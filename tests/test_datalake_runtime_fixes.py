"""Behavioral regressions without launching optional Spark, MySQL or paid providers.

The Spark doubles exercise orchestration/schema decisions, not the Delta runtime.
"""
import ast
from contextlib import contextmanager
import importlib.util
import json
from pathlib import Path
from types import SimpleNamespace

import pytest

ROOT = Path(__file__).resolve().parents[1]
LAKE = ROOT / "DataLake"


def load_file(path):
    spec = importlib.util.spec_from_file_location("lake_regression", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def sql_helpers():
    return vars(load_file(LAKE / "app/sql_safety.py"))


@pytest.mark.parametrize("query", [
    "SELECT GET_LOCK('shared',3600)", "SELECT RELEASE_LOCK('shared')",
    "SELECT custom_function(name) FROM products", "SELECT 1 INTO @state",
    "WITH RECURSIVE x AS (SELECT 1) SELECT * FROM x",
    'SELECT "GET_LOCK"(\'shared\',3600)', "SELECT `GET_LOCK`('shared',3600)",
])
def test_llm_sql_rejects_side_effects_and_unbounded_recursion(query):
    with pytest.raises(ValueError):
        sql_helpers()["safe_readonly_sql"](query)


@pytest.mark.parametrize("query", [
    "SELECT * FROM orders LIMIT 1000000",
    "WITH x AS (SELECT 1 LIMIT 1) SELECT * FROM orders",
])
def test_sql_outer_limit_cannot_be_bypassed(query):
    safe = sql_helpers()["safe_readonly_sql"](query)
    assert safe.endswith(") AS itlr_result LIMIT 200")


def test_chatbot_credentials_never_fall_back_to_root(monkeypatch):
    monkeypatch.delenv("MYSQL_CHATBOT_USER", raising=False)
    monkeypatch.delenv("MYSQL_CHATBOT_PASSWORD", raising=False)
    monkeypatch.setenv("MYSQL_ROOT_USER", "root")
    monkeypatch.setenv("MYSQL_ROOT_PASSWORD", "fixture-only")
    with pytest.raises(ValueError):
        sql_helpers()["readonly_credentials"]()


def test_query_has_readonly_transaction_timeout_and_result_cap():
    calls = []
    class Cursor:
        def execute(self, query, params=None):
            calls.append((query, params))
        def fetchmany(self, limit):
            calls.append(("fetchmany", limit))
            return [(1,)] * limit
        def close(self):
            calls.append(("cursor.close", None))
    class Connection:
        def cursor(self):
            return Cursor()
        def rollback(self):
            calls.append(("rollback", None))
        def close(self):
            calls.append(("connection.close", None))
    result = sql_helpers()["execute_readonly"](
        SimpleNamespace(raw_connection=lambda: Connection()), "SELECT 1")
    assert len(result) == 200
    assert calls[0] == ("SET SESSION MAX_EXECUTION_TIME = %s", (5000,))
    assert calls[1] == ("START TRANSACTION READ ONLY", None)
    assert calls[2][0].endswith(") AS itlr_result LIMIT 200")
    assert calls[-3:] == [("rollback", None), ("cursor.close", None), ("connection.close", None)]


def test_dagster_accepts_documented_data_plane_env(monkeypatch):
    settings = load_file(LAKE / "etl_pipeline/etl_pipeline/settings.py")
    for name in ("MINIO_ACCESS_KEY", "MINIO_SECRET_KEY"):
        monkeypatch.delenv(name, raising=False)
    for name, value in {"MINIO_LAKE_USER": "lake-reader", "MINIO_LAKE_PASSWORD": "fixture-secret",
                        "MINIO_ENDPOINT": "minio:9000", "DATALAKE_BUCKET": "lakehouse"}.items():
        monkeypatch.setenv(name, value)
    config = settings.minio_config_from_env()
    assert config["minio_access_key"] == "lake-reader"
    assert config["minio_secret_key"] == "fixture-secret"


def test_minio_must_not_mix_credentials_from_two_accounts(monkeypatch):
    settings = load_file(LAKE / "etl_pipeline/etl_pipeline/settings.py")
    monkeypatch.setenv("MINIO_ENDPOINT", "minio:9000")
    monkeypatch.setenv("DATALAKE_BUCKET", "lakehouse")
    monkeypatch.setenv("MINIO_LAKE_USER", "new-account")
    monkeypatch.delenv("MINIO_LAKE_PASSWORD", raising=False)
    monkeypatch.setenv("MINIO_SECRET_KEY", "old-account-secret")
    with pytest.raises(settings.MissingEnvVar):
        settings.minio_config_from_env()


def cdc_processor(spark):
    return lambda batch, batch_id: load_file(LAKE / "streaming/cdc_batches.py").process_batch(
        spark, batch, batch_id)


class Batch:
    def __init__(self, rows):
        self.rows = rows
    def select(self, *_):
        return self
    def collect(self):
        return self.rows


class SparkSink:
    def __init__(self):
        self.tables, self.views, self.statements = {}, {}, []
        self.catalog = SimpleNamespace(tableExists=lambda name: name in self.tables,
                                       dropTempView=lambda name: self.views.pop(name, None))
        self.conf = SimpleNamespace(set=lambda *_: None)
        self.sparkContext = SimpleNamespace(parallelize=lambda rows: rows)
        self.read = SimpleNamespace(json=lambda rows: self.createDataFrame([json.loads(row) for row in rows]))
    def table(self, name):
        return SimpleNamespace(columns=list(self.tables[name][0]))
    def createDataFrame(self, rows):
        sink = self
        class Frame:
            def __init__(self, rows):
                self.rows = rows
                self.write = self
            def createOrReplaceTempView(self, name):
                sink.views[name] = self.rows
            def format(self, *_):
                return self
            def mode(self, *_):
                return self
            def option(self, *_):
                return self
            def saveAsTable(self, name):
                sink.tables[name] = list(self.rows)
        return Frame(rows)
    def sql(self, statement):
        self.statements.append(statement)
        words = statement.split()
        if words[:2] == ["ALTER", "TABLE"]:
            column = statement.split("(", 1)[1].split()[0]
            if column in self.tables[words[2]][0]:
                raise ValueError("duplicate column")
            for row in self.tables[words[2]]:
                row[column] = None
        elif words[0] == "MERGE":
            target, view = words[2], words[5]
            ids = {r.get("_cdc_event_id") for r in self.tables[target]}
            self.tables[target].extend(r for r in self.views[view] if r["_cdc_event_id"] not in ids)


def event(op="c", pk=1):
    payload = {"op": op, "after": None if op == "d" else {"id": pk},
               "before": {"id": pk} if op == "d" else None}
    return SimpleNamespace(table_name="orders", value=json.dumps({"payload": payload}),
                           key=str(pk), event_timestamp="2026-12-05")


def test_cdc_second_batch_and_replay_are_idempotent():
    spark = SparkSink()
    process = cdc_processor(spark)
    batch = Batch([event(), event()])
    process(batch, 1)
    process(batch, 1)
    process(Batch([event(pk=2)]), 2)
    assert len(spark.tables["bronze.cdc_orders"]) == 2
    assert not any(s.startswith("ALTER") for s in spark.statements)


def test_cdc_preserves_delete_event_and_replay():
    spark = SparkSink()
    process = cdc_processor(spark)
    batch = Batch([event("d")])
    process(batch, 1)
    process(batch, 1)
    rows = spark.tables["bronze.cdc_orders"]
    assert len(rows) == 1 and rows[0]["id"] == 1
    assert rows[0]["_cdc_deleted"] is True


def test_cdc_retry_after_partial_failure_does_not_duplicate_first_table():
    spark = SparkSink()
    create = spark.createDataFrame
    failed = False
    def maybe_fail(rows):
        nonlocal failed
        if rows[0]['id'] == 2 and not failed:
            failed = True
            raise OSError('simulated second-table failure')
        return create(rows)
    spark.createDataFrame = maybe_fail
    second = event(pk=2)
    second.table_name = 'products'
    batch = Batch([event(), second])
    process = cdc_processor(spark)
    with pytest.raises(OSError):
        process(batch, 1)
    process(batch, 1)
    assert len(spark.tables['bronze.cdc_orders']) == 1
    assert len(spark.tables['bronze.cdc_products']) == 1


def test_cdc_legacy_schema_migration_runs_once():
    spark = SparkSink()
    spark.tables['bronze.cdc_orders'] = [{'id': 99}]
    process = cdc_processor(spark)
    process(Batch([event()]), 1)
    process(Batch([event()]), 1)
    assert len([s for s in spark.statements if s.startswith('ALTER')]) == 3
    assert len(spark.tables['bronze.cdc_orders']) == 2


def test_lesson_identity_survives_projection_and_gold_uses_snapshot():
    # The optional runtime is absent; check the critical Spark column/IO wiring too.
    silver = ast.parse((LAKE / "etl_pipeline/etl_pipeline/assets/silver_itlr.py").read_text())
    lesson_select = next(n for n in ast.walk(silver) if isinstance(n, ast.Assign)
                         and any(isinstance(t, ast.Name) and t.id == "lesson_events" for t in n.targets))
    assert 'F.col(\'lesson_id\')' in ast.unparse(lesson_select)
    gold = (LAKE / "etl_pipeline/etl_pipeline/assets/gold_itlr.py").read_text()
    assert '"merge_keys"' not in gold  # Rebuild the current snapshot, including removals.
    assert '"lesson_id"' in gold


def test_two_lessons_completed_at_the_same_time_are_not_collapsed():
    class Column:
        def __init__(self, name=None, value=None):
            self.name, self.value, self.output = name, value, name
        def alias(self, name):
            self.output = name
            return self
        def cast(self, _):
            return self
        def isin(self, *values):
            return lambda row: row[self.name] in values
        def get(self, row):
            return row[self.name] if self.name is not None else self.value
    class Frame:
        def __init__(self, rows):
            self.rows = rows
            self.na = self
        def drop(self, subset):
            return Frame([r for r in self.rows if all(r.get(k) is not None for k in subset)])
        def filter(self, predicate):
            return Frame([r for r in self.rows if predicate(r)])
        def select(self, *cols):
            cols = [Column(c) if isinstance(c, str) else c for c in cols]
            return Frame([{c.output: c.get(r) for c in cols} for r in self.rows])
        def join(self, other, key, _):
            return Frame([{**r, **s} for r in self.rows for s in other.rows if r[key] == s[key]])
        def unionByName(self, other):
            return Frame(self.rows + other.rows)
        def dropDuplicates(self):
            return Frame(list({tuple(sorted(r.items())): r for r in self.rows}.values()))
    spark = SimpleNamespace(sql=lambda _: None, createDataFrame=Frame)
    @contextmanager
    def session(*_):
        yield spark
    tree = ast.parse((LAKE / 'etl_pipeline/etl_pipeline/assets/silver_itlr.py').read_text())
    function = next(n for n in tree.body if isinstance(n, ast.FunctionDef)
                    and n.name == 'silver_itlr_interaction_events')
    function.decorator_list = []
    for arg in function.args.args:
        arg.annotation = None
    scope = {'get_spark_session': session, 'spark_config_from_env': lambda: {},
             'spark_output': lambda frame, _: frame, 'F': SimpleNamespace(
                 col=lambda name: Column(name), lit=lambda value: Column(value=value))}
    exec(compile(ast.Module(body=[function], type_ignores=[]), 'silver_itlr', 'exec'), scope)
    wrap = lambda rows: SimpleNamespace(to_pandas=lambda: rows)
    result = scope['silver_itlr_interaction_events'](
        SimpleNamespace(run=SimpleNamespace(run_id='fixture')),
        wrap([{'user_id': 1, 'course_id': 10, 'status': 'saved', 'updated_at': 'now'}]),
        wrap([{'id': 11, 'course_id': 10}, {'id': 12, 'course_id': 10}]),
        wrap([{'user_id': 1, 'lesson_id': 11, 'completed_at': 'now'},
              {'user_id': 1, 'lesson_id': 12, 'completed_at': 'now'}]))
    assert {r['lesson_id'] for r in result.rows} == {11, 12}
    assert all(r['event_type'] == 'lesson_completed' for r in result.rows)

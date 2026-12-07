import importlib
import sqlite3
import sys
from pathlib import Path
from types import ModuleType

import polars as pl
from dagster import build_op_context


def test_itlr_course_extraction_excludes_new_source_columns(monkeypatch):
    # Load the production assets without initializing the Spark/MinIO deployment.
    assets = ModuleType("bronze_test_assets")
    assets.__path__ = [str(Path(__file__).resolve().parents[1] / "etl_pipeline" / "assets")]
    monkeypatch.setitem(sys.modules, assets.__name__, assets)
    course = importlib.import_module(assets.__name__ + ".bronze_itlr").bronze_itlr_course

    with sqlite3.connect(":memory:") as db:
        db.execute("CREATE TABLE courses (item_id INTEGER, category TEXT, private_note TEXT)")
        db.execute("INSERT INTO courses VALUES (17, 'Python', 'fixture')")

        class Source:
            def extract_data(self, sql):
                result = db.execute(sql)
                return pl.DataFrame(result.fetchall(), schema=[c[0] for c in result.description], orient="row")

        with build_op_context(resources={"postgres_io_manager": Source()}) as context:
            frame = course(context).value
        assert frame.to_dicts() == [{"item_id": 17, "category": "Python"}]

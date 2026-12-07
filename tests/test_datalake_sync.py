import io
import json
from pathlib import Path

import pytest

from scripts.datalake_sync import (
    RESOURCE_POINTER, import_resources, publish_resources, read_object, validate_resources,
)

ROOT = Path(__file__).resolve().parents[1]
RESOURCE_COUNT = len((ROOT / 'data/curated_resources.jsonl').read_text().splitlines())


@pytest.fixture(autouse=True)
def _isolated_web_catalog(tmp_path, monkeypatch):
    monkeypatch.setenv('ITEMS_CSV', str(tmp_path / 'web_items.csv'))


class Lake:
    def __init__(self):
        self.objects = {}

    def put_object(self, bucket, key, data, length, content_type):
        self.objects[key] = data.read()

    def get_object(self, bucket, key):
        class Response(io.BytesIO):
            def release_conn(self):
                pass
        return Response(self.objects[key])


def test_curated_snapshot_roundtrip_and_retry(tmp_path):
    import os
    fd_before = len(os.listdir('/proc/self/fd'))
    lake = Lake()
    result = publish_resources(lake, 'lake', ROOT / 'data/curated_resources.jsonl')
    assert result['rows'] == RESOURCE_COUNT
    db = tmp_path / 'crawl.db'
    assert import_resources(lake, 'lake', db) == result
    assert import_resources(lake, 'lake', db) == result
    assert len(os.listdir('/proc/self/fd')) <= fd_before + 5
    import sqlite3
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT count(*) FROM docs').fetchone()[0] == RESOURCE_COUNT
        assert conn.execute('SELECT count(DISTINCT item_id) FROM item_map').fetchone()[0] == RESOURCE_COUNT


def test_snapshot_reimport_restores_missing_approved_document(tmp_path):
    import sqlite3
    lake = Lake()
    publish_resources(lake, 'lake', ROOT / 'data/curated_resources.jsonl')
    database = tmp_path / 'crawl.db'
    import_resources(lake, 'lake', database)
    with sqlite3.connect(database) as conn:
        conn.execute("UPDATE docs SET status='missing'")
    import_resources(lake, 'lake', database)
    with sqlite3.connect(database) as conn:
        assert conn.execute("SELECT count(*) FROM docs WHERE status='active'").fetchone()[0] == RESOURCE_COUNT


def test_snapshot_failure_rolls_back_documents_and_ids(tmp_path, monkeypatch):
    import sqlite3
    from itlr.collect.store import CollectStore
    lake = Lake()
    publish_resources(lake, 'lake', ROOT / 'data/curated_resources.jsonl')
    database = tmp_path / 'crawl.db'
    original = CollectStore.upsert_doc
    calls = 0
    def fail_second(self, doc):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise OSError('fixture ingest failure')
        return original(self, doc)
    monkeypatch.setattr(CollectStore, 'upsert_doc', fail_second)
    with pytest.raises(OSError, match='ingest failure'):
        import_resources(lake, 'lake', database)
    with sqlite3.connect(database) as conn:
        for table in ('docs', 'sources', 'item_map', 'title_seen'):
            assert conn.execute(f'SELECT count(*) FROM {table}').fetchone()[0] == 0


def test_reject_tampered_object_before_db_write(tmp_path):
    lake = Lake()
    publish_resources(lake, 'lake', ROOT / 'data/curated_resources.jsonl')
    pointer = json.loads(lake.objects[RESOURCE_POINTER])
    lake.objects[pointer['key']] += b'changed'
    with pytest.raises(ValueError, match='checksum'):
        import_resources(lake, 'lake', tmp_path / 'crawl.db')
    assert not (tmp_path / 'crawl.db').exists()


def test_reject_unapproved_source(tmp_path):
    row = json.loads((ROOT / 'data/curated_resources.jsonl').read_text().splitlines()[0])
    row['link'] = 'https://unapproved.example/page'
    path = tmp_path / 'resources.jsonl'
    path.write_text(json.dumps(row))
    with pytest.raises(ValueError, match='allowlist'):
        validate_resources(path)


def test_failed_publish_does_not_replace_current():
    lake = Lake()
    publish_resources(lake, 'lake', ROOT / 'data/curated_resources.jsonl')
    before = read_object(lake, 'lake', RESOURCE_POINTER)
    def fail(*args, **kwargs):
        raise OSError('upload failed')
    lake.put_object = fail
    with pytest.raises(OSError):
        publish_resources(lake, 'lake', ROOT / 'data/curated_resources.jsonl')
    assert read_object(lake, 'lake', RESOURCE_POINTER) == before


def test_id_conflict_is_detected_before_import_changes(tmp_path):
    import sqlite3
    lake = Lake()
    publish_resources(lake, 'lake', ROOT / 'data/curated_resources.jsonl')
    db = tmp_path / 'crawl.db'
    import_resources(lake, 'lake', db)
    with sqlite3.connect(db) as conn:
        conn.execute('UPDATE item_map SET item_id=9999999 WHERE item_id=(SELECT min(item_id) FROM item_map)')
        before = conn.execute('SELECT * FROM docs ORDER BY doc_id').fetchall()
    with pytest.raises(ValueError, match='conflicts'):
        import_resources(lake, 'lake', db)
    with sqlite3.connect(db) as conn:
        assert conn.execute('SELECT * FROM docs ORDER BY doc_id').fetchall() == before


def _web_rows(monkeypatch, rows):
    import sys
    from types import SimpleNamespace
    class Connection:
        def __enter__(self):
            return self
        def __exit__(self, *args):
            pass
        def execute(self, sql, *args):
            self._rows = rows if 'origin' in sql else [r[:2] for r in rows]
            return self
        def fetchall(self):
            return self._rows
    monkeypatch.setitem(sys.modules, 'psycopg', SimpleNamespace(connect=lambda _: Connection()))
    monkeypatch.setenv('DATABASE_URL', 'fixture')


def test_web_id_collision_rejected_before_sqlite_changes(tmp_path, monkeypatch):
    lake = Lake()
    publish_resources(lake, 'lake', ROOT / 'data/curated_resources.jsonl')
    row = json.loads((ROOT / 'data/curated_resources.jsonl').read_text().splitlines()[0])
    _web_rows(monkeypatch, [(int(row['item_id']), 'https://community.example/existing', 'community:post:1')])
    with pytest.raises(ValueError, match='Web catalog stable ID conflicts'):
        import_resources(lake, 'lake', tmp_path / 'crawl.db', sync_web=True)
    assert not (tmp_path / 'crawl.db').exists()


def test_web_url_collision_rejected_before_sqlite_changes(tmp_path, monkeypatch):
    lake = Lake()
    publish_resources(lake, 'lake', ROOT / 'data/curated_resources.jsonl')
    row = json.loads((ROOT / 'data/curated_resources.jsonl').read_text().splitlines()[0])
    # Same URL already exists in the Web catalog under a different stable ID.
    _web_rows(monkeypatch, [(int(row['item_id']) + 900000, row['link'], row['origin'])])

    def must_not_import(*args, **kwargs):
        raise AssertionError('snapshot imported despite Web URL conflict')

    monkeypatch.setattr('scripts.import_curated_snapshot.import_snapshot', must_not_import)
    with pytest.raises(ValueError, match='Web catalog URL conflicts'):
        import_resources(lake, 'lake', tmp_path / 'crawl.db', sync_web=True)
    assert not (tmp_path / 'crawl.db').exists()


def _write_community_csv(path, item_id):
    import csv
    from scripts.export_web_catalog import COLS
    with path.open('w', newline='', encoding='utf-8') as handle:
        writer = csv.DictWriter(handle, fieldnames=COLS)
        writer.writeheader()
        writer.writerow({column: '' for column in COLS} | {
            'item_id': str(item_id), 'title': 'Community upload', 'link': 'https://community.example/upload'})


def _fake_node(monkeypatch):
    calls = []

    def run(args, **kwargs):
        calls.append(kwargs)
        return None

    monkeypatch.setattr('subprocess.run', run)
    return calls


def test_sync_web_updates_canonical_catalog_csv(tmp_path, monkeypatch):
    import csv
    lake = Lake()
    publish_resources(lake, 'lake', ROOT / 'data/curated_resources.jsonl')
    csv_path = tmp_path / 'web_items.csv'
    _write_community_csv(csv_path, 900001)
    monkeypatch.setenv('ITEMS_CSV', str(csv_path))
    monkeypatch.setenv('ITLR_LAKE_SECRET_KEY', 'must-not-leak')
    _web_rows(monkeypatch, [])
    calls = _fake_node(monkeypatch)
    result = import_resources(lake, 'lake', tmp_path / 'crawl.db', sync_web=True)
    assert result['rows'] == RESOURCE_COUNT
    with csv_path.open(newline='', encoding='utf-8') as handle:
        rows = list(csv.DictReader(handle))
    assert len(rows) == RESOURCE_COUNT + 1
    assert any(row['item_id'] == '900001' for row in rows)
    assert calls and all('ITLR_LAKE_' not in (call.get('env') or {}) for call in calls)


def test_sync_web_rejects_community_id_collision(tmp_path, monkeypatch):
    lake = Lake()
    publish_resources(lake, 'lake', ROOT / 'data/curated_resources.jsonl')
    row = json.loads((ROOT / 'data/curated_resources.jsonl').read_text().splitlines()[0])
    csv_path = tmp_path / 'web_items.csv'
    _write_community_csv(csv_path, int(row['item_id']))
    monkeypatch.setenv('ITEMS_CSV', str(csv_path))
    _web_rows(monkeypatch, [])
    calls = _fake_node(monkeypatch)
    with pytest.raises(ValueError, match='Community catalog IDs collide'):
        import_resources(lake, 'lake', tmp_path / 'crawl.db', sync_web=True)
    assert calls == []
    assert not (tmp_path / 'crawl.db').exists()


def test_publish_rejects_new_community_collision_after_prepare(tmp_path, monkeypatch):
    from scripts.datalake_sync import prepare_web_catalog, write_web_catalog
    from scripts.export_web_catalog import _write_atomic
    target, fresh = tmp_path / 'web.csv', tmp_path / 'fresh.csv'
    _write_community_csv(target, 1)
    _write_atomic(fresh, [{'item_id': '2', 'title': 'Lake resource', 'origin': 'crawl:fixture'}])
    monkeypatch.setenv('ITEMS_CSV', str(target))
    path, prepared = prepare_web_catalog(fresh)
    # A Web process can allocate ID 2 before a detached prepared catalog is published.
    with target.open('a', newline='', encoding='utf-8') as handle:
        import csv
        from scripts.export_web_catalog import COLS
        csv.DictWriter(handle, fieldnames=COLS).writerow({'item_id': '2', 'title': 'New community upload'})
    before = target.read_bytes()
    with pytest.raises(ValueError, match='Community catalog IDs collide'):
        write_web_catalog(path, prepared)
    assert target.read_bytes() == before


def test_sync_holds_catalog_lock_through_db_publish(tmp_path, monkeypatch):
    from itlr.catalog_lock import catalog_lock
    from scripts.export_web_catalog import _read_rows
    lake = Lake()
    publish_resources(lake, 'lake', ROOT / 'data/curated_resources.jsonl')
    target = tmp_path / 'web.csv'
    _write_community_csv(target, 900001)
    monkeypatch.setenv('ITEMS_CSV', str(target))
    _web_rows(monkeypatch, [])

    def publish(*args, **kwargs):
        with pytest.raises(TimeoutError):
            with catalog_lock(target, timeout=0.05):
                pytest.fail('Web allocation entered the Lake publish critical section')

    monkeypatch.setattr('subprocess.run', publish)
    import_resources(lake, 'lake', tmp_path / 'crawl.db', sync_web=True)
    assert len(_read_rows(target)) == RESOURCE_COUNT + 1


def test_sync_reserves_catalog_ids_before_web_transaction(tmp_path, monkeypatch):
    from scripts.export_web_catalog import _read_rows
    lake = Lake()
    publish_resources(lake, 'lake', ROOT / 'data/curated_resources.jsonl')
    target = tmp_path / 'web.csv'
    _write_community_csv(target, 1)
    monkeypatch.setenv('ITEMS_CSV', str(target))
    _web_rows(monkeypatch, [])
    lake_ids = {int(row['item_id']) for row in validate_resources(ROOT / 'data/curated_resources.jsonl')}
    def publish(*args, **kwargs):
        assert lake_ids.issubset({int(row['item_id']) for row in _read_rows(target)})
        raise OSError('fixture Web transaction failed')
    monkeypatch.setattr('subprocess.run', publish)
    with pytest.raises(OSError, match='Web transaction failed'):
        import_resources(lake, 'lake', tmp_path / 'crawl.db', sync_web=True)
    # Failure leaves IDs reserved, so subsequent community uploads cannot reuse them.
    assert max(int(row['item_id']) for row in _read_rows(target)) >= max(lake_ids)


def test_learning_snapshot_streams_batches_and_commits_only_complete_files(monkeypatch):
    from contextlib import nullcontext
    from types import SimpleNamespace
    import hashlib
    import sys
    import pyarrow.parquet as pq
    from scripts import datalake_sync as sync

    class Cursor:
        description = [SimpleNamespace(name='id', type_code=23)]
        position = 0

        def execute(self, statement):
            assert '*' not in str(statement), 'schema additions must not automatically enter the lake'

        def fetchmany(self, size):
            assert 0 < size <= 2048
            rows = [(i,) for i in range(self.position, min(self.position + size, 4097))]
            self.position += len(rows)
            return rows

    class Connection:
        def execute(self, statement):
            assert 'REPEATABLE READ READ ONLY' in statement

        def cursor(self, name=None):
            assert name, 'use a server-side cursor to bound libpq memory'
            return nullcontext(Cursor())

    psycopg = SimpleNamespace(connect=lambda _: nullcontext(Connection()),
                              sql=SimpleNamespace(SQL=lambda s: s, Identifier=str))
    monkeypatch.setitem(sys.modules, 'psycopg', psycopg)
    lake = Lake()
    manifest = sync.export_learning(lake, 'lake', 'fixture')
    for info in manifest['tables'].values():
        payload = lake.objects[info['key']]
        assert info['rows'] == 4097
        assert info['sha256'] == hashlib.sha256(payload).hexdigest()
        parquet = pq.ParquetFile(io.BytesIO(payload))
        assert parquet.num_row_groups > 1
        assert parquet.read().to_pydict()['id'] == list(range(4097))


def test_lake_import_into_managed_web_catalog_keeps_both_aliases(tmp_path, monkeypatch):
    import csv
    from scripts.export_web_catalog import COLS, export

    snapshot = tmp_path / 'approved.jsonl'
    source = tmp_path / 'source.csv'
    target = tmp_path / 'web_items.csv'
    resources = ROOT / 'data/curated_resources.jsonl'
    first = json.loads(resources.read_text().splitlines()[0])
    with source.open('w', newline='') as out:
        writer = csv.DictWriter(out, fieldnames=COLS + ['full_text'], extrasaction='ignore')
        writer.writeheader()
        writer.writerow(first)
    export(source, target, snapshot)
    old = snapshot.resolve().parent
    lake = Lake()
    publish_resources(lake, 'lake', resources)
    _web_rows(monkeypatch, [])
    _fake_node(monkeypatch)
    import_resources(lake, 'lake', tmp_path / 'crawl.db', sync_web=True)
    assert target.is_symlink() and snapshot.is_symlink()
    assert snapshot.resolve().parent == target.resolve().parent != old
    with target.open(newline='') as handle:
        csv_ids = {int(row['item_id']) for row in csv.DictReader(handle)}
    assert {int(json.loads(line)['item_id']) for line in snapshot.read_text().splitlines()} == csv_ids
    assert len(csv_ids) == RESOURCE_COUNT

@pytest.mark.parametrize("existing", ["other_origin", "duplicate_url", "other_spelling"])
def test_lake_preflight_checks_full_db_identity(tmp_path, monkeypatch, existing):
    lake = Lake()
    path = ROOT / 'data/curated_resources.jsonl'
    publish_resources(lake, 'lake', path)
    row = json.loads(path.read_text().splitlines()[0])
    key = int(row['item_id']), row['link'], row['origin']
    db_rows = {
        "other_origin": [(key[0], key[1], 'community:post:1')],
        "duplicate_url": [key, (key[0] + 900000, key[1], key[2])],
        "other_spelling": [(key[0], key[1] + '#fragment', key[2])],
    }
    _web_rows(monkeypatch, db_rows[existing])
    calls = _fake_node(monkeypatch)
    with pytest.raises(ValueError, match='Web catalog'):
        import_resources(lake, 'lake', tmp_path / 'crawl.db', sync_web=True)
    assert not calls
    assert not (tmp_path / 'crawl.db').exists()
    assert not (tmp_path / 'web_items.csv').exists()


def test_publish_uses_the_bytes_validated_before_source_replacement(tmp_path, monkeypatch):
    from scripts import import_curated_snapshot as snapshot
    lake = Lake()
    path = tmp_path / 'snapshot.jsonl'
    original = (ROOT / 'data/curated_resources.jsonl').read_bytes().splitlines()[0]
    path.write_bytes(original)
    validate = snapshot.validate_row
    def replace_source(row, allowed):
        path.write_bytes(b'{}')
        return validate(row, allowed)
    monkeypatch.setattr(snapshot, 'validate_row', replace_source)
    publish_resources(lake, 'lake', path)
    published = json.loads(lake.objects[RESOURCE_POINTER])
    assert lake.objects[published["key"]] == original

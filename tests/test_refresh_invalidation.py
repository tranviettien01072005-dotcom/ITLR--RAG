"""Invariant: activating artifacts must invalidate the serving API engine."""

import hashlib
import json
import threading
from pathlib import Path
from types import SimpleNamespace
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from scripts.refresh_pipeline import reload_api


@pytest.fixture(autouse=True)
def _isolated_artifacts(tmp_path, monkeypatch):
    from itlr import config
    monkeypatch.setattr(config, 'ARTIFACTS_DIR', tmp_path / 'artifacts')
    monkeypatch.setattr(config, 'COLLECT_DB', tmp_path / 'var/data/collect/crawl.db')
    monkeypatch.delenv('ITEMS_CSV', raising=False)


def _successful_build(cmd, calls):
    """Model subprocess output, including the private receipt and catalog used for sync."""
    import pandas as pd
    from itlr import versioning
    calls.append(cmd)
    if 'scripts/build_all_v2.py' in cmd:
        directory = versioning.create_version_dir()
        frame = pd.DataFrame([dict(item_id=1, title='Document', origin='crawl:docs',
                                   link='https://example.org/doc', full_text='body')])
        frame.to_csv(directory / 'catalog.csv', index=False)
        frame.to_pickle(directory / 'item_list.pkl')
        versioning.write_manifest(directory, {'probe': 'ok'})
        digest = hashlib.sha256((directory / versioning.MANIFEST).read_bytes()).hexdigest()
        Path(cmd[cmd.index('--result-file') + 1]).write_text(json.dumps({
            'version': directory.name, 'manifest_sha256': digest}))
    return SimpleNamespace(returncode=0)


class _Handler(BaseHTTPRequestHandler):
    token = "secret"
    def do_POST(self):
        assert self.path == "/admin/reload"
        assert self.headers["X-Admin-Token"] == self.token
        body = json.dumps({"ok": True, "artifacts": {"version": "v2"}}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)
    def log_message(self, *_args):
        pass


def test_reload_api_uses_admin_token_and_returns_fingerprint():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        payload = reload_api(f"http://127.0.0.1:{server.server_port}", "secret", timeout=5)
        assert payload["artifacts"]["version"] == "v2"
    finally:
        server.shutdown()


def test_reload_api_fails_on_wrong_token():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        with pytest.raises(Exception):
            reload_api(f"http://127.0.0.1:{server.server_port}", "wrong", timeout=5)
    finally:
        server.shutdown()


@pytest.mark.parametrize('change', ['missing', 'restored', 'updated_quality', 'policy_changed'])
def test_main_rebuilds_for_index_state_changes(tmp_path, monkeypatch, change):
    from scripts import refresh_pipeline as refresh
    import sys
    out = tmp_path / 'var/data/collect'
    out.mkdir(parents=True)
    (out / 'last_run.json').write_text(json.dumps({'totals': {'new': 0, 'updated': 0, change: 1}}))
    calls = []
    monkeypatch.setattr(refresh, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['refresh_pipeline.py'])
    monkeypatch.setattr(refresh, '_run', lambda cmd, timeout: _successful_build(cmd, calls))
    monkeypatch.delenv('ITLR_API_URL', raising=False)
    assert refresh.main() == 0
    assert any('scripts/build_all_v2.py' in cmd for cmd in calls)


def _index_doc():
    return dict(content_key='key', source_id='source', external_id='',
                url='https://example.org/doc', norm_url='https://example.org/doc',
                title='Title', description='', text='Body', tags='', author='',
                published_at='', lang='en', license='MIT', full_text_allowed=1,
                content_hash='body-hash', n_chars=4, quality_status='ok',
                status='active', fetched_at='2026-12-05T00:00:00Z')


@pytest.mark.parametrize('field,value', [('status', 'missing'), ('quality_status', 'rejected'),
                                        ('text', 'Changed normalized body with original crawl hash'),
                                        ('full_text_allowed', 0), ('title', 'New title')])
def test_main_detects_index_drift_even_when_crawl_reports_unchanged(tmp_path, monkeypatch, field, value):
    import sys
    from itlr import config
    from itlr.collect.store import CollectStore
    from scripts import refresh_pipeline as refresh
    out = tmp_path / 'var/data/collect'
    out.mkdir(parents=True)
    database = out / 'crawl.db'
    store = CollectStore(database)
    store.upsert_doc(_index_doc())
    monkeypatch.setattr(config, 'COLLECT_DB', database)
    monkeypatch.setattr(refresh, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['refresh_pipeline.py'])
    monkeypatch.delenv('ITLR_API_URL', raising=False)
    (out / 'last_run.json').write_text(json.dumps({'totals': {'new': 1, 'updated': 0}}))
    calls = []
    monkeypatch.setattr(refresh, '_run', lambda cmd, timeout: _successful_build(cmd, calls))
    assert refresh.main() == 0
    calls.clear()
    (out / 'last_run.json').write_text(json.dumps({'totals': {'new': 0, 'updated': 0}}))
    # A stable rerun must remain idempotent.
    assert refresh.main() == 0
    assert not any('scripts/build_all_v2.py' in cmd for cmd in calls)
    store._conn.execute(f'UPDATE docs SET {field}=?', (value,))
    store._conn.commit()
    calls.clear()
    assert refresh.main() == 0
    assert any('scripts/build_all_v2.py' in cmd for cmd in calls)
    store.close()


def test_refresh_rebuilds_when_source_category_changes(tmp_path, monkeypatch):
    import sys
    from contextlib import closing
    from itlr import config
    from itlr.collect.store import CollectStore
    from itlr.collect.sources import Source
    from scripts import refresh_pipeline as refresh

    out = tmp_path / 'var/data/collect'
    out.mkdir(parents=True)
    with closing(CollectStore(out / 'crawl.db')) as store:
        source = Source('source', 'web', 'Source', 'Platform', 'https://example.org',
                        True, 'MIT', category='DevOps')
        store.upsert_source(source.as_dict())
        store.upsert_doc(_index_doc())
        monkeypatch.setattr(config, 'COLLECT_DB', out / 'crawl.db')
        monkeypatch.setattr(refresh, 'ROOT', tmp_path)
        monkeypatch.setattr(sys, 'argv', ['refresh_pipeline.py'])
        monkeypatch.delenv('ITLR_API_URL', raising=False)
        (out / 'last_run.json').write_text(json.dumps({'totals': {'new': 0, 'updated': 0}}))
        calls = []
        monkeypatch.setattr(refresh, '_run', lambda cmd, timeout: _successful_build(cmd, calls))
        assert refresh.main() == 0
        calls.clear()
        source.max_items_per_run += 1
        store.upsert_source(source.as_dict())
        assert refresh.main() == 0
        assert not any('scripts/build_all_v2.py' in cmd for cmd in calls)
        calls.clear()
        source.category = 'An ninh mạng'
        store.upsert_source(source.as_dict())
        assert refresh.main() == 0
        assert any('scripts/build_all_v2.py' in cmd for cmd in calls)


def test_failed_build_is_retried_after_crawl_becomes_unchanged(tmp_path, monkeypatch):
    import sys
    from itlr import config
    from itlr.collect.store import CollectStore
    from scripts import refresh_pipeline as refresh
    out = tmp_path / 'var/data/collect'
    out.mkdir(parents=True)
    store = CollectStore(out / 'crawl.db')
    store.upsert_doc(_index_doc())
    store.close()
    monkeypatch.setattr(config, 'COLLECT_DB', out / 'crawl.db')
    monkeypatch.setattr(refresh, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['refresh_pipeline.py'])
    (out / 'last_run.json').write_text(json.dumps({'totals': {'new': 1}}))
    calls = []
    monkeypatch.setattr(refresh, '_run', lambda cmd, timeout: calls.append(cmd) or SimpleNamespace(returncode=1 if 'scripts/build_all_v2.py' in cmd else 0))
    assert refresh.main() == 1
    calls.clear()
    (out / 'last_run.json').write_text(json.dumps({'totals': {'new': 0, 'updated': 0}}))
    assert refresh.main() == 1
    assert any('scripts/build_all_v2.py' in cmd for cmd in calls)


def test_deferred_reload_runs_when_config_arrives_without_rebuilding(tmp_path, monkeypatch):
    import sys
    from itlr import config
    from itlr.collect.store import CollectStore
    from scripts import refresh_pipeline as refresh
    out = tmp_path / 'var/data/collect'
    out.mkdir(parents=True)
    store = CollectStore(out / 'crawl.db')
    store.upsert_doc(_index_doc())
    store.close()
    monkeypatch.setattr(config, 'COLLECT_DB', out / 'crawl.db')
    monkeypatch.setattr(refresh, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['refresh_pipeline.py'])
    monkeypatch.delenv('ITLR_API_URL', raising=False)
    calls, reloads = [], []
    monkeypatch.setattr(refresh, '_run', lambda cmd, timeout: _successful_build(cmd, calls))
    (out / 'last_run.json').write_text(json.dumps({'totals': {'new': 1}}))
    assert refresh.main() == 0
    monkeypatch.setenv('ITLR_API_URL', 'http://test.invalid')
    monkeypatch.setenv('ITLR_ADMIN_TOKEN', 'fixture')
    def reload(*args):
        reloads.append(args)
        receipt = json.loads((out / 'last_refresh.json').read_text())
        return {'ok': True, 'artifacts': {'version': receipt['indexed_version'],
                                          'manifest_sha256': receipt['synced_manifest_sha256']}}
    monkeypatch.setattr(refresh, 'reload_api', reload)
    (out / 'last_run.json').write_text(json.dumps({'totals': {'new': 0}}))
    calls.clear()
    monkeypatch.delenv('DATABASE_URL', raising=False)
    assert refresh.main() == 1
    assert not reloads
    monkeypatch.setenv('DATABASE_URL', 'fixture')
    def sync(cmd, *, env, **kwargs):
        assert cmd[-2:] == ['run', 'sync']
        assert Path(env['ITEMS_CSV']).read_text().startswith('item_id,title,')
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(refresh.subprocess, 'run', sync)
    assert refresh.main() == 0
    assert len(reloads) == 1
    assert not any('scripts/build_all_v2.py' in cmd for cmd in calls)
    assert json.loads((out / 'last_refresh.json').read_text())['reload_pending'] is False


def test_reload_failure_payload_does_not_clear_pending(monkeypatch):
    from scripts import refresh_pipeline as refresh
    monkeypatch.setenv('ITLR_API_URL', 'http://test.invalid')
    monkeypatch.setenv('ITLR_ADMIN_TOKEN', 'fixture')
    monkeypatch.setattr(refresh, 'reload_api', lambda *args: {'ok': False})
    summary = {}
    assert refresh._reload_serving_api(summary) is False
    assert summary['reload_pending'] is True


def test_sync_failure_keeps_staged_release_unpublished(tmp_path, monkeypatch):
    import sys
    from scripts import refresh_pipeline as refresh

    out = tmp_path / "var/data"
    out.mkdir(parents=True)
    (out / "last_build.json").write_text(json.dumps({"version": "candidate"}))
    monkeypatch.setattr(refresh, "ROOT", tmp_path)
    monkeypatch.setattr(sys, "argv", ["refresh_pipeline.py", "--force-build", "--sync-web"])
    commands = []
    monkeypatch.setattr(refresh, "_run", lambda cmd, timeout: _successful_build(cmd, commands))
    monkeypatch.setattr(refresh, "_publish_web_catalog", lambda *args: False)
    monkeypatch.setattr(refresh, "_reload_serving_api", lambda *_: pytest.fail("Reload after failed sync"))

    assert refresh.main() == 1
    assert "--no-activate" in commands[1]
    summary = json.loads((out / "collect/last_refresh.json").read_text())
    assert summary["activated_version"] is None


def test_reload_must_confirm_expected_artifact_version(monkeypatch):
    from scripts import refresh_pipeline as refresh

    monkeypatch.setenv("ITLR_API_URL", "http://test.invalid")
    monkeypatch.setenv("ITLR_ADMIN_TOKEN", "fixture")
    monkeypatch.setattr(refresh, "reload_api", lambda *_: {"ok": True, "artifacts": {"version": "old"}})
    summary = {"activated_version": "new", "synced_version": "new"}

    assert refresh._reload_serving_api(summary) is False
    assert summary["reload_pending"] is True


def test_build_policy_is_part_of_index_fingerprint(tmp_path, monkeypatch):
    from scripts import refresh_pipeline as refresh
    from itlr.collect.store import CollectStore
    db = tmp_path / 'crawl.db'
    store = CollectStore(db)
    store.upsert_doc(_index_doc())
    store.close()
    plain = refresh._index_fingerprint(db)
    assert refresh._index_fingerprint(db, with_cf=True) != plain
    monkeypatch.setenv('EMBEDDING_MODEL', 'different-test-model')
    assert refresh._index_fingerprint(db) != plain


def test_chunking_policy_invalidates_existing_index(tmp_path, monkeypatch):
    from itlr.collect import chunk
    from itlr.collect.store import CollectStore
    from scripts import refresh_pipeline as refresh
    db = tmp_path / 'crawl.db'
    store = CollectStore(db)
    store.upsert_doc(_index_doc())
    store.close()
    original = refresh._index_fingerprint(db)
    monkeypatch.setitem(chunk.INDEX_CHUNKING, 'max_chars', 450)
    assert refresh._index_fingerprint(db) != original


def test_corrupt_refresh_receipt_stops_before_external_writes(tmp_path, monkeypatch):
    import sys
    from scripts import refresh_pipeline as refresh
    state = tmp_path / 'var/data/collect/last_refresh.json'
    state.parent.mkdir(parents=True)
    state.write_text('{"pending_release":')
    monkeypatch.setattr(refresh, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['refresh_pipeline.py'])
    monkeypatch.setattr(refresh, '_run', lambda *a, **kw: pytest.fail('invalid receipt reached subprocess'))
    assert refresh.main() == 1
    assert state.read_text() == '{"pending_release":'


@pytest.mark.parametrize('fields', [
    {}, {'manifest_sha256': None}, {'manifest_sha256': 'invalid'},
    *({'manifest_sha256': 'a' * 64, 'version': version} for version in (None, '', 'broken/name')),
])
def test_new_build_receipt_requires_valid_identity_before_publication(tmp_path, monkeypatch, fields):
    import sys
    from itlr import versioning
    from scripts import refresh_pipeline as refresh

    monkeypatch.setattr(refresh, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['refresh_pipeline.py', '--force-build'])
    monkeypatch.delenv('ITLR_API_URL', raising=False)
    def build(cmd, timeout):
        result = _successful_build(cmd, [])
        if '--result-file' in cmd:
            path = Path(cmd[cmd.index('--result-file') + 1])
            version = json.loads(path.read_text())['version']
            path.write_text(json.dumps({'version': version, **fields}))
        return result

    monkeypatch.setattr(refresh, '_run', build)
    assert refresh.main() == 1
    data = tmp_path / 'var/data'
    state = json.loads((data / 'collect/last_refresh.json').read_text())
    assert 'build_error' in state and 'pending_release' not in state
    assert versioning.current_version() is None
    assert not (data / 'web_items.csv').exists()


def test_reload_rejects_same_name_with_different_manifest(monkeypatch):
    from scripts import refresh_pipeline as refresh
    monkeypatch.setenv('ITLR_API_URL', 'http://fixture.invalid')
    monkeypatch.setenv('ITLR_ADMIN_TOKEN', 'fixture')
    monkeypatch.setattr(refresh, 'reload_api', lambda *a: {
        'ok': True, 'artifacts': {'version': 'v1', 'manifest_sha256': '0' * 64}})
    summary = dict(activated_version='v1', synced_version='v1', synced_manifest_sha256='1' * 64)
    assert not refresh._reload_serving_api(summary)
    assert summary['reload_pending']


def test_unchanged_sync_uses_active_candidate_and_retains_rollback(tmp_path, monkeypatch):
    import sys
    from itlr import config, versioning
    from itlr.collect.store import CollectStore
    from scripts import refresh_pipeline as refresh

    data = tmp_path / 'var/data'
    collect = data / 'collect'
    collect.mkdir(parents=True)
    store = CollectStore(collect / 'crawl.db')
    store.upsert_doc(_index_doc())
    store.close()
    monkeypatch.setattr(refresh, 'ROOT', tmp_path)
    monkeypatch.setattr(config, 'ARTIFACTS_DIR', tmp_path / 'artifacts')
    monkeypatch.setattr(config, 'COLLECT_DB', collect / 'crawl.db')
    for version in ('v1', 'v2'):
        directory = versioning.create_version_dir(config.ARTIFACTS_DIR, version)
        (directory / 'catalog.csv').write_text('item_id,title\n1,resource\n')
        versioning.write_manifest(directory, {'probe': 'ok'})
        versioning.activate(config.ARTIFACTS_DIR, version)
    (collect / 'last_run.json').write_text(json.dumps({'totals': {'new': 0}}))
    (collect / 'last_refresh.json').write_text(json.dumps({
        'indexed_version': 'v2', 'indexed_fingerprint': refresh._index_fingerprint(config.COLLECT_DB)}))
    monkeypatch.setattr(sys, 'argv', ['refresh_pipeline.py', '--sync-web', '--keep', '1'])
    calls, publications = [], []
    monkeypatch.setattr(refresh, '_run', lambda cmd, timeout: _successful_build(cmd, calls))
    monkeypatch.setattr(refresh, '_publish_web_catalog',
                        lambda candidate, sync, summary: publications.append((candidate, sync)) or True)
    assert refresh.main() == 0
    assert not any('scripts/build_all_v2.py' in cmd for cmd in calls)
    assert publications == [(directory, True)]
    assert versioning.history_prev_version(config.ARTIFACTS_DIR) == 'v1'


def test_rollback_republishes_previous_candidate_before_reload(tmp_path, monkeypatch):
    import sys
    from itlr import config, versioning
    from scripts import refresh_pipeline as refresh
    monkeypatch.setattr(refresh, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['refresh_pipeline.py', '--rollback', '--sync-web'])
    monkeypatch.delenv('ITLR_API_URL', raising=False)
    for name in ('first', 'second'):
        directory = versioning.create_version_dir(config.ARTIFACTS_DIR, name)
        versioning.write_manifest(directory, {'probe': 'ok'})
        versioning.activate(config.ARTIFACTS_DIR, name)
    calls = []
    monkeypatch.setattr(refresh, '_publish_web_catalog', lambda candidate, sync, summary:
                        calls.append((candidate.name, sync, versioning.current_version())) or True)
    assert refresh.main() == 0
    assert calls == [('first', True, 'second')]
    assert versioning.current_version() == 'first'
    assert versioning.read_history()[-1]['event'] == 'rollback'


def test_serving_reload_requires_postgres_sync_for_same_version(monkeypatch):
    from scripts import refresh_pipeline as refresh
    monkeypatch.setenv('ITLR_API_URL', 'http://fixture.invalid')
    monkeypatch.setenv('ITLR_ADMIN_TOKEN', 'fixture')
    monkeypatch.setattr(refresh, 'reload_api', lambda *a: pytest.fail('unsynced release reached API'))
    summary = dict(activated_version='candidate', synced_version='previous')
    assert not refresh._reload_serving_api(summary)
    assert summary['reload_pending']


@pytest.mark.parametrize('kind', ['real', 'mixed', 'tampered'])
def test_rollback_before_catalog_csv_uses_only_verified_real_index(tmp_path, monkeypatch, kind):
    import sys
    import pandas as pd
    from itlr import versioning
    from scripts import refresh_pipeline as refresh

    monkeypatch.setattr(refresh, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['refresh_pipeline.py', '--rollback', '--sync-web'])
    monkeypatch.delenv('ITLR_API_URL', raising=False)
    monkeypatch.setenv('DATABASE_URL', 'fixture')
    old = versioning.create_version_dir(version='old')
    row = dict(item_id=1, title='Old', origin='crawl:docs', link='https://example.org/1',
               full_text='Chữ cũ\nLine two')
    rows = [row]
    if kind == 'mixed':
        rows.append({**row, 'item_id': 3, 'origin': 'legacy'})
    pd.DataFrame(rows).to_pickle(old / 'item_list.pkl')
    versioning.write_manifest(old, {'probe': 'ok'})
    versioning.activate(version='old')
    current = versioning.create_version_dir(version='new')
    fresh = pd.DataFrame([{**row, 'item_id': 2, 'link': 'https://example.org/2',
                           'title': 'New', 'full_text': 'New text'}])
    fresh.to_csv(current / 'catalog.csv', index=False)
    fresh.to_pickle(current / 'item_list.pkl')
    versioning.write_manifest(current, {'probe': 'ok'})
    assert refresh._promote({'pending_release': dict(version='new', previous='old', sync_web=False,
                                                     fingerprint='new', keep=2)})
    data = tmp_path / 'var/data'
    fresh.to_csv(data / 'itlr_v2_items.csv', index=False)  # Mutable mirror belongs to the new version.
    web, snapshot = data / 'web_items.csv', data / 'curated_resources.jsonl'
    before = web.resolve(), snapshot.resolve(), versioning.read_history()
    old_manifest = (old / 'MANIFEST.json').read_bytes()
    if kind == 'tampered':
        (old / 'item_list.pkl').write_bytes(b'changed')
        monkeypatch.setattr(pd, 'read_pickle', lambda *_: pytest.fail('Loaded an unverified pickle'))
    synced = []
    def sync(cmd, *, env, **kwargs):
        assert versioning.current_version() == 'new'
        synced.extend(pd.read_csv(env['ITEMS_CSV']).item_id)
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(refresh.subprocess, 'run', sync)
    if kind == 'real':
        assert refresh.main() == 0
        assert synced == [1]
        assert list(pd.read_csv(web).item_id) == [1]
        assert json.loads(snapshot.read_text())['full_text'] == row['full_text']
        assert versioning.current_version() == 'old'
        versioning.verify_integrity(old, required=True)
    else:
        assert refresh.main() == 1
        assert synced == []
        assert versioning.current_version() == 'new'
        assert (web.resolve(), snapshot.resolve(), versioning.read_history()) == before
        if kind == 'mixed':
            error = json.loads((data / 'collect/last_refresh.json').read_text())['publication_error']
            assert 'only real crawl' in error
    assert (old / 'MANIFEST.json').read_bytes() == old_manifest
    assert not (old / 'catalog.csv').exists()


@pytest.mark.parametrize('boundary', ['projected_catalog', 'db_commit', 'version_pointer', 'history_mirror'])
def test_release_retry_converges_under_injected_failures(tmp_path, monkeypatch, boundary):
    import pandas as pd
    from itlr import versioning
    from scripts import export_web_catalog as exporter, refresh_pipeline as refresh

    monkeypatch.setattr(refresh, 'ROOT', tmp_path)
    monkeypatch.setenv('DATABASE_URL', 'fixture')
    publications = []
    def sync(cmd, *, env, **kwargs):
        publications.append(list(pd.read_csv(env['ITEMS_CSV']).item_id))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(refresh.subprocess, 'run', sync)
    for name, number in [('old', 1), ('new', 2)]:
        directory = versioning.create_version_dir(version=name)
        frame = pd.DataFrame([dict(item_id=number, title=name, origin='crawl:docs',
                                   link=f'https://example.org/{number}', full_text=name)])
        frame.to_csv(directory / 'catalog.csv', index=False)
        frame.to_pickle(directory / 'item_list.pkl')
        versioning.write_manifest(directory, {'probe': 'ok'})
    def pending(version, previous):
        return {'pending_release': dict(version=version, previous=previous, sync_web=True,
                                        fingerprint=version, keep=2)}
    assert refresh._promote(pending('old', None))
    web = tmp_path / 'var/data/web_items.csv'
    snapshot = web.with_name('curated_resources.jsonl')
    new = pending('new', 'old')
    refresh._write_summary(new)
    def fail(*args, **kwargs):
        raise OSError(boundary)
    with monkeypatch.context() as m:
        if boundary == 'projected_catalog':
            m.setattr(exporter, '_write_atomic', fail)
        elif boundary == 'db_commit':
            m.setattr(exporter, '_install_aliases', fail)
        elif boundary == 'version_pointer':
            m.setattr(versioning, '_write_pointer', fail)
        else:
            m.setattr(versioning, '_append_history', fail)
        committed = refresh._promote(new)
    assert committed == (boundary == 'history_mirror')
    assert publications[-1] == ([1] if boundary == 'projected_catalog' else [2])
    assert list(pd.read_csv(web).item_id) == [int(json.loads(snapshot.read_text())['item_id'])]
    receipt = json.loads((tmp_path / 'var/data/collect/last_refresh.json').read_text())
    if not committed:
        assert versioning.current_version() == 'old'
        assert receipt['pending_release']['version'] == 'new'
        assert refresh._promote(receipt)
    assert list(pd.read_csv(web).item_id) == publications[-1] == [2]
    assert versioning.current_version() == 'new'
    assert versioning.history_prev_version() == 'old'


def test_gc_failure_reports_cleanup_and_preserves_committed_release(tmp_path, monkeypatch):
    from itlr import versioning
    from scripts import refresh_pipeline as refresh

    monkeypatch.setattr(refresh, 'ROOT', tmp_path)
    candidate = versioning.create_version_dir(version='new')
    versioning.write_manifest(candidate, {'probe': 'ok'})
    monkeypatch.setattr(refresh, '_publish_web_catalog', lambda *_: True)

    def full_disk(*args, **kwargs):
        raise OSError('injected cleanup failure')

    monkeypatch.setattr(versioning, 'garbage_collect', full_disk)
    summary = {'pending_release': dict(version='new', previous=None, sync_web=True,
                                       fingerprint='new', keep=1)}
    assert refresh._promote(summary)
    receipt = json.loads((tmp_path / 'var/data/collect/last_refresh.json').read_text())
    assert versioning.current_version() == 'new'
    assert receipt['reload_pending'] is True
    assert receipt['cleanup_error'] == 'injected cleanup failure'
    assert 'pending_release' not in receipt


def test_retry_rejects_replaced_manifest_for_pending_release(tmp_path, monkeypatch):
    from itlr import versioning
    from scripts import refresh_pipeline as refresh

    monkeypatch.setattr(refresh, 'ROOT', tmp_path)
    candidate = versioning.create_version_dir(version='pending')
    versioning.write_manifest(candidate, {'probe': 'ok'})
    release = dict(version='pending', previous=None, sync_web=True, fingerprint='f', keep=1)
    summary = {'pending_release': release}
    def interrupted(*args):
        raise OSError('sync unavailable')
    monkeypatch.setattr(refresh, '_publish_web_catalog', interrupted)
    assert not refresh._promote(summary)
    state = tmp_path / 'var/data/collect/last_refresh.json'
    receipt = json.loads(state.read_text())

    (candidate / 'catalog.csv').write_text('different release contents')
    versioning.write_manifest(candidate, {'probe': 'ok'})
    monkeypatch.setattr(refresh, '_publish_web_catalog',
                        lambda *args: pytest.fail('retry attempted to publish a replacement candidate'))
    assert not refresh._promote(receipt)
    assert 'manifest' in receipt['publication_error'].lower()
    assert versioning.current_version() is None


def test_publish_current_projects_verified_active_release_before_serving(tmp_path, monkeypatch):
    import sys
    from itlr import versioning
    from scripts import refresh_pipeline as refresh

    monkeypatch.setattr(refresh, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['refresh_pipeline.py', '--publish-current', '--sync-web'])
    monkeypatch.delenv('ITLR_API_URL', raising=False)
    directory = versioning.create_version_dir(version='restored')
    versioning.write_manifest(directory, {'probe': 'ok'})
    versioning.activate(version='restored')
    before = versioning.read_history()
    calls = []
    monkeypatch.setattr(refresh, '_publish_web_catalog', lambda candidate, sync, summary:
                        calls.append((candidate, sync)) or True)
    monkeypatch.setattr(refresh, '_run', lambda *a, **kw: pytest.fail('restore launched crawl/build'))
    assert refresh.main() == 0
    assert calls == [(directory, True)]
    assert versioning.read_history() == before

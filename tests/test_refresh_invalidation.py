"""Invariant: activating artifacts must invalidate the serving API engine."""

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from scripts.refresh_pipeline import reload_api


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
    from types import SimpleNamespace
    out = tmp_path / 'var/data/collect'
    out.mkdir(parents=True)
    (out / 'last_run.json').write_text(json.dumps({'totals': {'new': 0, 'updated': 0, change: 1}}))
    calls = []
    monkeypatch.setattr(refresh, 'ROOT', tmp_path)
    monkeypatch.setattr(sys, 'argv', ['refresh_pipeline.py'])
    monkeypatch.setattr(refresh, '_run', lambda cmd, timeout: calls.append(cmd) or SimpleNamespace(returncode=0))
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
    from types import SimpleNamespace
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
    monkeypatch.setattr(refresh, '_run', lambda cmd, timeout: calls.append(cmd) or SimpleNamespace(returncode=0))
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


def test_failed_build_is_retried_after_crawl_becomes_unchanged(tmp_path, monkeypatch):
    import sys
    from types import SimpleNamespace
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
    from types import SimpleNamespace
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
    monkeypatch.setattr(refresh, '_run', lambda cmd, timeout: calls.append(cmd) or SimpleNamespace(returncode=0))
    (out / 'last_run.json').write_text(json.dumps({'totals': {'new': 1}}))
    assert refresh.main() == 0
    monkeypatch.setenv('ITLR_API_URL', 'http://test.invalid')
    monkeypatch.setenv('ITLR_ADMIN_TOKEN', 'fixture')
    monkeypatch.setattr(refresh, 'reload_api', lambda *args: reloads.append(args) or {'ok': True, 'artifacts': {'version': 'fixture'}})
    (out / 'last_run.json').write_text(json.dumps({'totals': {'new': 0}}))
    calls.clear()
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

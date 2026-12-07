"""Readiness identifies the verified loaded snapshot, never the current pointer alone."""
import hashlib
import pickle
import shutil
from types import SimpleNamespace

from itlr.catalog_identity import catalog_provenance, catalog_sha256
from test_api_integration import client as client  # Re-export the isolated artifact fixture.


def fingerprint(path):
    with (path / 'item_list.pkl').open('rb') as stream:
        items = pickle.load(stream)
    synthetic, mode = catalog_provenance(items)
    return {
        'version': path.name,
        'manifest_sha256': hashlib.sha256((path / 'MANIFEST.json').read_bytes()).hexdigest(),
        'catalog_sha256': catalog_sha256(items),
        'synthetic_items': synthetic,
        'catalog_mode': mode,
    }


def test_catalog_provenance_distinguishes_real_mixed_and_unknown():
    import pandas as pd

    assert catalog_provenance(pd.DataFrame({'origin': ['crawl:a', 'crawl:b']})) == (0, 'real')
    assert catalog_provenance(
        pd.DataFrame({'origin': ['crawl:a', 'legacy:synthetic']})) == (1, 'mixed')
    assert catalog_provenance(pd.DataFrame({'title': ['legacy']})) == (None, 'unknown')


def test_health_snapshot_changes_only_after_successful_reload(client, monkeypatch):
    from itlr import config, versioning
    from itlr.engine import _load_engine
    root = config.ARTIFACTS_DIR
    original = root / 'versions' / 'fixture'
    assert client.get('/health').json()['artifacts'] == fingerprint(original)
    candidate = root / 'versions' / 'candidate'
    shutil.copytree(original, candidate)
    versioning.activate(root, 'candidate')
    assert client.get('/health').json()['artifacts'] == fingerprint(original)
    monkeypatch.setenv('ITLR_ADMIN_TOKEN', 'fixture-only-fingerprint-token')
    unavailable = client.post('/admin/reload', headers={'X-Admin-Token': 'fixture-only-fingerprint-token'})
    assert unavailable.status_code == 503
    assert client.get('/health').json()['artifacts'] == fingerprint(original)
    _load_engine(provision_qdrant=True)
    response = client.post('/admin/reload', headers={'X-Admin-Token': 'fixture-only-fingerprint-token'})
    assert response.status_code == 200
    assert response.json()['artifacts'] == fingerprint(candidate)
    assert client.get('/health').json()['artifacts'] == fingerprint(candidate)


def test_failed_reload_retains_loaded_fingerprint(client, monkeypatch):
    from itlr import config, versioning
    root = config.ARTIFACTS_DIR
    original = root / 'versions' / 'fixture'
    candidate = root / 'versions' / 'candidate'
    shutil.copytree(original, candidate)
    versioning.activate(root, 'candidate')
    with (candidate / 'item_list.pkl').open('ab') as handle:
        handle.write(b'isolated tamper fixture')
    monkeypatch.setenv('ITLR_ADMIN_TOKEN', 'fixture-only-fingerprint-token')
    response = client.post('/admin/reload', headers={'X-Admin-Token': 'fixture-only-fingerprint-token'})
    assert response.status_code == 503
    assert client.get('/health').json()['artifacts'] == fingerprint(original)


def test_legacy_engine_without_fingerprint_remains_supported(monkeypatch):
    from itlr.api import server
    monkeypatch.setattr(server, 'load_engine', lambda: SimpleNamespace(items=[], cf_model=None))
    assert server.health()['artifacts'] is None

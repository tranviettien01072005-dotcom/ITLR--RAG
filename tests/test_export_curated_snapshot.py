import hashlib
import json
from pathlib import Path
import shutil

import pytest

from itlr.collect.store import CollectStore, utcnow
from itlr.collect.sources import Source
from itlr.collect.url_util import content_key, normalize_url
from scripts.export_curated_snapshot import export_snapshot
from scripts.import_curated_snapshot import import_snapshot

ROOT = Path(__file__).resolve().parents[1]


@pytest.mark.parametrize('duplicate', [False, True])
def test_merge_preserves_snapshot_ids_and_deduplicates(tmp_path, duplicate):
    output = tmp_path / 'snapshot.jsonl'
    shutil.copy2(ROOT / 'data/curated_resources.jsonl', output)
    original = [json.loads(line) for line in output.read_text().splitlines()]
    database = tmp_path / 'crawl.db'
    import_snapshot(output, database)
    manifest = json.loads((ROOT / 'configs/curated.resources.json').read_text())
    source = manifest['sources'][0]
    source['paths'].append('itlr-unit-fixture.html')
    manifest['max_pages'] = 300
    manifest_path = tmp_path / 'manifest.json'
    manifest_path.write_text(json.dumps(manifest))
    url = source['base_url'] + 'itlr-unit-fixture.html'
    text = original[0]['full_text'] if duplicate else 'Approved fixture content about relational joins. ' * 20
    with_store = CollectStore(database)
    try:
        with_store.upsert_source(Source(source['source_id'], 'web', source['source_id'],
            source['author'], source['base_url'], True, source['license']).as_dict())
        with_store.upsert_doc(dict(content_key=content_key(url), source_id=source['source_id'],
            external_id=url, url=url, norm_url=normalize_url(url), title='Relational joins fixture',
            description=text[:200], text=text, tags='sql', author=source['author'],
            published_at='', lang='en', license=source['license'], full_text_allowed=1,
            content_hash=hashlib.sha256(text.encode()).hexdigest(), n_chars=len(text),
            quality_status='ok', status='active', fetched_at=utcnow()))
    finally:
        with_store.close()
    result = export_snapshot(database, output, manifest_path)
    assert result['added'] == (0 if duplicate else 1)
    assert result['exact_duplicates_skipped'] == int(duplicate)
    merged = {row['item_id']: row for row in map(json.loads, output.read_text().splitlines())}
    assert all(merged[row['item_id']] == row for row in original)
    assert export_snapshot(database, output, manifest_path)['added'] == 0


def test_export_rejects_duplicate_normalized_urls(tmp_path):
    output = tmp_path / 'snapshot.jsonl'
    rows = [json.loads(line) for line in (ROOT / 'data/curated_resources.jsonl').read_text().splitlines()[:2]]
    rows[1]['link'] = rows[0]['link'] + '/'
    output.write_text('\n'.join(json.dumps(row) for row in rows))
    with pytest.raises(ValueError, match='duplicate normalized URLs'):
        export_snapshot(tmp_path / 'crawl.db', output)


def test_export_allocates_new_ids_after_snapshot_on_fresh_db(tmp_path):
    output = tmp_path / 'snapshot.jsonl'
    shutil.copy2(ROOT / 'data/curated_resources.jsonl', output)
    original = [json.loads(line) for line in output.read_text().splitlines()]
    database = tmp_path / 'crawl.db'
    manifest = json.loads((ROOT / 'configs/curated.resources.json').read_text())
    source = manifest['sources'][0]
    source['paths'].append('itlr-fresh-fixture.html')
    manifest_path = tmp_path / 'manifest.json'
    manifest_path.write_text(json.dumps(manifest))
    url = source['base_url'] + 'itlr-fresh-fixture.html'
    text = 'Fresh fixture content about relational joins. ' * 20
    with_store = CollectStore(database)
    try:
        with_store.upsert_source(Source(source['source_id'], 'web', source['source_id'],
            source['author'], source['base_url'], True, source['license']).as_dict())
        with_store.upsert_doc(dict(content_key=content_key(url), source_id=source['source_id'],
            external_id=url, url=url, norm_url=normalize_url(url), title='Fresh fixture',
            description=text[:200], text=text, tags='sql', author=source['author'],
            published_at='', lang='en', license=source['license'], full_text_allowed=1,
            content_hash=hashlib.sha256(text.encode()).hexdigest(), n_chars=len(text),
            quality_status='ok', status='active', fetched_at=utcnow()))
    finally:
        with_store.close()
    result = export_snapshot(database, output, manifest_path)
    assert result['added'] == 1
    merged = [json.loads(line) for line in output.read_text().splitlines()]
    new_row = [row for row in merged if row['link'] == url][0]
    assert int(new_row['item_id']) > max(int(row['item_id']) for row in original)


def test_packaged_snapshot_bootstraps_without_runtime_tree(tmp_path):
    # A release checkout contains the shipped data directory and no ignored var tree.
    checkout = tmp_path / 'checkout'
    shutil.copytree(ROOT / 'data', checkout / 'data', symlinks=True)
    snapshot = checkout / 'data/curated_resources.jsonl'
    import_snapshot(snapshot, checkout / 'crawl.db')
    assert snapshot.stat().st_size > 0


@pytest.mark.parametrize('origin, platform, level, category', [
    ('crawl:python-official', 'Python Docs', 'Cơ bản', 'Lập trình'),
    ('crawl:mdn-official', 'MDN Web Docs', 'Cơ bản', 'Lập trình Web'),
    ('crawl:owasp-cheatsheets', 'OWASP Cheat Sheet Series', 'Nâng cao', 'An ninh mạng'),
    ('crawl:github-actions', 'GitHub Docs', 'Cơ bản', 'DevOps'),
])
def test_offline_import_preserves_curated_source_metadata(
        tmp_path, monkeypatch, origin, platform, level, category):
    from itlr import config
    from itlr.collect.normalize import assemble_itlr_items

    source = next(row for row in map(json.loads,
        (ROOT / 'data/curated_resources.jsonl').read_text().splitlines())
        if row['origin'] == origin)
    snapshot = tmp_path / 'snapshot.jsonl'
    snapshot.write_text(json.dumps(source), encoding='utf-8')
    database = tmp_path / 'crawl.db'
    monkeypatch.setattr(config, 'COLLECT_DB', database)
    import_snapshot(snapshot, database)
    item = assemble_itlr_items(legacy_ids=[]).iloc[0]

    assert item['platform'] == platform
    assert item['level'] == level
    assert item['category'] == category
    assert int(item['item_id']) == int(source['item_id'])

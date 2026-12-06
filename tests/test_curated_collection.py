import json
from pathlib import Path
import pytest
from scripts.collect_curated import selected_urls, parse_page

def test_curated_urls_are_bounded_official_allowlist():
    manifest=json.loads(Path('configs/curated.resources.json').read_text())
    assert 100<=len(selected_urls(manifest))<=300
    manifest['sources'][0]['paths']=['https://evil.example/']
    with pytest.raises(ValueError):selected_urls(manifest)

def test_source_parser_uses_real_extractor_metadata_keys():
    title,text=parse_page('<html><head><title>Python Lists</title></head><body><main><h1>Lists</h1><p>'+('Real source content. '*30)+'</p></main></body></html>',12000)
    assert 'Python Lists' in title
    assert 'Real source content.' in text

def _valid_row():
    import hashlib
    return dict(link='https://docs.python.org/3/tutorial/introduction.html',
                origin='crawl:python-official', full_text='Source', crawl_license='PSF',
                crawl_hash=hashlib.sha256(b'Source').hexdigest(), item_id='5001',
                title='Title', description='Description', topics='', instructor='Python',
                source_updated_at='', crawl_lang='en', source_fetched_at='')


def test_validate_row_rejects_missing_required_field():
    from scripts.import_curated_snapshot import validate_row
    row = _valid_row()
    allowed = {row['link']: dict(source_id='python-official', license='PSF')}
    del row['title']
    with pytest.raises(ValueError, match='missing required'):
        validate_row(row, allowed)


def test_import_snapshot_rejects_duplicate_ids_before_db_write(tmp_path):
    from scripts.import_curated_snapshot import import_snapshot
    rows = [json.loads(line) for line in (Path('data/curated_resources.jsonl')).read_text().splitlines()[:2]]
    rows[1]['item_id'] = rows[0]['item_id']
    path = tmp_path / 'snap.jsonl'
    path.write_text('\n'.join(json.dumps(row) for row in rows))
    database = tmp_path / 'crawl.db'
    with pytest.raises(ValueError, match='duplicate item ID or URL'):
        import_snapshot(path, database)
    assert not database.exists()


def test_import_snapshot_rejects_duplicate_urls_before_db_write(tmp_path):
    from scripts.import_curated_snapshot import import_snapshot
    rows = [json.loads(line) for line in (Path('data/curated_resources.jsonl')).read_text().splitlines()[:2]]
    rows[1]['link'] = rows[0]['link']
    path = tmp_path / 'snap.jsonl'
    path.write_text('\n'.join(json.dumps(row) for row in rows))
    database = tmp_path / 'crawl.db'
    with pytest.raises(ValueError, match='duplicate item ID or URL'):
        import_snapshot(path, database)
    assert not database.exists()


def test_snapshot_content_and_origin_are_verified():
    from scripts.import_curated_snapshot import validate_row
    row=_valid_row()
    allowed={row['link']:dict(source_id='python-official',license='PSF')}
    assert validate_row(row,allowed)['source_id']=='python-official'
    row['full_text']='tampered'
    with pytest.raises(ValueError,match='hash'):validate_row(row,allowed)

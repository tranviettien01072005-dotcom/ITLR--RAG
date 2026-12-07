"""Catalog export refresh/verify tests (synthetic fixtures only; no real crawl data)."""
import csv
import json
from pathlib import Path

import pytest

from scripts import export_web_catalog


HEADER = export_web_catalog.COLS


def _write(path: Path, rows: list[dict]) -> None:
    with path.open('w', newline='') as fh:
        w = csv.DictWriter(fh, fieldnames=HEADER + ['full_text'], extrasaction='ignore')
        w.writeheader()
        w.writerows(rows)


def _row(item_id: int, title: str, origin: str = 'crawl:fixture') -> dict:
    return {'item_id': item_id, 'title': title, 'type': 'Tài liệu', 'level': 'Cơ bản',
            'description': f'{title} description', 'category': 'DevOps', 'topics': 'docker',
            'instructor': 'Fixture', 'platform': 'Fixture', 'link': f'https://example.test/{item_id}',
            'origin': origin, 'crawl_license': 'CC-BY-4.0', 'crawl_lang': 'en',
            'crawl_hash': 'a' * 64, 'source_updated_at': '', 'source_fetched_at': '',
            'full_text': f'{title} body'}


def test_export_refuses_to_overwrite_without_refresh(tmp_path):
    source, dest = tmp_path / 'source.csv', tmp_path / 'web.csv'
    _write(source, [_row(5001, 'Old')])
    _write(dest, [_row(5000, 'Existing')])
    with pytest.raises(FileExistsError):
        export_web_catalog.export(source=source, dest=dest, snapshot=tmp_path / 'snap.jsonl')


def test_refresh_updates_crawl_rows_adds_new_and_keeps_community_rows(tmp_path):
    source, dest = tmp_path / 'source.csv', tmp_path / 'web.csv'
    snapshot = tmp_path / 'snap.jsonl'
    _write(source, [_row(5001, 'Updated title'), _row(5002, 'New real item')])
    _write(dest, [_row(5001, 'Stale title'), _row(9000, 'Community upload', origin=''),
                  _row(9999, 'Other docs', origin='')])
    exported = export_web_catalog.export(source=source, dest=dest, snapshot=snapshot, refresh=True)
    rows = list(csv.DictReader(dest.open(newline='')))
    by_id = {int(r['item_id']): r for r in rows}
    assert exported == 2
    assert by_id[5001]['title'] == 'Updated title'      # refreshed, not duplicated
    assert by_id[5002]['title'] == 'New real item'      # new real row added
    assert by_id[9000]['title'] == 'Community upload'   # community row preserved
    assert by_id[9999]['title'] == 'Other docs'
    assert len(rows) == len(by_id)                       # no duplicate ids
    assert not list(tmp_path.glob('*.tmp'))
    assert len(snapshot.read_text().splitlines()) == 2
    snap = json.loads(snapshot.read_text().splitlines()[0])
    assert snap['snapshot_text_sha256']


def test_refresh_drops_stale_crawl_rows_but_never_community_rows(tmp_path):
    source, dest = tmp_path / 'source.csv', tmp_path / 'web.csv'
    _write(source, [_row(5002, 'Current')])
    _write(dest, [_row(5001, 'Removed from source'), _row(9000, 'Community', origin='')])
    export_web_catalog.export(source=source, dest=dest, snapshot=tmp_path / 's.jsonl', refresh=True)
    ids = {int(r['item_id']) for r in csv.DictReader(dest.open(newline=''))}
    assert ids == {5002, 9000}


def test_refresh_rejects_community_id_collision_without_changing_outputs(tmp_path):
    source, dest, snapshot = (tmp_path / name for name in ('source.csv', 'web.csv', 's.jsonl'))
    _write(source, [_row(2, 'Incoming crawl')])
    _write(dest, [_row(2, 'Community upload', origin='')])
    before = dest.read_bytes()
    with pytest.raises(ValueError, match='Community catalog IDs collide'):
        export_web_catalog.export(source=source, dest=dest, snapshot=snapshot, refresh=True)
    assert dest.read_bytes() == before
    assert not snapshot.exists()


def test_invalid_snapshot_does_not_publish_either_output(tmp_path):
    src, dst, snap = (tmp_path / n for n in ('input', 'web', 'snapshot'))
    _write(src, [_row(1, 'Original')])
    export_web_catalog.export(src, dst, snap)
    before = dst.read_bytes(), snap.read_bytes()
    _write(src, [{**_row(2, 'Missing text'), 'full_text': ''}])
    with pytest.raises(ValueError, match='text'):
        export_web_catalog.export(src, dst, snap, refresh=True)
    assert (dst.read_bytes(), snap.read_bytes()) == before


def test_publication_switch_is_atomic_across_process_exit(tmp_path):
    import subprocess
    import sys

    source, dest, snapshot = (tmp_path / f for f in ('input', 'web', 'snapshot'))
    _write(source, [_row(1, 'Old')])
    export_web_catalog.export(source, dest, snapshot)
    _write(source, [_row(2, 'New')])
    # Kill the writer immediately after each successful rename. Lock bytes are
    # scoped to each case so observing recovery never touches a live writer.
    code = """
import os, sys
from pathlib import Path
from scripts import export_web_catalog as m
replace = os.replace
def crash(source, target):
    replace(source, target)
    if Path(target).name in ('web', 'current'):
        os._exit(23)
m.os.replace = crash
m.export(*map(Path, sys.argv[1:]), refresh=True)
"""
    proc = subprocess.run([sys.executable, '-c', code, str(source), str(dest), str(snapshot)])
    assert proc.returncode == 23
    csv_id = next(csv.DictReader(dest.read_text().splitlines()))['item_id']
    assert csv_id == json.loads(snapshot.read_text())['item_id']


def test_retry_preserves_identical_bytes_for_unordered_candidate(tmp_path):
    source, web, snapshot = (tmp_path / f for f in ('input', 'web', 'snapshot'))
    _write(source, [_row(2, 'Second'), _row(1, 'First')])
    export_web_catalog.export(source, web, snapshot)
    before = web.read_bytes(), snapshot.read_bytes()
    export_web_catalog.export(source, web, snapshot, refresh=True)
    assert before == (web.read_bytes(), snapshot.read_bytes())


@pytest.mark.parametrize('missing', ['catalog', 'snapshot'])
def test_retry_repairs_missing_alias_using_last_committed_generation(tmp_path, monkeypatch, missing):
    source, web, snapshot = (tmp_path / name for name in ('source', 'web.csv', 'snapshot.jsonl'))
    _write(source, [_row(1, 'First')])
    _write(web, [_row(9, 'Upload', origin='community:post:1')])
    export_web_catalog.export(source, web, snapshot, refresh=True)
    before = web.read_bytes(), snapshot.read_bytes()
    (web if missing == 'catalog' else snapshot).unlink()
    _write(source, [_row(2, 'Second')])

    # Simulate interruption immediately after the public aliases have been repaired.
    install = export_web_catalog._install_aliases
    def interrupt(*args):
        install(*args)
        raise OSError('interrupted')
    with monkeypatch.context() as m:
        m.setattr(export_web_catalog, '_install_aliases', interrupt)
        with pytest.raises(OSError, match='interrupted'):
            export_web_catalog.export(source, web, snapshot, refresh=True)
    assert web.is_symlink() and snapshot.is_symlink()
    assert (web.read_bytes(), snapshot.read_bytes()) == before
    export_web_catalog.export(source, web, snapshot, refresh=True)
    assert [int(r['item_id']) for r in csv.DictReader(web.read_text().splitlines())] == [2, 9]
    assert json.loads(snapshot.read_text())['full_text'] == 'Second body'
    assert web.resolve().parent == snapshot.resolve().parent


def test_default_export_uses_verified_active_legacy_index_instead_of_mutable_mirror(tmp_path, monkeypatch):
    import pandas as pd
    from itlr import config, versioning
    monkeypatch.setattr(config, 'ARTIFACTS_DIR', tmp_path / 'artifacts')
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    legacy = versioning.create_version_dir(version='old')
    pd.DataFrame([_row(1, 'Active')]).to_pickle(legacy / 'item_list.pkl')
    versioning.write_manifest(legacy, {'probe': 'ok'})
    versioning.activate(version='old')
    _write(tmp_path / 'itlr_v2_items.csv', [_row(2, 'Different build')])

    export_web_catalog.export()
    assert json.loads((tmp_path / 'curated_resources.jsonl').read_text())['full_text'] == 'Active body'


@pytest.mark.parametrize('new_id,new_link', [(1, 'https://example.test/replacement'), (2, 'https://example.test/1')])
def test_refresh_preserves_bidirectional_crawl_identity(tmp_path, new_id, new_link):
    source, dest, snapshot = (tmp_path / name for name in ('candidate', 'web', 'snapshot'))
    _write(source, [_row(1, 'Original')])
    export_web_catalog.export(source, dest, snapshot)
    previous = dest.read_bytes(), snapshot.read_bytes()
    _write(source, [{**_row(new_id, 'Updated'), 'link': new_link}])
    with pytest.raises(ValueError, match='identity'):
        export_web_catalog.export(source, dest, snapshot, refresh=True)
    assert (dest.read_bytes(), snapshot.read_bytes()) == previous


@pytest.mark.parametrize('boundary', ['bootstrap_pointer', 'catalog_alias', 'snapshot_alias', 'commit_pointer'])
def test_legacy_regular_file_migration_survives_each_rename(tmp_path, boundary):
    import subprocess
    import sys

    source, web, snapshot = (tmp_path / name for name in ('candidate', 'web', 'snapshot'))
    _write(source, [_row(2, 'Next')])
    _write(web, [_row(1, 'Legacy')])
    snapshot.write_text(json.dumps(_row(1, 'Legacy')) + '\n')
    old = web.read_bytes(), snapshot.read_bytes()
    code = """
import os, sys
from pathlib import Path
from scripts import export_web_catalog as exporter
source, web, snapshot = map(Path, sys.argv[1:4])
boundary = sys.argv[4]
switch = exporter._switch
pointers = 0
def stop_after(link, target):
    global pointers
    switch(link, target)
    if link == web:
        step = 'catalog_alias'
    elif link == snapshot:
        step = 'snapshot_alias'
    else:
        pointers += 1
        step = 'bootstrap_pointer' if pointers == 1 else 'commit_pointer'
    if step == boundary:
        os._exit(23)
exporter._switch = stop_after
exporter.export(source, web, snapshot, refresh=True)
"""
    assert subprocess.run([sys.executable, '-c', code, str(source), str(web), str(snapshot),
                           boundary]).returncode == 23
    if boundary == 'commit_pointer':
        assert next(csv.DictReader(web.read_text().splitlines()))['item_id'] == '2'
        assert json.loads(snapshot.read_text())['item_id'] == '2'
    else:
        assert (web.read_bytes(), snapshot.read_bytes()) == old
    export_web_catalog.export(source, web, snapshot, refresh=True)
    assert next(csv.DictReader(web.read_text().splitlines()))['item_id'] == '2'
    assert json.loads(snapshot.read_text())['item_id'] == '2'
    assert web.resolve().parent == snapshot.resolve().parent


@pytest.mark.parametrize("output", ["dest", "snapshot"])
def test_runtime_publication_protects_portable_snapshot(tmp_path, monkeypatch, output):
    monkeypatch.setattr(export_web_catalog, "ROOT", tmp_path)
    portable = tmp_path / "data/curated_resources.jsonl"
    portable.parent.mkdir()
    portable.write_text("portable fixture\n")
    source = tmp_path / "candidate.csv"
    _write(source, [_row(1, "Published")])
    outputs = {"dest": tmp_path / "web.csv", "snapshot": tmp_path / "snap.jsonl"}
    outputs[output] = portable
    with pytest.raises(ValueError, match="portable snapshot"):
        export_web_catalog.export(source, refresh=True, **outputs)
    assert portable.read_text() == "portable fixture\n"
    assert not portable.is_symlink()

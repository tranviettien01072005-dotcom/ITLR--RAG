"""Export must not truncate a catalog receiving community uploads."""
import csv

import pytest

from scripts import export_web_catalog as exporter


def test_export_refuses_existing_destination_without_modifying_it(tmp_path, monkeypatch):
    monkeypatch.setattr(exporter, 'ROOT', tmp_path)
    source = tmp_path / 'source.csv'
    with source.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=['item_id', 'origin', 'full_text'])
        writer.writeheader()
        writer.writerow({'item_id': 1, 'origin': 'crawl:docs', 'full_text': 'source'})
    dest = tmp_path / 'web_items.csv'
    original = b'item_id,title\n9001,Community upload\n'
    dest.write_bytes(original)
    with pytest.raises(FileExistsError):
        exporter.export(source, dest)
    assert dest.read_bytes() == original
    assert not (tmp_path / 'data' / 'curated_resources.jsonl').exists()


def test_export_to_new_destination_keeps_provenance(tmp_path, monkeypatch):
    monkeypatch.setattr(exporter, 'ROOT', tmp_path)
    source = tmp_path / 'source.csv'
    with source.open('w', newline='') as handle:
        writer = csv.DictWriter(handle, fieldnames=['item_id', 'origin', 'full_text'])
        writer.writeheader()
        writer.writerow({'item_id': 1, 'origin': 'crawl:docs', 'full_text': 'source'})
    dest = tmp_path / 'new.csv'
    assert exporter.export(source, dest) == 1
    with dest.open() as handle:
        assert list(csv.DictReader(handle))[0]['origin'] == 'crawl:docs'


@pytest.mark.parametrize("fresh_ids, community_ids", [
    (["01", "1"], []),
    (["01"], ["1"]),
    (["1"], ["02", "2"]),
])
def test_export_rejects_postgres_equivalent_ids(tmp_path, fresh_ids, community_ids):
    source = tmp_path / "source.csv"
    source.write_text("item_id,origin\n" + "".join(f"{id_},crawl:docs\n" for id_ in fresh_ids))
    dest = tmp_path / "web_items.csv"
    original = "item_id,title\n" + "".join(f"{id_},Community upload\n" for id_ in community_ids)
    dest.write_text(original)
    snapshot = tmp_path / "snapshot.jsonl"

    with pytest.raises(ValueError, match="catalog IDs"):
        exporter.export(source, dest, snapshot, refresh=True)

    assert dest.read_text() == original
    assert not snapshot.exists()

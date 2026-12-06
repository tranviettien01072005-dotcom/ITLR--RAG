"""Merge vetted collected documents into the portable snapshot, retaining existing IDs."""

import argparse
import hashlib
import json
import sqlite3
from contextlib import contextmanager
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from itlr import config
from itlr.collect.store import CollectStore, utcnow
from itlr.collect.url_util import content_key, normalize_url
from scripts.collect_curated import selected_urls
from scripts.import_curated_snapshot import validate_row


@contextmanager
def _sqlite_connection(path):
    connection = sqlite3.connect(path)
    try:
        yield connection
        connection.commit()
    finally:
        connection.close()


def export_snapshot(
    database, output, manifest_path=ROOT / "configs/curated.resources.json"
):
    manifest = json.loads(Path(manifest_path).read_text())
    allowed = {normalize_url(url): source for source, url in selected_urls(manifest)}
    output = Path(output)
    rows = (
        [json.loads(line) for line in output.read_text().splitlines() if line.strip()]
        if output.exists()
        else []
    )
    by_url = {}
    for row in rows:
        url = normalize_url(row["link"])
        if url in by_url:
            raise ValueError("Snapshot contains duplicate normalized URLs")
        by_url[url] = row
    seen_hashes = {row.get("snapshot_text_sha256", row["crawl_hash"]) for row in rows}
    duplicate_keys = []
    store = CollectStore(database)
    try:
        # Stable IDs must survive a fresh/missing collect DB: seed the mapping from the
        # existing snapshot so new rows allocate after them instead of restarting at 1.
        with _sqlite_connection(database) as connection:
            for row in rows:
                key = content_key(row["link"])
                item_id = int(row["item_id"])
                current = connection.execute(
                    "SELECT item_id FROM item_map WHERE item_key=?", (key,)
                ).fetchone()
                if current and int(current[0]) != item_id:
                    raise ValueError(
                        "Existing snapshot item ID conflicts with collect DB"
                    )
                if not current:
                    try:
                        connection.execute(
                            "INSERT INTO item_map(item_key,item_id,created_at) VALUES(?,?,?)",
                            (key, item_id, utcnow()),
                        )
                    except sqlite3.IntegrityError as exc:
                        raise ValueError(
                            "Existing snapshot item ID conflicts with collect DB"
                        ) from exc
        for url, source in allowed.items():
            if url in by_url:
                continue  # Frozen resources and IDs retain their original snapshot content.
            doc = store.get_doc_by_key(content_key(url))
            if not doc or doc["status"] != "active" or doc["quality_status"] != "ok":
                continue
            if doc["license"] != source["license"] or not doc["full_text_allowed"]:
                raise ValueError(
                    "Collected document policy differs from approved manifest"
                )
            digest = hashlib.sha256(doc["text"].encode()).hexdigest()
            if digest in seen_hashes:
                duplicate_keys.append(content_key(url))
                continue
            item_id, _ = store.assign_item_id(content_key(url))
            by_url[url] = dict(
                item_id=str(item_id),
                title=doc["title"],
                type="Tài liệu",
                level="Chưa phân mức",
                category=source.get("category", "Lập trình"),
                topics=doc["tags"],
                instructor=doc["author"],
                platform=source["author"],
                link=url,
                origin="crawl:" + source["source_id"],
                crawl_license=doc["license"],
                crawl_lang=doc["lang"],
                crawl_hash=doc["content_hash"],
                source_updated_at=doc["published_at"],
                source_fetched_at=doc["fetched_at"],
                description=doc["description"],
                full_text=doc["text"],
                snapshot_text_sha256=digest,
                snapshot_transform="Main text extracted from HTML and truncated at configured character limit",
            )
            seen_hashes.add(digest)
    finally:
        store.close()
    result = sorted(by_url.values(), key=lambda row: int(row["item_id"]))
    ids = [int(row["item_id"]) for row in result]
    if len(ids) != len(set(ids)):
        raise ValueError("Duplicate stable IDs in merged snapshot")
    for row in result:
        validate_row(row, allowed)
    # Exclude exact duplicate new pages from the builder's existing quality='ok' query.
    with _sqlite_connection(database) as connection:
        connection.executemany(
            "UPDATE docs SET quality_status='duplicate' WHERE content_key=? AND quality_status='ok'",
            [(key,) for key in duplicate_keys],
        )
    temporary = output.with_name(output.name + ".tmp")
    try:
        temporary.write_text(
            "".join(json.dumps(row, ensure_ascii=False) + "\n" for row in result),
            encoding="utf-8",
        )
        temporary.replace(output)
    finally:
        temporary.unlink(missing_ok=True)
    return {
        "resources": len(result),
        "added": len(result) - len(rows),
        "exact_duplicates_skipped": len(duplicate_keys),
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--collect-db", type=Path, default=config.COLLECT_DB)
    parser.add_argument(
        "--output", type=Path, default=ROOT / "data/curated_resources.jsonl"
    )
    args = parser.parse_args()
    print(json.dumps(export_snapshot(args.collect_db, args.output)))


if __name__ == "__main__":
    main()

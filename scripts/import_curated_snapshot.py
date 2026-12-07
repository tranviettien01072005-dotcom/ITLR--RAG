"""Restore vetted real-source snapshot without network calls or modifying legacy CSV."""

import hashlib
import json
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from itlr import config
from itlr.collect.store import CollectStore, utcnow
from itlr.collect.sources import Source
from itlr.collect.url_util import content_key, normalize_url
from scripts.collect_curated import selected_urls


REQUIRED_FIELDS = (
    "item_id",
    "link",
    "origin",
    "full_text",
    "crawl_license",
    "crawl_hash",
    "title",
    "description",
    "topics",
    "instructor",
    "source_updated_at",
    "crawl_lang",
    "source_fetched_at",
)


def validate_row(row, allowed):
    missing = [key for key in REQUIRED_FIELDS if key not in row or row[key] is None]
    if missing:
        raise ValueError("Snapshot row missing required fields: " + ", ".join(missing))
    if not isinstance(row["full_text"], str):
        raise ValueError("Snapshot full_text must be text")
    url = normalize_url(row["link"])
    if url not in allowed or row["origin"] != "crawl:" + allowed[url]["source_id"]:
        raise ValueError("Snapshot source is outside curated allowlist")
    if hashlib.sha256(row["full_text"].encode()).hexdigest() != row.get(
        "snapshot_text_sha256", row["crawl_hash"]
    ):
        raise ValueError("Snapshot content hash mismatch")
    if row["crawl_license"] != allowed[url]["license"]:
        raise ValueError("Snapshot license mismatch")
    return allowed[url]


def import_snapshot(snapshot_path, collect_db):
    manifest = json.loads((ROOT / "configs/curated.resources.json").read_text())
    allowed = {normalize_url(url): s for s, url in selected_urls(manifest)}
    rows = [
        json.loads(line)
        for line in Path(snapshot_path).read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    seen_ids, seen_urls = set(), set()
    for row in rows:
        validate_row(row, allowed)
        raw_id = row["item_id"]
        if (
            isinstance(raw_id, bool)
            or not str(raw_id).isascii()
            or not str(raw_id).isdecimal()
            or not 0 < int(raw_id) <= 2147483647
        ):
            raise ValueError("Invalid stable item ID")
        item_id, url = int(raw_id), normalize_url(row["link"])
        if item_id in seen_ids or url in seen_urls:
            raise ValueError("Snapshot contains duplicate item ID or URL")
        seen_ids.add(item_id)
        seen_urls.add(url)
    store = CollectStore(collect_db)
    committed = False
    try:
        store.begin_assembly()
        # Detect all stable-ID conflicts before updating any source or document.
        conn = store._conn
        for row in rows:
            old = conn.execute(
                "SELECT item_id FROM item_map WHERE item_key=?",
                (content_key(row["link"]),),
            ).fetchone()
            other = conn.execute(
                "SELECT item_key FROM item_map WHERE item_id=?", (int(row["item_id"]),)
            ).fetchone()
            if (old and old[0] != int(row["item_id"])) or (
                other and other[0] != content_key(row["link"])
            ):
                raise ValueError("Existing stable item ID conflicts with snapshot")
        for row in rows:
            s = validate_row(row, allowed)
            url = row["link"]
            key = content_key(url)
            store.upsert_source(
                Source(
                    s["source_id"],
                    "web",
                    s["source_id"],
                    s.get("platform", s["author"]),
                    s["base_url"],
                    True,
                    s["license"],
                    lang=s.get("lang", "en"),
                    type_label=s.get("type_label", "Tài liệu"),
                    level_label=s.get("level_label", "Trung cấp"),
                    category=s.get("category", ""),
                ).as_dict()
            )
            store.upsert_doc(
                dict(
                    content_key=key,
                    source_id=s["source_id"],
                    external_id=url,
                    url=url,
                    norm_url=url,
                    title=row["title"],
                    description=row["description"],
                    text=row["full_text"],
                    tags=row["topics"],
                    author=row["instructor"],
                    published_at=row["source_updated_at"],
                    lang=row["crawl_lang"],
                    license=row["crawl_license"],
                    full_text_allowed=1,
                    content_hash=row["crawl_hash"],
                    n_chars=len(row["full_text"]),
                    quality_status="ok",
                    status="active",
                    fetched_at=row["source_fetched_at"],
                )
            )
            store.link_seen(s["source_id"], {key})
            old = conn.execute(
                "SELECT item_id FROM item_map WHERE item_key=?", (key,)
            ).fetchone()
            if old and old[0] != int(row["item_id"]):
                raise ValueError("Existing stable item ID conflicts with snapshot")
            conn.execute(
                "INSERT INTO item_map(item_key,item_id,created_at) VALUES(?,?,?) ON CONFLICT(item_key) DO NOTHING",
                (key, int(row["item_id"]), utcnow()),
            )
        store.commit_assembly()
        committed = True
    finally:
        store.close() if committed else store.abort()
    print(f"Restored {len(rows)} real sources with stable IDs")


def main():
    import_snapshot(ROOT / "data/curated_resources.jsonl", config.COLLECT_DB)


if __name__ == "__main__":
    main()

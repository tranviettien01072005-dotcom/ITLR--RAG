"""Resource identity and Web projection rules shared by catalog writers and verifiers."""
from collections import defaultdict
import hashlib
import json

WEB_COLUMNS = [
    "item_id", "title", "type", "level", "description", "category", "topics", "instructor",
    "platform", "link", "origin", "crawl_license", "crawl_lang", "crawl_hash",
    "source_updated_at", "source_fetched_at",
]


def is_community_row(row: dict) -> bool:
    """Rows the Web app appended have no origin or a non-crawl origin."""
    return not (row.get('origin') or '').strip().startswith('crawl:')


def catalog_id(row: dict) -> int:
    value = str(row.get('item_id', '')).strip()
    digits = value.removeprefix('+')
    if not digits.isascii() or not digits.isdecimal() or not 0 < int(digits) <= 2_147_483_647:
        raise ValueError('Invalid catalog IDs: expected positive PostgreSQL INTEGER values')
    return int(digits)


def aliased_ids(rows: list[dict]) -> list[int]:
    """A nonempty crawl URL has one ID across the published and candidate catalogs."""
    owners = defaultdict(set)
    crawl_links = set()
    for row in rows:
        link = row.get('link')
        if link:
            owners[link].add(catalog_id(row))
            if not is_community_row(row):
                crawl_links.add(link)
    return sorted({item_id for link in crawl_links if len(owners[link]) > 1
                   for item_id in owners[link]})


def catalog_provenance(items) -> tuple[int | None, str]:
    """Return ``(synthetic_count, mode)`` for a loaded catalog frame.

    ``origin`` is written by the V2 builder; older artifacts without it keep
    ``unknown`` instead of implying that every row is real.
    """
    if "origin" not in items.columns:
        return None, "unknown"
    origins = items["origin"].fillna("").astype(str)
    synthetic = int((~origins.str.startswith("crawl:")).sum())
    return synthetic, "real" if synthetic == 0 else "mixed"


def catalog_sha256(items) -> str:
    """SHA-256 of UTF-8 JSON arrays separated by LF, in numeric item_id order."""
    rows = items.reindex(columns=WEB_COLUMNS, fill_value="").astype(object).fillna("")
    rows["item_id"] = rows["item_id"].map(int)
    rows = rows.sort_values("item_id")
    digest = hashlib.sha256()
    for i, row in enumerate(rows.itertuples(index=False, name=None)):
        if i:
            digest.update(b"\n")
        values = [str(cell) for cell in row]
        digest.update(json.dumps(values, ensure_ascii=False, separators=(",", ":")).encode())
    return digest.hexdigest()

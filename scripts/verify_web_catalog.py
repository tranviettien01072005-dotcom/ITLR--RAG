"""Verify the Web catalog covers the freshly built RAG catalog.

Catches the 'click a course -> 404' class of bug: the RAG index contains an item that
the Web PostgreSQL catalog was never refreshed with. Also reports duplicate ids, stale
crawl rows and non-HTTP links. Community rows (no crawl origin) are ignored.

    python scripts/verify_web_catalog.py --source var/data/itlr_v2_items.csv \
        --web var/data/web_items.csv
Exit code 0 only when there are no missing ids, duplicates or invalid links.
"""
from __future__ import annotations

import argparse
import csv
from collections import Counter
from contextlib import contextmanager, ExitStack
import json
import sys
from pathlib import Path
from tempfile import TemporaryDirectory

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from itlr import config, versioning  # noqa: E402
from itlr.catalog_identity import WEB_COLUMNS, aliased_ids, catalog_id  # noqa: E402


def _rows(path: Path) -> list[dict]:
    if not path.exists():
        return []
    with path.open(newline='', encoding='utf-8') as handle:
        return list(csv.DictReader(handle))


def _id(row: dict) -> str:
    return str(catalog_id(row))


def _is_crawl(row: dict) -> bool:
    return str(row.get('origin') or '').strip().startswith('crawl:')


def _valid_link(row: dict) -> bool:
    link = str(row.get('link') or '').strip().lower()
    return link.startswith(('http://', 'https://'))


def compare(source_rows: list[dict], web_rows: list[dict]) -> dict:
    source_keys = [_id(r) for r in source_rows]
    web_ids = [_id(r) for r in web_rows]
    source_ids, web_set = set(source_keys), set(web_ids)
    duplicates = {key for keys in (source_keys, web_ids)
                  for key, count in Counter(keys).items() if count > 1}
    indexed = dict(zip(web_ids, web_rows, strict=True))
    fields = [field for field in WEB_COLUMNS if field not in ('item_id', 'origin', 'link')]
    metadata, mismatches = set(), set()
    for key, row in zip(source_keys, source_rows, strict=True):
        other = indexed.get(key)
        if other is None:
            continue
        if (row.get('origin'), row.get('link')) != (other.get('origin'), other.get('link')):
            mismatches.add(key)
        if any((row.get(field) or '') != (other.get(field) or '') for field in fields):
            metadata.add(key)
    missing = sorted(source_ids - web_set, key=int)
    crawl_rows = [(key, row) for key, row in zip(web_ids, web_rows, strict=True) if _is_crawl(row)]
    stale = sorted({key for key, _ in crawl_rows if key not in source_ids}, key=int)
    invalid = sorted({key for key, row in crawl_rows if not _valid_link(row)}, key=int)
    aliases = [str(i) for i in aliased_ids(source_rows + web_rows)]
    report = {
        'source_count': len(source_ids),
        'web_count': len(web_ids),
        'missing': missing,
        'aliased_ids': aliases,
        'duplicate_ids': sorted(duplicates, key=int),
        'stale_crawl': stale,
        'identity_mismatches': sorted(mismatches, key=int),
        'metadata_mismatches': sorted(metadata, key=int),
        'invalid_links': invalid,
    }
    report['ok'] = bool(source_ids) and not (aliases or mismatches or metadata or missing or duplicates or invalid or stale)
    return report


def _check_index_rows(rows: list[dict], items: list[dict]) -> None:
    if not rows or not all(_is_crawl(row) for row in rows):
        raise ValueError('Candidate must contain only real crawl resources')
    report = compare(rows, items)
    if not report['ok'] or len(rows) != len(items):
        raise ValueError(f'Engine/catalog mismatch: {report}')
    bodies = {_id(row): row.get('full_text') for row in rows}
    for item in items:
        body = item.get('full_text')
        if not isinstance(body, str) or not body.strip() or body != bodies[_id(item)]:
            raise ValueError(f'Engine/catalog full_text missing or different for item {_id(item)}')


def _load_index(directory: Path):
    import pandas as pd
    return pd.read_pickle(directory / 'item_list.pkl').fillna('')


def check_index(directory: Path, rows: list[dict]) -> None:
    """Inspect local freshly built or integrity-verified candidate files only."""
    _check_index_rows(rows, _load_index(directory).to_dict('records'))


@contextmanager
def candidate_catalog(directory: Path):
    """Expose the verified catalog, reconstructing pre-catalog releases outside the version."""
    versioning.verify_integrity(directory, required=True)
    if not versioning.probe_ok(directory):
        raise ValueError('Candidate has no successful probe')
    frame = _load_index(directory)
    with ExitStack() as stack:
        source = directory / 'catalog.csv'
        if not source.exists():
            temp = stack.enter_context(TemporaryDirectory(prefix='itlr-legacy-catalog-'))
            source = Path(temp) / 'catalog.csv'
            frame.to_csv(source, index=False)
        rows = _rows(source)
        _check_index_rows(rows, frame.to_dict('records'))
        yield source, rows


def verify_candidate(directory: Path) -> list[dict]:
    with candidate_catalog(directory) as (_, rows):
        return rows


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    inputs = ap.add_mutually_exclusive_group()
    inputs.add_argument('--source', type=Path, help='Compare explicit CSV inputs offline')
    inputs.add_argument('--candidate', type=Path, help='Verified release directory (default: active)')
    ap.add_argument('--web', type=Path, default=config.DATA_DIR / 'web_items.csv')
    ap.add_argument('--json', type=Path, default=None)
    args = ap.parse_args(argv)

    try:
        if args.source:
            if not args.source.is_file():
                raise FileNotFoundError(args.source)
            rows = _rows(args.source)
        else:
            rows = verify_candidate(args.candidate or versioning.current_dir(config.ARTIFACTS_DIR))
        report = compare(rows, _rows(args.web))
    except (OSError, ValueError, versioning.VersionError) as exc:
        print(f"[LỖI] {exc}", file=sys.stderr)
        return 2 if isinstance(exc, OSError) else 1
    text = json.dumps(report, ensure_ascii=False, indent=2)
    print(text)
    if args.json:
        Path(args.json).write_text(text + '\n', encoding='utf-8')
    if not report['ok']:
        print(f"[LỖI] Web catalog thiếu {len(report['missing'])} item / "
              f"{len(report['duplicate_ids'])} id trùng / "
              f"{len(report['invalid_links'])} link sai. Chạy export --refresh rồi sync PostgreSQL.",
              file=sys.stderr)
        return 1
    print('[OK] Web catalog phủ đủ item của RAG index.')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

"""Export a real-only catalog with provenance for PostgreSQL COPY and reproducible snapshot.

`--refresh` merges the freshly built crawl catalog into an existing Web catalog:
- real rows from the build are added/updated,
- community rows appended by the Web app are preserved,
- stale crawl rows (no longer in the build) are dropped from the CSV; PostgreSQL sync
  never deletes rows, so user data/enrollments are untouched.

Default behaviour stays no-clobber to protect Web-appended community rows.
"""
import argparse
import csv
import hashlib
import json
import os
import shutil
import uuid
from pathlib import Path
import sys

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
from itlr import config  # noqa: E402
from itlr.catalog_identity import WEB_COLUMNS as COLS, aliased_ids, catalog_id, is_community_row  # noqa: E402
from itlr.catalog_lock import catalog_lock  # noqa: E402
from itlr.versioning import fsync_directory  # noqa: E402


def _read_rows(path: Path) -> list[dict]:
    with path.open(newline='', encoding='utf-8') as handle:
        return list(csv.DictReader(handle))


def _write_atomic(path: Path, rows: list[dict]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + '.tmp')
    try:
        with tmp.open('w', newline='', encoding='utf-8') as handle:
            writer = csv.DictWriter(handle, fieldnames=COLS, extrasaction='ignore')
            writer.writeheader()
            writer.writerows(rows)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def _unique_ids(rows: list[dict]) -> set[int]:
    ids = {catalog_id(row) for row in rows}
    if len(ids) != len(rows):
        raise ValueError('Duplicate catalog IDs')
    return ids


def _merge(existing: list[dict], fresh: list[dict]) -> list[dict]:
    _unique_ids(existing)
    previous = {catalog_id(row): row for row in existing}
    for row in fresh:
        old = previous.get(catalog_id(row))
        if old is not None:
            if is_community_row(old):
                raise ValueError('Community catalog IDs collide with lake resources; resolve before sync')
            if (old.get('origin'), old.get('link')) != (row.get('origin'), row.get('link')):
                raise ValueError(f'Catalog identity changed at item {catalog_id(row)}')
    aliases = aliased_ids(existing + fresh)
    if aliases:
        raise ValueError(f'Catalog resource identity has multiple IDs: {aliases}')
    return sorted(fresh + [row for row in existing if is_community_row(row)], key=catalog_id)


def _switch(link: Path, target: Path) -> None:
    """Replace a relative link atomically; readers in mounted directories keep working."""
    temporary = link.with_name(f'.{link.name}-{uuid.uuid4().hex}')
    try:
        temporary.symlink_to(os.path.relpath(target, link.parent))
        os.replace(temporary, link)
        fsync_directory(link.parent)
    finally:
        temporary.unlink(missing_ok=True)


def _install_aliases(current: Path, dest: Path, snapshot: Path) -> None:
    aliases = ((dest, 'catalog.csv'), (snapshot, 'snapshot.jsonl'))
    detached = [(path, name) for path, name in aliases
                if not path.is_symlink() or path.readlink() != Path(os.path.relpath(current / name, path.parent))]
    if not detached:
        return
    # Bootstrap legacy regular files without a mixed-generation migration window.
    # A process exit after either alias install still exposes the previous bytes.
    if any(path.exists() for path, _ in detached):
        previous = current.parent / f'g-{uuid.uuid4().hex}'
        previous.mkdir()
        for path, name in aliases:
            existing = path if path.exists() else current / name
            if existing.exists():
                shutil.copy2(existing, previous / name)
                with (previous / name).open('rb') as handle:
                    os.fsync(handle.fileno())
        fsync_directory(previous)
        _switch(current, previous)
    for path, name in detached:
        path.parent.mkdir(parents=True, exist_ok=True)
        _switch(path, current / name)


def publish_generation_locked(dest, rows, real_rows, *, snapshot_alias=None, before_publish=None):
    """Install a CSV/JSONL pair with the caller's catalog lock held.

    Existing aliases follow the current pointer. Only the initial installation
    or repair needs an explicit external snapshot alias.
    """
    releases = dest.parent / f'.{dest.name}.releases'
    current = releases / 'current'
    if any(not (r.get('full_text') or '').strip() for r in real_rows):
        raise ValueError('Collected resources must contain full text before publication')
    releases.mkdir(exist_ok=True)
    fsync_directory(releases.parent)
    candidate = releases / f'g-{uuid.uuid4().hex}'
    candidate.mkdir()
    try:
        _write_atomic(candidate / 'catalog.csv', rows)
        existing = dest if dest.exists() else current / 'catalog.csv'
        if existing.exists():
            shutil.copymode(existing, candidate / 'catalog.csv')
        with (candidate / 'snapshot.jsonl').open('w', encoding='utf-8') as handle:
            for row in real_rows:
                digest = hashlib.sha256(row['full_text'].encode()).hexdigest()
                handle.write(json.dumps({**row, 'snapshot_text_sha256': digest},
                                        ensure_ascii=False) + '\n')
            handle.flush()
            os.fsync(handle.fileno())
        fsync_directory(candidate)
        if before_publish:
            before_publish(candidate / 'catalog.csv')
        if snapshot_alias is not None:
            _install_aliases(current, dest, snapshot_alias)
        _switch(current, candidate)
    finally:
        # Keep the committed generation on success or after an interrupted commit.
        # A later successful export also removes abandoned staging directories.
        active = current.resolve()
        for directory in releases.glob('g-*'):
            if directory.resolve() != active and not directory.is_symlink() and directory.is_dir():
                shutil.rmtree(directory)


def export(source=None, dest=None, snapshot=None, refresh=False, *, before_publish=None):
    """Publish the CSV and JSONL through a single directory switch under the catalog lock."""
    if source is None:
        from itlr import versioning
        from scripts.verify_web_catalog import candidate_catalog
        active = versioning.current_dir(config.ARTIFACTS_DIR)
        if (active != config.ARTIFACTS_DIR or (active / versioning.MANIFEST).exists()
                or (active / 'item_list.pkl').exists() or (active / 'catalog.csv').exists()):
            with candidate_catalog(active) as (catalog, _):
                return export(catalog, dest, snapshot, refresh, before_publish=before_publish)
        source = config.DATA_DIR / 'itlr_v2_items.csv'
    source = Path(source)
    dest = Path(dest or config.DATA_DIR / 'web_items.csv')
    snapshot = Path(snapshot or dest.parent / 'curated_resources.jsonl')
    portable = ROOT / 'data/curated_resources.jsonl'
    # Compare the directory entry we would replace, even on legacy checkouts
    # where the final path component is already a link to a runtime generation.
    if any(p.parent.resolve() / p.name == portable for p in (dest, snapshot)):
        raise ValueError('Runtime publication cannot replace the portable snapshot')
    if len({p.resolve() for p in (source, dest, snapshot)}) != 3:
        raise ValueError('Source, catalog and snapshot paths must be distinct')
    with source.open(encoding='utf-8', newline='') as handle:
        real_rows = [r for r in csv.DictReader(handle) if r.get('origin', '').startswith('crawl:')]
    if not real_rows:
        raise ValueError('No real collected resources; refusing synthetic product export')
    _unique_ids(real_rows)
    real_rows.sort(key=catalog_id)
    with catalog_lock(dest):
        releases = dest.parent / f'.{dest.name}.releases'
        current = releases / 'current'
        existing = dest if dest.exists() else current / 'catalog.csv'
        if existing.exists() and not refresh:
            raise FileExistsError(f'{dest} already exists; pass --refresh to merge')
        rows = _merge(_read_rows(existing) if existing.exists() else [], real_rows)
        publish_generation_locked(dest, rows, real_rows, snapshot_alias=snapshot, before_publish=before_publish)
    print(f'Exported {len(real_rows)} real resources to {dest} ({len(rows)} rows total)')
    return len(real_rows)


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument('--source', type=Path, default=None)
    ap.add_argument('--dest', type=Path, default=None)
    ap.add_argument('--snapshot', type=Path, default=None)
    ap.add_argument('--refresh', action='store_true',
                    help='merge into an existing catalog, preserving community rows')
    args = ap.parse_args(argv)
    try:
        export(source=args.source, dest=args.dest, snapshot=args.snapshot, refresh=args.refresh)
    except (FileExistsError, ValueError) as exc:
        print(f'[LỖI] {exc}', file=sys.stderr)
        return 2
    return 0


if __name__ == '__main__':
    raise SystemExit(main())

"""Explicit ITLR <-> MinIO exchange. No automatic index activation.

Install optional dependencies from requirements-datalake.txt. Credentials stay in env.
Learning exports are consistent PostgreSQL snapshots, never an append-only event log.
"""

from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
from pathlib import Path
import sys
import tempfile
import uuid
from contextlib import ExitStack
from datetime import datetime, timezone

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

# Snapshot v1 projections. Review schema additions before publishing them.
TABLE_COLUMNS = {
    "courses": "item_id, title, type, level, description, category, topics, instructor, "
               "platform, link, origin, crawl_license, crawl_lang, crawl_hash, "
               "source_updated_at, source_fetched_at, catalog_active",
    "enrollments": "id, user_id, course_id, status, progress, updated_at",
    "lessons": "id, course_id, title, youtube_id, added_by, created_at, approved",
    "lesson_progress": "user_id, lesson_id, completed_at",
}
POINTER = "itlr/learning/CURRENT.json"
RESOURCE_POINTER = "itlr/resources/CURRENT.json"


def client_from_env():
    from minio import Minio
    from urllib.parse import urlsplit

    endpoint = urlsplit(os.environ["ITLR_LAKE_ENDPOINT"])
    if (
        endpoint.scheme not in ("http", "https")
        or not endpoint.netloc
        or endpoint.path not in ("", "/")
        or endpoint.username
        or endpoint.query
        or endpoint.fragment
    ):
        raise ValueError("ITLR_LAKE_ENDPOINT must be an HTTP(S) origin")
    return Minio(
        endpoint.netloc,
        access_key=os.environ["ITLR_LAKE_ACCESS_KEY"],
        secret_key=os.environ["ITLR_LAKE_SECRET_KEY"],
        secure=endpoint.scheme == "https",
    )


def read_object(client, bucket, key):
    response = client.get_object(bucket, key)
    try:
        return response.read()
    finally:
        response.close()
        response.release_conn()


def put(client, bucket, key, body, content_type):
    client.put_object(
        bucket, key, io.BytesIO(body), len(body), content_type=content_type
    )


def put_json(client, bucket, key, value):
    put(
        client,
        bucket,
        key,
        json.dumps(value, ensure_ascii=False).encode(),
        "application/json",
    )


def export_learning(client, bucket, database_url):
    import psycopg
    from psycopg import sql
    import pyarrow as pa
    import pyarrow.parquet as pq

    run = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S") + "-" + uuid.uuid4().hex
    manifest = {
        "schema_version": 1,
        "kind": "postgres_snapshot",
        "run": run,
        "tables": {},
    }
    # All four SELECTs see the same committed database state.
    with psycopg.connect(database_url) as conn:
        conn.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ READ ONLY")
        for table, projection in TABLE_COLUMNS.items():
            key = f"itlr/learning/runs/{run}/{table}.parquet"
            with conn.cursor(name=f"snapshot_{table}") as cursor, tempfile.TemporaryFile() as output:
                cursor.execute(
                    sql.SQL("SELECT {} FROM {}").format(sql.SQL(projection), sql.Identifier(table))
                )
                columns = [column.name for column in cursor.description]
                types = {
                    16: pa.bool_(),
                    20: pa.int64(),
                    21: pa.int16(),
                    23: pa.int32(),
                    25: pa.string(),
                    1043: pa.string(),
                    1114: pa.timestamp("us"),
                    1184: pa.timestamp("us", tz="UTC"),
                }
                schema = pa.schema(
                    [
                        pa.field(column.name, types[column.type_code])
                        for column in cursor.description
                    ]
                )
                count = 0
                with pq.ParquetWriter(output, schema) as writer:
                    while rows := cursor.fetchmany(1024):
                        data = pa.table(
                            {name: [row[i] for row in rows] for i, name in enumerate(columns)},
                            schema=schema,
                        )
                        writer.write_table(data)
                        count += len(rows)
                length = output.tell()
                output.seek(0)
                digest = hashlib.file_digest(output, "sha256").hexdigest()
                output.seek(0)
                client.put_object(bucket, key, output, length, content_type="application/vnd.apache.parquet")
            manifest["tables"][table] = {"key": key, "rows": count, "sha256": digest}
    key = f"itlr/learning/runs/{run}/manifest.json"
    put_json(client, bucket, key, manifest)
    # Readers only observe complete runs. Concurrent exports use last completed writer.
    put_json(client, bucket, POINTER, {"manifest": key})
    return manifest


def validate_resources(path):
    return _validate_resources(Path(path).read_bytes())


def _validate_resources(body):
    from scripts.import_curated_snapshot import validate_row
    from scripts.collect_curated import selected_urls
    from itlr.collect.url_util import normalize_url

    allowed = {
        normalize_url(url): source
        for source, url in selected_urls(
            json.loads((ROOT / "configs/curated.resources.json").read_text())
        )
    }
    rows = [
        json.loads(line)
        for line in body.decode("utf-8").splitlines()
        if line.strip()
    ]
    if not rows:
        raise ValueError("Empty approved resource snapshot")
    ids, urls = set(), set()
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
        row["item_id"] = int(raw_id)
        url = normalize_url(row["link"])
        if row["item_id"] in ids or url in urls:
            raise ValueError("Duplicate resource ID or URL")
        ids.add(row["item_id"])
        urls.add(url)
    return rows


def publish_resources(client, bucket, path):
    body = Path(path).read_bytes()
    rows = _validate_resources(body)
    digest = hashlib.sha256(body).hexdigest()
    key = f"itlr/resources/approved/{digest}.jsonl"
    put(client, bucket, key, body, "application/x-ndjson")
    put_json(
        client,
        bucket,
        RESOURCE_POINTER,
        {"key": key, "sha256": digest, "rows": len(rows)},
    )
    return {"rows": len(rows), "sha256": digest}


def _web_catalog_path():
    raw = os.environ.get("ITEMS_CSV")
    target = Path(raw) if raw else ROOT / "var" / "data" / "web_items.csv"
    return target if target.is_absolute() else ROOT / "web" / target


def prepare_web_catalog(catalog):
    """Preserve community rows and check incoming crawl identities against the Web CSV."""
    from scripts.export_web_catalog import _merge, _read_rows

    target = _web_catalog_path()
    fresh = _read_rows(catalog)
    if target.exists():
        existing = _read_rows(target)
        fresh = _merge(existing, fresh)
    return target, fresh


def _write_web_catalog_locked(target, merged, snapshot_rows):
    from scripts.export_web_catalog import _write_atomic, publish_generation_locked

    current = target.parent / f".{target.name}.releases/current"
    if target.is_symlink() and target.readlink() == Path(os.path.relpath(current / "catalog.csv", target.parent)):
        # The public CSV and snapshot may have aliases in different directories.
        # Update the pointer they already share.
        publish_generation_locked(target, merged, snapshot_rows)
    else:
        _write_atomic(target.resolve(), merged)


def write_web_catalog(target, rows):
    from scripts.export_web_catalog import _merge, _read_rows
    from itlr.catalog_lock import catalog_lock

    with catalog_lock(target):
        # A community upload may have committed after prepare. Use its current projection.
        crawl_rows = [row for row in rows if (row.get("origin") or "").startswith("crawl:")]
        if target.exists():
            rows = _merge(_read_rows(target), crawl_rows)
        _write_web_catalog_locked(target, rows, crawl_rows)


def import_resources(client, bucket, collect_db, sync_web=False):
    pointer = json.loads(read_object(client, bucket, RESOURCE_POINTER))
    digest = pointer["sha256"]
    if pointer["key"] != f"itlr/resources/approved/{digest}.jsonl":
        raise ValueError("Resource pointer is outside approved prefix")
    body = read_object(client, bucket, pointer["key"])
    if hashlib.sha256(body).hexdigest() != digest:
        raise ValueError("Resource checksum mismatch")
    with tempfile.TemporaryDirectory() as directory, ExitStack() as guards:
        path = Path(directory) / "resources.jsonl"
        path.write_bytes(body)
        rows = _validate_resources(body)
        if len(rows) != pointer["rows"]:
            raise ValueError("Resource row count mismatch")
        if sync_web:
            from scripts.export_web_catalog import _write_atomic
            from itlr.catalog_lock import catalog_lock

            catalog = Path(directory) / "catalog.csv"
            _write_atomic(catalog, rows)
            # Reserve the incoming ID range before either database changes. Every Web
            # allocator shares this lock; publishing cannot overwrite a concurrent upload.
            guards.enter_context(catalog_lock(_web_catalog_path()))
            target, merged = prepare_web_catalog(catalog)
            import psycopg
            from itlr.collect.url_util import normalize_url

            with psycopg.connect(os.environ["DATABASE_URL"]) as conn:
                existing = conn.execute("SELECT item_id, link, origin FROM courses").fetchall()
            web_by_id = {item_id: (link, origin) for item_id, link, origin in existing}
            web_by_url = {}
            for item_id, link, _ in existing:
                url = normalize_url(link or "")
                if url:
                    web_by_url.setdefault(url, set()).add(item_id)
            for row in rows:
                item_id = row["item_id"]
                # Match the Web importer's exact link and provenance check before
                # committing any SQLite rows or publishing a catalog generation.
                if item_id in web_by_id and web_by_id[item_id] != (row["link"], row["origin"]):
                    raise ValueError("Web catalog stable ID conflicts with lake resources")
                if web_by_url.get(normalize_url(row["link"]), set()) - {item_id}:
                    raise ValueError("Web catalog URL conflicts with lake resources")
        from scripts.import_curated_snapshot import import_snapshot

        import_snapshot(path, collect_db)
        if sync_web:
            import subprocess

            # Reuse the Web's transactional upsert, including enrollment preservation.
            code = """
const { syncCourses } = require('./dist/db/sync-courses');
const { pool } = require('./dist/db/pool');
syncCourses(process.argv[1])
  .catch(() => {
    console.error('Lake catalog sync failed');
    process.exitCode = 1;
  })
  .finally(() => pool.end());
"""
            child_env = {
                key: value
                for key, value in os.environ.items()
                if not key.startswith("ITLR_LAKE_")
            }
            # Reserve IDs durably first. A failed Web transaction may leave this catalog
            # ahead of PostgreSQL, but a later upload can never reuse a committed Lake ID.
            _write_web_catalog_locked(target, merged, rows)
            subprocess.run(
                ["node", "-e", code, str(catalog)],
                cwd=ROOT / "web",
                check=True,
                env=child_env,
            )

    return {"rows": len(rows), "sha256": digest}


def main():
    from itlr import config

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "action", choices=["export-learning", "publish-resources", "import-resources"]
    )
    parser.add_argument(
        "--snapshot", type=Path, default=ROOT / "data/curated_resources.jsonl"
    )
    parser.add_argument(
        "--sync-web",
        action="store_true",
        help="Upsert approved resources into Web PostgreSQL after ingestion",
    )
    parser.add_argument("--collect-db", type=Path, default=config.COLLECT_DB)
    args = parser.parse_args()
    client = client_from_env()
    bucket = os.environ["ITLR_LAKE_BUCKET"]
    if not client.bucket_exists(bucket):
        client.make_bucket(bucket)
    if args.action == "export-learning":
        result = export_learning(client, bucket, os.environ["DATABASE_URL"])
    elif args.action == "publish-resources":
        result = publish_resources(client, bucket, args.snapshot)
    else:
        result = import_resources(client, bucket, args.collect_db, args.sync_web)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    try:
        main()
    except Exception as exc:
        # Connection exceptions may contain DSNs, passwords or signed URLs.
        print(
            f"Data lake operation failed ({type(exc).__name__}). Check service/configuration.",
            file=sys.stderr,
        )
        sys.exit(1)

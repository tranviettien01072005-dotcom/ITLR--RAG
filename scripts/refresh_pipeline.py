"""Pipeline refresh cho cron: thu thập → build index V2 → tổng kết JSON.

Mục đích: một lệnh duy nhất dành cho cron/systemd timer. An toàn khi lỗi:
- Nếu TẤT CẢ nguồn crawl lỗi (rc crawl=1) ⇒ KHÔNG build, giữ nguyên index đang chạy.
- Build V2 tự probe trước khi activate: probe fail ⇒ index đang chạy giữ nguyên.

    python scripts/refresh_pipeline.py                  # crawl tất cả nguồn; build nếu có docs mới
    python scripts/refresh_pipeline.py --force-build    # build dù không có docs mới
    python scripts/refresh_pipeline.py --sources devto-python,mdn-blog
    python scripts/refresh_pipeline.py --no-build       # chỉ crawl
Kết quả: var/data/collect/last_refresh.json (phục vụ giám sát / cảnh báo).
"""

from __future__ import annotations

import argparse
import os
import json
import hashlib
import re
import sqlite3
import subprocess
import sys
import time
import tempfile
from contextlib import closing
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _index_fingerprint(db_path: Path, *, with_cf: bool = False) -> str | None:
    """Hash semantic index inputs, excluding crawl timestamps that change every run."""
    db_path = Path(db_path)
    if not db_path.exists():
        return None
    from itlr.core.embeddings import resolve_preset
    from itlr.collect.chunk import INDEX_CHUNKING
    policy = {'corpus': 'real-only-section-v3', 'with_cf': with_cf, 'embedding': resolve_preset(),
              'chunking': INDEX_CHUNKING}
    digest = hashlib.sha256(json.dumps(policy, sort_keys=True).encode())
    # Read-only: checking whether a refresh is needed must never create a crawl database.
    with closing(sqlite3.connect(db_path.resolve().as_uri() + '?mode=ro', uri=True)) as conn:
        rows = conn.execute(
            "SELECT d.content_key,d.content_hash,d.text,d.source_id,d.url,d.norm_url,d.title,"
            "d.description,d.tags,d.author,d.published_at,d.lang,d.license,"
            "s.name,s.platform,s.type_label,s.level_label,s.extras_json "
            "FROM docs d LEFT JOIN sources s ON s.source_id=d.source_id "
            "WHERE d.status='active' AND d.quality_status='ok' AND d.full_text_allowed=1 "
            "ORDER BY d.content_key")
        for row in rows:
            try:
                extras = json.loads(row[-1] or '{}')
            except (TypeError, ValueError):
                extras = {}
            category = extras.get('category', '') if isinstance(extras, dict) else ''
            digest.update(json.dumps([*row[:-1], category], ensure_ascii=False, separators=(',', ':')).encode())
            digest.update(b'\n')
    return digest.hexdigest()


def _run(cmd: list[str], timeout: float) -> subprocess.CompletedProcess:
    print(f"[i] $ {' '.join(cmd)}", flush=True)
    return subprocess.run(cmd, cwd=str(ROOT), timeout=timeout)


def reload_api(base_url: str, token: str, timeout: float = 30.0) -> dict:
    """Invalidate the serving process after CURRENT.json changes."""
    import urllib.request
    request = urllib.request.Request(
        base_url.rstrip("/") + "/admin/reload", method="POST",
        headers={"X-Admin-Token": token, "Content-Type": "application/json"})
    with urllib.request.urlopen(request, timeout=timeout) as response:
        return json.loads(response.read().decode("utf-8"))


def _reload_serving_api(summary: dict) -> bool:
    api_url = os.environ.get('ITLR_API_URL')
    admin_token = os.environ.get('ITLR_ADMIN_TOKEN')
    summary['reload_pending'] = True
    expected = summary.get('activated_version') or summary.get('reload_target_version')
    summary['reload_target_version'] = expected
    if not api_url or not admin_token:
        summary['reload_rc'] = 'skipped:set ITLR_API_URL and ITLR_ADMIN_TOKEN'
        print('[!] Không reload API: thiếu ITLR_API_URL/ITLR_ADMIN_TOKEN; reload còn chờ.', flush=True)
        return True  # Offline build/export is supported; do not claim serving readiness.
    if expected and summary.get('synced_version') != expected:
        summary['reload_rc'] = 'pending:catalog_not_synced'
        return False
    try:
        payload = reload_api(api_url, admin_token)
        if not isinstance(payload, dict) or payload.get('ok') is not True:
            raise ValueError('API did not confirm successful reload')
        fingerprint = payload.get('artifacts')
        if expected and (not isinstance(fingerprint, dict) or fingerprint.get('version') != expected):
            raise ValueError('API reported a different artifact version')
        digest = summary.get('synced_manifest_sha256')
        if expected and digest and fingerprint.get('manifest_sha256') != digest:
            raise ValueError('API reported a different artifact manifest')
        summary['reload_rc'] = 0
        summary['reload_artifacts'] = fingerprint
        summary['reload_pending'] = False
        return True
    except Exception as exc:
        summary['reload_rc'] = f'error:{type(exc).__name__}'
        print(f'[!] API reload thất bại ({type(exc).__name__}); serving vẫn là bản cũ.', flush=True)
        return False


def _write_summary(summary: dict) -> None:
    out = ROOT / 'var/data/collect/last_refresh.json'
    out.parent.mkdir(parents=True, exist_ok=True)
    temporary = out.with_suffix('.tmp')
    with temporary.open('w', encoding='utf-8') as handle:
        json.dump(summary, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, out)
    from itlr.versioning import fsync_directory
    fsync_directory(out.parent)


def _publish_web_catalog(candidate: Path, sync_web: bool, summary: dict) -> bool:
    from scripts.export_web_catalog import export, _read_rows
    from scripts.verify_web_catalog import candidate_catalog, compare

    data = ROOT / 'var/data'
    target = Path(os.environ.get('ITEMS_CSV') or data / 'web_items.csv')
    if not target.is_absolute():
        target = ROOT / 'web' / target

    def verify_and_sync(projected: Path) -> None:
        report = compare(rows, _read_rows(projected))
        summary['verify_rc'] = 0 if report['ok'] else 1
        if not report['ok']:
            raise ValueError(f'Projected catalog differs from candidate: {report}')
        if sync_web:
            if not os.environ.get('DATABASE_URL'):
                raise ValueError('--sync-web requires DATABASE_URL')
            npm = 'npm.cmd' if os.name == 'nt' else 'npm'
            web = ROOT / 'web'
            # The release image ships the compiled sync tool from the Web image.
            cmd = [npm, 'run', 'sync']
            if (web / 'dist/db/sync-courses.js').is_file() and not (web / 'src').is_dir():
                cmd = ['node', 'dist/db/sync-courses.js']
            result = subprocess.run(cmd, cwd=web, timeout=900,
                                    env={**os.environ, 'ITEMS_CSV': str(projected),
                                         'ITLR_SYNC_VERSION': candidate.name,
                                         'ITLR_SYNC_MANIFEST_SHA256': hashlib.sha256(
                                             (candidate / 'MANIFEST.json').read_bytes()).hexdigest()})
            summary['sync_web_rc'] = result.returncode
            if result.returncode:
                raise ValueError('PostgreSQL catalog sync failed')

    with candidate_catalog(candidate) as (source, rows):
        export(source, target, data / 'curated_resources.jsonl',
               refresh=True, before_publish=verify_and_sync)
    summary['export_rc'] = 0
    return True


def _promote(summary: dict) -> bool:
    from itlr import config, versioning
    release = summary['pending_release']
    root = config.ARTIFACTS_DIR

    def publish(directory: Path) -> None:
        current = versioning.current_version(root)
        if directory.name != release['version'] or current not in (release['previous'], release['version']):
            raise versioning.VersionError('Active version changed since staging')
        digest = hashlib.sha256((directory / versioning.MANIFEST).read_bytes()).hexdigest()
        if release.get('manifest_sha256') is None:
            # Older receipts and an existing rollback target have no build receipt.
            # Persist their verified bytes before the first external publication.
            release['manifest_sha256'] = digest
            _write_summary(summary)
        elif release['manifest_sha256'] != digest:
            raise versioning.VersionError('Release manifest changed since staging')
        if not _publish_web_catalog(directory, release['sync_web'], summary):
            raise ValueError('Web catalog publication failed')

    try:
        version = release['version']
        if release.get('rollback') and version != versioning.current_version(root):
            if not versioning.rollback(root, before_commit=publish):
                raise versioning.VersionError('No previous release')
        else:
            versioning.activate(root, version, before_commit=publish)
    except (OSError, ValueError, versioning.VersionError, subprocess.TimeoutExpired) as exc:
        summary['publication_error'] = str(exc)
        _write_summary(summary)
        print(f'[!] Release {release["version"]}: {exc}', flush=True)
        return False
    if release['sync_web']:
        summary['synced_version'] = version
        summary['synced_manifest_sha256'] = release['manifest_sha256']
    summary.update(activated_version=version, indexed_version=version,
                   indexed_fingerprint=release['fingerprint'], reload_pending=True,
                   reload_target_version=version)
    del summary['pending_release']
    _write_summary(summary)
    try:
        if release.get('discard'):
            versioning.release_candidate(root, release['discard'])
        versioning.garbage_collect(root, keep=release['keep'])
    except (OSError, versioning.VersionError) as exc:
        # CURRENT and the catalog already committed. Keep the reload receipt so
        # a retention failure cannot leave an old serving engine pinned.
        summary['cleanup_error'] = str(exc)
        _write_summary(summary)
        print(f'[!] Release {version} cleanup failed: {exc}', flush=True)
    return True


def _build_candidate(py: str, args, summary: dict) -> tuple[str, str] | None:
    """Run the builder child and validate its version/manifest receipt.

    Returns ``(version, manifest_sha256)`` or ``None`` after writing a failed summary.
    """
    from itlr import versioning

    with tempfile.TemporaryDirectory(prefix='itlr-build-') as directory:
        receipt = Path(directory) / 'result.json'
        cmd = [py, 'scripts/build_all_v2.py', '--no-activate',
               '--keep', str(args.keep), '--result-file', str(receipt)]
        if args.online:
            cmd.append('--online')
        if args.with_cf:
            cmd.append('--with-cf')
        try:
            summary['build_rc'] = _run(cmd, timeout=24 * 3600.0).returncode
            if summary['build_rc'] != 0:
                _write_summary(summary)
                return None
            result = json.loads(receipt.read_text(encoding='utf-8'))
            if not isinstance(result, dict):
                raise ValueError('Expected a build receipt object')
            manifest_sha256 = result.get('manifest_sha256')
            if not isinstance(manifest_sha256, str) or not re.fullmatch('[0-9a-f]{64}', manifest_sha256):
                raise ValueError('Build receipt must contain the manifest SHA-256')
            return versioning.validate_version_id(result.get('version')), manifest_sha256
        except (subprocess.TimeoutExpired, OSError, ValueError, versioning.VersionError) as exc:
            summary['build_error'] = str(exc)
            _write_summary(summary)
            return None


def _resume_pending_release(args, previous: dict, summary: dict, serving: bool) -> int | None:
    """Carry an interrupted rollback/publish to completion; return an exit code if done."""
    from itlr import config, versioning

    if args.rollback and not previous.get('pending_release', {}).get('rollback'):
        current = versioning.current_version(config.ARTIFACTS_DIR)
        # Undo an interrupted publication by republishing the still-active release.
        pending = previous.get('pending_release', {})
        target = (pending.get('previous') if pending
                  else versioning.history_prev_version(config.ARTIFACTS_DIR))
        if not target:
            print('[!] No previous release available for rollback', flush=True)
            return 1
        summary['pending_release'] = dict(version=target, previous=current, rollback=True,
                                          discard=pending.get('version'),
                                          sync_web=args.sync_web or serving or pending.get('sync_web', False),
                                          fingerprint=None, keep=args.keep)
    elif previous.get('pending_release'):
        summary['pending_release'] = previous['pending_release']
    elif args.publish_current:
        current = versioning.current_version(config.ARTIFACTS_DIR)
        if not current:
            print('[!] No active version to publish', flush=True)
            return 1
        summary['pending_release'] = dict(version=current, previous=current,
                                         fingerprint=previous.get('indexed_fingerprint') if
                                         previous.get('indexed_version') == current else None,
                                         keep=args.keep, sync_web=args.sync_web or serving)
    if summary.get('pending_release') and not args.no_build:
        summary['pending_release']['sync_web'] |= args.sync_web or serving
        _write_summary(summary)
        if not _promote(summary):
            return 1
        ok = _reload_serving_api(summary)
        _write_summary(summary)
        return 0 if ok else 1
    return None


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--sources", default=None,
                    help="Phân tách phẩy: chỉ crawl các nguồn này (VD: devto-python,mdn-blog)")
    action = ap.add_mutually_exclusive_group()
    action.add_argument("--rollback", action="store_true",
                        help="Republish the previous candidate and roll back without crawling")
    action.add_argument("--publish-current", action="store_true",
                        help="Republish the verified active version without crawling or rebuilding")
    action.add_argument("--force-build", action="store_true", help="Build dù không có docs mới")
    action.add_argument("--no-build", action="store_true", help="Chỉ crawl, không build")
    ap.add_argument("--online", action="store_true",
                    help="Chuyển --online sang build_all_v2 (lần đầu, model chưa có cache)")
    ap.add_argument("--with-cf", action="store_true", help="Chuyển --with-cf sang build_all_v2")
    ap.add_argument("--keep", type=int, default=3, help="Số phiên bản artifacts giữ lại")
    ap.add_argument("--sync-web", action="store_true",
                    help="Sau export, chạy `npm run sync` để nạp catalog vào PostgreSQL "
                         "(cần DATABASE_URL; mặc định chỉ export + verify)")
    args = ap.parse_args()
    if args.keep < 1:
        ap.error('--keep must be at least 1')

    py = sys.executable
    summary: dict = {"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "crawl_rc": None,
                     "build_rc": None, "activated_version": None, "fresh_docs": None}
    try:
        previous = json.loads((ROOT / 'var/data/collect/last_refresh.json').read_text())
        if not isinstance(previous, dict):
            raise ValueError('Expected a JSON object')
    except FileNotFoundError:
        previous = {}
    except (OSError, ValueError) as exc:
        print(f'[!] Cannot read last_refresh.json ({type(exc).__name__}); release paused.', flush=True)
        return 1
    summary['indexed_fingerprint'] = previous.get('indexed_fingerprint')
    summary['indexed_version'] = previous.get('indexed_version')
    summary['synced_version'] = previous.get('synced_version')
    summary['synced_manifest_sha256'] = previous.get('synced_manifest_sha256')
    serving = bool(os.environ.get('ITLR_API_URL') and os.environ.get('ITLR_ADMIN_TOKEN'))
    summary['reload_pending'] = previous.get('reload_pending', False)
    summary['reload_target_version'] = previous.get('reload_target_version')

    from itlr import config, versioning
    done = _resume_pending_release(args, previous, summary, serving)
    if done is not None:
        return done

    # ---- 1. Thu thập (luôn chạy; kiểm state DB bên trong) ----
    collect_cmd = [py, "scripts/collect_data.py"]
    if args.sources:
        collect_cmd += ["--sources", args.sources]
    try:
        c = _run(collect_cmd, timeout=6 * 3600.0)
    except subprocess.TimeoutExpired:
        summary["crawl_rc"] = "timeout(6h)"
        print("[!] Crawl quá 6h — abort refresh.", flush=True)
        _write_summary(summary)
        return 1
    summary["crawl_rc"] = c.returncode
    if c.returncode != 0:
        print("[!] Crawl rc≠0 (mọi nguồn lỗi) ⇒ KHÔNG build — tránh phá index bằng rác.",
              flush=True)
        summary["build_rc"] = "skipped:collect_failed"
        _write_summary(summary)
        return 1

    if args.no_build:
        print("[--no-build] Dừng sau thu thập.", flush=True)
        _write_summary(summary)
        return 0

    # ---- 2. Membership, policy and quality changes also invalidate the index. ----
    current = versioning.current_version(config.ARTIFACTS_DIR)
    build_trigger = args.force_build or not current or current != summary['indexed_version']
    fingerprint = None
    try:
        fingerprint = _index_fingerprint(config.COLLECT_DB, with_cf=args.with_cf)
        if fingerprint != previous.get('indexed_fingerprint'):
            build_trigger = True
            print('[i] Index inputs changed since the last successful refresh — build.', flush=True)
    except (OSError, sqlite3.Error) as exc:
        print(f'[!] Không đọc được index inputs ({type(exc).__name__}) — ép build.', flush=True)
        build_trigger = True
    try:
        last = json.loads((ROOT / "var" / "data" / "collect" / "last_run.json")
                          .read_text(encoding="utf-8"))
        tot = last.get("totals", {})
        fresh = sum(int(tot.get(key, 0) or 0) for key in
                    ('new', 'updated', 'missing', 'marked_missing', 'restored',
                     'updated_quality', 'policy_changed'))
        summary["fresh_docs"] = fresh
        if fresh > 0:
            build_trigger = True
            print(f"[i] Có {fresh} docs mới/cập nhật — build index.", flush=True)
        elif not build_trigger:
            print("[i] Không có docs mới/cập nhật — bỏ build (dùng --force-build để ép).",
                  flush=True)
    except FileNotFoundError:
        print("[i] last_run.json chưa tồn tại — coi như lần đầu chạy, ép build.", flush=True)
        build_trigger = True
    except Exception as exc:  # noqa: BLE001 — file hỏng không nên chặn refresh
        print(f"[!] Đọc last_run.json lỗi ({exc}) — ép build đề phòng.", flush=True)
        build_trigger = True

    sync_web = args.sync_web or (serving and (build_trigger or summary['synced_version'] != current))
    if not build_trigger and not sync_web:
        ok = not summary['reload_pending'] or _reload_serving_api(summary)
        _write_summary(summary)
        return 0 if ok else 1

    build_version = current
    manifest_sha256 = None
    if build_trigger:
        built = _build_candidate(py, args, summary)
        if built is None:
            return 1
        build_version, manifest_sha256 = built

    if not build_version:
        raise ValueError('Missing candidate version')
    # Write the immutable candidate ID before any external commit. A retry after
    # process exit must finish this release, including a previously requested sync.
    summary['pending_release'] = dict(version=build_version, previous=current,
                                      sync_web=sync_web, fingerprint=fingerprint, keep=args.keep,
                                      manifest_sha256=manifest_sha256)
    _write_summary(summary)
    if not _promote(summary):
        return 1
    ok = _reload_serving_api(summary)
    _write_summary(summary)
    print(json.dumps(summary, ensure_ascii=False, indent=2), flush=True)
    return 0 if ok else 1


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT))
    from itlr.locking import file_lock
    with file_lock(ROOT / "var" / "data" / ".refresh.lock"):
        sys.exit(main())

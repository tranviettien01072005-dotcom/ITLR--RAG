"""Phiên bản hóa artifacts: build → kiểm thử → kích hoạt → rollback.

Vì sao: index mới cần chạy thử (probe) trước khi làm đụng API đang sống; khi có
sự cố phải quay về phiên bản gần nhất đã được chứng minh hoạt động.

Cơ chế (đơn giản, dễ debug — không symlink, không dịch vụ ngoài):
    var/artifacts/
        CURRENT.json                 # {version, dir} — KHÔNG kích hoạt phiên bản nào thì không có file này
        versions/<id>/...            # artifacts đầy đủ (đúng bộ artifact() mà engine nạp)
        CURRENT.json.history.json    # nhật ký activate/rollback (append)
Quy tắc:
    - `activate()` chỉ cho phép phiên bản CÓ MANIFEST ghi "probe": "ok" (đã kiểm thử).
    - Kích hoạt/rollback ghi file POINTER nguyên tử (tmp + os.replace) — engine nạp
      artifacts qua itlr.config.current_dir() nên thấy thay đổi ngay khi reload.
"""

from __future__ import annotations

import logging
import hashlib
import re
import json
import os
import shutil
import time
import uuid
from itlr.locking import artifact_locked, file_lock
from pathlib import Path

from itlr import config

HISTORY_FILE = "CURRENT.json.history.json"
PROBE_OK = "ok"


class VersionError(RuntimeError):
    """Lỗi thiết lập/kích hoạt phiên bản index."""


def validate_version_id(version: object) -> str:
    if not isinstance(version, str) or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,127}", version):
        raise VersionError("Invalid artifact version identifier")
    return version


def _dir(root: Path, version: str) -> Path:
    candidate = Path(root) / "versions" / validate_version_id(version)
    if not candidate.resolve().is_relative_to(Path(root).resolve()):
        raise VersionError("Artifact version escapes trusted root")
    return candidate


def create_version_dir(root=None, version: str | None = None) -> Path:
    """Tạo thư mục phiên bản build (staging). Trả về đường dẫn thư mục."""
    from itlr.versioning import _id

    root = Path(root or config.ARTIFACTS_DIR)
    version = version or (_id() + "-" + uuid.uuid4().hex[:12])
    d = _dir(root, version)
    d.mkdir(parents=True)
    return d


def _id(now: float | None = None) -> str:
    """ID phiên bản = timestamp locale giây — đủ phân biệt giữa các lượt build."""
    return time.strftime("%Y%m%d-%H%M%S", time.localtime(now or time.time()))

def write_manifest(version_dir, manifest: dict) -> None:
    vdir = Path(version_dir)
    # A flat engine load creates this lock before verifying the inventory.
    try:
        (vdir / '.activation.lock').touch(exist_ok=False)
    except FileExistsError:
        pass
    manifest = {**manifest, "sha256": artifact_hashes(vdir), "integrity_schema": 1}
    (vdir / MANIFEST).write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")


MANIFEST = "MANIFEST.json"


def artifact_hashes(version_dir) -> dict[str, str]:
    """Local build integrity, not authentication: the artifact directory must be trusted."""
    hashes = {}
    for p in sorted(Path(version_dir).iterdir()):
        if p.name == MANIFEST:
            continue
        if p.is_symlink():
            raise VersionError("Symlink artifacts are not allowed")
        if p.is_file():
            with p.open("rb") as stream:
                hashes[p.name] = hashlib.file_digest(stream, "sha256").hexdigest()
    return hashes


def verify_integrity(version_dir, *, required=False) -> None:
    p = Path(version_dir) / MANIFEST
    if p.is_symlink():
        raise VersionError("Symlink artifact manifests are not allowed")
    if not p.exists() and not required:
        return  # Legacy local builds; production must require a manifest.
    try:
        manifest = json.loads(p.read_text(encoding="utf-8"))
        if not isinstance(manifest, dict):
            raise VersionError("Invalid artifact integrity manifest")
        if manifest.get("integrity_schema") != 1 or manifest.get("sha256") != artifact_hashes(version_dir):
            raise VersionError("Artifact integrity mismatch; rebuild and probe trusted artifacts")
    except (OSError, ValueError, TypeError) as exc:
        raise VersionError("Invalid artifact integrity manifest") from exc


def probe_ok(version_dir) -> bool:
    """True nếu manifest ghi probe == "ok" (bài kiểm thử index đã đạt)."""
    try:
        path = Path(version_dir) / MANIFEST
        if path.is_symlink():
            return False
        m = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return False
    return isinstance(m, dict) and m.get("probe") == PROBE_OK


def list_versions(root=None) -> list[str]:
    root = Path(root or config.ARTIFACTS_DIR)
    vdir = root / "versions"
    if not vdir.is_dir():
        return []
    out = [p.name for p in sorted(vdir.iterdir(), key=lambda p: p.name, reverse=True)
           if p.is_dir()]
    return out


def current_version(root=None) -> str | None:
    root = Path(root or config.ARTIFACTS_DIR)
    try:
        meta = json.loads((root / "CURRENT.json").read_text(encoding="utf-8"))
        return meta.get("version")
    except Exception:
        return None


def current_dir(root=None) -> Path:
    """Thư mục artifacts đang hoạt động: con trỏ CURRENT.json → dir, không con trỏ → root."""
    root = Path(root or config.ARTIFACTS_DIR)
    pointer = root / "CURRENT.json"
    if not pointer.exists():
        return root
    try:
        meta = json.loads(pointer.read_text(encoding="utf-8"))
        candidate = _dir(root, meta["version"])
        if meta.get("dir") != f"versions/{meta['version']}" or not candidate.is_dir():
            raise VersionError("Invalid active artifact directory")
        return candidate
    except (OSError, ValueError, KeyError, TypeError) as exc:
        raise VersionError("Invalid artifact pointer") from exc


def _write_pointer(root: Path, version: str, event="activate") -> None:
    root = Path(root)
    hist = read_history(root)
    hist.append({"ts": time.strftime("%Y-%m-%dT%H:%M:%S"), "event": event, "version": version})
    meta = {"version": version, "dir": f"versions/{version}", "history": hist[-200:]}
    tmp = root / f".CURRENT.json.tmp{os.getpid()}"
    with tmp.open("w", encoding="utf-8") as handle:
        json.dump(meta, handle, ensure_ascii=False, indent=2)
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(tmp, root / "CURRENT.json")
    fsync_directory(root)


def fsync_directory(root: Path) -> None:
    if hasattr(os, "O_DIRECTORY"):  # Windows cannot fsync a directory; POSIX can
        fd = os.open(root, os.O_RDONLY | os.O_DIRECTORY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _append_history(root: Path, event: str, version: str | None) -> None:
    # Compatibility mirror; CURRENT.json is the authoritative atomic transaction.
    root = Path(root)
    tmp = root / f".{HISTORY_FILE}.tmp{os.getpid()}"
    tmp.write_text(json.dumps(read_history(root), ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, root / HISTORY_FILE)


@artifact_locked
def _commit_version(root: Path, version: str, event: str) -> None:
    if current_version(root) != version:
        _write_pointer(root, version, event)
    try:
        _append_history(root, event, version)
    except OSError:
        logging.getLogger(__name__).warning("Committed %s; history mirror unavailable", version)


def _deferred_path(root: Path, version: str) -> Path:
    return root / ".deferred" / _dir(root, version).name


@artifact_locked
def defer_candidate(root, version: str) -> None:
    """Keep a successfully probed candidate across process exits until its decision."""
    if not probe_ok(_dir(root, version)):
        raise VersionError("Only successfully probed candidates may be deferred")
    marker = _deferred_path(root, version)
    marker.parent.mkdir(exist_ok=True)
    marker.touch()
    fsync_directory(marker.parent)
    fsync_directory(root)


def _clear_deferral(root: Path, version: str) -> None:
    marker = _deferred_path(root, version)
    if marker.exists():
        marker.unlink()
        fsync_directory(marker.parent)


@artifact_locked
def release_candidate(root, version: str) -> None:
    """Allow GC to reclaim an explicitly abandoned candidate."""
    _clear_deferral(root, version)


def _publication_lock(root: Path):
    return file_lock(root / "versions" / ".publication.lock")


def activate(root=None, version: str | None = None, *, before_commit=None) -> str:
    """Kích hoạt một phiên bản (đÃ phải probe ok). Con trỏ ghi nguyên tử."""
    root = Path(root or config.ARTIFACTS_DIR)
    # Serialize the external publication with other writers. Engine readers
    # keep using CURRENT until _commit_version takes the separate pointer lock.
    with _publication_lock(root):
        version = version or current_version(root)
        if not version:
            raise VersionError("Không xác định được phiên bản để kích hoạt.")
        d = _dir(root, version)
        if not d.is_dir():
            raise VersionError(f"Thư mục phiên bản không tồn tại: {d}")
        if not probe_ok(d):
            raise VersionError(
                f"Phiên bản '{version}' CHỨA MANIFEST probe ok — chạy kiểm thử trước khi kích hoạt.")
        verify_integrity(d, required=True)
        if before_commit:
            before_commit(d)
        _commit_version(root, version, "activate")
        _clear_deferral(root, version)
        return version


def history_prev_version(root=None):
    root = Path(root or config.ARTIFACTS_DIR)
    hist = read_history(root)
    cur = current_version(root)
    transitions = [h["version"] for h in hist
                   if h.get("event") in {"activate", "rollback"} and h.get("version")]
    for version in reversed(transitions):
        if version != cur:
            return version
    return None


def rollback(root=None, *, before_commit=None) -> bool:
    """Quay về phiên bản activate trước — trả True nếu có và đã quay thành công."""
    root = Path(root or config.ARTIFACTS_DIR)
    with _publication_lock(root):
        prev = history_prev_version(root)
        if not prev:
            return False
        d = _dir(root, prev)
        if not probe_ok(d):
            raise VersionError("Previous artifact version has no successful probe")
        verify_integrity(d, required=True)
        if before_commit:
            before_commit(d)
        cur = current_version(root)
        _commit_version(root, prev, "rollback" if cur else "activate")
        return True


def read_history(root=None) -> list[dict]:
    root = Path(root or config.ARTIFACTS_DIR)
    pointer = root / "CURRENT.json"
    if pointer.exists():
        try:
            meta = json.loads(pointer.read_text(encoding="utf-8"))
            if "history" in meta:
                if not isinstance(meta["history"], list):
                    raise VersionError("Invalid pointer history")
                return meta["history"]
        except (OSError, ValueError, TypeError) as exc:
            raise VersionError("Invalid artifact pointer history") from exc
    try:
        return json.loads((root / HISTORY_FILE).read_text(encoding="utf-8"))
    except FileNotFoundError:
        return []
    except (OSError, ValueError) as exc:
        raise VersionError("Invalid legacy artifact history") from exc


def candidate_lock(root: Path):
    # Keep coordination files out of the manifest inventory of legacy flat engines.
    return file_lock(root / "versions" / ".candidate.lock")


def garbage_collect(root=None, keep: int = 3) -> None:
    """Retain recent releases, rollback and explicitly deferred candidates."""
    root = Path(root or config.ARTIFACTS_DIR)
    # Wait for the builder to hand off a successful probe. Engine loads only
    # acquire the activation lock, so they can continue during that probe.
    with candidate_lock(root), _publication_lock(root):
        _collect_versions(root, keep)


@artifact_locked
def _collect_versions(root: Path, keep: int) -> None:
    versions = [v for v in list_versions(root) if probe_ok(_dir(root, v))]
    retained = {current_version(root), history_prev_version(root)}
    for name in versions[max(keep, 0):]:
        if name not in retained and not _deferred_path(root, name).exists():
            shutil.rmtree(_dir(root, name))

"""Cross-process writer lock shared by Python and the Node Web catalog append path.

Linux flock on <csv>.flock is the lock. While held, a writer creates a +1 marker
for older writers. They parse it as PID 1, which exists in their own PID namespace
and therefore prevents stealing the marker from a different container. The next
flock holder can discard a signed marker after the old owner dies.
Legacy unsigned PID markers retain their conservative stale-owner check.
Every writer must hold this lock while reading max item_id and replacing/appending the CSV.
"""

from __future__ import annotations

import fcntl
import os
import time
from contextlib import contextmanager
from pathlib import Path

STALE_SECONDS = 30.0
_TIMEOUT_SECONDS = 30.0


def _owner_alive(raw: bytes) -> bool:
    try:
        pid = int(raw)
        if pid <= 0:
            return False
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    except (OSError, ValueError):
        return False
    return True


@contextmanager
def catalog_lock(csv_path: str | Path, timeout: float = _TIMEOUT_SECONDS):
    lock_path = Path(f"{csv_path}.lock")
    lock_path.parent.mkdir(parents=True, exist_ok=True)
    deadline = time.monotonic() + timeout
    # A stable inode serializes stale-marker inspection and removal. flock is
    # released by the kernel on process death (including SIGKILL).
    guard_fd = os.open(f"{csv_path}.flock", os.O_CREAT | os.O_RDONLY, 0o644)
    with os.fdopen(guard_fd, "rb") as guard:
        while True:
            try:
                fcntl.flock(guard, fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except BlockingIOError:
                if time.monotonic() >= deadline:
                    raise TimeoutError(f"Catalog CSV lock timeout: {lock_path}")
                time.sleep(0.025)
        with _pid_marker(lock_path, deadline):
            yield


@contextmanager
def _pid_marker(lock_path: Path, deadline: float):
    fd = None
    while fd is None:
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o644)
            try:
                os.write(fd, b"+1")
            except BaseException:
                os.close(fd)
                lock_path.unlink(missing_ok=True)
                fd = None
                raise
        except FileExistsError:
            try:
                age = time.time() - lock_path.stat().st_mtime
                raw = lock_path.read_bytes().strip()
                if (raw.startswith(b"+") and raw[1:].isdigit()) or (
                    age > STALE_SECONDS and not _owner_alive(raw)
                ):
                    lock_path.unlink(missing_ok=True)
                    continue
            except FileNotFoundError:
                continue
            if time.monotonic() >= deadline:
                raise TimeoutError(f"Catalog CSV lock timeout: {lock_path}")
            time.sleep(0.025)
    try:
        yield
    finally:
        try:
            os.close(fd)
        finally:
            lock_path.unlink(missing_ok=True)

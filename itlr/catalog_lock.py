"""Cross-process writer lock shared by Python and the Node Web catalog append path.

Protocol: create ``<csv>.lock`` with O_CREAT|O_EXCL; Node uses the same path with
``fs.open(lock, "wx")`` and writes its PID. An old lock is removed only when its owner
PID is provably dead (or metadata is malformed); age alone never steals an active lock.
Every writer must hold this lock while reading max item_id and replacing/appending the CSV.
"""

from __future__ import annotations

import os
import time
from contextlib import contextmanager
from pathlib import Path

STALE_SECONDS = 30.0
_TIMEOUT_SECONDS = 30.0


def _owner_alive(lock_path: Path) -> bool:
    try:
        raw = lock_path.read_text(encoding="ascii").strip()
        pid = int(raw)
        if pid <= 0:
            return False
        os.kill(pid, 0)
    except FileNotFoundError:
        return False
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
    fd = None
    while fd is None:
        try:
            fd = os.open(lock_path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
            try:
                os.write(fd, str(os.getpid()).encode("ascii"))
            except BaseException:
                os.close(fd)
                lock_path.unlink(missing_ok=True)
                fd = None
                raise
        except FileExistsError:
            try:
                age = time.time() - lock_path.stat().st_mtime
                if age > STALE_SECONDS and not _owner_alive(lock_path):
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

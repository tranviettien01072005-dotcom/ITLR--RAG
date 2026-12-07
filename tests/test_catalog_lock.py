"""Cross-process invariant: all catalog writers serialize on the same lock file."""

import multiprocessing
import os
import time
from pathlib import Path

from itlr.catalog_lock import catalog_lock


def _hold(path: str, ready: multiprocessing.Event, release: multiprocessing.Event):
    with catalog_lock(path):
        ready.set()
        time.sleep(0.8)


def test_lock_blocks_another_process_until_release(tmp_path):
    csv = tmp_path / "catalog.csv"
    ready, release = multiprocessing.Event(), multiprocessing.Event()
    proc = multiprocessing.Process(target=_hold, args=(str(csv), ready, release))
    proc.start()
    try:
        assert ready.wait(5)
        started = time.monotonic()
        with catalog_lock(csv, timeout=5):
            waited = time.monotonic() - started
        assert 0.4 <= waited < 5
    finally:
        release.set()
        proc.join(5)
        proc.terminate()


def test_active_old_lock_is_not_recovered(tmp_path):
    csv = tmp_path / "catalog.csv"
    lock = Path(f"{csv}.lock")
    lock.write_text(str(os.getpid()))
    old = time.time() - 120
    os.utime(lock, (old, old))
    started = time.monotonic()
    try:
        with catalog_lock(csv, timeout=0.15):
            raise AssertionError("active lock was incorrectly stolen")
    except TimeoutError:
        assert time.monotonic() - started >= 0.1
    finally:
        lock.unlink(missing_ok=True)


def test_lock_creates_missing_parent(tmp_path):
    csv = tmp_path / "nested" / "catalog.csv"
    with catalog_lock(csv):
        assert Path(f"{csv}.lock").exists()


def test_dead_old_lock_is_recovered(tmp_path):
    csv = tmp_path / "catalog.csv"
    lock = Path(f"{csv}.lock")
    lock.write_text("99999999")
    old = time.time() - 120
    os.utime(lock, (old, old))
    with catalog_lock(csv, timeout=2):
        assert lock.exists()


def test_reaper_waits_for_kernel_guard_before_touching_dead_pid(tmp_path):
    import fcntl
    import pytest

    csv = tmp_path / "catalog.csv"
    marker = Path(f"{csv}.lock")
    marker.write_text("99999999")
    os.utime(marker, (0, 0))
    with Path(f"{csv}.flock").open("a") as contender:
        fcntl.flock(contender, fcntl.LOCK_EX)
        with pytest.raises(TimeoutError):
            with catalog_lock(csv, timeout=0.05):
                pass
        assert marker.read_text() == "99999999"
    with catalog_lock(csv, timeout=1):
        assert marker.read_text() == "+1"


def test_guarded_marker_recovers_even_when_pid_still_exists(tmp_path):
    # A +pid marker is created only while holding the kernel lock. A new
    # container may also be PID 1 after the previous publisher was SIGKILLed.
    csv = tmp_path / "catalog.csv"
    Path(f"{csv}.lock").write_text("+1")
    with catalog_lock(csv, timeout=0.1):
        assert Path(f"{csv}.lock").read_text() == "+1"

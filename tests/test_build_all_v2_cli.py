"""Regression: CLI `build_all_v2.py --with-cf` không được crash vì tuple sai shape.

Bug gốc: steps.append(("interactions_fake", module, None, False)) — 4 phần tử trong
khi cả hai vòng lặp unpack 3. Test này chạy dry-run (không cần model/artifacts) nên
bắt được lỗi ngay trong CI nhẹ.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def _run(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "scripts/build_all_v2.py", *args],
        cwd=str(ROOT),
        capture_output=True,
        text=True,
        timeout=120,
    )


def test_dry_run_with_cf_lists_cf_steps():
    proc = _run("--dry-run", "--with-cf")
    assert proc.returncode == 0, proc.stderr
    assert "interactions_fake" in proc.stdout
    assert "cf_model" in proc.stdout


def test_dry_run_without_cf_stays_clean():
    proc = _run("--dry-run")
    assert proc.returncode == 0, proc.stderr
    assert "interactions_fake" not in proc.stdout
    assert "cf_model" not in proc.stdout


def test_default_product_build_uses_only_publishable_rows(monkeypatch, tmp_path):
    import pandas as pd
    from itlr import config
    from itlr.collect import normalize
    from scripts import build_all_v2 as builder

    monkeypatch.delenv('ITLR_REAL_ONLY', raising=False)
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    legacy = tmp_path / 'legacy.csv'
    row = dict(item_id=1, title='Old', type='Doc', level='', description='', category='',
               topics='', instructor='', platform='', link='https://example.org/legacy')
    pd.DataFrame([row]).to_csv(legacy, index=False)
    monkeypatch.setattr(config, 'ITEMS_CSV', legacy)
    real = {**row, **dict.fromkeys(normalize.PROVENANCE_COLS, ''), 'item_id': 2,
            'origin': 'crawl:docs', 'title': 'Current', 'link': 'https://example.org/current'}
    monkeypatch.setattr(normalize, 'assemble_itlr_items', lambda **kw: pd.DataFrame([real]))
    assert list(pd.read_csv(builder.build_catalog()).item_id) == [2]


def test_private_candidate_catalog_leaves_shared_csv_unchanged(monkeypatch, tmp_path):
    import pandas as pd
    from itlr import config
    from itlr.collect import normalize
    from scripts import build_all_v2 as builder
    old = tmp_path / 'itlr_v2_items.csv'
    old.write_text('previous-release')
    monkeypatch.setattr(config, 'DATA_DIR', tmp_path)
    row = dict(item_id=2, title='New', type='Doc', level='', description='Desc', category='Docs',
               topics='', instructor='', platform='', link='https://example.org/doc',
               **dict.fromkeys(normalize.PROVENANCE_COLS, ''))
    row['origin'] = 'crawl:docs'
    monkeypatch.setattr(normalize, 'assemble_itlr_items', lambda **kw: pd.DataFrame([row]))
    candidate = tmp_path / 'release' / 'catalog.csv'
    assert builder.build_catalog(out_path=candidate) == candidate
    assert old.read_text() == 'previous-release'


def test_concurrent_gc_waits_for_deferred_build_handoff(tmp_path, monkeypatch):
    """GC starts after the final probe succeeded but before the build receipt is handed off."""
    import json
    import os
    from itlr import config, indexv2, versioning
    from scripts import build_all_v2 as builder

    root = tmp_path / "artifacts"
    monkeypatch.setattr(config, "ARTIFACTS_DIR", root)
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    monkeypatch.setattr(sys, "argv", ["builder", "--include-legacy", "--no-activate"])

    def catalog(*args, out_path, **kwargs):
        out_path.write_text("item_id,title\n1,Fixture\n")
        return out_path

    monkeypatch.setattr(builder, "build_catalog", catalog)
    monkeypatch.setattr(builder, "run_step", lambda *a, **kw: {"rc": 0, "seconds": 0})
    monkeypatch.setattr(builder, "check_outputs", lambda *a: [])
    # The child tests the kernel lock before running the actual GC. This gives
    # the parent a deterministic handshake without waiting for an arbitrary sleep.
    child_code = """
import os, sys
from pathlib import Path
from itlr.versioning import garbage_collect
root = Path(sys.argv[1])
with (root / "versions" / ".candidate.lock").open("a") as handle:
    try:
        if os.name == "nt":
            import msvcrt
            msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
        else:
            import fcntl
            fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        print("locked", flush=True)
    else:
        print("unprotected", flush=True)
garbage_collect(root, keep=0)
"""
    workers = []
    def probe(directory, **kwargs):
        versioning.write_manifest(directory, {"probe": "ok"})
        worker = subprocess.Popen([sys.executable, "-c", child_code, os.fspath(root)],
                                  stdout=subprocess.PIPE, text=True)
        workers.append(worker)
        assert worker.stdout.readline().strip() == "locked"
        return True, {}

    monkeypatch.setattr(indexv2, "probe", probe)
    try:
        assert builder.main() == 0
    finally:
        for worker in workers:
            assert worker.wait(timeout=30) == 0
            worker.stdout.close()
    receipt = json.loads((tmp_path / "last_build.json").read_text())
    assert versioning.probe_ok(Path(receipt["dir"]))
    versioning.release_candidate(root, receipt["version"])
    versioning.garbage_collect(root, keep=0)
    assert not Path(receipt["dir"]).exists()


def test_offline_build_uses_same_default_model_cache_as_release_probe(tmp_path, monkeypatch):
    from itlr import config
    from scripts import build_all_v2 as builder

    monkeypatch.setattr(config, "ARTIFACTS_DIR", tmp_path)
    monkeypatch.delenv("HF_HOME", raising=False)
    monkeypatch.setattr(sys, "argv", ["builder", "--real-only", "--no-activate"])
    monkeypatch.setattr(builder, "build_catalog", lambda *args, **kw: kw["out_path"])
    caches = []

    def first_step(module, env, timeout):
        caches.append(env.get("HF_HOME"))
        return {"rc": 1, "seconds": 0}

    monkeypatch.setattr(builder, "run_step", first_step)
    assert builder.main() != 0
    assert caches == [str(config.ROOT / "var" / "hf")]

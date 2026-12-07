"""Tests cho index theo phiên bản: staging → probe → activate → rollback.

Hợp đồng quan trọng: API đang chạy không được phá vỡ khi một phiên bản build mới
không đạt kiểm thử (không kích hoạt) và rollback cuối phải trả về đúng phiên bản cũ.
"""

import json
import threading
from concurrent.futures import ThreadPoolExecutor

import pytest

from itlr import versioning
from itlr.locking import file_lock


@pytest.fixture()
def vroot(tmp_path, monkeypatch):
    root = tmp_path / "artifacts"
    root.mkdir()
    monkeypatch.setattr(versioning.config, "ARTIFACTS_DIR", root)
    return root


class TestVersions:
    def test_no_pointer_returns_base_dir(self, vroot):
        assert versioning.current_dir() == vroot

    def test_activate_writes_pointer_and_current_dir(self, vroot):
        d = versioning.create_version_dir(vroot, "v1")
        versioning.write_manifest(d, {"probe": "ok"})
        versioning.activate(vroot, "v1")
        cur = versioning.current_dir()
        assert cur == d
        meta = json.loads((vroot / "CURRENT.json").read_text())
        assert meta["version"] == "v1"
        assert meta["dir"].endswith("v1")

    def test_activate_missing_version_fails(self, vroot):
        with pytest.raises(versioning.VersionError):
            versioning.activate(vroot, "nope")

    def test_activation_requires_marker_file(self, vroot):
        """Phiên bản không có MANIFEST 'activated ok' → CHƯA được phép kích hoạt."""
        versioning.create_version_dir(vroot, "v_bad")
        with pytest.raises(versioning.VersionError):
            versioning.activate(vroot, "v_bad")

    def test_rollback_to_previous(self, vroot):
        versioning.create_version_dir(vroot, "v1")
        versioning.write_manifest(vroot / "versions" / "v1", {"probe": "ok"})
        versioning.activate(vroot, "v1")
        versioning.create_version_dir(vroot, "v2")
        versioning.write_manifest(vroot / "versions" / "v2", {"probe": "ok"})
        versioning.activate(vroot, "v2")
        assert versioning.current_version(vroot) == "v2"
        ok = versioning.rollback(vroot)
        assert ok is True
        assert versioning.current_version(vroot) == "v1"

    def test_rollback_without_history(self, vroot):
        assert versioning.rollback(vroot) is False

    def test_history_note(self, vroot):
        versioning.create_version_dir(vroot, "v1")
        versioning.write_manifest(vroot / "versions" / "v1", {"probe": "ok"})
        versioning.activate(vroot, "v1")
        versioning.create_version_dir(vroot, "v2")
        versioning.write_manifest(vroot / "versions" / "v2", {"probe": "ok"})
        versioning.activate(vroot, "v2")
        h = versioning.read_history(vroot)
        assert [x["version"] for x in h if x["event"] == "activate"][-2:] == \
            ["v1", "v2"]

    def test_garbage_collect_keeps_recent(self, vroot):
        for v in ["v1", "v2", "v3", "v4"]:
            d = versioning.create_version_dir(vroot, v)
            (d / f"{v}.txt").write_text("x")
            versioning.write_manifest(d, {"probe": "ok"})
            versioning.activate(vroot, v)
        versioning.garbage_collect(vroot, keep=3)
        assert versioning.list_versions(vroot) == ["v4", "v3", "v2"]


def test_generated_staging_ids_do_not_collide(vroot, monkeypatch):
    monkeypatch.setattr(versioning.time, 'time', lambda: 1234567890.)
    a = versioning.create_version_dir(vroot)
    b = versioning.create_version_dir(vroot)
    assert a != b


def test_rollback_tracks_actual_transition(vroot):
    for name in ['v1', 'v2', 'v3']:
        d = versioning.create_version_dir(vroot, name)
        versioning.write_manifest(d, {'probe': 'ok'})
        versioning.activate(vroot, name)
    assert versioning.rollback(vroot)
    assert versioning.current_version(vroot) == 'v2'
    assert versioning.rollback(vroot)
    assert versioning.current_version(vroot) == 'v3'


def test_concurrent_activations_preserve_all_history(vroot):
    from concurrent.futures import ThreadPoolExecutor
    names = [f'v{i}' for i in range(12)]
    for name in names:
        d = versioning.create_version_dir(vroot, name)
        versioning.write_manifest(d, {'probe':'ok'})
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(lambda name: versioning.activate(vroot,name), names))
    assert len(versioning.read_history(vroot)) == len(names)
    assert {h['version'] for h in versioning.read_history(vroot)} == set(names)


def test_gc_preserves_in_progress_staging(vroot):
    staged = versioning.create_version_dir(vroot,'aaa-staging')
    d = versioning.create_version_dir(vroot,'zzz-active')
    versioning.write_manifest(d, {'probe':'ok'})
    versioning.activate(vroot,'zzz-active')
    versioning.garbage_collect(vroot,keep=1)
    assert staged.is_dir()


def test_multiprocess_activation_history_is_consistent(vroot):
    import subprocess
    import sys
    from concurrent.futures import ThreadPoolExecutor
    names = [f'p{i}' for i in range(8)]
    for name in names:
        d = versioning.create_version_dir(vroot,name)
        versioning.write_manifest(d, {'probe':'ok'})
    def activate(name):
        subprocess.run([sys.executable,'-c',
                        'import sys; from itlr.versioning import activate; activate(sys.argv[1],sys.argv[2])',
                        str(vroot),name],check=True)
    with ThreadPoolExecutor(max_workers=4) as pool:
        list(pool.map(activate,names))
    hist = versioning.read_history(vroot)
    assert len(hist) == 8
    assert {h['version'] for h in hist} == set(names)
    assert versioning.current_version(vroot) == hist[-1]['version']


def test_mirror_io_failure_returns_committed_version_and_preserves_rollback(vroot, monkeypatch, caplog):
    for name in ['v1','v2']:
        d=versioning.create_version_dir(vroot,name)
        versioning.write_manifest(d, {'probe':'ok'})
    versioning.activate(vroot,'v1')
    def crash(*args): raise OSError('simulated interruption after pointer commit')
    with monkeypatch.context() as m:
        m.setattr(versioning,'_append_history',crash)
        assert versioning.activate(vroot, 'v2') == 'v2'
    assert 'Committed v2; history mirror unavailable' in caplog.text
    assert versioning.current_version(vroot) == 'v2'
    assert versioning.read_history(vroot)[-1]['version']=='v2'
    assert versioning.rollback(vroot)
    assert versioning.current_version(vroot)=='v1'


def test_restart_after_process_exit_between_pointer_and_mirror(vroot):
    import subprocess
    import sys
    for name in ['v1','v2']:
        d=versioning.create_version_dir(vroot,name)
        versioning.write_manifest(d, {'probe':'ok'})
    versioning.activate(vroot,'v1')
    code = ('import os,sys; from itlr import versioning as v; '
            'v._append_history=lambda *a: os._exit(23); v.activate(sys.argv[1],"v2")')
    result=subprocess.run([sys.executable,'-c',code,str(vroot)],check=False)
    assert result.returncode==23
    assert versioning.current_version(vroot)=='v2'
    assert versioning.read_history(vroot)[-1]['version']=='v2'
    assert versioning.rollback(vroot)
    assert versioning.current_version(vroot)=='v1'


def test_integrity_rejects_non_object_manifest(vroot):
    (vroot / versioning.MANIFEST).write_text("[]")
    with pytest.raises(versioning.VersionError, match="Invalid artifact integrity manifest"):
        versioning.verify_integrity(vroot, required=True)
    assert versioning.probe_ok(vroot) is False


def test_integrity_rejects_symlink_manifest(vroot, tmp_path):
    versioning.write_manifest(vroot, {"probe": "ok"})
    original = vroot / versioning.MANIFEST
    linked = tmp_path / "external-manifest.json"
    original.rename(linked)
    original.symlink_to(linked)
    with pytest.raises(versioning.VersionError, match="Symlink"):
        versioning.verify_integrity(vroot, required=True)
    assert versioning.probe_ok(vroot) is False


def test_committed_pointer_survives_history_mirror_failure(tmp_path, monkeypatch):
    candidate = versioning.create_version_dir(tmp_path, 'candidate')
    versioning.write_manifest(candidate, {'probe': 'ok'})
    def failed(*args):
        raise OSError('fixture: disk full')
    monkeypatch.setattr(versioning, '_append_history', failed)
    assert versioning.activate(tmp_path, 'candidate') == versioning.current_version(tmp_path)


def test_gc_keeps_probed_candidate_waiting_for_external_sync(vroot):
    for name in ('a-pending', 'b-orphan', 'z1', 'z2', 'z3'):
        directory = versioning.create_version_dir(vroot, name)
        versioning.write_manifest(directory, {'probe': 'ok'})
        if name == 'a-pending':
            versioning.defer_candidate(vroot, name)
        elif name != 'b-orphan':
            versioning.activate(vroot, name)
    versioning.garbage_collect(vroot, keep=1)
    assert set(versioning.list_versions(vroot)) == {'a-pending', 'z2', 'z3'}

    versioning.activate(vroot, 'a-pending')
    for name in ('new1', 'new2'):
        directory = versioning.create_version_dir(vroot, name)
        versioning.write_manifest(directory, {'probe': 'ok'})
        versioning.activate(vroot, name)
    versioning.garbage_collect(vroot, keep=0)
    assert set(versioning.list_versions(vroot)) == {'new1', 'new2'}


def test_gc_preserves_flat_manifest_integrity(vroot):
    versioning.write_manifest(vroot, {'probe': 'ok'})
    versioning.garbage_collect(vroot, keep=0)
    versioning.verify_integrity(vroot, required=True)


def test_existing_release_cannot_be_reopened_as_staging(vroot):
    release = versioning.create_version_dir(vroot, 'first')
    versioning.write_manifest(release, {'probe': 'ok'})
    versioning.activate(vroot, 'first')
    with pytest.raises(FileExistsError):
        versioning.create_version_dir(vroot, 'first')
    versioning.verify_integrity(release, required=True)


def test_activation_retry_repairs_history_mirror_without_duplicate_event(vroot, monkeypatch):
    for name in ('old', 'new'):
        directory = versioning.create_version_dir(vroot, name)
        versioning.write_manifest(directory, {'probe': 'ok'})
    versioning.activate(vroot, 'old')
    def fail(*args):
        raise OSError('mirror write interrupted')
    with monkeypatch.context() as m:
        m.setattr(versioning, '_append_history', fail)
        assert versioning.activate(vroot, 'new') == 'new'

    pointer = (vroot / 'CURRENT.json').read_bytes()
    assert versioning.activate(vroot, 'new') == 'new'
    assert (vroot / 'CURRENT.json').read_bytes() == pointer
    assert json.loads((vroot / versioning.HISTORY_FILE).read_text()) == versioning.read_history(vroot)


def test_publication_does_not_block_serving_reader_and_serializes_writers(vroot):
    for name in ("old", "new", "other"):
        versioning.write_manifest(versioning.create_version_dir(vroot, name), {"probe": "ok"})
    versioning.activate(vroot, "old")
    entered, finish, writer_started = threading.Event(), threading.Event(), threading.Event()

    def publish(directory):
        assert directory.name == "new"
        entered.set()
        assert finish.wait(5)

    def read():
        with file_lock(vroot / ".activation.lock", shared=True):
            return versioning.current_version(vroot)

    def other_writer():
        writer_started.set()
        return versioning.activate(vroot, "other")

    with ThreadPoolExecutor(3) as executor:
        publication = executor.submit(versioning.activate, vroot, "new", before_commit=publish)
        try:
            assert entered.wait(5)
            other = executor.submit(other_writer)
            assert writer_started.wait(5)
            assert executor.submit(read).result(timeout=2) == "old"
            assert not other.done()
        finally:
            finish.set()
        assert publication.result(timeout=5) == "new"
        assert other.result(timeout=5) == "other"
    assert versioning.history_prev_version(vroot) == "new"

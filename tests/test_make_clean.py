"""Developer cleanup must preserve runtime data and historical evidence."""
import shutil
import subprocess


def test_clean_preserves_runtime_and_reports(tmp_path, repo_root):
    shutil.copy2(repo_root / 'Makefile', tmp_path / 'Makefile')
    protected = ['var/artifacts/model.pkl', 'var/data/collect/crawl.db',
                 'var/hf/model.safetensors', 'reports/historical.md']
    for name in protected:
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(b'preserve')
    subprocess.run(['make', 'clean'], cwd=tmp_path, check=True, capture_output=True)
    assert all((tmp_path / name).read_bytes() == b'preserve' for name in protected)

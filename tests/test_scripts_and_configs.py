"""Yêu cầu hạ tầng dự án: pyproject.toml hợp lệ + .env.example đầy đủ + scripts/build_all.py.

Bugs được hồi quy:
  - server.py lifespan hướng dẫn `python scripts/build_all.py` nhưng script KHÔNG TỒN TẠI.
  - Không có pyproject.toml -> người dùng checkout phải cài dependency bằng tay.
"""

from __future__ import annotations

import os
import subprocess
import sys
import tomllib
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent


def test_local_model_smoke_preserves_external_hf_cache(tmp_path, monkeypatch):
    from scripts import verify_local_models as smoke

    cache = tmp_path / "offline-models"
    monkeypatch.setattr(os, "environ", {**os.environ, "HF_HOME": str(cache)})
    monkeypatch.setattr(smoke, "ROOT", tmp_path)
    (tmp_path / "var/downloads").mkdir(parents=True)
    monkeypatch.setattr("itlr.chatbot.llm_client.ollama_chat", lambda *a, **kw: "fixture")

    def inspect_child(*args, env, **kwargs):
        assert env["HF_HOME"] == str(cache)
        raise StopIteration

    monkeypatch.setattr(subprocess, "Popen", inspect_child)
    with pytest.raises(StopIteration):
        smoke.main()


def test_pyproject_exists_and_valid_toml():
    p = ROOT / "pyproject.toml"
    assert p.exists(), "phải có pyproject.toml (metadata + dependencies)"
    data = tomllib.loads(p.read_text(encoding="utf-8"))
    assert data.get("project", {}).get("name"), "project.name bắt buộc"


def test_pyproject_declares_core_deps():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    for dep in ("fastapi", "uvicorn", "pandas", "scikit-learn", "openai",
                "sentence-transformers"):
        assert dep in text, f"pyproject.toml thiếu dependency {dep}"


@pytest.mark.parametrize(
    "var",
    ["DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_MODEL",
     "OPENAI_API_KEY", "USE_OLLAMA", "OLLAMA_BASE_URL"],
)
def test_env_example_documents_llm_vars(var: str):
    """.env.example phải ghi chép mọi biến cấu hình LLM mà code đọc."""
    p = ROOT / ".env.example"
    assert p.exists(), "thiếu .env.example (hướng dẫn cấu hình)"
    assert var in p.read_text(encoding="utf-8"), f".env.example thiếu biến {var}"


def test_scripts_build_all_dry_run_missing_artifacts(tmp_path):
    """--dry-run với artifacts TRỐNG (tmp) -> phải mô tả đủ 3 bước build (rc=0)."""
    script = ROOT / "scripts" / "build_all.py"
    assert script.exists(), (
        "scripts/build_all.py KHÔNG TỒN TẠI nhưng server.py lifespan hướng dẫn chạy script này"
    )
    env = {**os.environ, "ITLR_ARTIFACTS_DIR": str(tmp_path / "empty_artifacts")}
    r = subprocess.run(
        [sys.executable, str(script), "--dry-run"],
        capture_output=True, text=True, timeout=120, cwd=str(ROOT), env=env,
    )
    assert r.returncode == 0, f"--dry-run phải rc=0. stderr: {r.stderr[:400]}"
    out = r.stdout
    assert len(out.strip().splitlines()) >= 3, "--dry-run phải mô tả các bước build"
    for step in ("retrieval_model", "embeddings_ann", "collaborative"):
        assert step in out, f"--dry-run thiếu bước {step}"


def test_scripts_build_all_dry_run_all_present(tmp_path):
    """--dry-run khi artifacts ĐẦY ĐỦ (tmp chứa sentinel) -> báo không cần build (rc=0)."""
    have = tmp_path / "full_artifacts"
    have.mkdir()
    for name in ("item_list.pkl", "retrieval_model.pkl", "tfidf_vectorizer.pkl",
                 "tfidf_matrix.pkl", "embeddings.pkl", "search_meta.pkl",
                 "char_vectorizer.pkl", "char_matrix.pkl", "cf_model.pkl"):
        (have / name).write_bytes(b"")
    env = {**os.environ, "ITLR_ARTIFACTS_DIR": str(have)}
    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "build_all.py"), "--dry-run"],
        capture_output=True, text=True, timeout=120, cwd=str(ROOT), env=env,
    )
    assert r.returncode == 0
    assert "Tất cả artifact đã sẵn sàng" in r.stdout


def test_scripts_build_all_help():
    script = ROOT / "scripts" / "build_all.py"
    r = subprocess.run(
        [sys.executable, str(script), "--help"],
        capture_output=True, text=True, timeout=60, cwd=str(ROOT),
    )
    assert r.returncode == 0, f"--help phải rc=0. stderr: {r.stderr[:400]}"


def test_release_lock_pins_direct_requirements_once():
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name

    def requirements(path):
        out = []
        for line in path.read_text().splitlines():
            line = line.split('#', 1)[0].strip()
            if not line:
                continue
            if line.startswith('-r '):
                out.extend(requirements(ROOT / line[3:].strip()))
            else:
                out.append(Requirement(line))
        return out

    direct = requirements(ROOT / 'requirements.txt')
    assert len({canonicalize_name(r.name) for r in direct}) == len(direct)
    pinned = requirements(ROOT / 'requirements-cpu-py312.lock')
    lock = {canonicalize_name(r.name): str(r.specifier) for r in pinned}
    assert len(lock) == len(pinned)
    for req in direct:
        pin = lock[canonicalize_name(req.name)]
        assert pin.startswith('==') and pin[2:] in req.specifier
    assert all(pin.startswith('==') and '*' not in pin for pin in lock.values())


def test_ci_runs_datalake_suite_and_postgres_integrations():
    import yaml

    jobs = yaml.safe_load((ROOT / ".github/workflows/ci.yml").read_text())["jobs"]
    lake_steps = [step.get("run", "") for step in jobs.get("datalake", {}).get("steps", [])]
    assert any("pytest" in cmd and "DataLake/etl_pipeline/etl_pipeline_tests" in cmd for cmd in lake_steps)
    web_steps = [step.get("run", "") for step in jobs["web-integration"]["steps"]]
    required = ["npm run migrate", "npm run build", "node integration/catalog.cjs", "node integration/serving.mjs"]
    assert [cmd for cmd in web_steps if cmd in required] == required

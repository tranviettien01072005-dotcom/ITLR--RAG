"""Test probe/validate index V2 — dùng artifacts MINI tự dựng (numpy + sklearn), không torch."""

import pickle

import numpy as np
import pandas as pd
import pytest
from sklearn.feature_extraction.text import TfidfVectorizer
from sklearn.preprocessing import normalize

from itlr.indexv2 import probe, self_retrieval_sanity, validate_artifacts


def _mini_artifacts(tmp_path, *, n=30, dim=8, corrupt=None):
    rng = np.random.RandomState(20240623)
    titles = [f"Hướng dẫn lập trình web docker kubernetes bài {idx}"
              if idx % 2 == 0 else f"Tài liệu machine learning học máy part {idx}"
              for idx in range(n)]
    items = pd.DataFrame({
        "item_id": np.arange(1, n + 1),
        "title": titles,
        "type": ["Tài liệu"] * n,
        "level": ["Trung cấp"] * n,
        "description": titles,
        "category": ["Docker & Web"] * n,
        "topics": ["docker, kubernetes"] * n,
        "instructor": ["A"] * n,
        "platform": ["P"] * n,
        "link": [f"https://x/{idx}" for idx in range(n)],
    })
    vec = TfidfVectorizer(min_df=1).fit(titles)
    matrix = vec.transform(titles)
    emb = rng.randn(n, dim).astype(np.float32)
    emb = normalize(emb)
    for name in ("item_list.pkl",):
        with open(tmp_path / name, "wb") as f:
            pickle.dump(items, f)
    for name in ("embeddings.pkl",):
        with open(tmp_path / name, "wb") as f:
            pickle.dump(emb, f)
    for name in ("search_meta.pkl",):
        with open(tmp_path / name, "wb") as f:
            pickle.dump({"model_name": "test", "query_prefix": "",
                         "passage_prefix": "", "dim": dim}, f)
    for name in ("tfidf_vectorizer.pkl", "char_vectorizer.pkl"):
        with open(tmp_path / name, "wb") as f:
            pickle.dump(vec, f)
    for name in ("tfidf_matrix.pkl", "char_matrix.pkl"):
        with open(tmp_path / name, "wb") as f:
            pickle.dump(matrix, f)
    retrieval_model = {
        "vectorizers": {"full": vec},
        "matrices": {"full": matrix},
        "bm25": None,   # probe chỉ cần vectorizers/matrices/bm25/categories tồn tại
        "categories": ["Docker & Web"],
    }
    with open(tmp_path / "retrieval_model.pkl", "wb") as f:
        pickle.dump(retrieval_model, f)
    if corrupt:
        corrupt(tmp_path)
    return tmp_path


class TestValidation:
    def test_valid_artifacts_pass(self, tmp_path):
        d = _mini_artifacts(tmp_path)
        ok, report = validate_artifacts(d)
        assert ok is True, report

    def test_missing_file_fails(self, tmp_path):
        d = _mini_artifacts(tmp_path)
        (d / "embeddings.pkl").unlink()
        ok, report = validate_artifacts(d)
        assert ok is False
        assert any("required_files" == c["check"] for c in report["checks"])

    def test_nan_embeddings_fails(self, tmp_path):
        def corrupt(p):
            with open(p / "embeddings.pkl", "rb") as f:
                emb = pickle.load(f)
            emb[0] = np.nan
            with open(p / "embeddings.pkl", "wb") as f:
                pickle.dump(emb, f)
        d = _mini_artifacts(tmp_path, corrupt=corrupt)
        ok, report = validate_artifacts(d)
        assert ok is False
        assert any(c["check"] == "no_nan" and not c["ok"] for c in report["checks"])

    def test_row_mismatch_fails(self, tmp_path):
        def corrupt(p):
            with open(p / "embeddings.pkl", "rb") as f:
                emb = pickle.load(f)
            with open(p / "embeddings.pkl", "wb") as f:
                pickle.dump(emb[:-1], f)
        d = _mini_artifacts(tmp_path, corrupt=corrupt)
        ok, _ = validate_artifacts(d)
        assert ok is False

    def test_duplicate_item_ids_fail(self, tmp_path):
        def corrupt(p):
            with open(p / "item_list.pkl", "rb") as f:
                items = pickle.load(f)
            items.loc[1, "item_id"] = items.loc[0, "item_id"]
            with open(p / "item_list.pkl", "wb") as f:
                pickle.dump(items, f)
        d = _mini_artifacts(tmp_path, corrupt=corrupt)
        ok, report = validate_artifacts(d)
        assert ok is False


class TestSelfRetrieval:
    def test_tfidf_self_retrieval_high(self, tmp_path):
        d = _mini_artifacts(tmp_path)
        ratio, _ = self_retrieval_sanity(d, n_samples=10, top_k=5)
        assert ratio >= 0.8

    def test_probe_writes_manifest(self, tmp_path):
        d = _mini_artifacts(tmp_path)
        ok, report = probe(d, with_engine=False, min_self_recall=0.8)
        assert ok is True
        import json

        with open(d / "MANIFEST.json") as f:
            m = json.load(f)
        assert m["probe"] == "ok"


def test_self_retrieval_handles_catalog_smaller_than_top_k(tmp_path):
    d = _mini_artifacts(tmp_path, n=2)
    ratio, report = self_retrieval_sanity(d, top_k=5)
    assert ratio == 1.0
    assert report['n_samples'] == 2


def test_self_retrieval_rejects_zero_top_k(tmp_path):
    import pytest
    d = _mini_artifacts(tmp_path, n=2)
    with pytest.raises(ValueError, match='positive'):
        self_retrieval_sanity(d, top_k=0)


@pytest.mark.parametrize("custom_cache", [False, True])
def test_engine_probe_accepts_quoted_directory_as_data(monkeypatch, tmp_path, custom_cache):
    import subprocess
    from types import SimpleNamespace
    from itlr import config
    from itlr.indexv2 import engine_probe
    path = tmp_path / "index's folder"
    if custom_cache:
        cache = tmp_path / "custom cache"
        monkeypatch.setenv("HF_HOME", str(cache))
    else:
        cache = config.ROOT / "var" / "hf"
        monkeypatch.delenv("HF_HOME", raising=False)
    def run(args, **kwargs):
        compile(args[2], '<probe>', 'exec')
        assert kwargs['env']['ITLR_ARTIFACTS_DIR'] == str(path)
        assert kwargs['env']['HF_HOME'] == str(cache)
        return SimpleNamespace(stdout='ENGINE_PROBE_OK 1', stderr='', returncode=0)
    monkeypatch.setattr(subprocess, 'run', run)
    assert engine_probe(path)['ok'] is True


def test_engine_probe_requires_successful_exit(monkeypatch, tmp_path):
    import subprocess
    from types import SimpleNamespace
    from itlr.indexv2 import engine_probe
    monkeypatch.setattr(subprocess, 'run', lambda *a, **kw: SimpleNamespace(
        stdout='ENGINE_PROBE_OK 1', stderr='shutdown failed', returncode=1))
    assert engine_probe(tmp_path)['ok'] is False


@pytest.mark.parametrize('returned_ids, expected', [([7], True), ([], False), ([8], False)])
def test_engine_probe_checks_a_resource_in_the_candidate(monkeypatch, tmp_path, returned_ids, expected):
    import contextlib
    import io
    import subprocess
    from types import SimpleNamespace
    from itlr import engine
    from itlr.indexv2 import engine_probe

    title = 'Quickstart for GitHub Actions'

    def search(query, **kwargs):
        assert query == title, 'Probe must query the candidate corpus'
        assert kwargs['min_pct'] == 10
        return {'results': [{'item_id': item_id} for item_id in returned_ids]}

    monkeypatch.setattr(engine, 'load_engine', lambda: SimpleNamespace(
        items=pd.DataFrame([{'item_id': 7, 'title': title}]), search=search))

    def run(args, **kwargs):
        output = io.StringIO()
        try:
            with contextlib.redirect_stdout(output):
                exec(compile(args[2], '<probe>', 'exec'), {})
        except AssertionError as exc:
            return SimpleNamespace(stdout=output.getvalue(), stderr=str(exc), returncode=1)
        return SimpleNamespace(stdout=output.getvalue(), stderr='', returncode=0)

    monkeypatch.setattr(subprocess, 'run', run)
    assert engine_probe(tmp_path)['ok'] is expected

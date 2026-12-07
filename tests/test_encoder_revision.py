import pytest

from itlr.core import embeddings


def test_reranker_loads_the_reviewed_hub_snapshot(monkeypatch, tmp_path):
    from huggingface_hub import constants, hf_hub_download
    import sentence_transformers
    from itlr.core import rerank

    release = "2cfc18c9415c912f9d8155881c133215df768a70"
    upstream = "b" * 40
    repo = tmp_path / "models--BAAI--bge-reranker-base"
    for commit in (release, upstream):
        snapshot = repo / "snapshots" / commit
        snapshot.mkdir(parents=True)
        (snapshot / "config.json").write_text("{}")
    (repo / "refs").mkdir()
    (repo / "refs" / "main").write_text(upstream)
    monkeypatch.setattr(constants, "HF_HUB_CACHE", str(tmp_path))
    monkeypatch.setattr(rerank, "_RERANKER", None)
    monkeypatch.delenv("RERANKER_MODEL", raising=False)
    monkeypatch.setenv("DISABLE_RERANKER", "0")

    def resolve(name, *, max_length, revision=None):
        from pathlib import Path
        return Path(hf_hub_download(name, "config.json", revision=revision, local_files_only=True))

    monkeypatch.setattr(sentence_transformers, "CrossEncoder", resolve)
    assert rerank.get_reranker().parent.name == release


def test_local_encoder_change_requires_new_release(tmp_path):
    config = tmp_path / "config.json"
    config.write_text('{"fixture": 1}')
    pin = embeddings.pin_encoder({"model_name": str(tmp_path)})
    config.write_text('{"fixture": 2}')
    with pytest.raises(ValueError, match="digest"):
        embeddings.load_release_model(pin)


def test_hub_encoder_load_uses_builder_commit(monkeypatch, tmp_path):
    import huggingface_hub
    import sentence_transformers
    commit = 'a' * 40
    path = tmp_path / 'snapshots' / commit / 'config.json'
    monkeypatch.setattr(huggingface_hub, 'hf_hub_download', lambda **kwargs: str(path))
    monkeypatch.setattr(sentence_transformers, 'SentenceTransformer', lambda name, revision: (name, revision))
    preset = embeddings.pin_encoder(embeddings.resolve_preset('org/unpinned-test-model'))
    meta = embeddings.meta_from_preset(preset)
    assert embeddings.load_release_model(meta) == (preset['model_name'], commit)


def test_default_encoder_build_reuses_release_commit_after_main_moves(tmp_path, monkeypatch):
    from huggingface_hub import constants

    monkeypatch.setattr(constants, "HF_HUB_CACHE", str(tmp_path))
    monkeypatch.setattr(constants, "HF_HUB_OFFLINE", True)
    model = tmp_path / "models--intfloat--multilingual-e5-base"
    release = "d128750597153bb5987e10b1c3493a34e5a4502a"
    upstream = "b" * 40
    for revision in (release, upstream):
        snapshot = model / "snapshots" / revision
        snapshot.mkdir(parents=True)
        (snapshot / "config.json").write_text("{}")
    (model / "refs").mkdir()
    (model / "refs" / "main").write_text(upstream)
    assert embeddings.pin_encoder(embeddings.resolve_preset("e5-base"))["model_revision"] == release

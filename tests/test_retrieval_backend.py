"""Qdrant must preserve release identity and open it read-only for serving."""
import pytest


def test_qdrant_requires_manifest_identity():
    from itlr.retrieval.backend import build_chunk_index
    with pytest.raises(ValueError, match='identity'):
        build_chunk_index([], [], {'version': 'release'})


def test_qdrant_serving_opens_read_only_and_preserves_failure(monkeypatch):
    from itlr.retrieval.backend import build_chunk_index
    from itlr.retrieval import qdrant_index
    monkeypatch.setenv('ITLR_QDRANT_URL', 'http://127.0.0.1:16333')
    seen = {}
    def unavailable(rows, vectors, **kwargs):
        seen.update(kwargs)
        raise ConnectionError('fixture unavailable')
    monkeypatch.setattr(qdrant_index, 'QdrantChunkIndex', unavailable)
    identity = dict(version='release', manifest_sha256='a' * 64, catalog_sha256='b' * 64)
    with pytest.raises(ConnectionError):
        build_chunk_index([], [], identity)
    assert seen['provision'] is False
    assert seen['url'] == 'http://127.0.0.1:16333'
    assert 'a' * 64 in seen['release_id'] and 'b' * 64 in seen['release_id']

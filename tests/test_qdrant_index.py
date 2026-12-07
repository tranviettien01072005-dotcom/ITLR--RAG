"""Contract tests; real-server smoke is separately recorded, never implied here."""
import json

import httpx
import numpy as np
import pytest

from itlr.retrieval.qdrant_index import QdrantChunkIndex, RetrievalUnavailable


class Store:
    def __init__(self):
        self.points = {}
        self.config = None
        self.writes = 0

    def handle(self, req):
        path = req.url.path
        body = json.loads(req.content) if req.content else {}
        if req.method in {'PUT', 'PATCH'}:
            self.writes += 1
            if req.method == 'PATCH':
                self.config.update(body)
            elif path.endswith('/points'):
                self.points.update({p['id']: p for p in body['points']})
            elif not path.endswith('/index'):
                self.config = body
            result = True
        elif path.endswith('/exists'):
            result = {'exists': self.config is not None}
        elif path.endswith('/count'):
            result = {'count': len(self.points)}
        elif path.endswith('/query') or path.endswith('/groups'):
            hits = []
            for p in self.points.values():
                if any(p['payload'][c['key']] not in c['match'].get('any', [c['match'].get('value')])
                       for c in body['filter']['must']):
                    continue
                score = float(np.dot(p['vector'], body['query']))
                if score >= body['score_threshold']:
                    hits.append({**p, 'score': score})
            hits.sort(key=lambda p: (-p['score'], p['id']))
            if path.endswith('/groups'):
                groups = {}
                for h in hits:
                    groups.setdefault(h['payload']['item_id'], {'hits': [h]})
                result = {'groups': list(groups.values())[:body['limit']]}
            else:
                result = {'points': hits[:body['limit']]}
        elif path.endswith('/points'):
            result = [self.points[i] for i in body['ids'] if i in self.points]
        else:
            if self.config is None:
                return httpx.Response(404)
            result = {'config': {'params': self.config, 'metadata': self.config.get('metadata')}}
        return httpx.Response(200, json={'result': result})


def make_chunk_index(rows, vectors):
    return QdrantChunkIndex(rows, vectors, release_id="fixture", provision=True,
                            transport=httpx.MockTransport(Store().handle))


@pytest.fixture
def fixture():
    rows = [{'item_id': 1, 'chunk_idx': 0, 'chunk_text': 'Python RuntimeError deployment'},
            {'item_id': 1, 'chunk_idx': 1, 'chunk_text': 'Python code snippets'},
            {'item_id': 2, 'chunk_idx': 0, 'chunk_text': 'Docker Kubernetes deployment'}]
    vectors = np.array([[1., 0.], [.8, .2], [0., 1.]], dtype=np.float32)
    store = Store()
    kwargs = dict(release_id='fixture-release', transport=httpx.MockTransport(store.handle))
    index = QdrantChunkIndex(rows, vectors, provision=True, **kwargs)
    yield index, store, rows, vectors, kwargs
    index.close()


def test_parallel_hybrid_rrf_preserves_lexical_candidate(fixture):
    index, *_ = fixture
    hits = index.search('RuntimeError', [0., 1.], top_k=3)
    assert hits[0]['chunk_id'] == '1:0'
    assert hits[0]['dense_score'] == 0
    assert hits[0]['score'] == pytest.approx(1 / 63 + 1 / 61)


def test_filters_and_unique_resources(fixture):
    index, *_ = fixture
    assert [h['item_id'] for h in index.search('Python', [1., 0.], unique_items=True)] == [1, 2]
    assert {h['item_id'] for h in index.search('Python', [1., 0.], allowed_item_ids={2})} == {2}
    assert index.search('Python', [1., 0.], allowed_item_ids=set()) == []


def test_explicit_floor_remains_compatible(fixture):
    index, *_ = fixture
    hits = index.search('RuntimeError', [0., 1.], min_relevance=.84)
    assert [h['item_id'] for h in hits] == [2]


def test_reopen_is_read_only(fixture):
    _, store, rows, vectors, kwargs = fixture
    before = store.writes
    reopened = QdrantChunkIndex(rows, vectors, provision=True, **kwargs)
    assert store.writes == before
    reopened.close()


def test_mutated_payload_fails_closed(fixture):
    _, store, rows, vectors, kwargs = fixture
    store.points[0]['payload']['chunk']['chunk_text'] = 'tampered'
    with pytest.raises(ValueError, match='content mismatch'):
        QdrantChunkIndex(rows, vectors, **kwargs)


def test_missing_point_fails_closed(fixture):
    _, store, rows, vectors, kwargs = fixture
    del store.points[0]
    with pytest.raises(ValueError, match='count mismatch'):
        QdrantChunkIndex(rows, vectors, **kwargs)
    before = store.writes
    with pytest.raises(ValueError, match='count mismatch'):
        QdrantChunkIndex(rows, vectors, provision=True, **kwargs)
    assert store.writes == before


def test_resume_after_interrupted_upload():
    rows = [{'item_id': i, 'chunk_idx': 0, 'chunk_text': 'Docker'} for i in range(65)]
    vectors = [[1., 0.]] * len(rows)
    store = Store()

    def interrupted(req):
        if req.method == 'PUT' and req.url.path.endswith('/points') and len(store.points) == 64:
            return httpx.Response(503)
        return store.handle(req)

    kwargs = dict(release_id='fixture-recovery', transport=httpx.MockTransport(interrupted))
    with pytest.raises(RetrievalUnavailable):
        QdrantChunkIndex(rows, vectors, provision=True, **kwargs)
    assert len(store.points) == 64
    with pytest.raises(ValueError, match='incomplete'):
        QdrantChunkIndex(rows, vectors, **kwargs)
    first_point = store.points[0]
    kwargs['transport'] = httpx.MockTransport(store.handle)
    QdrantChunkIndex(rows, vectors, provision=True, **kwargs).close()
    assert store.points[0] is first_point
    assert len(store.points) == 65
    QdrantChunkIndex(rows, vectors, **kwargs).close()


def test_readiness_failure_is_cached(fixture, monkeypatch):
    index, *_ = fixture
    calls = []

    def unavailable():
        calls.append(1)
        raise RetrievalUnavailable('outage')

    monkeypatch.setattr(index, '_verify_config_count', unavailable)
    for _ in range(3):
        with pytest.raises(RetrievalUnavailable, match='unavailable'):
            index.verify_available()
    assert len(calls) == 1


def test_full_pending_collection_requires_publication(fixture):
    index, store, rows, vectors, kwargs = fixture
    store.config['metadata']['itlr_provision']['state'] = 'pending'
    before = store.writes
    with pytest.raises(ValueError, match='incomplete'):
        QdrantChunkIndex(rows, vectors, **kwargs)
    assert store.writes == before
    points = dict(store.points)
    QdrantChunkIndex(rows, vectors, provision=True, **kwargs).close()
    assert store.config['metadata']['itlr_provision'] == {
        'state': 'ready', 'sha256': index.content_sha256,
    }
    assert all(point is store.points[i] for i, point in points.items())


def test_missing_release_never_created_implicitly():
    store = Store()
    with pytest.raises(RetrievalUnavailable):
        QdrantChunkIndex([{'item_id': 1, 'chunk_idx': 0, 'chunk_text': 'x'}], [[1., 0.]],
                         release_id='new', transport=httpx.MockTransport(store.handle))
    assert store.writes == 0


def test_rerank_pool_is_bounded_and_scores_validated(fixture):
    index, *_ = fixture

    class Reranker:
        def predict(self, pairs, **kwargs):
            assert len(pairs) == 2
            return [0., 1.]

    before = index.search('Python', [1., 0.], top_k=2, candidate_k=2)
    after = index.search('Python', [1., 0.], top_k=2, candidate_k=2, reranker=Reranker())
    assert after[0]['chunk_id'] == before[1]['chunk_id']
    with pytest.raises(ValueError, match='limits'):
        index.search('Python', [1., 0.], candidate_k=10000)


def test_server_unavailable_does_not_silently_fallback(fixture):
    index, *_ = fixture
    index.close()
    with pytest.raises(RuntimeError):
        index.search('Python', [1., 0.])


def test_dense_and_sparse_execute_concurrently(fixture, monkeypatch):
    from threading import Barrier

    index, *_ = fixture
    barrier = Barrier(2, timeout=2)
    dense, sparse = index._dense, index._sparse

    def concurrent_dense(*args):
        barrier.wait()
        return dense(*args)

    def concurrent_sparse(*args):
        barrier.wait()
        return sparse(*args)

    monkeypatch.setattr(index, '_dense', concurrent_dense)
    monkeypatch.setattr(index, '_sparse', concurrent_sparse)
    assert index.search('Python', [1., 0.])


def test_availability_probe_caches_success_and_fails_closed(fixture):
    index, store, *_ = fixture
    index.verify_available()
    del store.points[0]
    index.verify_available()  # bounded five-second cached result
    index._available_until = 0
    from itlr.retrieval.qdrant_index import RetrievalUnavailable
    with pytest.raises(RetrievalUnavailable, match='unavailable'):
        index.verify_available()


def test_availability_probe_after_close_is_unavailable(fixture):
    index, *_ = fixture
    index.close()
    from itlr.retrieval.qdrant_index import RetrievalUnavailable
    with pytest.raises(RetrievalUnavailable):
        index.verify_available()


def test_http_trickle_has_total_deadline(fixture):
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    index, *_ = fixture

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.send_header('Content-Length', '500')
            self.end_headers()
            try:
                for _ in range(100):
                    self.wfile.write(b' ')
                    self.wfile.flush()
                    time.sleep(.02)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        index._url = f'http://127.0.0.1:{server.server_port}'
        index._transport = None
        index._timeout = .12
        from itlr.retrieval.qdrant_index import RetrievalUnavailable
        start = time.monotonic()
        with pytest.raises(RetrievalUnavailable):
            index._request('GET', '/trickle')
        assert time.monotonic() - start < .65
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)

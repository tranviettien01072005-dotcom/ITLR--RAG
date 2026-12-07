"""Release-scoped Qdrant retrieval; BM25 and dense search execute concurrently.

REST contracts: https://api.qdrant.tech/api-reference/search/query-points
https://api.qdrant.tech/api-reference/search/query-points-groups
Provision explicitly before serving. Opening an existing index is read-only and
verifies every payload/vector against the trusted local release, once at startup.
"""
import asyncio
from concurrent.futures import ThreadPoolExecutor
from contextvars import ContextVar
from hashlib import sha256
import json
import logging
from threading import BoundedSemaphore, Lock
from time import monotonic
from urllib.parse import urlsplit

import httpx
import numpy as np

from itlr.core.chunks import chunk_hit, ranking_text
from itlr.retrieval.bm25 import BM25Index

_WORKERS = ThreadPoolExecutor(max_workers=4, thread_name_prefix='itlr-bm25')
_ADMISSION = BoundedSemaphore(4)
_HTTP_WORKERS = ThreadPoolExecutor(max_workers=4, thread_name_prefix='itlr-qdrant-http')
_HTTP_ADMISSION = BoundedSemaphore(4)
_DEADLINE = ContextVar('qdrant_deadline', default=None)
_PROVISION_MARKER = 'itlr_provision'


class RetrievalUnavailable(RuntimeError):
    """Backend unavailable; callers must fail closed, not silently switch indexes."""

class QdrantChunkIndex:
    def __init__(self, rows, vectors, *, release_id, url='http://127.0.0.1:6333',
                 api_key=None, provision=False, timeout=5., transport=None):
        address = urlsplit(url)
        if (address.scheme not in {'http', 'https'} or not address.hostname
                or address.username or address.password or address.query or address.fragment
                or address.path not in {'', '/'}):
            raise ValueError('Invalid Qdrant origin')
        if api_key and address.scheme != 'https' and address.hostname not in {'localhost', '127.0.0.1', '::1'}:
            raise ValueError('Remote Qdrant credentials require HTTPS')
        if not release_id or not 0 < timeout <= 30:
            raise ValueError('Release identity and bounded timeout required')
        self.rows = [dict(row) for row in rows]
        vectors = np.asarray(vectors, dtype=np.float32)
        if (vectors.ndim != 2 or not len(rows) or len(vectors) != len(rows)
                or not np.isfinite(vectors).all() or np.any(np.linalg.norm(vectors, axis=1) == 0)):
            raise ValueError('Invalid chunk vectors or ownership')
        keys = [(int(r['item_id']), int(r['chunk_idx'])) for r in rows]
        if len(set(keys)) != len(keys):
            raise ValueError('Duplicate chunk identifiers')
        self.vectors = vectors / np.linalg.norm(vectors, axis=1, keepdims=True)
        self.dimension = vectors.shape[1]
        self.release_id = str(release_id)
        self._item_ids = np.array([k[0] for k in keys])
        serialized = json.dumps(self.rows, sort_keys=True, ensure_ascii=False, separators=(',', ':'))
        digest = sha256(self.release_id.encode() + b'\0' + serialized.encode() + self.vectors.astype('<f4').tobytes())
        self.content_sha256 = digest.hexdigest()
        self.collection = 'itlr_chunks_' + self.content_sha256
        self.bm25 = BM25Index().fit([ranking_text(row) for row in self.rows])
        self._url = url.rstrip('/')
        self._headers = {'api-key': api_key} if api_key else {}
        self._transport = transport
        self._tls = httpx.create_ssl_context(trust_env=False)
        self._timeout = timeout
        self._closed = False
        self._availability_lock = Lock()
        self._available_until = 0.
        self._unavailable_until = 0.
        try:
            if provision:
                self._provision()
            else:
                self._verify()
        except BaseException:
            self.close()
            raise

    def close(self):
        # Each HTTP operation owns its async client and closes it on completion or
        # cancellation. Closing an index prevents new work without tearing down
        # another request's socket during snapshot retirement.
        self._closed = True
        self._available_until = 0.

    def _request(self, method, path, **kwargs):
        deadline = _DEADLINE.get() or monotonic() + self._timeout
        if self._closed:
            raise RetrievalUnavailable('Qdrant index closed')
        remaining = deadline - monotonic()
        if remaining <= 0 or not _HTTP_ADMISSION.acquire(timeout=remaining):
            raise RetrievalUnavailable('Qdrant HTTP capacity deadline exceeded')

        async def request():
            remaining = deadline - monotonic()
            if remaining <= 0:
                raise TimeoutError('Qdrant HTTP queue deadline exceeded')
            async with asyncio.timeout(remaining):
                async with httpx.AsyncClient(base_url=self._url, timeout=remaining,
                        follow_redirects=False, trust_env=False, verify=self._tls, headers=self._headers,
                        transport=self._transport) as client:
                    async with client.stream(method, path, **kwargs) as response:
                        response.raise_for_status()
                        body = bytearray()
                        async for part in response.aiter_bytes():
                            body.extend(part)
                            if len(body) > 16 * 1024 * 1024:
                                raise ValueError('Oversized Qdrant response')
                    return json.loads(body)['result']

        def run():
            with asyncio.Runner() as runner:
                return runner.run(request())

        try:
            future = _HTTP_WORKERS.submit(run)
        except BaseException:
            _HTTP_ADMISSION.release()
            raise
        # Keep admission until cancelled network work really exits: a timed-out
        # caller cannot create an unbounded backlog of abandoned worker futures.
        future.add_done_callback(lambda _: _HTTP_ADMISSION.release())
        try:
            return future.result(timeout=max(0., deadline - monotonic()))
        except (TimeoutError, httpx.HTTPError, ValueError, KeyError, RuntimeError) as exc:
            future.cancel()
            raise RetrievalUnavailable('Qdrant request unavailable') from exc

    def verify_available(self):
        """Single-flight probe with five-second success and one-second failure caches.

        Full payload/vector verification remains mandatory at startup. This cheap
        probe checks availability and release count, not arbitrary in-place edits.
        """
        if self._closed:
            raise RetrievalUnavailable('Qdrant index closed')
        if monotonic() < self._available_until:
            return
        if monotonic() < self._unavailable_until:
            raise RetrievalUnavailable('Qdrant release unavailable')
        deadline = monotonic() + min(self._timeout, 1.)
        if not self._availability_lock.acquire(timeout=max(0., deadline - monotonic())):
            raise RetrievalUnavailable('Qdrant readiness deadline exceeded')
        token = _DEADLINE.set(deadline)
        try:
            if monotonic() < self._available_until:
                return
            if monotonic() < self._unavailable_until:
                raise RetrievalUnavailable('Qdrant release unavailable')
            try:
                self._verify_config_count()
            except (RetrievalUnavailable, ValueError, KeyError, TypeError) as exc:
                self._available_until = 0.
                self._unavailable_until = monotonic() + 1.
                raise RetrievalUnavailable('Qdrant release unavailable') from exc
            self._available_until = monotonic() + 5.
        finally:
            _DEADLINE.reset(token)
            self._availability_lock.release()

    def _payload(self, i):
        return {'row': i, 'item_id': int(self.rows[i]['item_id']),
                'release_id': self.release_id, 'content_sha256': self.content_sha256,
                'chunk': self.rows[i]}

    def _provision(self):
        path = '/collections/' + self.collection
        pending = {'state': 'pending', 'sha256': self.content_sha256}
        exists = self._request('GET', path + '/exists')['exists']
        if exists:
            marker = self._collection_marker(path)
            if marker != pending:
                self._verify()
                return  # Serving and legacy collections are always read-only.
            missing = []
            for ids in self._point_batches():
                present = self._read_verified_points(path, ids)
                missing.extend(i for i in ids if i not in present)
            if self._point_count(path) != len(self.rows) - len(missing):
                raise ValueError('Qdrant pending collection has unexpected points')
        else:
            self._request('PUT', path, json={
                'vectors': {'size': self.dimension, 'distance': 'Cosine'},
                'metadata': {_PROVISION_MARKER: pending},
            })
            missing = range(len(self.rows))
        for start in range(0, len(missing), 64):
            points = [{'id': i, 'vector': self.vectors[i].tolist(), 'payload': self._payload(i)}
                      for i in missing[start:start + 64]]
            self._request('PUT', path + '/points', params={'wait': 'true'},
                          json={'points': points, 'update_mode': 'insert_only'})
        self._request('PUT', path + '/index', params={'wait': 'true'},
                      json={'field_name': 'item_id', 'field_schema': 'integer'})
        self._verify(allow_pending=True)
        published = self._request('PATCH', path, json={'metadata': {
            _PROVISION_MARKER: {'state': 'ready', 'sha256': self.content_sha256},
        }})
        if published is not True:
            raise RetrievalUnavailable('Qdrant publication was not acknowledged')

    def _collection_marker(self, path):
        info = self._request('GET', path)
        config = info['config']['params']['vectors']
        if config.get('size') != self.dimension or config.get('distance') != 'Cosine':
            raise ValueError('Qdrant vector configuration mismatch')
        return (info['config'].get('metadata') or {}).get(_PROVISION_MARKER)

    def _point_count(self, path):
        return self._request('POST', path + '/points/count', json={'exact': True})['count']

    def _verify_config_count(self, *, allow_pending=False):
        path = '/collections/' + self.collection
        marker = self._collection_marker(path)
        valid_states = {'ready', 'pending'} if allow_pending else {'ready'}
        if marker is not None and (not isinstance(marker, dict)
                                   or marker.get('sha256') != self.content_sha256
                                   or marker.get('state') not in valid_states):
            raise ValueError('Qdrant release incomplete or publication marker invalid')
        if self._point_count(path) != len(self.rows):
            raise ValueError('Qdrant release count mismatch')

    def _point_batches(self):
        for start in range(0, len(self.rows), 64):
            yield list(range(start, min(start + 64, len(self.rows))))

    def _read_verified_points(self, path, ids):
        points = self._request('POST', path + '/points',
                               json={'ids': ids, 'with_payload': True, 'with_vector': True})
        by_id = {point['id']: point for point in points}
        if len(by_id) != len(points) or not set(by_id).issubset(ids):
            raise ValueError('Qdrant release IDs mismatch')
        for i, point in by_id.items():
            vector = np.asarray(point['vector'])
            if (point['payload'] != self._payload(i) or vector.shape != (self.dimension,)
                    or not np.allclose(vector, self.vectors[i], atol=2e-6, rtol=2e-6)):
                raise ValueError('Qdrant release content mismatch')
        return by_id

    def _verify(self, *, allow_pending=False):
        self._verify_config_count(allow_pending=allow_pending)
        path = '/collections/' + self.collection
        for ids in self._point_batches():
            if len(self._read_verified_points(path, ids)) != len(ids):
                raise ValueError('Qdrant release IDs mismatch')

    def _dense(self, vector, allowed, candidate_k, unique_items, min_relevance):
        conditions = [{'key': 'content_sha256', 'match': {'value': self.content_sha256}}]
        if allowed is not None:
            conditions.append({'key': 'item_id', 'match': {'any': sorted(allowed)}})
        body = {'query': vector.tolist(), 'filter': {'must': conditions}, 'limit': candidate_k,
                'with_payload': True, 'with_vector': False,
                'params': {'exact': True}, 'score_threshold': float(min_relevance) - 1e-6}
        path = '/collections/' + self.collection + '/points/query'
        if unique_items:
            body.update(group_by='item_id', group_size=1)
            result = self._request('POST', path + '/groups', json=body)
            hits = [group['hits'][0] for group in result['groups']]
        else:
            hits = self._request('POST', path, json=body)['points']
        ranked = []
        for hit in hits:
            i = int(hit['id'])
            if i < 0 or i >= len(self.rows) or hit.get('payload') != self._payload(i):
                raise ValueError('Qdrant search release mismatch')
            if allowed is not None and int(self._item_ids[i]) not in allowed:
                raise ValueError('Qdrant search filter mismatch')
            ranked.append(i)
        return ranked

    def _sparse(self, query, allowed, candidate_k, unique_items, vector, floor):
        lexical = self.bm25.score_query(query)
        candidates = [i for i, score in enumerate(lexical) if score > 0
                      and (allowed is None or int(self._item_ids[i]) in allowed)
                      and float(self.vectors[i] @ vector) + 1e-6 >= floor]
        candidates.sort(key=lambda i: (-lexical[i], i))
        if unique_items:
            seen = set()
            candidates = [i for i in candidates if not (int(self._item_ids[i]) in seen
                          or seen.add(int(self._item_ids[i])))]
        return candidates[:candidate_k]

    def search(self, query, vector, *, top_k=8, candidate_k=32, reranker=None,
               allowed_item_ids=None, min_relevance=-1., unique_items=False):
        if not 1 <= top_k <= 256 or not 1 <= candidate_k <= 256 or not -1 <= min_relevance <= 1:
            raise ValueError('Invalid retrieval limits')
        candidate_k = max(candidate_k, top_k)
        vector = np.asarray(vector, dtype=np.float32).reshape(-1)
        if len(vector) != self.dimension or not np.isfinite(vector).all() or not np.linalg.norm(vector):
            raise ValueError('Invalid query vector')
        vector = vector / np.linalg.norm(vector)
        allowed = None if allowed_item_ids is None else {int(i) for i in allowed_item_ids}
        if allowed == set():
            return []
        deadline = monotonic() + self._timeout
        if not _ADMISSION.acquire(timeout=self._timeout):
            raise RetrievalUnavailable('Qdrant retrieval capacity exhausted')
        token = _DEADLINE.set(deadline)
        try:
            sparse_future = _WORKERS.submit(self._sparse, query, allowed, candidate_k,
                                            unique_items, vector, min_relevance)
            try:
                dense = self._dense(vector, allowed, candidate_k, unique_items, min_relevance)
            finally:
                try:
                    sparse = sparse_future.result(timeout=max(0., deadline - monotonic()))
                except TimeoutError as exc:
                    sparse_future.cancel()
                    raise RetrievalUnavailable('Qdrant sparse deadline exceeded') from exc
        finally:
            _DEADLINE.reset(token)
            # Retain admission while any timed-out lexical task still runs.
            if 'sparse_future' in locals() and not sparse_future.done():
                sparse_future.add_done_callback(lambda _: _ADMISSION.release())
            else:
                _ADMISSION.release()
        fused, representatives = {}, {}
        for ranking in (dense, sparse):
            for rank, i in enumerate(ranking, 1):
                key = int(self._item_ids[i]) if unique_items else i
                fused[key] = fused.get(key, 0.) + 1 / (60 + rank)
                representatives[key] = min(representatives.get(key, (rank, i)), (rank, i))
        row_scores = {representatives[key][1]: score for key, score in fused.items()}
        ranked = sorted(row_scores, key=lambda i: (-row_scores[i], i))[:candidate_k]
        if reranker is not None and ranked:
            try:
                predictions = reranker.predict([[query, ranking_text(self.rows[i])] for i in ranked],
                                                convert_to_numpy=True, show_progress_bar=False)
            except (RuntimeError, TimeoutError):
                logging.getLogger(__name__).warning('Cross-encoder unavailable; using fused ranking')
            else:
                predictions = np.asarray(predictions).reshape(-1)
                if len(predictions) != len(ranked) or not np.isfinite(predictions).all():
                    raise ValueError('Invalid cross-encoder scores')
                ranked = [i for i, _ in sorted(zip(ranked, predictions), key=lambda pair: -float(pair[1]))]
        return [chunk_hit(self.rows[i], row_scores[i], np.clip(self.vectors[i] @ vector, -1., 1.))
                for i in ranked[:top_k]]

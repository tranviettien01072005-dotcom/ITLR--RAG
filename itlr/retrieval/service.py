"""Shared chunk retrieval contract for search, chat and relevance gating."""
from heapq import nlargest

import numpy as np

from itlr.core.embeddings import encode_query

DEFAULT_SEARCH_MIN_PCT = 84


def catalog_heading(row):
    return ". ".join(str(row.get(field) or "").strip() for field in
                     ("title", "topics", "platform", "category") if row.get(field))


class RetrievalService:
    def __init__(self, index, items, encoder, query_prefix='', reranker=None, catalog_vectors=None):
        self.index = index
        self.encoder = encoder
        self.query_prefix = query_prefix
        self.reranker = reranker
        self.items = {int(r['item_id']): r for r in items.to_dict('records')}

        self.catalog_vectors = catalog_vectors
        self.catalog_ids = tuple(self.items)
        if catalog_vectors is not None and (
            catalog_vectors.shape != (len(self.catalog_ids), self.index.dimension)
            or not np.isfinite(catalog_vectors).all()
            or not np.allclose(np.linalg.norm(catalog_vectors, axis=1), 1., atol=1e-4)
        ):
            raise ValueError("Invalid catalog heading embeddings")

    def vector(self, query):
        return encode_query(self.encoder, query, {'query_prefix':self.query_prefix})

    def relevance(self, query, vector=None):
        if not query.strip():
            return 0.
        hits = self.index.search('', vector if vector is not None else self.vector(query),
                                 top_k=1, candidate_k=1)
        return hits[0]['dense_score'] if hits else 0.

    def search(self, query, *, top_k=8, candidate_k=32, item_type=None, min_relevance=0.,
               use_reranker=True, unique_items=False, vector=None, include_catalog=False):
        if not query.strip():
            return []
        allowed = {iid for iid, row in self.items.items() if row['type'] == item_type} if item_type else None
        vector = self.vector(query) if vector is None else vector
        hits = self.index.search(query, vector,
                                 top_k=top_k, candidate_k=candidate_k, allowed_item_ids=allowed,
                                 min_relevance=min_relevance, unique_items=unique_items,
                                 reranker=self.reranker if use_reranker else None)
        if include_catalog and self.catalog_vectors is not None and len(hits) < top_k:
            # A course heading is discovery metadata. Only document chunks may be
            # used as evidence for a generated answer.
            remaining = (self.items.keys() if allowed is None else allowed) - {hit["item_id"] for hit in hits}
            direction = np.asarray(vector, dtype=np.float32).ravel()
            cosine = np.clip(self.catalog_vectors @ (direction / np.linalg.norm(direction)), -1., 1.)
            eligible = (i for i in np.flatnonzero(cosine >= min_relevance)
                        if self.catalog_ids[i] in remaining)
            for pos in nlargest(top_k - len(hits), eligible, key=cosine.__getitem__):
                item_id = self.catalog_ids[pos]
                hits.append(dict(item_id=item_id, chunk_id=None, dense_score=float(cosine[pos]),
                                 excerpt=catalog_heading(self.items[item_id]), evidence_kind="catalog_metadata"))
        return [{**h,'item':self.items[int(h['item_id'])]} for h in hits]

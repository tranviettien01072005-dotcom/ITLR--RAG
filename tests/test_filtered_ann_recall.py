"""Regression: item_type filter must not hide a valid match outside the ANN top-N."""

import numpy as np
import pandas as pd

from itlr.core import recommender as rec


class _Model:
    def encode(self, texts, **_kwargs):
        return np.array([[1.0, 0.0]], dtype="float32")


def _items():
    return pd.DataFrame([
        {"item_id": 1, "title": "Khoá học ANN", "type": "Khóa học", "category": "CNTT",
         "description": "top ANN hit", "topics": "python", "instructor": "a",
         "platform": "p", "link": "https://example.org/1"},
        {"item_id": 2, "title": "Tài liệu đúng", "type": "Tài liệu", "category": "CNTT",
         "description": "valid filtered match", "topics": "python", "instructor": "a",
         "platform": "p", "link": "https://example.org/2"},
        {"item_id": 3, "title": "Tài liệu khác", "type": "Tài liệu", "category": "CNTT",
         "description": "second filtered match", "topics": "python", "instructor": "a",
         "platform": "p", "link": "https://example.org/3"},
    ])


def test_filtered_search_falls_back_to_exact_scores(monkeypatch):
    embeddings = np.array([[1.0, 0.0], [0.9, 0.1], [0.8, 0.2]], dtype="float32")

    calls = []

    def fake_ann(_ann, _query, top_n):
        calls.append(top_n)
        return np.array([0]), np.array([0.99])  # wrong-type item only

    monkeypatch.setattr("itlr.core.ann.ann_search", fake_ann)
    hits = rec.search_by_embedding(
        "python", _items(), _Model(), embeddings, item_type="Tài liệu", ann=object(),
    )
    ids = [hit["item_id"] for hit in hits]
    assert calls == [], "filtered search must use exact scores, not ANN top-N"
    assert ids == [2, 3], ids

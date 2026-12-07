"""Item-level evaluation still supports the document type filter."""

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


def test_filtered_item_scores_keep_the_best_matching_documents():
    embeddings = np.array([[1.0, 0.0], [0.9, 0.1], [0.8, 0.2]], dtype="float32")

    hits = rec.search_by_embedding(
        "python", _items(), _Model(), embeddings, item_type="Tài liệu",
    )
    ids = [hit["item_id"] for hit in hits]
    assert ids == [2, 3], ids

import pytest

from eval.compare_retrieval import verify_corpus


def test_benchmark_rejects_reused_ids_with_changed_content():
    expected = [{"item_id": 2, "title": "New title", "full_text": "Original source"}]
    for field in ("full_text", "title"):
        changed = [{**expected[0], field: "Changed after indexing"}]
        with pytest.raises(ValueError, match="differ"):
            verify_corpus(expected, changed)
    verify_corpus(expected, expected)


def test_sequential_ceiling_counts_items_from_all_encoded_queries():
    import numpy as np
    from types import SimpleNamespace
    from eval.compare_retrieval import eligibility

    service = SimpleNamespace(index=SimpleNamespace(vectors=np.eye(2), rows=[{"item_id": 1}, {"item_id": 2}]),
                              catalog_ids=(1, 2), catalog_vectors=np.eye(2))
    judgments = [{"item_id": i, "quote": "passage"} for i in (1, 2)]
    assert eligibility(service, np.eye(2), judgments, [])["ceiling_recall"] == 1.0


def test_sequence_benchmark_pairs_within_split_and_language_only():
    import json
    from eval.compare_retrieval import ROOT, sequence_cases

    cases = [json.loads(line) for line in (ROOT / 'eval/engineering_queries.jsonl').read_text().splitlines()]
    dev = sequence_cases(cases, 'dev')
    held = sequence_cases(cases, 'holdout')
    for pairs, split in ((dev, "dev"), (held, "holdout")):
        assert len(pairs) == 9
        assert all(row["split"] == split for row in pairs)
        assert sorted(len(row["judgments"]) for row in pairs) == [0] * 3 + [2] * 6
    assert {j["item_id"] for c in dev for j in c["judgments"]}.isdisjoint(
        j["item_id"] for c in held for j in c["judgments"])

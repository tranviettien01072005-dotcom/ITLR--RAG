import os
import pickle
import subprocess
import sys

from itlr.retrieval.bm25 import BM25Index


def test_bm25_artifact_uses_stable_term_order_across_build_processes():
    script = """
import hashlib, pickle
from itlr.retrieval.bm25 import BM25Index
index = BM25Index().fit(["git clone repository clone", "python typing annotations"])
print(hashlib.sha256(pickle.dumps(index)).hexdigest())
"""
    hashes = [subprocess.check_output(
        [sys.executable, "-c", script], env={**os.environ, "PYTHONHASHSEED": seed}
    ) for seed in ("1", "2")]
    assert hashes[0] == hashes[1]


def test_vietnamese_function_words_do_not_match_documents():
    index = BM25Index().fit(["các của những Python", "PostgreSQL transaction"])
    assert index.score_query("các của những") == [0., 0.]
    assert index.score_query("các Python")[0] > 0
    assert index.score_query("các Python")[1] == 0


def test_query_filter_keeps_content_and_legacy_pickle_usable():
    index = BM25Index().fit(["cổ tích", "Python transaction"])
    del index.postings
    restored = pickle.loads(pickle.dumps(index))
    assert restored.score_query("cổ tích")[0] > 0
    assert restored.score_query("Python transaction")[1] > 0
    assert restored.score_query("của")== [0., 0.]

import numpy as np
import pytest


def test_chunk_dense_retrieves_tail_without_item_mean(chunk_index):
    rows = [dict(item_id=1, chunk_idx=0, chunk_text='unrelated intro'),
            dict(item_id=1, chunk_idx=1, chunk_text='database transaction rollback'),
            dict(item_id=2, chunk_idx=0, chunk_text='database overview')]
    index = chunk_index(rows, np.array([[1, 0], [0, 1], [.8, .6]], dtype='float32'))
    hits = index.search('transaction rollback', np.array([0, 1], dtype='float32'), top_k=2)
    assert hits[0]['chunk_id'] == '1:1'
    assert hits[0]['excerpt'] == rows[1]['chunk_text']
    assert len(index.rows) == 3


def test_chunk_cross_encoder_receives_passages_and_reorders(chunk_index):
    class Cross:
        def predict(self, pairs, **kwargs):
            assert all(len(p) == 2 for p in pairs)
            return np.array([0., 10.])
    rows = [dict(item_id=i, chunk_idx=0, chunk_text=t) for i,t in
            [(1,'docker networking'), (2,'docker volumes')]]
    index = chunk_index(rows, np.eye(2, dtype='float32'))
    hits = index.search('docker networking', np.array([1., 0.], dtype='float32'), reranker=Cross())
    assert hits[0]['item_id'] == 2


def test_chunk_invalid_vectors_fail_closed(chunk_index):
    with pytest.raises(ValueError):
        chunk_index([dict(item_id=1, chunk_idx=0, chunk_text='x')], np.zeros((2, 2)))


def test_citation_rejects_chunk_not_in_selected_evidence():
    from itlr.chatbot.citations import validate_citations
    sources = [dict(item_id=1, chunk_id='1:2', evidence_kind='source_text')]
    assert validate_citations('[item_id:1] [chunk_id:1:99]', sources)['status'] == 'invalid'
    assert validate_citations('[item_id:1] [chunk_id:1:2]', sources)['status'] == 'valid'


def test_chunk_top_k_larger_than_default_candidate_pool(chunk_index):
    rows = [dict(item_id=i, chunk_idx=0, chunk_text='docker') for i in range(40)]
    index = chunk_index(rows, np.tile([1., 0.], (40, 1)))
    assert len(index.search('docker', [1., 0.], top_k=40)) == 40


def test_item_search_diversifies_before_candidate_truncation(chunk_index):
    rows = [dict(item_id=1, chunk_idx=i, chunk_text='docker') for i in range(40)]
    rows.append(dict(item_id=2, chunk_idx=0, chunk_text='docker volumes'))
    index = chunk_index(rows, np.array([[1., 0.]] * 40 + [[.8, .6]]))
    hits = index.search('docker', [1., 0.], top_k=2, unique_items=True)
    assert [h['item_id'] for h in hits] == [1, 2]
    assert len(index.search('docker', [1., 0.], top_k=2)) == 2


def test_cosine_threshold_is_inclusive_at_one_after_normalization(chunk_index):
    rows = [dict(item_id=1, chunk_idx=0, chunk_text='docker')]
    index = chunk_index(rows, [[1., 2., 3.]])
    hits = index.search('docker', [1., 2., 3.], min_relevance=1.)
    assert len(hits) == 1
    assert hits[0]['dense_score'] <= 1.


def test_min_relevance_gates_sparse_candidates_before_fusion(chunk_index):
    """Hợp đồng hiện hành: ngưỡng dense (min_relevance) áp cho CẢ candidate BM25 TRƯỚC
    fusion ⇒ mọi kết quả trả về đều có dense_score >= min_relevance. Chunk khớp BM25
    tốt nhưng dense dưới ngưỡng KHÔNG được trả về.

    Đây là lựa chọn design có chủ đích (ngưỡng floor chặt trên kết quả cuối), không phải
    bug. Muốn tách candidate generation dense/sparse độc lập (thêm ứng viên lexical
    xuyên ngưỡng) phải: thay đổi test này một cách có chủ ý, chạy lại eval Recall@5
    trên frozen benchmark, và ghi ADR."""
    rows = [dict(item_id=1, chunk_idx=0, chunk_text='terraform state locking guide'),
            dict(item_id=2, chunk_idx=0, chunk_text='container orchestration overview')]
    index = chunk_index(rows, np.array([[0., 1.], [1., 0.]], dtype='float32'))
    query_vec = np.array([1., 0.], dtype='float32')
    # BM25 khớp item 1 (3 token), dense item 1 = 0.0 dưới ngưỡng 0.5 → bị loại.
    hits = index.search('terraform state locking', query_vec, top_k=2, min_relevance=0.5)
    assert [h['item_id'] for h in hits] == [2]
    assert all(h['dense_score'] >= 0.5 for h in hits)
    # Không ngưỡng: RRF trả cả hai, item 1 đứng đầu nhờ sparse top-1.
    hits = index.search('terraform state locking', query_vec, top_k=2)
    assert {h['item_id'] for h in hits} == {1, 2}


def test_small_candidate_pool_avoids_full_sorted_search_with_ties(chunk_index, monkeypatch):
    rows = [dict(item_id=i // 2, chunk_idx=i % 2, chunk_text="fixture") for i in range(100)]
    index = chunk_index(rows, np.tile([1., 0.], (len(rows), 1)))
    original = index._request

    def bounded_search(method, path, **kwargs):
        if path.endswith('/query/groups'):
            assert kwargs["json"]["limit"] == 2
        return original(method, path, **kwargs)

    monkeypatch.setattr(index, "_request", bounded_search)
    hits = index.search("fixture", [1., 0.], top_k=2, candidate_k=2,
                        allowed_item_ids={3, 5, 9}, unique_items=True)
    assert [hit["chunk_id"] for hit in hits] == ["3:0", "5:0"]


def test_item_fusion_combines_agreement_across_passages_only_for_item_search(chunk_index):
    rows = [dict(item_id=20, chunk_idx=0, chunk_text='general introduction'),
            dict(item_id=10, chunk_idx=0, chunk_text='related concept'),
            dict(item_id=10, chunk_idx=1, chunk_text='postgres rollback')]
    index = chunk_index(rows, [[1, 0], [.8, .6], [.6, .8]])
    options = dict(top_k=1, candidate_k=2)
    item = index.search('rollback', [1, 0], unique_items=True, **options)[0]
    assert item['item_id'] == 10
    assert item['score'] == pytest.approx(1 / 62 + 1 / 61)
    assert item['chunk_id'] == '10:1'
    passage = index.search('rollback', [1, 0], **options)[0]
    assert passage['chunk_id'] == '20:0'
    assert passage['score'] == pytest.approx(1 / 61)


def test_item_search_keeps_fused_order_if_optional_reranker_is_unavailable(chunk_index):

    class Unavailable:
        def predict(self, pairs, **kwargs):
            raise RuntimeError('unavailable')

    rows = [dict(item_id=i, chunk_idx=0, chunk_text=text)
            for i, text in [(1, 'docker volumes'), (2, 'docker network')]]
    index = chunk_index(rows, np.eye(2, dtype='float32'))
    expected = index.search('docker volumes', [1., 0.], unique_items=True)
    assert index.search('docker volumes', [1., 0.], unique_items=True,
                        reranker=Unavailable()) == expected

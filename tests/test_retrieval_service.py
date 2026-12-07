import numpy as np
import pandas as pd
import pytest


def fixture_service(chunk_index):
    from itlr.retrieval.service import RetrievalService
    rows=[dict(item_id=1,chunk_idx=0,chunk_text='docker networks'),
          dict(item_id=2,chunk_idx=0,chunk_text='python lists')]
    items=pd.DataFrame([dict(item_id=1,type='article'),dict(item_id=2,type='video')])
    class Encoder:
        def encode(self,texts,**kwargs): return np.array([[1.,0.] for _ in texts],dtype='float32')
    return RetrievalService(chunk_index(rows,np.eye(2,dtype='float32')),items,Encoder(),'query: ')


def test_shared_service_filters_before_candidate_selection(chunk_index):
    service=fixture_service(chunk_index)
    hits=service.search('python',item_type='video',min_relevance=0,top_k=1)
    assert hits[0]['item_id']==2


def test_gate_uses_chunk_cosine_not_rrf_score(chunk_index):
    service=fixture_service(chunk_index)
    assert service.relevance('docker') == 1.
    assert service.search('docker',min_relevance=.9)[0]['chunk_id']=='1:0'


def test_empty_and_zero_query_have_no_results(chunk_index):
    assert fixture_service(chunk_index).search('   ')==[]


def test_search_default_uses_calibrated_floor_and_keeps_explicit_override(chunk_index, monkeypatch):
    from itlr.api.server import SearchReq
    from itlr.engine import RecommenderEngine
    from itlr.chatbot import query_understanding, knowledge_base

    service = fixture_service(chunk_index)
    service.index = chunk_index([dict(item_id=1, chunk_idx=0, chunk_text='docker')],
                               [[.86, (1 - .86**2)**.5]])
    service.items[1].update(title='Docker', category='DevOps', topics='docker',
                            description='Docker', instructor='', platform='Docs',
                            link='https://example.org')
    monkeypatch.setattr(query_understanding, 'understand_query', lambda *a: dict(
        corrected='docker', expansions=[], display='docker', corrections=[]))
    monkeypatch.setattr(knowledge_base, 'safe_concept_match', lambda *a: None)
    engine = RecommenderEngine(None, None, {'retrieval': service}, None, None)
    assert SearchReq(query='docker').min_pct == 84
    assert engine.search('docker')['results']
    assert engine.search('docker', min_pct=90)['results'] == []


def test_glossary_expansion_preserves_specific_question_intent(monkeypatch):
    from types import SimpleNamespace
    from itlr.engine import RecommenderEngine
    from itlr.chatbot import query_understanding, knowledge_base

    seen = []

    def search(query, **kwargs):
        seen.append(query)
        return []

    monkeypatch.setattr(query_understanding, 'understand_query', lambda q, *a: dict(
        corrected=q, expansions=[], display=q, corrections=[]))
    monkeypatch.setattr(knowledge_base, 'safe_concept_match', lambda *a: 'token')
    monkeypatch.setitem(knowledge_base.CONCEPTS, 'token', dict(
        name='Token', aliases=['token'], topics=['authentication', 'security']))
    engine = RecommenderEngine(None, None, {'retrieval': SimpleNamespace(search=search)}, None, None)
    question = 'What is the secret session token for my logged-in user?'
    engine.search(question)
    assert seen[-1] == question
    engine.search('TOKEN')
    assert 'authentication' in seen[-1]


@pytest.mark.parametrize('changed', [False, True])
def test_dense_search_keeps_raw_text_unless_a_correction_is_needed(monkeypatch, changed):
    from types import SimpleNamespace
    from itlr.engine import RecommenderEngine
    from itlr.chatbot import query_understanding, knowledge_base

    question = 'Which Python function handles this case?'
    normalized = 'which python function handles this case'
    seen = []
    monkeypatch.setattr(query_understanding, 'understand_query', lambda *a: dict(
        corrected=normalized, expansions=[], display=normalized,
        corrections=[('fixture', 'corrected')] if changed else []))
    monkeypatch.setattr(knowledge_base, 'safe_concept_match', lambda *a: None)

    def search(query, **kwargs):
        seen.append(query)
        return []

    engine = RecommenderEngine(None, None, {'retrieval': SimpleNamespace(search=search)}, None, None)
    engine.search(question)
    assert seen == [normalized if changed else question]


def test_legacy_bm25_pickle_global_still_resolves():
    import pickle
    from itlr.retrieval.bm25 import BM25Index
    assert pickle.loads(b'citlr.core.bm25\nBM25Index\n.') is BM25Index


def test_engine_search_returns_distinct_items_when_one_has_many_chunks(chunk_index, monkeypatch):
    from itlr.retrieval.service import RetrievalService
    from itlr.engine import RecommenderEngine
    from itlr.chatbot import query_understanding, knowledge_base
    from types import SimpleNamespace

    service = fixture_service(chunk_index)
    rows = [dict(item_id=1, chunk_idx=i, chunk_text='docker') for i in range(40)]
    rows.append(dict(item_id=2, chunk_idx=0, chunk_text='docker volumes'))
    items = pd.DataFrame([
        dict(item_id=i, title='Docker', type='article', category='DevOps',
             description='Docker documentation', topics='docker', instructor='',
             platform='Docs', link='https://example.org') for i in (1, 2)])
    service = RetrievalService(chunk_index(rows, [[1., 0.]] * 40 + [[.8, .6]]),
                               items, service.encoder)
    monkeypatch.setattr(query_understanding, 'understand_query', lambda *a: dict(
        corrected='docker', expansions=[], display='docker', corrections=[]))
    monkeypatch.setattr(knowledge_base, 'safe_concept_match', lambda *a: None)
    engine = RecommenderEngine(items, None, {'retrieval': service}, None, None)
    assert {r['item_id'] for r in engine.search('docker', min_pct=0)['results']} == {1, 2}
    from itlr.chatbot.chatbot import EducationalChatbot
    bot = SimpleNamespace(search_index={'retrieval': service})
    assert {r['item_id'] for r in EducationalChatbot._quick_resources(bot, 'docker', k=2)} == {1, 2}


def test_product_discovery_uses_catalog_metadata_without_treating_it_as_chunk_evidence(chunk_index):
    from itlr.retrieval.service import RetrievalService

    items = pd.DataFrame([dict(item_id=i, type=t, title='Course', topics='math',
                               platform='Docs', category='STEM') for i,t in
                          [(1, 'article'), (2, 'article'), (3, 'video'), (4, 'article')]])
    rows = [dict(item_id=i, chunk_idx=0, chunk_text='Chapter') for i in range(1, 5)]
    index = chunk_index(rows, [[1.,0.], [0.,1.], [0.,1.], [0.,1.]])
    catalog = np.asarray([[1.,0.], [.9,np.sqrt(.19)], [1.,0.], [0.,1.]], dtype='float32')
    service = RetrievalService(index, items, fixture_service(chunk_index).encoder, catalog_vectors=catalog)
    options = dict(min_relevance=.84, item_type='article', unique_items=True)
    assert [r['item_id'] for r in service.search('math', **options)] == [1]
    hits = service.search('math', include_catalog=True, **options)
    assert [r['item_id'] for r in hits] == [1, 2]
    assert hits[1]['chunk_id'] is None and hits[1]['evidence_kind'] == 'catalog_metadata'
    assert hits[1]['dense_score'] == pytest.approx(.9)


def test_catalog_heading_uses_cosine_for_scaled_query_vector(chunk_index):
    service = fixture_service(chunk_index)
    service.catalog_vectors = np.array([[0., 1.], [.6, .8]], dtype=np.float32)
    hits = service.search('docker', vector=np.array([10., 0.]), include_catalog=True,
                          min_relevance=.84, unique_items=True)
    assert [hit['item_id'] for hit in hits] == [1]


@pytest.mark.parametrize("cited_id,mode", [(1, "llm"), (2, "template")])
def test_coach_cites_source_chunk_but_not_catalog_result(chunk_index, monkeypatch, cited_id, mode):
    import asyncio
    from itlr.agent import coach
    from itlr.agent.contracts import CoachRequest, PlanRequest
    from itlr.agent.plan import build_plan
    from itlr.agent.tools import search_resources
    from itlr.chatbot.llm_client import LLMResult
    from itlr.engine import RecommenderEngine
    from itlr.retrieval.service import RetrievalService

    items = pd.DataFrame([dict(item_id=i, type="article", title="Documentation", topics="math",
                               platform="Docs", category="STEM", instructor="", description="Listing",
                               link="https://example.org/docs", origin="crawl:example") for i in (1, 2)])
    rows = [dict(item_id=i, chunk_idx=0, chunk_text="Chapter") for i in (1, 2)]
    index = chunk_index(rows, np.eye(2, dtype="float32"))
    service = RetrievalService(index, items, fixture_service(chunk_index).encoder,
                               catalog_vectors=np.array([[1., 0.], [1., 0.]], dtype="float32"))
    engine = RecommenderEngine(items, None, {"retrieval": service}, None, None)
    refs, status = search_resources(engine, {1: "math notes"})
    assert status == "ok" and [ref.item_id for ref in refs[1]] == [1, 2]
    plan = PlanRequest(goal="Build an expense API", level="beginner", quiz_score=1,
                       self_rating=1, weekly_minutes=300)
    task = build_plan(plan, refs).milestones[0].tasks[0]
    req = CoachRequest(goal=plan.goal, level=plan.level, task=task, message="Help with math notes")

    async def complete(*args, **kwargs):
        return LLMResult(text=f"Read the chapter [item_id:{cited_id}].", provider="fixture", model="fixture")

    monkeypatch.setattr(coach.llm_client, "achat", complete)
    result = asyncio.run(coach.answer(req, refs[1]))
    assert result.mode == mode
    assert [citation.item_id for citation in result.citations] == ([1] if cited_id == 1 else [])


def test_unfiltered_discovery_omits_redundant_catalog_ids(chunk_index, monkeypatch):
    from unittest.mock import Mock
    service = fixture_service(chunk_index)
    search = Mock(wraps=service.index.search)
    monkeypatch.setattr(service.index, 'search', search)
    assert service.search('python')
    assert search.call_args.kwargs['allowed_item_ids'] is None
    service.search('python', item_type='video')
    assert search.call_args.kwargs['allowed_item_ids'] == {2}


def test_discovery_embedding_includes_bounded_description_but_heading_stays_metadata():
    from itlr.pipelines.build_embeddings_v2 import catalog_embedding_text
    from itlr.retrieval.service import catalog_heading

    row = {"title": "HTTP", "topics": "network", "description": " Not Modified " + "x" * 400}
    assert catalog_heading(row) == "HTTP. network"
    assert catalog_embedding_text(row) == "HTTP. network\n" + row["description"].strip()[:320]
    assert catalog_embedding_text({"title": "HTTP"}) == "HTTP"


def test_sequential_discovery_preserves_full_hit_and_recovers_both_tasks(chunk_index):
    from itlr.engine import RecommenderEngine

    service = fixture_service(chunk_index)
    # Orthogonal item vectors stand for two distinct tasks. Full query points
    # to the first one. Keep real Qdrant adapter, floor, ranking and ID mapping.
    first, second = "configure docker networks", "inspect python lists"
    for item in service.items.values():
        item.update(title="Title", category="", description="", topics="",
                    instructor="", platform="", link="")
    def encode(texts, **kwargs):
        return np.array([[0., 1.] if text == "query: " + second else [1., 0.]
                         for text in texts], dtype="float32")
    service.encoder.encode = encode
    engine = RecommenderEngine(None, None, {"retrieval": service}, None, None)
    query = f"{first}, then {second}"
    response = engine.search(query, min_pct=95)
    results = response["results"]
    assert [r["item_id"] for r in results] == [1, 2]
    assert [r["chunk_id"] for r in results] == ["1:0", "2:0"]
    assert response["corrected"] and response["note"]  # Search page displays the note under this flag.
    assert [r["item_id"] for r in engine.search(query, item_type="article")["results"]] == [1]


def test_sequential_search_keeps_completed_full_result_on_optional_backend_failure(monkeypatch):
    from itlr.engine import RecommenderEngine
    from itlr.retrieval.qdrant_index import RetrievalUnavailable

    engine = RecommenderEngine(None, None, {}, None, None)
    query = "configure the docker network, then inspect the python environment"
    full = {"results": [{"item_id": 1}], "note": "", "corrected": False, "display": query}
    def search(part, *_):
        if part == query:
            return full
        raise RetrievalUnavailable("query deadline")
    monkeypatch.setattr(engine, "_search_one", search)
    assert engine.search(query) == full

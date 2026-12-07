"""Synthetic regressions for bounded retrieval and literal evidence diversity."""
from types import SimpleNamespace

import pytest

from itlr.chatbot.chatbot import EducationalChatbot
from itlr.collect.chunk import chunk_text


def retrieve(monkeypatch, excerpts, top_k=2):
    calls = []
    item = dict(item_id=1, title='Docker', type='document', category='DevOps',
                topics='Docker', description='', instructor='', platform='', link='https://example.org')
    hits = [dict(item={**item, 'item_id': i + 1}, chunk_id=f'{i+1}:0',
                 excerpt=text, dense_score=.9, evidence_kind='source_text')
            for i, text in enumerate(excerpts)]
    def search(query, **kwargs):
        calls.append(kwargs)
        return hits[:kwargs['top_k']]
    bot = EducationalChatbot(None, {"categories": []},
                             search_index={'retrieval': SimpleNamespace(search=search)}, embed_model=object())
    return EducationalChatbot._semantic_retrieve(bot, 'Docker', top_k=top_k), calls


def test_chat_retrieves_wider_pool_before_exact_evidence_dedup(monkeypatch):
    monkeypatch.delenv('ITLR_CHAT_CANDIDATE_K', raising=False)
    hits, calls = retrieve(monkeypatch, ['same code', 'same code', 'different passage'])
    assert calls[0]['candidate_k'] == 32
    assert calls[0]['top_k'] == 32
    assert [hit['chunk_id'] for hit in hits] == ['1:0', '3:0']


@pytest.mark.parametrize('value', ['30', '40', '50'])
def test_chat_pool_is_configurable(monkeypatch, value):
    monkeypatch.setenv('ITLR_CHAT_CANDIDATE_K', value)
    _, calls = retrieve(monkeypatch, ['source'])
    assert calls[0]['candidate_k'] == int(value)


@pytest.mark.parametrize('value', ['0', '29', '51', '1000000', 'invalid'])
def test_invalid_pool_config_fails_closed(monkeypatch, value):
    monkeypatch.setenv('ITLR_CHAT_CANDIDATE_K', value)
    with pytest.raises(ValueError, match='ITLR_CHAT_CANDIDATE_K'):
        EducationalChatbot(None, {"categories": []}, search_index={'retrieval': object()})


def test_extractive_response_can_cite_the_fourth_passage_when_it_anchors_the_query():
    bot = EducationalChatbot(None, {"categories": []})
    sources = [{
        "item": {"item_id": idx, "title": "Gói phần mềm", "link": "https://example.org", "origin": "crawl:fixture"},
        "chunk_id": f"{idx}:0", "evidence_kind": "source_text",
        "excerpt": "Package reference for FastAPI." if idx == 4 else "General deployment note.",
    } for idx in range(1, 5)]
    answer = bot._extractive_final("answer", sources, [], query="How do I configure FastAPI?")
    assert answer["generation_mode"] == "extractive"
    assert "[chunk_id:4:0]" in answer["response"]
    assert answer["response"].count("[chunk_id:") == 3


def test_exact_dedup_does_not_merge_distinct_code_indentation(monkeypatch):
    monkeypatch.delenv('ITLR_CHAT_CANDIDATE_K', raising=False)
    hits, _ = retrieve(monkeypatch, ['if valid:\n    run()', 'if valid:\nrun()'])
    assert len(hits) == 2


@pytest.mark.parametrize('fence', ['```', '~~~'])
def test_small_complete_code_block_is_not_split_at_arbitrary_offset(fence):
    code = f'{fence}python\ndef chào():\n    if True:\n        return "Việt Nam"\n{fence}'
    text = 'A' * 144 + '\n' + code + '\n' + 'B' * 220
    parts = chunk_text(text, max_chars=180, overlap_chars=30)
    assert any(code in part for part in parts)
    assert all(part in text and len(part) <= 180 for part in parts)
    assert parts[0] + ''.join(part[30:] for part in parts[1:]) == text

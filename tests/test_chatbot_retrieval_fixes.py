"""Regression tests cho các lỗi tìm thấy khi audit retrieval + chatbot (Batch A).

1. Gate off-topic + truy hồi semantic encodes query MỘT lần (dùng lại vector),
   không phải 2–3 lần encode E5 (~100ms CPU mỗi lần).
2. `_quick_resources` giữ điểm cosine hiện hành, không nâng thành confidence.
3. `_quick_resources` giữ hợp đồng lọc: hụt filter trả RỖNG, không trả nguyên
   danh sách bỏ lọc (ngược hợp đồng require_overlap).
4. `_answer_time_estimate` in khoảng tháng đúng chiều thấp→cao.
5. `_answer_next_skill` phân biệt "chưa nêu kỹ năng" với "đồ thị đã cạn".
6. `_answer_admin_stat` từ khoá top không quá khớp "topic".
7. `_answer_interview` chịu được dữ liệu role có roadmap=[].
"""
from types import SimpleNamespace

import numpy as np
import pandas as pd
import pytest

import itlr.chatbot.knowledge_base as kb
from itlr.chatbot.chatbot import EducationalChatbot


class CountingEncoder:
    """Encoder giả: đếm số lần encode và trả vector cố định."""

    def __init__(self, vec=(1.0, 0.0)):
        self.calls = []
        self._vec = np.asarray(vec, dtype="float32")

    def encode(self, texts, **kwargs):
        self.calls.extend(list(texts))
        return np.tile(self._vec, (len(texts), 1))


def build_service(encoder, texts=("docker networks", "docker volumes", "python lists"),
                  vectors=((1.0, 0.0), (0.8, 0.6), (0.0, 1.0)),
                  platforms=("Docs", "Coursera", "Coursera"),
                  origin="crawl:example.org"):
    from itlr.retrieval.service import RetrievalService
    from test_qdrant_index import make_chunk_index
    rows = [dict(item_id=i + 1, chunk_idx=0, chunk_text=t) for i, t in enumerate(texts)]
    items = pd.DataFrame([
        dict(item_id=i + 1, type='Tài liệu', title=f'Item {i + 1}', category='DevOps',
             description=f'Về {t}', topics=t, instructor='', platform=platforms[i],
             link='https://example.org', level='Cơ bản', origin=origin)
        for i, t in enumerate(texts)
    ])
    vecs = np.asarray(vectors, dtype='float32')[:len(texts)]
    return RetrievalService(make_chunk_index(rows, vecs), items, encoder, 'query: ')


def chatbot_stub(service):
    return SimpleNamespace(embed_model=object(), search_index={'retrieval': service}, chat_candidate_k=32)


class BotHarness(EducationalChatbot):
    """Test harness: bỏ __init__ nặng, chỉ wire các thuộc tính handler cần."""

    def __init__(self, item_list=None, embed_model=None, search_index=None, categories=()):
        self.item_list = item_list
        self.embed_model = embed_model
        self.search_index = search_index
        self.query_prefix = ''
        self.ann = None
        self.reranker = None
        self.retrieval_model = None
        self.rag = SimpleNamespace(categories=list(categories))


def count_encodes(enc):
    return len(enc.calls)


# ---------------------------------------------------------------- single-encode

def test_service_encodes_once_when_vector_shared():
    enc = CountingEncoder()
    svc = build_service(enc)
    vec = svc.vector('docker')
    gate = svc.relevance('docker', vector=vec)
    hits = svc.search('docker', vector=vec)
    assert count_encodes(enc) == 1, f"encoded {enc.calls} times"
    assert gate == pytest.approx(1.0)
    assert hits


def test_chatbot_gate_then_retrieve_encodes_once():
    enc = CountingEncoder()
    svc = build_service(enc)
    bot = chatbot_stub(svc)
    vec = svc.vector('docker')
    EducationalChatbot._is_off_topic(bot, 'docker', vector=vec)
    EducationalChatbot._semantic_retrieve(bot, 'docker', vector=vec, top_k=2)
    assert count_encodes(enc) == 1, f"encoded {enc.calls} times"


def test_shared_vector_without_param_still_works():
    """Backward compatible: không truyền vector vẫn encode như cũ."""
    enc = CountingEncoder()
    svc = build_service(enc)
    assert svc.relevance('docker') == pytest.approx(1.0)
    assert svc.search('docker')[0]['chunk_id']
    assert len(enc.calls) == 2


def test_prepare_reuses_encoding_through_type_filter_fallback(monkeypatch):
    from itlr.chatbot import chatbot as module

    enc = CountingEncoder()
    svc = build_service(enc)
    bot = BotHarness(embed_model=enc, search_index={'retrieval': svc})
    bot.vocab = frozenset()
    bot.rag.detect_category = lambda query: None
    monkeypatch.setattr(module, 'understand_query', lambda *a: {
        'corrected': 'docker', 'display': 'docker', 'corrections': []})
    monkeypatch.setattr(module, 'route_intent', lambda *a: (None, {}))
    monkeypatch.setattr(module, '_route_multi', lambda *a: None)
    monkeypatch.setattr(module, '_llm_available', lambda: False)
    monkeypatch.setattr(module, 'intent_note', lambda *a: '')
    monkeypatch.setattr(module, 'concept_overview_block', lambda *a: '')
    # Requested type is absent: exercise gate + empty filtered retrieval + retry.
    monkeypatch.setattr(module, 'detect_item_type', lambda *a: 'Khóa học')
    kind, result = bot._prepare('docker')
    assert kind == 'final' and result['sources']
    assert len(enc.calls) == 1


# ---------------------------------------------------- _quick_resources contract

def test_quick_resources_preserves_cosine_scores():
    svc = build_service(CountingEncoder([0.8, 0.6]))
    bot = chatbot_stub(svc)
    items = EducationalChatbot._quick_resources(bot, 'docker networks', k=3)
    assert items, "expected retrieval hits"
    scores = [it['score'] for it in items]
    assert sorted(scores) == pytest.approx([60.0, 80.0, 100.0])


def test_quick_resources_returns_empty_when_filter_cannot_match():
    svc = build_service(CountingEncoder(), texts=("docker networks", "docker volumes"),
                        vectors=((1.0, 0.0), (0.9, 0.43589)), platforms=("Coursera", "Coursera"))
    bot = BotHarness(item_list=pd.DataFrame(), search_index={'retrieval': svc})
    out = EducationalChatbot._quick_resources(bot, 'docker networks', k=2, filters={'free': True})
    assert out == [], "filter hụt phải trả rỗng, không trả nguyên danh sách bỏ lọc"


def test_quick_resources_positive_filter_still_applies():
    svc = build_service(CountingEncoder(), texts=("docker networks", "docker volumes"),
                        vectors=((1.0, 0.0), (0.9, 0.43589)), platforms=("Docs", "Coursera"))
    bot = BotHarness(item_list=pd.DataFrame(), search_index={'retrieval': svc})
    out = EducationalChatbot._quick_resources(bot, 'docker networks', k=3,
                                              filters={'platform': 'coursera'})
    assert out and all('coursera' in it.get('platform', '').lower() for it in out)


# ------------------------------------------------------------------- handlers

def test_time_estimate_month_range_is_low_to_high():
    bot = SimpleNamespace()
    career = next(iter(kb.CAREERS))
    result = EducationalChatbot._answer_time_estimate(bot, {'career': career}, 'q', 'm', [])
    import re
    m = re.search(r"khoảng (\d+)[–—-](\d+) tháng", result['response'])
    assert m, "missing month range in weekly-line"
    assert int(m.group(1)) <= int(m.group(2)), result['response']


def test_next_skill_distinguishes_exhausted_graph(monkeypatch):
    svc = build_service(CountingEncoder())
    bot = BotHarness(search_index={'retrieval': svc})
    result = EducationalChatbot._answer_next_skill(bot, {'known': ['TypeScript']}, 'q', 'q', [])
    assert 'Bạn chưa nêu kỹ năng đã học' not in result['response'], result['response']


def test_next_skill_unstated_message_kept_when_nothing_known():
    svc = build_service(CountingEncoder())
    bot = BotHarness(search_index={'retrieval': svc})
    result = EducationalChatbot._answer_next_skill(bot, {'known': []}, 'q', 'q', [])
    assert 'Bạn chưa nêu kỹ năng đã học' in result['response'], result['response']


def test_admin_stat_top_word_not_overmatched():
    df = pd.DataFrame([
        dict(item_id=i + 1, type='Khóa học' if i % 3 else 'Tài liệu',
             category='Docker', level='Cơ bản')
        for i in range(9)
    ])
    bot = SimpleNamespace(item_list=df, rag=SimpleNamespace(categories=[]))
    result = EducationalChatbot._answer_admin_stat(bot, {'raw': 'thống kê về topic AI'},
                                                   'q', 'm', [])
    assert 'Top chuyên mục' not in result['response'], result['response']
    assert 'Thống kê' in result['response']


def test_admin_stat_top_word_still_matches():
    df = pd.DataFrame([
        dict(item_id=i + 1, type='Khóa học', category=f'Cat{i}', level='')
        for i in range(4)
    ])
    bot = SimpleNamespace(item_list=df, rag=SimpleNamespace(categories=[]))
    result = EducationalChatbot._answer_admin_stat(bot, {'raw': 'top chuyên mục'},
                                                   'q', 'm', [])
    assert 'Top chuyên mục' in result['response'], result['response']


def test_interview_tolerates_empty_roadmap(monkeypatch):
    monkeypatch.setattr(kb, 'ROLES', {
        'qa': {'name': 'QA', 'interview': ['Câu hỏi 1?'], 'roadmap': []},
    })
    bot = BotHarness(item_list=pd.DataFrame(
        [dict(item_id=1, type='Tài liệu', title='QA', category='QA', description='qa',
              topics='qa', instructor='', platform='Docs', link='https://e.org', level='')
        ]), search_index={'retrieval': build_service(CountingEncoder())})
    result = EducationalChatbot._answer_interview(bot, {'role': 'qa'}, 'q', 'm', [])
    assert result and 'Câu hỏi 1' in result['response']


def test_v3_retrieval_enriches_followup_with_history_once():
    seen = []

    class Svc:
        def search(self, query, **kwargs):
            seen.append((query, kwargs.get("vector")))
            return [{"item_id": 1, "dense_score": 0.9,
                     "item": {"item_id": 1, "title": "Docker", "type": "Tài liệu",
                              "category": "DevOps", "description": "container",
                              "topics": "docker", "instructor": "", "platform": "Docs",
                              "link": "https://example.org", "level": "Cơ bản"}}]

    bot = BotHarness(embed_model=object(), search_index={"retrieval": Svc()})
    history = [{"role": "user", "content": "Docker là gì?"},
               {"role": "assistant", "content": "Docker là nền tảng container."}]
    hits = bot._semantic_retrieve("nó dùng để làm gì?", top_k=2, history=history,
                                  vector=np.array([1.0, 0.0], dtype="float32"))
    assert hits and hits[0]["item"]["item_id"] == 1
    assert len(seen) == 1
    query, vector = seen[0]
    assert "Docker là gì?" in query and "nó dùng để làm gì?" in query
    assert vector is None  # stale pre-enrichment vector must not be reused


@pytest.mark.parametrize('history_topic', ['docker', 'sql'])
def test_explicit_topic_switch_keeps_gate_and_retrieval_query_identical(history_topic):
    class TopicEncoder(CountingEncoder):
        def encode(self, texts, **kwargs):
            self.calls.extend(texts)
            vectors = []
            for text in texts:
                values = np.asarray([text.lower().count(t) for t in ('docker', 'python', 'sql')],
                                    dtype='float32')
                vectors.append(values / np.linalg.norm(values))
            return np.asarray(vectors)

    enc = TopicEncoder()
    svc = build_service(enc, texts=('docker containers', 'python generators', 'sql joins'),
                        vectors=((1., 0., 0.), (0., 1., 0.), (0., 0., 1.)))
    bot = BotHarness(embed_model=enc, search_index={'retrieval': svc})
    bot.vocab = frozenset()
    kind, result = bot._prepare('Tìm tài liệu Python generators', [
        {'role': 'user', 'content': (history_topic + ' ') * 20}])
    assert kind == 'final' and result['sources'][0]['excerpt'] == 'python generators'
    assert len(enc.calls) == 1
    assert history_topic not in enc.calls[0].lower()


def test_followup_resolves_before_encoding_and_reuses_gate_vector(monkeypatch):
    from itlr.chatbot import chatbot as module

    enc = CountingEncoder()
    bot = BotHarness(embed_model=enc, search_index={'retrieval': build_service(enc)})
    bot.vocab = frozenset()
    monkeypatch.setattr(module, 'route_intent', lambda *_: (None, {}))
    kind, result = bot._prepare('cho ví dụ cụ thể', [
        {'role': 'user', 'content': 'Tìm tài liệu Docker network bridge'}])
    assert kind == 'final' and result['sources']
    assert len(enc.calls) == 1
    assert 'docker' in enc.calls[0].lower() and 'ví dụ' in enc.calls[0].lower()

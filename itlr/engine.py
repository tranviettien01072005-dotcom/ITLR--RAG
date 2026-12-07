"""Engine nạp artifacts & expose API thuần Python — ĐỘC LẬP framework (không Streamlit).

Đây là đường nạp artifacts DUY NHẤT cho mọi lớp trình bày (web API FastAPI, CLI, hay
code khác). Toàn bộ giao diện Streamlit cũ đã được gỡ bỏ — hệ thống chạy thuần FastAPI.

Toàn bộ logic lõi (truy hồi ngữ nghĩa, RAG, chatbot có cổng off-topic + khái niệm-trước,
Collaborative Filtering) được giữ nguyên — engine chỉ gói lại cho tiện gọi.
"""

import hashlib
import logging
import os
import pickle
import re
import threading
from pathlib import Path
from time import monotonic

from itlr import config
from itlr.catalog_identity import catalog_provenance, catalog_sha256
from itlr.core.recommender import recommend_for_user, row_to_dict
from itlr.retrieval.qdrant_index import RetrievalUnavailable
from itlr.retrieval.service import DEFAULT_SEARCH_MIN_PCT

LOG = logging.getLogger("itlr.engine")


class CFUnavailable(RuntimeError):
    """Collaborative Filtering chưa được build (cf_model.pkl không có) — CF là TUỲ CHỌN V2."""


class RecommenderEngine:
    """Gói gọn artifacts + 3 năng lực: tìm kiếm ngữ nghĩa · chatbot · gợi ý CF."""

    def __init__(self, items, model, search_index, cf_model, chatbot):
        self.items = items
        self.model = model
        self.search_index = search_index
        self.cf_model = cf_model   # None khi chưa build CF (tính năng tùy chọn)
        self.chatbot = chatbot
        self.artifact_fingerprint = None

    def search(self, query, item_type=None, min_pct=DEFAULT_SEARCH_MIN_PCT):
        full = self._search_one(query, item_type, min_pct)
        if not full["results"]:
            return full
        # Only an explicit two-step request. Bare conjunctions, code and quoted
        # examples often describe a single task.
        parts = re.split(r",\s*(?:sau đó|then)\s+", query, flags=re.IGNORECASE)
        if (len(parts) != 2 or any(len(p.split()) < 3 for p in parts)
                or any(mark in query for mark in ('`', '"', '\n'))):
            return full
        legs = []
        for part in parts:
            try:
                hits = self._search_one(part.strip(), item_type, min_pct)["results"]
            except RetrievalUnavailable:
                LOG.info("Sequential discovery returned the completed full-query result")
                return full
            if not hits:
                return full
            legs.append(hits)
        first, second = legs
        original = full["results"]
        ordered = {}
        for hit in [original[0], first[0], second[0], *original, *first, *second]:
            ordered.setdefault(hit["item_id"], hit)
        full["results"] = list(ordered.values())[:8]
        full["note"] = " · ".join(filter(None, [full["note"], "tìm theo câu đầy đủ và từng bước"]))
        full["corrected"] = True
        return full

    def _search_one(self, query, item_type=None, min_pct=DEFAULT_SEARCH_MIN_PCT):
        """Tìm kiếm ngữ nghĩa — logic hiểu truy vấn của tab Tìm kiếm.

        Mở rộng viết tắt + sửa lỗi chính tả + bổ sung tên/chủ đề khái niệm (nếu truy vấn
        là một khái niệm trong glossary), rồi truy hồi qua `search_by_embedding`.
        Trả dict: {results, display, note, corrected}.
        """
        from itlr.chatbot.knowledge_base import (
            CONCEPTS,
            result_mentions_concept,
            safe_concept_match,
            _key,
        )
        from itlr.chatbot.query_understanding import strip_search_boilerplate, understand_query

        if not query or not query.strip():
            return {"results": [], "display": "", "note": "", "corrected": False}

        base_query = strip_search_boilerplate(query)
        understanding = understand_query(base_query, self.search_index.get("vocab") or frozenset())
        search_query = base_query
        if understanding["corrections"] or understanding["expansions"]:
            search_query = understanding["corrected"] or base_query

        matched = None
        mkey = safe_concept_match(base_query)
        concept = CONCEPTS[mkey] if mkey else None
        if concept and _key(base_query) in {_key(alias) for alias in
                                           [concept['name'], *concept.get('aliases', [])]}:
            matched = concept
            topics = matched.get("topics", [])
            # Use the canonical catalog topic directly. For generic names such
            # as "Token", the glossary topics supply the missing domain.
            if _key(matched["name"]) in {_key(topic) for topic in topics}:
                search_query = f"{matched['name']} tutorial"
            else:
                search_query = f"{search_query} {matched['name']} {' '.join(topics)}"

        notes = []
        if base_query != " ".join(query.split()):
            notes.append("bỏ cụm từ chung")
        if understanding["expansions"]:
            notes.append("mở rộng: " + ", ".join(understanding["expansions"]))
        if matched:
            notes.append(f"khái niệm: {matched['name']}")

        hits = self.search_index["retrieval"].search(
            search_query, item_type=item_type, min_relevance=min_pct / 100.,
            unique_items=True, include_catalog=True,
        )
        results = [{**row_to_dict(hit["item"], score=hit["dense_score"]),
                    "chunk_id": hit["chunk_id"], "excerpt": hit["excerpt"],
                    "evidence_kind": hit["evidence_kind"]}
                   for hit in hits]

        if matched and results:
            direct = [item for item in results if result_mentions_concept(item, matched)]
            if not direct:
                notes.append(f"corpus chưa có tài liệu trực tiếp về {matched['name']}")
            results = direct
        return {
            "results": results,
            "display": understanding["display"],
            "note": " · ".join(notes),
            "corrected": bool(understanding["corrections"] or notes),
        }

    def chat(self, message, history=None):
        """Trả lời chatbot (off-topic gate + khái niệm-trước đã nằm trong EducationalChatbot)."""
        return self.chatbot.chat(message, history=history or [])

    def chat_stream(self, message, history=None):
        """Bản STREAMING: generator yield (event, data) — xem EducationalChatbot.chat_stream."""
        yield from self.chatbot.chat_stream(message, history=history or [])

    async def achat_stream(self, message, history=None):
        from contextlib import aclosing
        async with aclosing(self.chatbot.achat_stream(message, history=history or [])) as response:
            async for event in response:
                yield event

    def personas(self):
        """Danh sách hồ sơ người dùng mô phỏng: [{uid, label}]."""
        self._require_cf()
        labels = self.cf_model["labels"]
        return [{"uid": int(u), "label": labels[u]} for u in labels]

    def for_you(self, persona_uid, interested_item_ids=None, top_n=12):
        """Gợi ý CF cho một persona. `interested_item_ids` = các item_id user vừa bấm 'Quan tâm'
        trong phiên (chuyển sang vị trí và nối vào lịch sử để feed học thêm)."""
        self._require_cf()
        histories = self.cf_model["histories"]
        id_to_pos = self.cf_model["id_to_pos"]
        uid = int(persona_uid)
        base = list(histories.get(uid, []))
        extra = [id_to_pos[int(i)] for i in (interested_item_ids or []) if int(i) in id_to_pos]
        recs = recommend_for_user(base + extra, self.cf_model, self.items, top_n=top_n)
        return {"recs": recs}

    def _require_cf(self) -> None:
        """CF là tùy chọn trong V2: chỉ endpoint CF mới yêu cầu model tồn tại."""
        if self.cf_model is None:
            raise CFUnavailable(
                "Chưa có cf_model.pkl — Collaborative Filtering là tính năng tùy chọn. "
                "Build phiên bản staging mới bằng `python scripts/build_all_v2.py --with-cf` "
                "rồi probe/activate (dữ liệu tương tác giả mô phỏng, "
                "không gắn dữ liệu thật).")


def _load_engine(*, provision_qdrant=False):
    """Nạp toàn bộ artifacts MỘT LẦN (cache process-level) và dựng RecommenderEngine.

    Ném FileNotFoundError nếu thiếu artifacts -> caller hiển thị hướng dẫn build.
    """
    from itlr.retrieval.backend import build_chunk_index
    from itlr.versioning import VersionError, probe_ok, verify_integrity

    active_dir = config.current_dir()
    verify_integrity(active_dir, required=True)
    if active_dir.parent.name != "versions" or not probe_ok(active_dir):
        raise VersionError("Qdrant requires a validated versioned release")
    manifest_path = active_dir / "MANIFEST.json"
    fingerprint = {
        "version": active_dir.name if active_dir.parent.name == "versions" else None,
        "manifest_sha256": hashlib.sha256(manifest_path.read_bytes()).hexdigest() if manifest_path.is_file() else None,
    }
    def artifact(name):
        return str(active_dir / name)
    with open(artifact("item_list.pkl"), "rb") as f:
        items = pickle.load(f).reset_index(drop=True)
    fingerprint["catalog_sha256"] = catalog_sha256(items)
    fingerprint["synthetic_items"], fingerprint["catalog_mode"] = catalog_provenance(items)
    with open(artifact("search_meta.pkl"), "rb") as f:
        meta = pickle.load(f)
    with open(artifact("retrieval_model.pkl"), "rb") as f:
        retrieval_model = pickle.load(f)
    # CF là TUỲ CHỌN V2: thiếu cf_model.pkl → log WARNING, engine vẫn chạy
    # (search/chatbot giữ nguyên; endpoint CF sẽ trả 503). KHÔNG nuốt lỗi cho artifact khác.
    cf_path = artifact("cf_model.pkl")
    if Path(cf_path).is_file():
        with open(cf_path, "rb") as f:
            cf_model = pickle.load(f)
    else:
        LOG.warning("Thiếu %s — Collaborative Filtering bị tắt (tùy chọn V2); "
                    "/api/personas và /api/for-you sẽ trả 503 cho tới khi build CF.", cf_path)
        cf_model = None
    search_index = {
        "embeddings": None,
        "char_vectorizer": None,
        "char_matrix": None,
        "query_prefix": meta.get("query_prefix", ""),
    }
    with open(artifact("embeddings.pkl"), "rb") as f:
        search_index["embeddings"] = pickle.load(f)
    with open(artifact("char_vectorizer.pkl"), "rb") as f:
        search_index["char_vectorizer"] = pickle.load(f)
    with open(artifact("char_matrix.pkl"), "rb") as f:
        search_index["char_matrix"] = pickle.load(f)

    chunk_path = active_dir / "chunk_meta.pkl"
    has_chunk_meta = chunk_path.is_file()
    if has_chunk_meta:
        with chunk_path.open("rb") as handle:
            chunk_meta = pickle.load(handle)
        search_index["chunk_meta"] = (chunk_meta.get("rows", []) if isinstance(chunk_meta, dict)
                                      else chunk_meta.to_dict("records") if hasattr(chunk_meta, "to_dict") else chunk_meta)

    embeddings_path = active_dir / "chunk_embeddings.pkl"
    if not has_chunk_meta or not embeddings_path.is_file():
        raise FileNotFoundError("Qdrant requires chunk_meta.pkl and chunk_embeddings.pkl")
    with embeddings_path.open("rb") as handle:
        search_index["chunks"] = build_chunk_index(
            search_index["chunk_meta"], pickle.load(handle), fingerprint,
            provision=provision_qdrant,
        )

    from itlr.core.embeddings import load_release_model

    from itlr.chatbot.chatbot import EducationalChatbot
    from itlr.core.rerank import get_reranker
    from itlr.retrieval.service import RetrievalService

    model = load_release_model(meta)
    reranker = None if "DISABLE_RERANKER" not in os.environ else get_reranker()
    search_index["reranker"] = reranker

    search_index["retrieval"] = RetrievalService(
        search_index["chunks"], items, model, search_index["query_prefix"], reranker,
        catalog_vectors=meta.get("catalog_vectors"),
    )

    chatbot = EducationalChatbot(
        items, retrieval_model, search_index=search_index, embed_model=model,
        query_prefix=search_index["query_prefix"], reranker=reranker,
    )
    search_index["vocab"] = chatbot.vocab
    engine = RecommenderEngine(items, model, search_index, cf_model, chatbot)
    engine.artifact_fingerprint = fingerprint
    return engine


_ENGINE = None
_ENGINE_LOCK = threading.RLock()
_ENGINE_RETRY_AT = 0.0


def load_engine():
    cached = _ENGINE
    if cached is not None:
        return cached
    with _ENGINE_LOCK:
        if _ENGINE is None:
            if monotonic() < _ENGINE_RETRY_AT:
                raise RetrievalUnavailable("Engine waiting to retry Qdrant")
            return _reload_engine()
        return _ENGINE


def _reload_engine():
    global _ENGINE, _ENGINE_RETRY_AT
    from itlr.locking import file_lock
    with _ENGINE_LOCK, file_lock(config.ARTIFACTS_DIR / ".activation.lock", shared=True):
        try:
            candidate = _load_engine()
        except RetrievalUnavailable:
            if _ENGINE is None:
                _ENGINE_RETRY_AT = monotonic() + 5
            raise
        _ENGINE = candidate
        _ENGINE_RETRY_AT = 0.0
        return candidate


def _clear_engine():
    global _ENGINE, _ENGINE_RETRY_AT
    with _ENGINE_LOCK:
        _ENGINE = None
        _ENGINE_RETRY_AT = 0.0


load_engine.cache_clear = _clear_engine
load_engine.reload = _reload_engine

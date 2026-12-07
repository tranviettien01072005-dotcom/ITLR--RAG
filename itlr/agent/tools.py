"""Controlled tool surface for the learning agent.

Every tool has an allowlisted name, bounded timeout and structured errors. The
model never chooses or invokes a tool; the orchestrator does. No tool offers
shell, arbitrary SQL, filesystem or URL access.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Callable

from itlr.agent.contracts import ResourceRef


@dataclass(frozen=True)
class ToolSpec:
    name: str
    timeout_s: float
    permission: str
    summary: str


TOOL_SPECS: dict[str, ToolSpec] = {
    "search_resources": ToolSpec("search_resources", 15.0, "read:resources",
                                  "Tra cứu tài liệu nguồn thật trong catalog."),
    "analyze_submission": ToolSpec("analyze_submission", 5.0, "read:submission",
                                    "Phân tích bài nộp dưới dạng dữ liệu, không chạy code."),
    "evaluate_rubric": ToolSpec("evaluate_rubric", 5.0, "compute:rubric",
                                 "Áp dụng tiêu chí tất định lên facts."),
    "build_plan": ToolSpec("build_plan", 5.0, "compute:plan",
                            "Sinh kế hoạch từ template MVP và mức đầu vào."),
    "compose_feedback": ToolSpec("compose_feedback", 25.0, "generate:feedback",
                                  "Soạn phản hồi/gợi ý qua llm_client."),
}


class ToolError(RuntimeError):
    def __init__(self, code: str, message: str, *, retryable: bool = False):
        super().__init__(message)
        self.code = code
        self.retryable = retryable


def search_resources(engine: Any, queries: dict[int, str], limit: int = 2) -> tuple[dict[int, list[ResourceRef]], str]:
    """Return real crawled sources only; never promote synthetic rows to evidence."""
    if engine is None:
        return {}, "unavailable"
    found: dict[int, list[ResourceRef]] = {}
    errors = 0
    for position, query in queries.items():
        try:
            result = engine.search(query, min_pct=55)
        except Exception:  # noqa: BLE001 — a missing/broken engine must not fabricate sources
            errors += 1
            continue
        refs: list[ResourceRef] = []
        for item in result.get("results", []):
            origin = str(item.get("origin") or "")
            link = str(item.get("link") or "")
            if not origin.startswith("crawl:") or not link.startswith(("http://", "https://")):
                continue
            try:
                refs.append(ResourceRef(
                    item_id=int(item.get("item_id")) if item.get("item_id") is not None else None,
                    title=str(item.get("title") or "Tài liệu")[:300],
                    url=link[:1000],
                    origin=origin[:120],
                    excerpt=str(item.get("excerpt") or item.get("description") or "")[:1200],
                    chunk_id=(item.get("chunk_id") if item.get("evidence_kind") == "source_text"
                              and item.get("excerpt") else None),
                ))
            except Exception:  # noqa: BLE001
                continue
            if len(refs) >= limit:
                break
        if refs:
            found[position] = refs
    if not found:
        return {}, "unavailable"
    return found, "ok" if not errors else "partial"


def call_with_timeout(fn: Callable[[], Any], timeout_s: float) -> Any:
    """Sync helper used by tests; async callers use asyncio.wait_for."""
    import concurrent.futures

    with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
        future = pool.submit(fn)
        return future.result(timeout=timeout_s)

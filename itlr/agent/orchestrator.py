"""Bounded orchestration for plan, evaluation and coach runs.

Each run returns ordered steps with status/duration and a final result. A failed
or timed-out run never returns a partial result. Learner code is only analysed as
data; no tool executes it.
"""

from __future__ import annotations

import asyncio
import concurrent.futures
import inspect
import os
import threading
import time
from dataclasses import dataclass
from typing import Any, Callable

from itlr.agent import coach
from itlr.agent.code_review import analyze_submission
from itlr.agent.contracts import (
    AgentStep,
    CoachRequest,
    EvaluationRequest,
    PlanRequest,
    ResourceRef,
    ToolEnvelope,
)
from itlr.agent.plan import RESOURCE_QUERIES, build_plan
from itlr.agent.rubric import evaluate
from itlr.agent.tools import search_resources


@dataclass
class RunFailure(RuntimeError):
    code: str
    message: str
    steps: list[AgentStep]
    retryable: bool = False

    def __str__(self) -> str:  # pragma: no cover - trivial
        return self.message


def _env_float(name: str, default: float) -> float:
    try:
        value = float(os.environ.get(name, default))
    except (TypeError, ValueError):
        return default
    return value if 0.5 <= value <= 180 else default


def _env_int(name: str, default: int) -> int:
    try:
        value = int(str(os.environ.get(name, "")).strip() or default)
    except (TypeError, ValueError):
        return default
    return value if value > 0 else default


class WorkerGate:
    """Counts real tool work, not in-flight HTTP requests.

    A sync tool runs in a thread and cannot be interrupted; when its wait times
    out the thread keeps going. Releasing the slot with the HTTP response would
    let new runs start more threads than the configured limit. This gate is only
    released by the thread's own completion callback, so orphaned work still
    occupies a worker until it truly finishes.
    """

    def __init__(self, limit: int) -> None:
        self.limit = limit
        self._sem = threading.BoundedSemaphore(limit)

    def try_acquire(self) -> bool:
        return self._sem.acquire(blocking=False)

    def release(self) -> None:
        try:
            self._sem.release()
        except ValueError:  # pragma: no cover - release without an owner
            pass


_WORK_LIMIT = _env_int("ITLR_CONCURRENCY_AGENT", 4)
# One bounded pool for every synchronous tool. Even when the async side stops
# waiting, at most `_WORK_LIMIT` threads can be running at once.
_GATE = WorkerGate(_WORK_LIMIT)
_POOL = concurrent.futures.ThreadPoolExecutor(
    max_workers=_WORK_LIMIT, thread_name_prefix="agent-tool")

_TIMEOUT = object()
_SATURATED = object()


def _drain(fut: "concurrent.futures.Future[Any]") -> None:
    """Consume a late exception so an abandoned future never warns."""
    if fut.cancelled():
        return
    try:
        fut.exception()
    except Exception:  # noqa: BLE001 - retrieval must not raise
        pass


async def _run_sync(fn: Callable[[], Any], timeout_s: float) -> Any:
    """Run a blocking tool on the bounded pool.

    Returns the value, or the `_TIMEOUT`/`_SATURATED` sentinels. On timeout the
    thread is *not* cancelled (it cannot be); it keeps its worker until it
    returns, and its result is discarded.
    """
    gate = _GATE
    pool = _POOL
    if not gate.try_acquire():
        return _SATURATED
    try:
        cf = pool.submit(fn)
    except RuntimeError:  # pool already shut down
        gate.release()
        raise
    # Bind this gate: a completion callback must never release a newer gate.
    cf.add_done_callback(lambda _f: gate.release())
    af = asyncio.wrap_future(cf)
    af.add_done_callback(lambda f: _drain(cf))
    try:
        return await asyncio.wait_for(asyncio.shield(af), timeout=timeout_s)
    except asyncio.TimeoutError:
        return _TIMEOUT


def _step(seq: int, tool: str, status: str, started: float,
          summary: str = "", error_code: str = "") -> AgentStep:
    return AgentStep(seq=seq, tool=tool, status=status,  # type: ignore[arg-type]
                     duration_ms=max(0, int((time.monotonic() - started) * 1000)),
                     summary=summary[:300], error_code=error_code)


async def _tool(steps: list[AgentStep], tool: str, fn: Callable[[], Any],
                timeout_s: float, summary: str, *, allow_fail: bool = False) -> Any:
    started = time.monotonic()
    seq = len(steps) + 1
    try:
        if inspect.iscoroutinefunction(fn):
            # Coroutines are genuinely cancellable: the wait cancels the call and
            # any provider I/O it owns. Nothing keeps running afterwards.
            value = await asyncio.wait_for(fn(), timeout=timeout_s)
        else:
            # Sync tools are thread-bound. `_run_sync` bounds how many run at once
            # and tells us whether the wait timed out or the pool was saturated.
            outcome = await _run_sync(fn, timeout_s)
            if outcome is _SATURATED:
                steps.append(_step(seq, tool, "timed_out", started,
                                   f"{tool} đang bận", "tool_busy"))
                if allow_fail:
                    return None
                raise RunFailure("tool_busy", f"{tool} đang bận; thử lại sau",
                                 steps, retryable=True)
            if outcome is _TIMEOUT:
                steps.append(_step(seq, tool, "timed_out", started,
                                   f"{tool} quá thời gian", "tool_timeout"))
                if allow_fail:
                    return None
                raise RunFailure("tool_timeout", f"{tool} quá thời gian",
                                 steps, retryable=True)
            value = outcome
        steps.append(_step(seq, tool, "succeeded", started, summary))
        return value
    except RunFailure:
        raise
    except asyncio.TimeoutError:
        steps.append(_step(seq, tool, "timed_out", started, f"{tool} quá thời gian", "tool_timeout"))
        if allow_fail:
            return None
        raise RunFailure("tool_timeout", f"{tool} quá thời gian", steps, retryable=True) from None
    except asyncio.CancelledError:
        steps.append(_step(seq, tool, "cancelled", started, f"{tool} bị hủy", "cancelled"))
        raise
    except Exception as exc:  # noqa: BLE001 — structured failure, no partial result
        steps.append(_step(seq, tool, "failed", started, f"{tool} lỗi", "tool_failed"))
        if allow_fail:
            return None
        raise RunFailure("tool_failed", f"{tool} không hoàn tất ({type(exc).__name__})",
                         steps, retryable=True) from None


def _envelope(result: dict | None, steps: list[AgentStep], error: dict | None = None) -> dict:
    return ToolEnvelope(ok=error is None, result=result, error=error, steps=steps).model_dump(mode="json")


async def run_plan(req: PlanRequest, engine: Any = None) -> dict:
    steps: list[AgentStep] = []
    total = _env_float("ITLR_AGENT_PLAN_TIMEOUT_S", 20.0)
    try:
        async with asyncio.timeout(total):
            if engine is None:
                started = time.monotonic()
                steps.append(_step(1, "search_resources", "failed", started,
                                   "Engine retrieval chưa sẵn sàng", "engine_unavailable"))
                resources, resource_status = {}, "unavailable"
            else:
                found = await _tool(
                    steps, "search_resources",
                    lambda: search_resources(engine, RESOURCE_QUERIES, limit=2),
                    _env_float("ITLR_AGENT_SEARCH_TIMEOUT_S", 15.0),
                    "Tra cứu tài liệu nguồn thật cho 5 mốc.", allow_fail=True,
                )
                resources, resource_status = (found if found else ({}, "unavailable"))
            plan = await _tool(steps, "build_plan", lambda: build_plan(req, resources),
                               _env_float("ITLR_AGENT_BUILD_TIMEOUT_S", 5.0),
                               "Sinh kế hoạch 5 mốc từ template MVP.")
        result = plan.model_dump(mode="json")
        if resource_status == "unavailable" and engine is not None:
            result["resource_status"] = "unavailable"
        return _envelope(result, steps)
    except TimeoutError:
        raise RunFailure("run_timeout", "Toàn bộ lượt lập kế hoạch quá thời gian", steps,
                         retryable=True) from None


async def run_evaluation(req: EvaluationRequest) -> dict:
    steps: list[AgentStep] = []
    total = _env_float("ITLR_AGENT_EVAL_TIMEOUT_S", 15.0)
    try:
        async with asyncio.timeout(total):
            facts = await _tool(steps, "analyze_submission",
                                lambda: analyze_submission(req.content, req.language),
                                _env_float("ITLR_AGENT_ANALYZE_TIMEOUT_S", 5.0),
                                "Phân tích tĩnh bài nộp; không chạy code.")
            result = await _tool(steps, "evaluate_rubric", lambda: evaluate(req, facts),
                                 _env_float("ITLR_AGENT_RUBRIC_TIMEOUT_S", 5.0),
                                 "Áp dụng rubric tất định lên bằng chứng tĩnh.")
        return _envelope(result.model_dump(mode="json"), steps)
    except TimeoutError:
        raise RunFailure("run_timeout", "Lượt đánh giá quá thời gian", steps,
                         retryable=True) from None


async def run_coach(req: CoachRequest, engine: Any = None) -> dict:
    steps: list[AgentStep] = []
    total = _env_float("ITLR_AGENT_COACH_TIMEOUT_S", 30.0)
    sources: list[ResourceRef] = []
    try:
        async with asyncio.timeout(total):
            if engine is not None:
                found = await _tool(
                    steps, "search_resources",
                    lambda: search_resources(engine, {1: f"{req.task.title} {req.message}"[:300]}, limit=3),
                    _env_float("ITLR_AGENT_SEARCH_TIMEOUT_S", 10.0),
                    "Tra cứu tài liệu liên quan câu hỏi.", allow_fail=True,
                )
                if found:
                    sources = list(found.get(1, []))
            llm_enabled = os.environ.get("ITLR_AGENT_LLM", "1").strip().lower() not in {"0", "false", "no"}
            started = time.monotonic()
            seq = len(steps) + 1
            try:
                result = await asyncio.wait_for(
                    coach.answer(req, sources, llm_enabled=llm_enabled),
                    timeout=_env_float("ITLR_AGENT_COMPOSE_TIMEOUT_S", 25.0),
                )
                steps.append(_step(seq, "compose_feedback", "succeeded", started,
                                   f"Soạn phản hồi ({result.mode})."))
            except Exception as exc:  # noqa: BLE001
                failed = _step(seq, "compose_feedback", "timed_out" if isinstance(exc, asyncio.TimeoutError)
                               else "failed", started, "Soạn phản hồi lỗi", "compose_failed")
                steps.append(failed)
                result = await asyncio.wait_for(coach.answer(req, [], llm_enabled=False), timeout=5.0)
                steps.append(_step(len(steps) + 1, "compose_feedback_fallback", "succeeded",
                                   time.monotonic(), "Dùng phản hồi theo quy tắc."))
        return _envelope(result.model_dump(mode="json"), steps)
    except TimeoutError:
        raise RunFailure("run_timeout", "Lượt huấn luyện quá thời gian", steps,
                         retryable=True) from None


def failure_envelope(exc: RunFailure) -> dict:
    return _envelope(None, exc.steps, {"code": exc.code, "message": exc.message,
                                       "retryable": exc.retryable})

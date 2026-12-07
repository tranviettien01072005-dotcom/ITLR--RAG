"""FastAPI routes for bounded learning-agent runs.

These routes are stateless: durable state and authorization live in the Web
service. They never execute learner code and never write to PostgreSQL.
"""

from __future__ import annotations

import asyncio
import contextlib
from typing import Any, Awaitable, TypeVar

from fastapi import APIRouter, Depends, HTTPException, Request
from fastapi.responses import JSONResponse

from itlr.agent.contracts import CoachRequest, EvaluationRequest, PlanRequest
from itlr.agent.orchestrator import RunFailure, failure_envelope, run_coach, run_evaluation, run_plan
from itlr.api import ratelimit
from itlr.engine import load_engine
from itlr.observability import metrics as obs
from itlr.versioning import VersionError

router = APIRouter(prefix="/api/agent", tags=["agent"])

RATE_AGENT_DEFAULT = 20
CONCURRENCY_AGENT_DEFAULT = 4


def _rate(request: Request) -> None:
    ratelimit.enforce(request, bucket="AGENT", default_per_min=RATE_AGENT_DEFAULT)


def _slots():
    token = ratelimit.acquire_slot("AGENT", CONCURRENCY_AGENT_DEFAULT)
    if token is None:
        raise HTTPException(status_code=429, detail="Agent đang xử lý quá nhiều yêu cầu.",
                            headers={"Retry-After": "5"})
    try:
        yield
    finally:
        ratelimit.release_slot(token)


def _engine_or_none() -> Any:
    try:
        return load_engine()
    except (FileNotFoundError, VersionError):
        return None


async def _engine() -> Any:
    # Loading pickles/models is CPU-bound; keep it off the ASGI loop.
    return await asyncio.to_thread(_engine_or_none)


def _run_error(exc: RunFailure) -> JSONResponse:
    if exc.code == "tool_busy":
        return JSONResponse(status_code=429, content=failure_envelope(exc),
                            headers={"Retry-After": "5"})
    status = 504 if exc.code in {"run_timeout", "tool_timeout"} else 502
    return JSONResponse(status_code=status, content=failure_envelope(exc))


async def _disconnect_guard(request: Request) -> None:
    if await request.is_disconnected():
        raise HTTPException(status_code=499, detail="Client đã ngắt kết nối.")


T = TypeVar("T")


async def _run_guarded(request: Request, coro: Awaitable[T], poll_s: float = 0.25) -> T:
    """Cancel the run (and its provider/tool waits) when the client disconnects.

    Without this, aborting the Web -> API fetch would only drop the HTTP response
    while the API kept generating, wasting a slot and a provider call.
    """
    task: asyncio.Task[T] = asyncio.create_task(coro)
    try:
        while True:
            done, _ = await asyncio.wait({task}, timeout=poll_s)
            if task in done:
                return task.result()
            if await request.is_disconnected():
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
                raise HTTPException(status_code=499, detail="Client đã ngắt kết nối; run đã hủy.")
    finally:
        if not task.done():
            task.cancel()


@router.get("/capabilities")
def capabilities():
    return {
        "project": "expense-api",
        "projects": [
            {"slug": "expense-api", "title": "API quản lý chi tiêu bằng Python/FastAPI"},
            {"slug": "deploy-app", "title": "Triển khai ứng dụng có sẵn bằng Docker"},
        ],
        "title": "API quản lý chi tiêu bằng Python/FastAPI",
        "milestones": 5,
        "tasks": 10,
        "evaluation": "static_ast",
        "execution": "disabled",
        "limits": {"agent_per_minute": RATE_AGENT_DEFAULT,
                   "concurrent_runs": CONCURRENCY_AGENT_DEFAULT,
                   "submission_chars": 50_000},
        "tools": ["search_resources", "analyze_submission", "evaluate_rubric",
                  "build_plan", "compose_feedback"],
    }


@router.post("/plan", dependencies=[Depends(_rate), Depends(_slots)])
async def plan(req: PlanRequest, request: Request):
    await _disconnect_guard(request)
    try:
        envelope = await _run_guarded(request, run_plan(req, await _engine()))
    except RunFailure as exc:
        obs.AGENT_RUNS.labels(operation="plan", outcome="error").inc()
        return _run_error(exc)
    obs.AGENT_RUNS.labels(operation="plan", outcome="ok").inc()
    return envelope


@router.post("/evaluate", dependencies=[Depends(_rate), Depends(_slots)])
async def evaluate(req: EvaluationRequest, request: Request):
    await _disconnect_guard(request)
    try:
        envelope = await _run_guarded(request, run_evaluation(req))
    except RunFailure as exc:
        obs.AGENT_RUNS.labels(operation="evaluate", outcome="error").inc()
        return _run_error(exc)
    outcome = (envelope.get("result") or {}).get("outcome", "needs_revision")
    obs.AGENT_RUNS.labels(operation="evaluate", outcome=str(outcome)).inc()
    return envelope


@router.post("/coach", dependencies=[Depends(_rate), Depends(_slots)])
async def coach(req: CoachRequest, request: Request):
    await _disconnect_guard(request)
    try:
        envelope = await _run_guarded(request, run_coach(req, await _engine()))
    except RunFailure as exc:
        obs.AGENT_RUNS.labels(operation="coach", outcome="error").inc()
        return _run_error(exc)
    mode = (envelope.get("result") or {}).get("mode", "unknown")
    obs.AGENT_RUNS.labels(operation="coach", outcome=str(mode)).inc()
    return envelope

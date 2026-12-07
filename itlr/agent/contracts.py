"""Typed contracts for the learning agent.

All payloads crossing the Web -> Python boundary are validated here. Learner
content is untrusted data; these models never turn it into executable actions.
"""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field, field_validator

Status = Literal["pass", "fail", "unknown"]
CriterionKind = Literal[
    "route",
    "response",
    "validation",
    "error",
    "storage",
    "auth",
    "tests",
    "docs",
    "quality",
    "security",
]


class CriterionSpec(BaseModel):
    id: str = Field(min_length=2, max_length=60, pattern=r"^[a-z0-9_.-]+$")
    label: str = Field(min_length=3, max_length=200)
    kind: str = Field(min_length=3, max_length=80)
    target: str = Field(default="", max_length=120)
    required: bool = True


class ResourceRef(BaseModel):
    item_id: int | None = None
    title: str = Field(min_length=1, max_length=300)
    url: str = Field(default="", max_length=1000)
    origin: str = Field(default="", max_length=120)
    excerpt: str = Field(default="", max_length=1200)
    chunk_id: str | None = Field(default=None, max_length=120)


class TaskSpec(BaseModel):
    slug: str = Field(pattern=r"^[a-z0-9-]{2,80}$")
    title: str = Field(min_length=3, max_length=200)
    brief: str = Field(min_length=10, max_length=4000)
    deliverable: str = Field(min_length=5, max_length=1000)
    estimated_minutes: int = Field(ge=15, le=600)
    criteria: list[CriterionSpec] = Field(min_length=1, max_length=12)
    evidence_requirements: list[str] = Field(min_length=1, max_length=8)
    hint_ladder: list[str] = Field(min_length=1, max_length=4)
    resources: list[ResourceRef] = Field(default_factory=list, max_length=4)


class MilestoneSpec(BaseModel):
    position: int = Field(ge=1, le=20)
    title: str = Field(min_length=3, max_length=200)
    outcome: str = Field(min_length=5, max_length=1000)
    tasks: list[TaskSpec] = Field(min_length=1, max_length=6)


class PlanRequest(BaseModel):
    project_slug: Literal["auto", "expense-api", "deploy-app"] = "auto"
    goal: str = Field(min_length=5, max_length=240)
    level: Literal["beginner", "intermediate"]
    quiz_score: int = Field(ge=0, le=3)
    self_rating: int = Field(ge=0, le=2)
    weekly_minutes: int = Field(ge=60, le=2400)
    experience: str = Field(default="", max_length=500)

    @field_validator("goal", "experience")
    @classmethod
    def _strip(cls, value: str) -> str:
        return value.strip()

    @field_validator("goal")
    @classmethod
    def _actionable_goal(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("goal must not be blank")
        return value


class PlanResponse(BaseModel):
    project_slug: str
    title: str
    summary: str
    assumptions: list[str]
    mode: str
    resource_status: Literal["ok", "partial", "unavailable", "not_requested"]
    estimated_weeks: int
    milestones: list[MilestoneSpec]
    limits: list[str]


class EvaluationRequest(BaseModel):
    goal: str = Field(min_length=5, max_length=240)
    level: Literal["beginner", "intermediate"]
    task: TaskSpec
    content: str = Field(min_length=1, max_length=50_000)
    language: Literal["python", "javascript", "typescript", "text"] = "python"
    attempt: int = Field(ge=1, le=50)
    is_last_task: bool = False
    history: list[dict] = Field(default_factory=list, max_length=6)


class EvidenceRef(BaseModel):
    line: int | None = Field(default=None, ge=1, le=100_000)
    snippet: str = Field(default="", max_length=200)
    kind: str = Field(default="static", max_length=40)


class CriterionResult(BaseModel):
    id: str
    label: str
    required: bool
    status: Status
    reason: str
    evidence: list[EvidenceRef] = Field(default_factory=list, max_length=6)


class NextStep(BaseModel):
    kind: Literal["revise", "next_task", "complete_plan", "wait"]
    title: str
    detail: str


class EvaluationResponse(BaseModel):
    outcome: Literal["passed", "needs_revision"]
    summary: str
    criteria: list[CriterionResult]
    execution: Literal["not_run"] = "not_run"
    # A static AST/pattern review is never evidence that the submitted program
    # runs correctly. Keep this explicit in the wire contract so callers cannot
    # accidentally present a static pass as runtime verification.
    runtime_verified: Literal[False] = False
    analysis_mode: Literal["static_ast", "pattern", "text"]
    feedback_mode: Literal["llm", "rule_based", "template"]
    model_note: str = ""
    limits: list[str]
    injection_suspected: bool = False
    next_step: NextStep


class CoachRequest(BaseModel):
    goal: str = Field(min_length=5, max_length=240)
    level: Literal["beginner", "intermediate"]
    task: TaskSpec
    message: str = Field(min_length=1, max_length=2000)
    submission_excerpt: str = Field(default="", max_length=6000)
    last_evaluation: dict | None = None
    history: list[dict] = Field(default_factory=list, max_length=20)
    hint_level: int = Field(default=0, ge=0, le=3)

    @field_validator("message")
    @classmethod
    def _trim_message(cls, value: str) -> str:
        return value.strip()


class Citation(BaseModel):
    item_id: int | None = None
    title: str
    url: str = ""
    excerpt: str = ""


class CoachResponse(BaseModel):
    answer: str
    mode: Literal["llm", "template", "refusal"]
    basis: Literal["guidance", "evidence", "task", "static_review"]
    evidence_status: Literal["used", "none", "unavailable"]
    citations: list[Citation]
    citation_status: Literal["valid", "missing", "invalid", "not_applicable"]
    history_used: bool
    limits: list[str]


class AgentStep(BaseModel):
    seq: int = Field(ge=1, le=20)
    tool: str = Field(min_length=2, max_length=80)
    status: Literal["succeeded", "failed", "timed_out", "cancelled"]
    duration_ms: int = Field(ge=0, le=600_000)
    summary: str = Field(default="", max_length=300)
    error_code: str = ""


class ToolEnvelope(BaseModel):
    """What the API returns: result or structured failure, never partial success."""

    ok: bool
    result: dict | None = None
    error: dict | None = None
    steps: list[AgentStep]

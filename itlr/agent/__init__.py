"""Bounded learning-agent orchestration.

The Web service owns durable learner state and authorization. This package only
proposes plans, analyses submissions as data, and produces evidence-bound
feedback. No tool here executes learner code or writes to a database.
"""

from itlr.agent.contracts import (
    AgentStep,
    CoachRequest,
    CoachResponse,
    CriterionResult,
    CriterionSpec,
    EvaluationRequest,
    EvaluationResponse,
    MilestoneSpec,
    PlanRequest,
    PlanResponse,
    TaskSpec,
)

__all__ = [
    "AgentStep",
    "CoachRequest",
    "CoachResponse",
    "CriterionResult",
    "CriterionSpec",
    "EvaluationRequest",
    "EvaluationResponse",
    "MilestoneSpec",
    "PlanRequest",
    "PlanResponse",
    "TaskSpec",
]

"""Typesafe Jev decision routing; optional, off by default, deterministic fallback."""

from itlr.decision.contracts import (
    DIRECT_LABELS,
    QUESTION,
    QUESTION_LABELS,
    QUESTION_VERSION,
    DecisionConfig,
    DecisionContractError,
    DecisionResult,
)

__all__ = [
    "DIRECT_LABELS",
    "QUESTION",
    "QUESTION_LABELS",
    "QUESTION_VERSION",
    "DecisionConfig",
    "DecisionContractError",
    "DecisionResult",
]

"""POC decision seam (Laya/Ollaya) — optional, off by default.

Chỉ định tuyến intent; không thay retrieval/generation/authorization.
Xem docs/DECISION_POC.md.
"""

from itlr.decision.contracts import (  # noqa: F401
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

"""Contract cho POC Laya decision: request/result, nhãn và validation.

Không import mạng ở module này để `mode=off` không kéo thêm runtime.
"""

from __future__ import annotations

import hashlib
import json
import math
from dataclasses import dataclass, field, replace
from typing import Mapping

# Thứ tự nhãn là một phần của contract: đổi thứ tự phải đổi question_version.
QUESTION_LABELS: tuple[str, ...] = (
    "definition",
    "comparison",
    "debug",
    "howto",
    "career_path",
    "skill_gap",
    "next_skill",
    "time_estimate",
    "other",
)

# Nhãn handler trực tiếp, có thể bỏ qua generation khi đã đủ slot.
DIRECT_LABELS: frozenset[str] = frozenset({"definition", "comparison", "debug", "howto"})

QUESTION: dict = {
    "intent": {
        "type": "choice",
        "instructions": "Phân loại ý định chính của câu hỏi sau về học CNTT.",
        "criteria": {
            "definition": "Hỏi khái niệm, định nghĩa, giải thích công nghệ là gì, hoạt động thế nào",
            "comparison": "So sánh, phân biệt hai công nghệ, khác nhau ở điểm nào",
            "debug": "Sửa lỗi code, traceback, exception, chương trình không chạy",
            "howto": "Hướng dẫn cài đặt, cấu hình, thực hành từng bước",
            "career_path": "Lộ trình học để trở thành một nghề, roadmap",
            "skill_gap": "Còn thiếu kỹ năng gì so với nghề mục tiêu",
            "next_skill": "Nên học gì tiếp theo sau khi đã biết X",
            "time_estimate": "Mất bao lâu, bao nhiêu tháng để học xong",
            "other": "Tìm khóa học/tài liệu, câu hỏi khác hoặc ngoài lề",
        },
    }
}

QUESTION_SHA256 = hashlib.sha256(
    json.dumps(QUESTION, ensure_ascii=False, sort_keys=False).encode("utf-8")
).hexdigest()
QUESTION_VERSION = f"intent-vi-1-{QUESTION_SHA256[:12]}"


class DecisionError(RuntimeError):
    """Lỗi decision đã được phân loại; không bao giờ chứa raw query."""


class DecisionContractError(DecisionError):
    """Backend trả payload sai contract (schema/nhãn/xác suất/truncation)."""


class DecisionConfigError(DecisionError):
    """Cấu hình/calibration không hợp lệ — POC phải tắt thay vì đoán."""


@dataclass(frozen=True)
class DecisionConfig:
    mode: str = "off"
    base_url: str = "http://127.0.0.1:11435"
    model: str = "laya:multilingual"
    model_digest: str = ""
    api_key: str = field(default="", repr=False)
    timeout_ms: int = 350
    queue_wait_ms: int = 50
    cache_size: int = 256
    cache_ttl_s: float = 300.0
    circuit_fails: int = 5
    circuit_cooldown_s: float = 30.0
    question_version: str = QUESTION_VERSION
    calibration_version: str = "uncalibrated"
    temperature: float = 1.0
    thresholds: Mapping[str, float] = field(default_factory=dict)
    min_margin: float = 0.05
    assist_labels: frozenset[str] = DIRECT_LABELS

    @property
    def timeout_s(self) -> float:
        return max(0.05, self.timeout_ms / 1000.0)


@dataclass(frozen=True)
class DecisionResult:
    label: str
    probabilities: Mapping[str, float]
    p_max: float
    margin: float
    accepted: bool
    abstain_reason: str | None
    model: str
    model_digest: str
    question_version: str
    calibration_version: str
    backend: str
    elapsed_ms: float
    cache_hit: bool = False
    eval_ms: float | None = None
    input_tokens: int | None = None


def _finite(value: object) -> bool:
    try:
        return math.isfinite(float(value))
    except (TypeError, ValueError, OverflowError):
        return False


def _intent_answer(payload: Mapping) -> Mapping:
    if not isinstance(payload, Mapping):
        raise DecisionContractError("payload không phải object")
    if payload.get("state_truncated") is not False:
        raise DecisionContractError("state bị truncate")
    answers = payload.get("answers")
    if not isinstance(answers, Mapping) or not isinstance(answers.get("intent"), Mapping):
        raise DecisionContractError("thiếu answers.intent")
    answer = answers["intent"]
    if answer.get("type") != "choice":
        raise DecisionContractError("answers.intent không phải choice")
    return answer


def _probabilities(answer: Mapping) -> dict[str, float]:
    raw_probs = answer.get("probabilities")
    if not isinstance(raw_probs, Mapping) or set(raw_probs) != set(QUESTION_LABELS):
        raise DecisionContractError("probabilities không khớp bộ nhãn đã pin")
    probs: dict[str, float] = {}
    for label in QUESTION_LABELS:
        value = raw_probs[label]
        if type(value) not in (int, float) or not _finite(value):
            raise DecisionContractError(f"probability không hữu hạn: {label}")
        p = float(value)
        if not 0.0 <= p <= 1.0:
            raise DecisionContractError(f"probability ngoài [0,1]: {label}")
        probs[label] = p
    total = sum(probs.values())
    if abs(total - 1.0) > 0.02:
        raise DecisionContractError(f"tổng probability lệch 1: {total:.6f}")
    return probs


def _choice(answer: Mapping, probs: Mapping[str, float]) -> tuple[str, float, float]:
    choice = answer.get("choice")
    if choice not in QUESTION_LABELS:
        raise DecisionContractError("choice ngoài allowlist")
    ranked = sorted(probs.items(), key=lambda kv: kv[1], reverse=True)
    top_label, top_p = ranked[0]
    second_p = ranked[1][1] if len(ranked) > 1 else 0.0
    if choice != top_label and abs(probs[choice] - top_p) > 0.015:
        raise DecisionContractError("choice không phải argmax")
    return str(choice), top_p, second_p


def _model_name(payload: Mapping, config: DecisionConfig) -> str:
    model = payload.get("model", "")
    configured = config.model.split("@", 1)[0]
    digest = config.model_digest.removeprefix("sha256:")
    if model != configured and model != f"{configured}@sha256:{digest}":
        raise DecisionContractError("model hoặc digest trả về không khớp cấu hình")
    for field in ("digest", "model_digest"):
        if field in payload and payload[field] not in (digest, f"sha256:{digest}"):
            raise DecisionContractError("response digest does not match pin")
    return model or configured


def _usage(payload: Mapping) -> tuple[int | None, float | None]:
    usage = payload.get("usage", {})
    if not isinstance(usage, Mapping):
        raise DecisionContractError("usage không phải object")
    tokens = usage.get("input_tokens")
    if tokens is not None and (type(tokens) is not int or tokens < 0):
        raise DecisionContractError("input_tokens không hợp lệ")
    eval_ns = payload.get("eval_duration")
    if eval_ns is not None and (type(eval_ns) not in (int, float) or not _finite(eval_ns) or eval_ns < 0):
        raise DecisionContractError("eval_duration không hợp lệ")
    return tokens, eval_ns


def parse_decision(
    payload: Mapping,
    *,
    config: DecisionConfig,
    elapsed_ms: float,
) -> DecisionResult:
    """Validate payload `/api/decide` và trả result chưa qua acceptance policy."""
    answer = _intent_answer(payload)
    probs = _probabilities(answer)
    choice, top_p, second_p = _choice(answer, probs)
    model = _model_name(payload, config)
    tokens, eval_ns = _usage(payload)
    return DecisionResult(
        label=choice,
        probabilities=probs,
        p_max=top_p,
        margin=max(0.0, top_p - second_p),
        accepted=False,
        abstain_reason=None,
        model=model,
        model_digest=config.model_digest,
        question_version=config.question_version,
        calibration_version=config.calibration_version,
        backend="ollaya-onnx",
        elapsed_ms=round(float(elapsed_ms), 3),
        eval_ms=round(float(eval_ns) / 1e6, 3) if eval_ns is not None else None,
        input_tokens=tokens,
    )


def with_acceptance(result: DecisionResult, *, accepted: bool, reason: str | None) -> DecisionResult:
    return replace(result, accepted=accepted, abstain_reason=reason)

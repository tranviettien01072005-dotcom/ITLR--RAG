"""Acceptance policy tối thiểu: temperature, threshold/margin, cache, circuit.

Đây là gate HẬU KIỂM. Checkpoint encoder không trả native abstention/conformal set;
không được gọi các trường này là abstention của model.
"""

from __future__ import annotations

import math
import threading
import time
from collections import OrderedDict
from dataclasses import replace
from typing import Callable, Hashable, Mapping

from itlr.decision.contracts import (
    QUESTION_LABELS,
    DecisionConfig,
    DecisionResult,
    with_acceptance,
)


def temperature_scale(probabilities: Mapping[str, float], temperature: float) -> dict[str, float]:
    """Softmax(log p / T). T=1 giữ nguyên phân phối (sai khác làm tròn không đáng kể)."""
    if not math.isfinite(temperature) or temperature <= 0:
        raise ValueError("temperature phải hữu hạn và > 0")
    if temperature == 1.0:
        return {label: float(probabilities[label]) for label in QUESTION_LABELS}
    logits = [math.log(max(float(probabilities[label]), 1e-12)) / temperature
              for label in QUESTION_LABELS]
    peak = max(logits)
    exps = [math.exp(value - peak) for value in logits]
    total = sum(exps)
    return {label: value / total for label, value in zip(QUESTION_LABELS, exps)}


def calibrate_and_accept(result: DecisionResult, config: DecisionConfig) -> DecisionResult:
    """Trả result với xác suất đã temperature-scale và quyết định accepted/reason."""
    probs = temperature_scale(result.probabilities, config.temperature)
    ranked = sorted(probs.items(), key=lambda kv: kv[1], reverse=True)
    p_max = ranked[0][1]
    margin = max(0.0, p_max - (ranked[1][1] if len(ranked) > 1 else 0.0))
    calibrated = replace(result, probabilities=probs, p_max=p_max, margin=margin)
    return with_reason(calibrated, config)


def with_reason(result: DecisionResult, config: DecisionConfig) -> DecisionResult:
    if result.label not in config.assist_labels:
        return with_acceptance(result, accepted=False, reason="label_not_assistable")
    threshold = config.thresholds.get(result.label)
    if threshold is None:
        return with_acceptance(result, accepted=False, reason="no_threshold")
    # The wire parser tolerates small rounding differences. A runner-up must
    # never borrow the winning label's probability or margin for routing.
    if result.probabilities[result.label] < result.p_max:
        return with_acceptance(result, accepted=False, reason="choice_not_top")
    if result.p_max < float(threshold):
        return with_acceptance(result, accepted=False, reason="below_threshold")
    if result.margin < float(config.min_margin):
        return with_acceptance(result, accepted=False, reason="below_margin")
    return with_acceptance(result, accepted=True, reason=None)


class CircuitBreaker:
    """5 lỗi hạ tầng liên tiếp → mở 30s → một half-open probe."""

    def __init__(self, fails: int = 5, cooldown_s: float = 30.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.fails = max(1, int(fails))
        self.cooldown_s = max(1.0, float(cooldown_s))
        self._clock = clock
        self._lock = threading.Lock()
        self._failures = 0
        self._state = "closed"
        self._opened_at = 0.0

    @property
    def state(self) -> str:
        with self._lock:
            return self._state

    def allow(self) -> bool:
        with self._lock:
            if self._state == "closed":
                return True
            if self._state == "open" and self._clock() - self._opened_at >= self.cooldown_s:
                self._state = "half_open"
                return True
            return False

    def record_success(self) -> None:
        with self._lock:
            self._failures = 0
            self._state = "closed"
            self._opened_at = 0.0

    def record_failure(self) -> None:
        with self._lock:
            if self._state == "half_open":
                self._state = "open"
                self._opened_at = self._clock()
                return
            self._failures += 1
            if self._failures >= self.fails:
                self._state = "open"
                self._opened_at = self._clock()


class TTLCache:
    """Cache bounded theo kích thước + TTL; key do caller băm, value không chứa raw query."""

    def __init__(self, maxsize: int = 256, ttl_s: float = 300.0,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.maxsize = max(0, int(maxsize))
        self.ttl_s = max(0.0, float(ttl_s))
        self._clock = clock
        self._lock = threading.Lock()
        self._data: OrderedDict[Hashable, tuple[float, object]] = OrderedDict()

    def get(self, key: Hashable) -> object | None:
        if self.maxsize == 0 or self.ttl_s == 0:
            return None
        now = self._clock()
        with self._lock:
            entry = self._data.get(key)
            if entry is None:
                return None
            stored_at, value = entry
            if now - stored_at >= self.ttl_s:
                self._data.pop(key, None)
                return None
            self._data.move_to_end(key)
            return value

    def set(self, key: Hashable, value: object) -> None:
        if self.maxsize == 0 or self.ttl_s == 0:
            return
        with self._lock:
            self._data[key] = (self._clock(), value)
            self._data.move_to_end(key)
            while len(self._data) > self.maxsize:
                self._data.popitem(last=False)

    def clear(self) -> None:
        with self._lock:
            self._data.clear()

    def __len__(self) -> int:
        with self._lock:
            return len(self._data)

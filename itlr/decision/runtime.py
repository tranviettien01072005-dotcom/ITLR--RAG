"""Runtime seam: mode off/shadow/assist, lazy client, calibration, activation.

`off` không tạo client và không gửi request mạng. Lỗi cấu hình/backend luôn rơi về baseline;
không có exception nào từ module này được phép làm hỏng `/api/chat`.
"""

from __future__ import annotations

import json
import logging
import math
import os
import threading
from pathlib import Path

from itlr import config as itlr_config
from itlr.decision.client import DecisionClient
from itlr.decision.contracts import (
    DIRECT_LABELS,
    QUESTION_VERSION,
    DecisionConfig,
    DecisionConfigError,
    DecisionResult,
)
from itlr.decision.policy import calibrate_and_accept
from itlr.observability import metrics as obs

logger = logging.getLogger("itlr.decision")

_MODES = {"off", "shadow", "assist"}
_LOCK = threading.RLock()
_CLIENT: DecisionClient | None = None
_CLIENT_FAILED = False
_WARNED: set[str] = set()


def _warn_once(key: str, message: str, *args) -> None:
    if key not in _WARNED:
        _WARNED.add(key)
        logger.warning(message, *args)


def mode() -> str:
    raw = str(os.environ.get("ITLR_DECISION_MODE", "off")).strip().lower()
    if raw in _MODES:
        return raw
    _warn_once(f"mode:{raw}", "ITLR_DECISION_MODE=%r không hợp lệ — dùng off", raw)
    return "off"


def enabled() -> bool:
    return mode() != "off"


def _env_int(name: str, default: int, low: int, high: int) -> int:
    try:
        value = int(str(os.environ.get(name, "")).strip() or default)
    except (TypeError, ValueError):
        return default
    return value if low <= value <= high else default


def _env_float(name: str, default: float, low: float, high: float) -> float:
    try:
        value = float(str(os.environ.get(name, "")).strip() or default)
    except (TypeError, ValueError):
        return default
    return value if low <= value <= high else default


def _load_calibration() -> dict:
    path = Path(os.environ.get("ITLR_DECISION_CALIBRATION")
                or (itlr_config.ROOT / "configs" / "jev_decision_calibration.json"))
    if not path.is_file():
        raise DecisionConfigError(f"không có calibration: {path}")
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise DecisionConfigError(f"calibration không đọc được: {type(exc).__name__}") from exc
    if not isinstance(data, dict):
        raise DecisionConfigError("calibration phải là object")
    return data


def calibration_identity(data: dict) -> tuple[str, str, str]:
    if data.get("question_version") != QUESTION_VERSION:
        raise DecisionConfigError("calibration thiếu hoặc sai question_version")
    model = data.get("model")
    version = data.get("version")
    if data.get("provider") != "typesafe" or not all(isinstance(v, str) and v.strip() for v in (model, version)):
        raise DecisionConfigError("Jev calibration requires provider, model and version")
    requested_model = os.environ.get("ITLR_DECISION_MODEL") or model
    if requested_model != model or model != "jev-1.14.0":
        raise DecisionConfigError("model differs from evaluated Jev version")
    if os.environ.get("ITLR_DECISION_DIGEST"):
        raise DecisionConfigError("Jev does not expose model digests; remove legacy configuration")
    return model, "", version


def load_config() -> DecisionConfig:
    current = mode()
    if current == "off":
        return DecisionConfig(mode="off")

    data = _load_calibration()
    model, digest, version = calibration_identity(data)
    if current == "assist" and data.get("serving_approved") is not True:
        raise DecisionConfigError("Jev assist requires a passing held-out evaluation")
    endpoint = os.environ.get("ITLR_DECISION_URL") or "https://api.typesafe.ai"
    if endpoint.rstrip("/") != "https://api.typesafe.ai":
        raise DecisionConfigError("Typesafe credentials require the official HTTPS origin")
    key = os.environ.get("TYPESAFE_API_KEY", "").strip()
    if not key:
        raise DecisionConfigError("TYPESAFE_API_KEY is required")
    raw_thresholds = data.get("thresholds")
    if not isinstance(raw_thresholds, dict) or (current == "assist" and not raw_thresholds):
        raise DecisionConfigError("calibration thiếu thresholds")
    thresholds: dict[str, float] = {}
    for label, value in raw_thresholds.items():
        if label not in DIRECT_LABELS:
            raise DecisionConfigError(f"threshold cho nhãn ngoài allowlist: {label}")
        try:
            number = float(value)
        except (TypeError, ValueError) as exc:
            raise DecisionConfigError(f"threshold không phải số: {label}") from exc
        if not 0.0 <= number <= 1.0:
            raise DecisionConfigError(f"threshold ngoài [0,1]: {label}")
        thresholds[label] = number

    raw_labels = os.environ.get("ITLR_DECISION_ALLOWLIST")
    if raw_labels is None:
        raw_labels = ",".join(data.get("assist_labels") or sorted(DIRECT_LABELS))
    assist_labels = frozenset(x.strip() for x in raw_labels.split(",") if x.strip())
    if not assist_labels <= DIRECT_LABELS:
        raise DecisionConfigError("assist_labels chứa nhãn ngoài DIRECT_LABELS")

    temperature = float(data.get("temperature", 1.0))
    min_margin = float(data.get("min_margin", 0.05))
    if not math.isfinite(temperature) or temperature <= 0:
        raise DecisionConfigError("temperature phải hữu hạn và > 0")
    if not 0.0 <= min_margin <= 1.0:
        raise DecisionConfigError("min_margin ngoài [0,1]")

    return DecisionConfig(
        mode=current,
        base_url=endpoint,
        model=model,
        model_digest=digest,
        api_key=key,
        timeout_ms=_env_int("ITLR_DECISION_TIMEOUT_MS", 350, 50, 2000),
        queue_wait_ms=_env_int("ITLR_DECISION_QUEUE_WAIT_MS", 50, 0, 1000),
        cache_size=_env_int("ITLR_DECISION_CACHE_SIZE", 256, 0, 4096),
        cache_ttl_s=_env_float("ITLR_DECISION_CACHE_TTL_S", 300.0, 0.0, 86400.0),
        circuit_fails=_env_int("ITLR_DECISION_CIRCUIT_FAILS", 5, 1, 100),
        circuit_cooldown_s=_env_float("ITLR_DECISION_CIRCUIT_COOLDOWN_S", 30.0, 1.0, 600.0),
        question_version=QUESTION_VERSION,
        calibration_version=version,
        temperature=temperature,
        thresholds=thresholds,
        min_margin=min_margin,
        assist_labels=assist_labels,
    )


def _get_client() -> DecisionClient | None:
    global _CLIENT, _CLIENT_FAILED
    with _LOCK:
        if _CLIENT is not None:
            return _CLIENT
        if _CLIENT_FAILED:
            return None
        try:
            cfg = load_config()
            _CLIENT = DecisionClient(cfg)
        except Exception as exc:  # noqa: BLE001 - POC optional, không được chết app
            _CLIENT_FAILED = True
            logger.warning("decision disabled: %s", type(exc).__name__)
            return None
        return _CLIENT


def classify(query: str) -> DecisionResult | None:
    """Gọi backend + policy. Trả None khi off/lỗi/circuit/bận; không raise."""
    if mode() == "off" or not query or not query.strip():
        return None
    client = _get_client()
    if client is None:
        return None
    try:
        result = client.decide(query)
        if result is None:
            return None
        result = calibrate_and_accept(result, client.config)
    except Exception as exc:  # noqa: BLE001 - tuyệt đối không làm hỏng chat
        logger.warning("decision classify error: %s", type(exc).__name__)
        return None
    if result.accepted:
        obs.observe_decision_accepted(result.label)
    else:
        obs.observe_decision_abstain(result.abstain_reason or "unknown")
    return result


def activate(result: DecisionResult | None, query: str) -> tuple[str, dict] | None:
    """Chỉ assist mới đổi nhãn; slot thiếu → abstain về baseline."""
    if mode() != "assist" or result is None or not result.accepted:
        return None
    from itlr.chatbot.intent_router import slots_for_intent

    try:
        slots = slots_for_intent(result.label, query)
    except Exception as exc:  # noqa: BLE001 - slot extraction lỗi không được làm hỏng chat
        logger.warning("decision slot gate error: %s", type(exc).__name__)
        return None
    if slots is None:
        obs.observe_decision_abstain("missing_slot")
        logger.info("decision abstain: missing slot for %s", result.label)
        return None
    return result.label, slots


def startup() -> None:
    """Kiểm kết nối Typesafe Jev khi API khởi động ở chế độ shadow hoặc assist."""
    if mode() == "off":
        return
    client = _get_client()
    if client is not None:
        client.health()


def shutdown() -> None:
    global _CLIENT, _CLIENT_FAILED
    with _LOCK:
        if _CLIENT is not None:
            _CLIENT.close()
        _CLIENT = None
        _CLIENT_FAILED = False


def reset() -> None:
    """Test-only: xoá singleton + cache để đọc lại env/calibration."""
    shutdown()
    with _LOCK:
        _WARNED.clear()

"""HTTP client tối thiểu cho Ollaya `/api/decide`.

Một decision mỗi request, một inference đồng thời (queue chờ rất ngắn), không retry
inline. Mọi lỗi hạ tầng trả `None` để caller rơi về baseline; lỗi không bao giờ chứa
raw query trong log/metric.
"""

from __future__ import annotations

import asyncio
import hashlib
import logging
import threading
import time
from typing import Hashable

import httpx

from eval.legacy_laya.contracts import (
    QUESTION,
    DecisionConfig,
    DecisionContractError,
    DecisionResult,
    parse_decision,
)
from itlr.decision.policy import CircuitBreaker, TTLCache
from itlr.observability import metrics as obs

logger = logging.getLogger("itlr.decision")

_SCOPE = "chat.intent"


class DecisionClient:
    def __init__(self, config: DecisionConfig, *, http: httpx.Client | None = None,
                 clock=time.monotonic) -> None:
        self._injected_http = http
        self.config = config
        self._clock = clock
        self._circuit = CircuitBreaker(config.circuit_fails, config.circuit_cooldown_s,
                                       clock=clock)
        self._cache = TTLCache(config.cache_size, config.cache_ttl_s, clock=clock)
        self._sem = threading.BoundedSemaphore(1)
        self._http = http or httpx.Client(
            base_url=config.base_url.rstrip("/"),
            timeout=httpx.Timeout(0.1, read=config.timeout_s, write=config.timeout_s, pool=0.1),
            trust_env=False,
            headers=({"Authorization": f"Bearer {config.api_key}"} if config.api_key else {}),
        )

    @property
    def circuit_state(self) -> str:
        return self._circuit.state

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.config.api_key}"} if self.config.api_key else {}

    def health(self) -> bool:
        """Kiểm tra model/digest đang phục vụ; không mở circuit khi lỗi."""
        try:
            response = self._http.get("/api/tags", headers=self._headers(), timeout=1.0)
            response.raise_for_status()
            models = response.json().get("models")
        except Exception as exc:  # noqa: BLE001 - startup probe không được làm chết app
            logger.warning("decision health: không đọc được /api/tags (%s)", type(exc).__name__)
            return False
        if not isinstance(models, list) or not all(isinstance(model, dict) for model in models):
            logger.warning("decision health: danh sách model không hợp lệ")
            return False
        base = self.config.model.split("@", 1)[0]
        match = next((m for m in models if m.get("name") == base or m.get("model") == base), None)
        if match is None:
            logger.warning("decision health: model %s chưa có trên sidecar", base)
            return False
        digest = str(match.get("digest") or "")
        if self.config.model_digest and digest != self.config.model_digest:
            logger.error("decision health: digest lệch pin (expected %s…, got %s…)",
                         self.config.model_digest[:12], digest[:12])
            return False
        logger.info("decision health: %s digest=%s… backend=onnx", base, digest[:12])
        return True

    def _cache_key(self, state: str) -> str:
        digest = hashlib.sha256()
        for part in (_SCOPE, self.config.question_version, self.config.calibration_version,
                     self.config.model, self.config.model_digest, state):
            digest.update(str(part).encode("utf-8"))
            digest.update(b"\x1f")
        return digest.hexdigest()

    async def _post(self, state: str, deadline: float):
        remaining = max(0.001, deadline - time.monotonic())
        payload = {"model": self.config.model.split('@', 1)[0] + '@sha256:' + self.config.model_digest.removeprefix('sha256:'),
                   "state": state, "questions": QUESTION, "extras": ["laya"]}
        headers = {**self._headers(), "X-Ollaya-Timeout-Ms": str(max(1, int(remaining * 1000)))}
        async with asyncio.timeout(remaining):
            # MockTransport injection keeps existing deterministic fault tests local.
            transport = self._injected_http._transport if self._injected_http is not None else None
            async with httpx.AsyncClient(base_url=self.config.base_url.rstrip('/'),
                    transport=transport, trust_env=False, timeout=remaining) as client:
                response = await client.post('/api/decide', headers=headers, json=payload)
                if time.monotonic() >= deadline:
                    raise TimeoutError('decision deadline exceeded')
                return response

    def decide(self, state: str) -> DecisionResult | None:
        if not state or not state.strip():
            return None
        deadline = time.monotonic() + self.config.timeout_s
        if not self._circuit.allow():
            obs.observe_decision_request(self.config.mode, "circuit_open")
            obs.set_decision_circuit(True)
            return None
        obs.set_decision_circuit(False)

        key: Hashable = self._cache_key(state)
        cached = self._cache.get(key)
        if cached is not None:
            obs.observe_decision_request(self.config.mode, "cache")
            obs.observe_decision_latency(self.config.mode, "hit", 0.0)
            self._circuit.record_success()
            return DecisionResult(**{**cached.__dict__, "cache_hit": True, "elapsed_ms": 0.0})

        wait = min(self.config.queue_wait_ms / 1000.0, deadline - time.monotonic())
        if not self._sem.acquire(timeout=max(0., wait)):
            if self._circuit.state == "half_open":
                self._circuit.record_failure()
            obs.observe_decision_request(self.config.mode, "busy")
            return None
        started = self._clock()
        try:
            with asyncio.Runner() as runner:
                response = runner.run(self._post(state, deadline))
            elapsed_ms = (self._clock() - started) * 1000.0
            response.raise_for_status()
            result = parse_decision(response.json(), config=self.config, elapsed_ms=elapsed_ms)
            if time.monotonic() >= deadline:
                raise TimeoutError("decision deadline exceeded during parsing")
        except (httpx.TimeoutException, TimeoutError):
            self._fail("timeout", started)
            return None
        except httpx.HTTPStatusError as exc:
            status = exc.response.status_code
            # 5xx/429 = hạ tầng; 4xx = request/contract (không mở circuit toàn cục).
            self._fail(f"http_{status // 100}xx", started,
                       count_failure=(status >= 500 or status == 429))
            return None
        except httpx.TransportError:
            self._fail("transport", started)
            return None
        except DecisionContractError:
            self._fail("contract", started, count_failure=False)
            return None
        except ValueError:
            self._fail("contract", started, count_failure=False)
            return None
        except Exception as exc:  # noqa: BLE001 - fallback phải luôn còn
            logger.warning("decision unexpected error: %s", type(exc).__name__)
            self._fail("error", started)
            return None
        finally:
            self._sem.release()

        self._circuit.record_success()
        obs.set_decision_circuit(False)
        self._cache.set(key, result)
        obs.observe_decision_request(self.config.mode, "ok")
        obs.observe_decision_latency(self.config.mode, "miss", (elapsed_ms / 1000.0))
        return result

    def _fail(self, outcome: str, started: float, *, count_failure: bool = True) -> None:
        if count_failure or self._circuit.state == "half_open":
            self._circuit.record_failure()
        obs.observe_decision_request(self.config.mode, outcome)
        obs.observe_decision_latency(self.config.mode, "miss", max(0.0, self._clock() - started))
        obs.set_decision_circuit(self._circuit.state == "open")
        logger.warning("decision backend %s — fallback baseline", outcome)

    def close(self) -> None:
        try:
            self._http.close()
        finally:
            self._cache.clear()

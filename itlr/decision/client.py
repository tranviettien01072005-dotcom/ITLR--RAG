"""HTTP client cho Typesafe Jev `/v1/systemone`.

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

from itlr.decision.contracts import (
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
        self._tls = httpx.create_ssl_context(trust_env=False) if http is None else True
        self.config = config
        self._clock = clock
        self._circuit = CircuitBreaker(config.circuit_fails, config.circuit_cooldown_s,
                                       clock=clock)
        self._cache = TTLCache(config.cache_size, config.cache_ttl_s, clock=clock)
        self._sem = threading.BoundedSemaphore(1)

    @property
    def circuit_state(self) -> str:
        return self._circuit.state

    def _headers(self) -> dict[str, str]:
        return {"Authorization": f"Bearer {self.config.api_key}"} if self.config.api_key else {}

    def health(self) -> bool:
        """Check authentication/catalog only; each inference verifies the exact model.

        The hosted catalog may list only aliases, not every callable version.
        This probe is not checkpoint integrity attestation.
        """
        try:
            with asyncio.Runner() as runner:
                response = runner.run(self._request("GET", "/v1/models", time.monotonic() + 1.0))
            response.raise_for_status()
            models = response.json().get("models")
            return (isinstance(models, list) and bool(models)
                    and all(isinstance(m, dict) and isinstance(m.get("name"), str)
                            and bool(m["name"]) for m in models))
        except Exception as exc:  # noqa: BLE001 - optional backend
            logger.warning("decision catalog unavailable: %s", type(exc).__name__)
            return False

    def _cache_key(self, state: str) -> str:
        digest = hashlib.sha256()
        for part in (_SCOPE, self.config.question_version, self.config.calibration_version,
                     self.config.model, self.config.model_digest, state):
            digest.update(str(part).encode("utf-8"))
            digest.update(b"\x1f")
        return digest.hexdigest()

    async def _post(self, state: str, deadline: float):
        payload = {"model": self.config.model, "state": state, "questions": QUESTION}
        return await self._request("POST", "/v1/systemone", deadline, payload)

    async def _request(self, method: str, path: str, deadline: float, payload=None):
        remaining = max(0.001, deadline - time.monotonic())
        headers = self._headers()
        async with asyncio.timeout(remaining):
            # MockTransport injection keeps existing deterministic fault tests local.
            transport = self._injected_http._transport if self._injected_http is not None else None
            async with httpx.AsyncClient(base_url=self.config.base_url.rstrip('/'),
                    transport=transport, trust_env=False, verify=self._tls, timeout=remaining) as client:
                async with client.stream(method, path, headers=headers, json=payload) as response:
                    body = bytearray()
                    async for chunk in response.aiter_bytes():
                        body.extend(chunk)
                        if len(body) > 65536:
                            raise DecisionContractError("decision response exceeds size limit")
                    # aiter_bytes already decoded content-encoding; do not decode it twice.
                    response = httpx.Response(response.status_code,
                                              content=bytes(body), request=response.request)
                if time.monotonic() >= deadline:
                    raise TimeoutError('decision deadline exceeded')
                return response

    def decide(self, state: str) -> DecisionResult | None:
        if not isinstance(state, str) or not state.strip() or len(state) > 12000:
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
                       count_failure=(status >= 500 or status in (401, 403, 429)))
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
            if self._injected_http is not None:
                self._injected_http.close()
        finally:
            self._cache.clear()

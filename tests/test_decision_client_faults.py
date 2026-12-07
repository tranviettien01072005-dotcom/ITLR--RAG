"""Client/fault-injection tests: timeout, circuit, cache, busy, late response, runtime."""

import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import httpx
import pytest

from eval.legacy_laya.client import DecisionClient
from eval.legacy_laya.contracts import QUESTION_LABELS, QUESTION_VERSION, DecisionConfig
from eval.legacy_laya import runtime


def valid_payload(model="laya:multilingual"):
    probs = {label: 0.0 for label in QUESTION_LABELS}
    probs["debug"] = 0.8
    probs["howto"] = 0.1
    probs["definition"] = 0.1
    return {
        "model": model,
        "answers": {"intent": {"type": "choice", "choice": "debug",
                               "probabilities": probs}},
        "usage": {"input_tokens": 10, "output_tokens": 0},
        "state_truncated": False,
        "eval_duration": 5_000_000,
    }


def cfg(**overrides):
    base = dict(mode="shadow", model="laya:multilingual", model_digest="digest",
                timeout_ms=200, queue_wait_ms=50, cache_size=8, cache_ttl_s=60,
                question_version=QUESTION_VERSION, calibration_version="t",
                thresholds={"debug": 0.5}, min_margin=0.05,
                assist_labels=frozenset({"debug"}))
    base.update(overrides)
    return DecisionConfig(**base)


def client_with(handler, **overrides):
    transport = httpx.MockTransport(handler)
    http = httpx.Client(transport=transport, base_url="http://test", trust_env=False)
    return DecisionClient(cfg(**overrides), http=http)


def test_success_and_cache_hit_without_second_http_call():
    calls = []

    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(200, json=valid_payload())

    client = client_with(handler)
    first = client.decide("Docker lỗi gì?")
    second = client.decide("Docker lỗi gì?")
    assert first is not None and first.label == "debug"
    assert second is not None and second.cache_hit is True and second.elapsed_ms == 0.0
    assert calls.count("/api/decide") == 1
    client.close()


def test_cache_key_preserves_diacritics_negation_and_code_tokens():
    client = client_with(lambda request: httpx.Response(200, json=valid_payload()),
                         cache_size=0)
    keys = {client._cache_key(text) for text in
            ("Docker là gì", "docker la gi", "không dùng Docker", "dùng Docker",
             "x.split()", "x split")}
    assert len(keys) == 6
    assert client._cache_key("Docker là gì") == client._cache_key("Docker là gì")
    client.close()


def test_errors_are_not_cached_and_circuit_opens_after_five():
    calls = []

    def handler(request):
        calls.append(1)
        return httpx.Response(500, json={"error": "down"})

    client = client_with(handler)
    for _ in range(6):
        assert client.decide(f"q{_}") is None
    assert len(calls) == 5, "circuit phải mở sau 5 lỗi, không gọi thêm"
    assert client.circuit_state == "open"
    client.close()


def test_4xx_contract_errors_do_not_open_circuit():
    calls = []

    def handler(request):
        calls.append(1)
        if len(calls) <= 6:
            return httpx.Response(422, json={"code": "STATE_TRUNCATED"})
        return httpx.Response(200, json=valid_payload())

    client = client_with(handler)
    for i in range(6):
        assert client.decide(f"q{i}") is None
    assert client.circuit_state == "closed"
    assert client.decide("ok") is not None
    client.close()


def test_contract_error_falls_back_without_retry():
    calls = []

    def handler(request):
        calls.append(1)
        body = valid_payload()
        body["answers"]["intent"]["choice"] = "unknown"
        return httpx.Response(200, json=body)

    client = client_with(handler)
    assert client.decide("q") is None
    assert len(calls) == 1
    client.close()


def test_read_timeout_is_not_retried():
    calls = []

    def handler(request):
        calls.append(1)
        raise httpx.ReadTimeout("slow", request=request)

    client = client_with(handler)
    assert client.decide("q") is None
    assert len(calls) == 1
    client.close()


def test_health_rejects_digest_mismatch():
    def handler(request):
        return httpx.Response(200, json={"models": [
            {"name": "laya:multilingual", "model": "laya:multilingual",
             "digest": "different"}]})

    client = client_with(handler, model_digest="pinned")
    assert client.health() is False
    client.close()


def test_health_accepts_matching_digest():
    def handler(request):
        return httpx.Response(200, json={"models": [
            {"name": "laya:multilingual", "model": "laya:multilingual",
             "digest": "pinned"}]})

    client = client_with(handler, model_digest="pinned")
    assert client.health() is True
    client.close()


def test_second_concurrent_call_is_busy_not_queued_unbounded():
    entered = threading.Event()
    release = threading.Event()

    def handler(request):
        entered.set()
        assert release.wait(2)
        return httpx.Response(200, json=valid_payload())

    client = client_with(handler, queue_wait_ms=0)
    results = {}

    def first():
        results["first"] = client.decide("first")

    thread = threading.Thread(target=first)
    thread.start()
    assert entered.wait(2)
    results["second"] = client.decide("second")
    release.set()
    thread.join(2)
    assert results["first"] is not None
    assert results["second"] is None
    client.close()


# ------------------------------------------------------- real HTTP: late response

class _Handler(BaseHTTPRequestHandler):
    hits = 0
    delay = 0.3

    def log_message(self, *args):  # noqa: D401 - silence test server
        return

    def do_GET(self):
        self._json(200, {"models": [{"name": "laya:multilingual",
                                     "model": "laya:multilingual", "digest": "digest"}]})

    def do_POST(self):
        length = int(self.headers.get("Content-Length") or 0)
        self.rfile.read(length)
        type(self).hits += 1
        time.sleep(type(self).delay)
        self._json(200, valid_payload())

    def _json(self, status, body):
        data = json.dumps(body).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)


@pytest.fixture()
def http_server():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    _Handler.hits = 0
    _Handler.delay = 0.3
    try:
        yield f"http://127.0.0.1:{server.server_port}"
    finally:
        server.shutdown()
        server.server_close()
        thread.join(2)


def test_timeout_discards_late_result_and_recovers(http_server):
    client = client_with(lambda request: httpx.Response(200, json=valid_payload()),
                         base_url=http_server, timeout_ms=100, cache_size=0)
    # MockTransport không dùng base_url; tạo client thật cho test này.
    client.close()
    client = DecisionClient(cfg(base_url=http_server, timeout_ms=100, cache_size=0))
    started = time.perf_counter()
    assert client.decide("slow") is None
    assert (time.perf_counter() - started) < 1.0
    assert _Handler.hits == 1
    time.sleep(0.4)  # server hoàn tất forward pass dù client đã ngắt
    assert _Handler.hits == 1
    _Handler.delay = 0.0
    result = client.decide("fast")
    assert result is not None and result.label == "debug"
    client.close()


# --------------------------------------------------------------------- runtime

def test_off_mode_never_builds_client(monkeypatch):
    monkeypatch.setenv("ITLR_DECISION_MODE", "off")
    runtime.reset()
    monkeypatch.setattr(runtime, "DecisionClient",
                        lambda *a, **k: (_ for _ in ()).throw(AssertionError("no client")))
    assert runtime.classify("bất kỳ") is None
    runtime.reset()


def test_invalid_mode_falls_back_to_off(monkeypatch):
    monkeypatch.setenv("ITLR_DECISION_MODE", "sometimes")
    runtime.reset()
    assert runtime.mode() == "off"
    runtime.reset()


def _write_calibration(tmp_path: Path, **overrides):
    data = {
        "version": "test-1", "model": "laya:multilingual", "model_digest": "digest",
        "question_version": QUESTION_VERSION, "temperature": 1.0, "min_margin": 0.05,
        "assist_labels": ["debug"], "thresholds": {"debug": 0.5},
    }
    data.update(overrides)
    path = tmp_path / "cal.json"
    path.write_text(json.dumps(data), encoding="utf-8")
    return path


def test_load_config_requires_matching_question_and_digest(monkeypatch, tmp_path):
    monkeypatch.setenv("ITLR_DECISION_MODE", "shadow")
    monkeypatch.setenv("ITLR_DECISION_CALIBRATION", str(_write_calibration(tmp_path)))
    runtime.reset()
    cfg = runtime.load_config()
    assert cfg.mode == "shadow" and cfg.model_digest == "digest"
    assert cfg.thresholds["debug"] == 0.5

    monkeypatch.setenv("ITLR_DECISION_CALIBRATION",
                       str(_write_calibration(tmp_path, question_version="other")))
    runtime.reset()
    with pytest.raises(runtime.DecisionConfigError):
        runtime.load_config()
    runtime.reset()


def test_load_config_rejects_threshold_outside_allowlist(monkeypatch, tmp_path):
    monkeypatch.setenv("ITLR_DECISION_MODE", "shadow")
    monkeypatch.setenv("ITLR_DECISION_CALIBRATION",
                       str(_write_calibration(tmp_path, thresholds={"career_path": 0.5})))
    runtime.reset()
    with pytest.raises(runtime.DecisionConfigError):
        runtime.load_config()
    runtime.reset()


def test_activate_only_assists_and_requires_slots(monkeypatch):
    from eval.legacy_laya.contracts import DecisionResult

    result = DecisionResult(
        label="debug", probabilities={"debug": 1.0}, p_max=1.0, margin=1.0,
        accepted=True, abstain_reason=None, model="m", model_digest="d",
        question_version=QUESTION_VERSION, calibration_version="t", backend="b",
        elapsed_ms=1.0)
    monkeypatch.setattr(runtime, "mode", lambda: "shadow")
    assert runtime.activate(result, "AttributeError") is None
    monkeypatch.setattr(runtime, "mode", lambda: "assist")
    monkeypatch.setattr("itlr.chatbot.intent_router.slots_for_intent", lambda *a: {})
    assert runtime.activate(result, "AttributeError") == ("debug", {})
    monkeypatch.setattr("itlr.chatbot.intent_router.slots_for_intent", lambda *a: None)
    assert runtime.activate(result, "CORS") is None


def test_inference_pins_model_digest():
    seen = []
    client = client_with(lambda r: seen.append(json.loads(r.content)) or httpx.Response(200, json=valid_payload()))
    try:
        assert client.decide('pin') is not None
        assert seen[0]['model'] == 'laya:multilingual@sha256:digest'
    finally:
        client.close()


def test_half_open_contract_error_can_probe_again():
    now = [0.0]
    responses = [500, 200, 200]
    def handler(request):
        n = responses.pop(0)
        return httpx.Response(n, json={} if len(responses) == 1 else valid_payload())
    http = httpx.Client(base_url='http://test', transport=httpx.MockTransport(handler))
    client = DecisionClient(cfg(circuit_fails=1, circuit_cooldown_s=1, cache_size=0), http=http, clock=lambda: now[0])
    try:
        assert client.decide('one') is None
        now[0] = 2
        assert client.decide('two') is None
        now[0] = 4
        assert client.decide('three') is not None
    finally:
        client.close()


def test_total_deadline_rejects_trickling_body():
    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *args): pass
        def do_POST(self):
            self.rfile.read(int(self.headers['Content-Length']))
            body = json.dumps(valid_payload()).encode()
            self.send_response(200)
            self.send_header('Content-Length', str(len(body)))
            self.end_headers()
            try:
                for i in range(0, len(body), max(1, len(body)//12)):
                    self.wfile.write(body[i:i+max(1, len(body)//12)])
                    self.wfile.flush()
                    time.sleep(.025)
            except (BrokenPipeError, ConnectionResetError): pass
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    server.daemon_threads = True
    threading.Thread(target=server.serve_forever, daemon=True).start()
    client = DecisionClient(cfg(base_url=f'http://127.0.0.1:{server.server_port}', timeout_ms=100, cache_size=0))
    try:
        started = time.monotonic()
        assert client.decide('trickle') is None
        assert time.monotonic() - started < .25
    finally:
        client.close(); server.shutdown(); server.server_close()


@pytest.mark.parametrize("models", [[None], {"unexpected": {}}, "not a list", 1])
def test_health_rejects_malformed_sidecar_model_list(models):
    client = client_with(lambda request: httpx.Response(200, json={"models": models}))
    try:
        assert client.health() is False
        assert client.circuit_state == "closed"
    finally:
        client.close()


def test_admission_wait_is_bounded_by_total_deadline(monkeypatch):
    client = client_with(lambda request: httpx.Response(200, json=valid_payload()),
                         timeout_ms=50, queue_wait_ms=500)
    waits = []
    def unavailable(*, timeout):
        waits.append(timeout)
        return False
    monkeypatch.setattr(client._sem, "acquire", unavailable)
    try:
        assert client.decide("queued") is None
        assert 0 <= waits[0] <= .05
    finally:
        client.close()


@pytest.mark.parametrize(("changed", "overrides"), [
    ({"ITLR_DECISION_DIGEST": "different"}, {}),
    ({"ITLR_DECISION_MODEL": "another-checkpoint"}, {}),
    ({}, {"question_version": ""}),
    ({}, {"version": ""}),
])
def test_calibration_is_bound_to_question_checkpoint_and_version(monkeypatch, tmp_path, changed, overrides):
    monkeypatch.setenv("ITLR_DECISION_MODE", "assist")
    monkeypatch.setenv("ITLR_DECISION_CALIBRATION", str(_write_calibration(tmp_path, **overrides)))
    for key, value in changed.items():
        monkeypatch.setenv(key, value)
    with pytest.raises(runtime.DecisionConfigError):
        runtime.load_config()

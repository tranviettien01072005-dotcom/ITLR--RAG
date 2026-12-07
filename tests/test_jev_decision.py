"""Typesafe transport contract and failures, never calls the paid provider."""

import json
from dataclasses import replace

import httpx
import pytest

from itlr.decision import runtime
from itlr.decision.client import DecisionClient
from itlr.decision.contracts import (
    DecisionConfig,
    DecisionContractError,
    QUESTION_LABELS,
    parse_decision,
)


def payload():
    return {
        "model": "jev-1.14.0",
        "answers": {
            "intent": {
                "type": "choice",
                "choice": "debug",
                "confidence": 1.0,
                "probabilities": {k: float(k == "debug") for k in QUESTION_LABELS},
            }
        },
        "usage": {"input_tokens": 500, "output_tokens": 86},
    }


def config(**kw):
    return replace(
        DecisionConfig(mode="shadow", model="jev-1.14.0", api_key="fixture-secret"),
        **kw,
    )


def test_jev_real_wire_shape_without_fabricated_digest_or_truncation():
    result = parse_decision(payload(), config=config(), elapsed_ms=123)
    assert result.label == "debug" and not result.accepted
    assert result.model_digest == "" and result.eval_ms is None
    assert result.confidence == 1.0 and result.backend == "typesafe-api"


@pytest.mark.parametrize(
    "mutate",
    [
        lambda d: d.update(model="jev-2.0.0"),
        lambda d: d["answers"]["intent"].update(confidence=float("nan")),
        lambda d: d["answers"]["intent"].update(confidence=True),
        lambda d: d["answers"]["intent"].pop("confidence"),
        lambda d: d["answers"]["intent"].update(choice="admin"),
        lambda d: d["answers"]["intent"]["probabilities"].pop("other"),
        lambda d: d["answers"]["intent"]["probabilities"].update(debug=-1),
        lambda d: d["answers"]["intent"]["probabilities"].update(debug=1.01),
        lambda d: d["answers"]["intent"]["probabilities"].update(debug=0.97),
        lambda d: d["answers"]["intent"]["probabilities"].update(debug=0.49, other=0.51),
        lambda d: d["usage"].update(input_tokens=True),
        lambda d: d["usage"].update(input_tokens=-1),
        lambda d: d["usage"].pop("input_tokens"),
        lambda d: d["usage"].update(output_tokens=-1),
        lambda d: d.update(state_truncated=True),
    ],
)
def test_rejects_untrusted_contract(mutate):
    data = payload()
    mutate(data)
    with pytest.raises(DecisionContractError):
        parse_decision(data, config=config(), elapsed_ms=1)


def test_pinned_request_auth_bounded_input_and_cache():
    calls = []

    def handler(r):
        calls.append(r)
        assert str(r.url) == "https://api.typesafe.ai/v1/systemone"
        assert r.headers["Authorization"] == "Bearer fixture-secret"
        body = json.loads(r.content)
        assert (
            set(body) == {"model", "state", "questions"}
            and body["model"] == "jev-1.14.0"
        )
        assert "X-Ollaya-Timeout-Ms" not in r.headers
        return httpx.Response(200, json=payload())

    http = httpx.Client(transport=httpx.MockTransport(handler))
    with_client = DecisionClient(config(), http=http)
    try:
        assert with_client.decide("Docker traceback").label == "debug"
        assert with_client.decide("Docker traceback").cache_hit
        assert with_client.decide("x" * 12001) is None
        assert len(calls) == 1
    finally:
        with_client.close()


def test_serving_client_does_not_allocate_unused_sync_transport(monkeypatch):
    monkeypatch.setattr(httpx, "Client", lambda **_: pytest.fail("unused sync client"))
    client = DecisionClient(config())
    client.close()


@pytest.mark.parametrize("status", [401, 403, 429, 500])
def test_provider_failure_falls_back_without_retry_or_secret_log(status, caplog):
    calls = []

    def handler(r):
        calls.append(r)
        return httpx.Response(status, text="fixture-secret private query")

    client = DecisionClient(
        config(circuit_fails=1),
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    try:
        assert client.decide("private query") is None
        assert len(calls) == 1
        assert (
            "fixture-secret" not in caplog.text and "private query" not in caplog.text
        )
        assert client.circuit_state == "open"
    finally:
        client.close()


def test_redirect_never_forwards_credentials():
    calls = []

    def handler(r):
        calls.append(r)
        return httpx.Response(307, headers={"Location": "https://other.example/"})

    client = DecisionClient(
        config(), http=httpx.Client(transport=httpx.MockTransport(handler))
    )
    try:
        assert client.decide("test") is None
        assert len(calls) == 1
    finally:
        client.close()


def test_runtime_uses_jev_and_no_legacy_calibration(monkeypatch):
    monkeypatch.setenv("ITLR_DECISION_MODE", "shadow")
    monkeypatch.setenv("TYPESAFE_API_KEY", "fixture-secret")
    monkeypatch.delenv("ITLR_DECISION_CALIBRATION", raising=False)
    c = runtime.load_config()
    assert c.model == "jev-1.14.0" and c.base_url == "https://api.typesafe.ai"
    assert c.model_digest == "" and c.temperature == 1.0 and c.thresholds == {}
    assert c.api_key == "fixture-secret" and "fixture-secret" not in repr(c)


def test_assist_without_jev_evaluation_fails_closed(monkeypatch):
    monkeypatch.setenv("ITLR_DECISION_MODE", "assist")
    monkeypatch.setenv("TYPESAFE_API_KEY", "fixture-secret")
    monkeypatch.delenv("ITLR_DECISION_CALIBRATION", raising=False)
    with pytest.raises(runtime.DecisionConfigError):
        runtime.load_config()


@pytest.mark.parametrize(
    "url",
    [
        "http://api.typesafe.ai",
        "https://evil.example",
        "https://api.typesafe.ai@evil.example",
    ],
)
def test_runtime_rejects_credential_exfiltration_url(monkeypatch, url):
    monkeypatch.setenv("ITLR_DECISION_MODE", "shadow")
    monkeypatch.setenv("TYPESAFE_API_KEY", "fixture-secret")
    monkeypatch.setenv("ITLR_DECISION_URL", url)
    with pytest.raises(runtime.DecisionConfigError):
        runtime.load_config()


def test_timeout_and_busy_admission_are_bounded():
    import threading
    import time

    entered = threading.Event()
    release = threading.Event()

    def handler(r):
        entered.set()
        assert release.wait(2)
        return httpx.Response(200, json=payload())

    client = DecisionClient(
        config(queue_wait_ms=0),
        http=httpx.Client(transport=httpx.MockTransport(handler)),
    )
    result = []
    thread = threading.Thread(target=lambda: result.append(client.decide("first")))
    try:
        thread.start()
        assert entered.wait(1)
        t = time.monotonic()
        assert client.decide("second") is None
        assert time.monotonic() - t < 0.1
        release.set()
        thread.join(2)
        assert result[0].label == "debug"
    finally:
        release.set()
        thread.join(2)
        client.close()


def test_real_http_deadline_discards_late_result_and_recovers(monkeypatch):
    import ssl
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        delay = 0.15
        hits = 0

        def log_message(self, *args):
            pass

        def do_GET(self):
            self.send_response(200)
            self.end_headers()
            self.wfile.write(b'{"models":[{"name":"jev-1.14.0"}]}')

        def do_POST(self):
            self.rfile.read(int(self.headers["Content-Length"]))
            type(self).hits += 1
            time.sleep(type(self).delay)
            body = json.dumps(payload()).encode()
            try:
                self.send_response(200)
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    client = DecisionClient(
        config(
            base_url=f"http://127.0.0.1:{server.server_port}",
            api_key="",
            timeout_ms=50,
            cache_size=0,
        )
    )
    ca_loads = []
    load_cas = ssl.SSLContext.load_verify_locations

    def record_ca_load(context, *args, **kwargs):
        ca_loads.append(True)
        return load_cas(context, *args, **kwargs)

    monkeypatch.setattr(ssl.SSLContext, "load_verify_locations", record_ca_load)
    try:
        assert client.health()  # API lifespan probes the provider before admitting inference.
        t = time.monotonic()
        assert client.decide("slow") is None
        assert time.monotonic() - t < 0.3
        time.sleep(0.2)
        Handler.delay = 0
        assert client.decide("recovered").label == "debug"
        assert not ca_loads, "Trust store was read inside the inference deadline"
        assert Handler.hits == 2
    finally:
        client.close()
        server.shutdown()
        server.server_close()
        thread.join(2)


def test_oversized_body_rejected_and_cache_isolated_by_model():
    client = DecisionClient(
        config(),
        http=httpx.Client(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(200, content=b"x" * 65537)
            )
        ),
    )
    other = DecisionClient(
        config(model="jev-2.0.0"),
        http=httpx.Client(transport=httpx.MockTransport(lambda r: httpx.Response(500))),
    )
    try:
        assert client.decide("query") is None
        assert client._cache_key("query") != other._cache_key("query")
    finally:
        client.close()
        other.close()


def test_off_mode_has_no_provider_calls(monkeypatch):
    monkeypatch.setenv("ITLR_DECISION_MODE", "off")
    runtime.reset()
    monkeypatch.setattr(
        runtime, "DecisionClient", lambda *a, **k: pytest.fail("off mode built client")
    )
    assert runtime.classify("Docker error") is None
    runtime.reset()


def test_compressed_provider_response_is_decoded_exactly_once():
    import gzip

    client = DecisionClient(
        config(),
        http=httpx.Client(
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    200,
                    content=gzip.compress(json.dumps(payload()).encode()),
                    headers={"content-encoding": "gzip"},
                )
            )
        ),
    )
    try:
        assert client.decide("Docker error").label == "debug"
    finally:
        client.close()


def test_health_response_size_is_bounded():
    client = DecisionClient(
        config(),
        http=httpx.Client(
            base_url="https://api.typesafe.ai",
            transport=httpx.MockTransport(
                lambda r: httpx.Response(
                    200, json={"models": [{"name": "jev-latest"}] * 4000}
                )
            ),
        ),
    )
    try:
        assert client.health() is False
    finally:
        client.close()


def test_health_trickle_cannot_block_optional_backend_startup():
    import threading
    import time
    from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

    class Handler(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def do_GET(self):
            body = json.dumps({"models": [{"name": "jev-latest"}]}).encode()
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            try:
                for i in range(0, len(body), 4):
                    self.wfile.write(body[i : i + 4])
                    self.wfile.flush()
                    time.sleep(0.15)
            except (BrokenPipeError, ConnectionResetError):
                pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    server.daemon_threads = True
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    client = DecisionClient(
        config(base_url=f"http://127.0.0.1:{server.server_port}", api_key="")
    )
    try:
        t = time.monotonic()
        assert client.health() is False
        assert time.monotonic() - t < 1.3
    finally:
        client.close()
        server.shutdown()
        server.server_close()
        thread.join(2)


def test_api_lifespan_probes_jev_outside_running_event_loop(monkeypatch):
    import asyncio
    from itlr.api import server
    calls = []
    def handler(request):
        calls.append(request.url.path)
        return httpx.Response(200, json={'models': [{'name': 'jev-latest'}]})
    client = DecisionClient(config(), http=httpx.Client(transport=httpx.MockTransport(handler)))
    monkeypatch.setattr(server, 'load_engine', lambda: None)
    monkeypatch.setattr(server, '_prewarm_ollama', lambda: None)
    monkeypatch.setattr(server, 'init_tracing', lambda *a: False)
    monkeypatch.setattr(runtime, 'mode', lambda: 'shadow')
    monkeypatch.setattr(runtime, '_get_client', lambda: client)
    async def boot():
        async with server.lifespan(None):
            assert calls == ['/v1/models']
    try:
        asyncio.run(boot())
    finally:
        client.close()


def test_jev_assist_threshold_uses_probability_of_returned_choice():
    from itlr.decision.policy import calibrate_and_accept

    data = payload()
    answer = data["answers"]["intent"]
    # Wire contract tolerates rounded, almost-tied choices.
    answer["probabilities"].update(debug=0.496, howto=0.504)
    cfg = config(thresholds={"debug": 0.5}, min_margin=0.0)
    result = parse_decision(data, config=cfg, elapsed_ms=1)
    assert result.label == "debug"
    assert not calibrate_and_accept(result, cfg).accepted

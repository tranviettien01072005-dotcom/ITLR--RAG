"""Contract + policy tests cho POC decision (không gọi mạng)."""

import pytest

from eval.legacy_laya.contracts import (
    QUESTION,
    QUESTION_LABELS,
    QUESTION_VERSION,
    DecisionConfig,
    DecisionContractError,
    parse_decision,
)
from itlr.decision.policy import (
    CircuitBreaker,
    TTLCache,
    calibrate_and_accept,
    temperature_scale,
)


def payload(**overrides):
    probs = {label: 0.0 for label in QUESTION_LABELS}
    probs["debug"] = 0.80
    probs["howto"] = 0.10
    probs["definition"] = 0.10
    answer = {"type": "choice", "choice": "debug", "confidence": 0.8,
              "probabilities": probs}
    body = {"model": "laya:multilingual", "answers": {"intent": answer},
            "usage": {"input_tokens": 42, "output_tokens": 0},
            "state_truncated": False, "eval_duration": 12_000_000}
    answer.update(overrides.pop("answer", {}))
    body.update(overrides)
    return body


def config(**overrides):
    base = dict(
        mode="shadow", model="laya:multilingual", model_digest="abc123",
        question_version=QUESTION_VERSION, calibration_version="t",
        temperature=1.0, min_margin=0.05,
        thresholds={"debug": 0.5, "howto": 0.5, "definition": 0.5},
        assist_labels=frozenset({"debug", "howto", "definition", "comparison"}),
    )
    base.update(overrides)
    return DecisionConfig(**base)


# --------------------------------------------------------------- contracts

def test_valid_payload_parses_and_exposes_contract_fields():
    result = parse_decision(payload(), config=config(), elapsed_ms=12.5)
    assert result.label == "debug"
    assert result.p_max == pytest.approx(0.8)
    assert result.margin == pytest.approx(0.7)
    assert result.accepted is False and result.abstain_reason is None
    assert result.model_digest == "abc123"
    assert result.question_version == QUESTION_VERSION
    assert result.elapsed_ms == 12.5 and result.eval_ms == 12.0
    assert result.input_tokens == 42


def test_question_labels_and_criteria_order_are_pinned():
    criteria = list(QUESTION["intent"]["criteria"])
    assert tuple(criteria) == QUESTION_LABELS
    assert len(set(QUESTION_LABELS)) == 9
    assert QUESTION_VERSION.startswith("intent-vi-1-")


@pytest.mark.parametrize("mutate", [
    lambda p: p["answers"]["intent"]["probabilities"].pop("other"),
    lambda p: p["answers"]["intent"]["probabilities"].update(other=0.2),
    lambda p: p["answers"]["intent"].update(choice="unknown"),
    lambda p: p["answers"]["intent"].update(choice="howto"),  # không phải argmax
    lambda p: p.update(state_truncated=True),
    lambda p: p.update(model="other-model"),
    lambda p: p["answers"]["intent"]["probabilities"].update(debug=float("nan")),
    lambda p: p["answers"]["intent"]["probabilities"].update(debug=-0.1),
])
def test_invalid_payloads_raise_contract_error(mutate):
    body = payload()
    mutate(body)
    with pytest.raises(DecisionContractError):
        parse_decision(body, config=config(), elapsed_ms=1.0)


def test_probability_sum_tolerance_accounts_for_server_rounding():
    body = payload()
    body["answers"]["intent"]["probabilities"] = {
        "definition": 0.1111, "comparison": 0.1111, "debug": 0.1112,
        "howto": 0.1111, "career_path": 0.1111, "skill_gap": 0.1111,
        "next_skill": 0.1111, "time_estimate": 0.1111, "other": 0.1111,
    }
    body["answers"]["intent"]["choice"] = "debug"
    result = parse_decision(body, config=config(), elapsed_ms=1.0)
    assert sum(result.probabilities.values()) == pytest.approx(1.0, abs=0.02)


def test_result_is_frozen():
    result = parse_decision(payload(), config=config(), elapsed_ms=1.0)
    with pytest.raises(Exception):
        result.label = "other"  # type: ignore[misc]


# ------------------------------------------------------------------ policy

def test_temperature_preserves_argmax_and_normalizes():
    probs = {"definition": 0.5, "comparison": 0.2, "debug": 0.1, "howto": 0.1,
             "career_path": 0.02, "skill_gap": 0.02, "next_skill": 0.02,
             "time_estimate": 0.02, "other": 0.02}
    warm = temperature_scale(probs, 1.5)
    sharp = temperature_scale(probs, 0.5)
    assert abs(sum(warm.values()) - 1.0) < 1e-9
    assert abs(sum(sharp.values()) - 1.0) < 1e-9
    assert max(warm, key=warm.get) == max(sharp, key=sharp.get) == "definition"
    assert sharp["definition"] > probs["definition"]


def test_temperature_rejects_non_positive():
    with pytest.raises(ValueError):
        temperature_scale({"debug": 1.0}, 0)


def test_accept_and_abstain_reasons():
    result = parse_decision(payload(), config=config(), elapsed_ms=1.0)
    accepted = calibrate_and_accept(result, config())
    assert accepted.accepted is True and accepted.abstain_reason is None

    low = calibrate_and_accept(result, config(thresholds={"debug": 0.95}))
    assert low.accepted is False and low.abstain_reason == "below_threshold"

    narrow = calibrate_and_accept(result, config(min_margin=0.75))
    assert narrow.accepted is False and narrow.abstain_reason == "below_margin"

    blocked = calibrate_and_accept(result, config(assist_labels=frozenset({"howto"})))
    assert blocked.accepted is False and blocked.abstain_reason == "label_not_assistable"

    missing = calibrate_and_accept(result, config(thresholds={"howto": 0.5}))
    assert missing.accepted is False and missing.abstain_reason == "no_threshold"


def test_circuit_opens_half_opens_once_and_recovers():
    now = [0.0]
    breaker = CircuitBreaker(fails=5, cooldown_s=30, clock=lambda: now[0])
    for _ in range(5):
        assert breaker.allow() is True
        breaker.record_failure()
    assert breaker.state == "open"
    assert breaker.allow() is False
    now[0] = 31.0
    assert breaker.allow() is True          # half-open probe
    assert breaker.state == "half_open"
    assert breaker.allow() is False         # chỉ một probe
    breaker.record_failure()
    assert breaker.state == "open" and breaker.allow() is False
    now[0] = 62.0
    assert breaker.allow() is True
    breaker.record_success()
    assert breaker.state == "closed" and breaker.allow() is True


def test_cache_ttl_and_bounded_size():
    now = [0.0]
    cache = TTLCache(maxsize=2, ttl_s=10, clock=lambda: now[0])
    cache.set("a", 1)
    cache.set("b", 2)
    cache.set("c", 3)
    assert len(cache) == 2 and cache.get("a") is None
    assert cache.get("c") == 3
    now[0] = 11.0
    assert cache.get("c") is None
    cache.clear()
    assert len(cache) == 0


def test_zero_sized_cache_disables_reads_and_writes():
    cache = TTLCache(maxsize=0, ttl_s=10)
    cache.set("a", 1)
    assert cache.get("a") is None


def test_response_digest_mismatch_is_rejected():
    with pytest.raises(DecisionContractError, match='digest'):
        parse_decision(payload(digest='wrong'), config=config(), elapsed_ms=1)


def test_other_is_a_label_not_abstention():
    from eval.eval_decision_routing import summarize
    result = summarize([{'label': 'other'}], [{'pred': 'other'}], 'laya')
    assert result['coverage'] == 1.0
    assert result['abstain_rate'] == 0.0


def test_canonical_pinned_response_model_is_accepted():
    result = parse_decision(payload(model='laya:multilingual@sha256:abc123'), config=config(), elapsed_ms=1)
    assert result.model_digest == 'abc123'


def test_canonical_wrong_response_model_digest_is_rejected():
    with pytest.raises(DecisionContractError, match='digest'):
        parse_decision(payload(model='laya:multilingual@sha256:wrong'), config=config(), elapsed_ms=1)


@pytest.mark.parametrize("update", [
    {"usage": ["bad"]}, {"usage": {"input_tokens": -1}}, {"eval_duration": float("inf")},
    {"state_truncated": "true"}, {"model": "laya:multilingual@unknown"},
    {"digest": "abc123", "model_digest": "different"},
])
def test_malformed_sidecar_metadata_is_a_contract_error(update):
    with pytest.raises(DecisionContractError):
        parse_decision(payload(**update), config=config(), elapsed_ms=1)


def test_standalone_unavailable_backend_does_not_predict_other(monkeypatch, tmp_path):
    import json
    import sys

    from eval import eval_decision_routing as bench

    cases = [{"id": "unavailable", "label": "other", "split": "H"}]
    output = tmp_path / "report.json"
    monkeypatch.setattr(sys, "argv", ["benchmark", "--split", "H", "--out", str(output)])
    monkeypatch.setattr(bench, "load_cases", lambda: cases)
    monkeypatch.setattr(bench, "arm_baseline", lambda _: [
        {"id": "unavailable", "raw_pred": None, "pred": "other", "rule_ms": 0.1}])
    monkeypatch.setattr(bench, "run_laya", lambda *args, **kwargs: (
        [{"id": "unavailable", "gold": "other", "label": None, "accepted": False,
          "reason": "backend_unavailable", "ms": 2.0}], {"rss_mb": 1, "first_ms": 2.0}))
    # Zero labelled responses is a failed run (exit 1), but the report must still
    # record the unavailable backend instead of predicting "other".
    assert bench.main() == 1
    model = json.loads(output.read_text())["arms"]["laya"]
    assert (model["coverage"], model["accuracy"], model["unresolved_accuracy"]) == (0, 0, 0)


def test_decision_benchmark_rejects_changed_frozen_cases(tmp_path, monkeypatch):
    import hashlib
    import json
    from eval import eval_decision_routing as benchmark

    cases = tmp_path / "cases.jsonl"
    manifest = tmp_path / "manifest.json"
    original = b'{"id":"one","label":"howto"}\n'
    manifest.write_text(json.dumps({"sha256": hashlib.sha256(original).hexdigest()}))
    monkeypatch.setattr(benchmark, "CASES", cases)
    monkeypatch.setattr(benchmark, "MANIFEST", manifest)
    cases.write_bytes(original)
    assert benchmark.load_cases() == [{"id": "one", "label": "howto"}]
    cases.write_bytes(original.replace(b"howto", b"debug"))
    with pytest.raises(ValueError, match="checksum"):
        benchmark.load_cases()


def test_decision_latency_exposes_successes_separately_from_fast_fallbacks():
    from eval.eval_decision_routing import summarize

    cases = [{"label": "howto"}, {"label": "debug"}]
    unavailable = {"pred": "other", "ms": 0.1, "source": "fallback",
                   "label": None, "reason": "backend_unavailable"}
    valid = {"pred": "other", "label": "howto", "ms": 470, "source": "fallback",
             "reason": "below_threshold"}
    metrics = summarize(cases, [valid, unavailable], "assist")
    assert metrics["decision_latency_ms"]["n"] == 2
    assert metrics["decision_latency_ms"]["responses"] == 1
    assert metrics["decision_latency_ms"]["response_p95"] == 470
    down = summarize(cases, [unavailable, unavailable], "assist")
    assert down["decision_latency_ms"]["responses"] == 0
    assert down["decision_latency_ms"]["response_p95"] is None

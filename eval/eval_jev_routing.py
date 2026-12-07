"""Jev frozen holdout, auth via env and explicit paid opt-in. No raw queries in output."""

import argparse
import os, json, time, sys, hashlib
from pathlib import Path

root = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(root))
from eval.eval_decision_routing import load_cases, preprocess, baseline_label, ROUTABLE
from itlr.decision.client import DecisionClient
from itlr.decision.contracts import DecisionConfig
from itlr.chatbot.intent_router import slots_for_intent


def main() -> int:
    parser = argparse.ArgumentParser(
        description="Frozen Jev holdout; synthetic labels, explicit paid opt-in"
    )
    parser.add_argument("--allow-paid", action="store_true")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--min-responses", type=int, default=1)
    args = parser.parse_args()
    if not args.allow_paid or not os.environ.get("TYPESAFE_API_KEY"):
        parser.error("--allow-paid and TYPESAFE_API_KEY are required")
    if args.min_responses < 1:
        parser.error("--min-responses must be positive")
    key = os.environ["TYPESAFE_API_KEY"]
    args.out.parent.mkdir(parents=True, exist_ok=True)
    cases = [c for c in load_cases() if c["split"] == "H"]
    rows = []
    client = DecisionClient(DecisionConfig(mode="shadow", api_key=key, cache_size=0))
    try:
        for c in cases:
            rule, _ = baseline_label(c)
            rule_text, text = preprocess(c)
            t = time.monotonic()
            result = client.decide(text)
            row = {
                "id": c["id"],
                "gold": c["label"],
                "baseline": rule or "other",
                "rule_resolved": rule is not None,
                "label": result.label if result else None,
                "latency_ms": round((time.monotonic() - t) * 1000, 2),
                "probabilities": dict(result.probabilities) if result else None,
                "confidence": result.confidence if result else None,
                "input_tokens": result.input_tokens if result else None,
                "slot_ok": slots_for_intent(result.label, rule_text) is not None
                if result
                else None,
            }
            rows.append(row)
    finally:
        client.close()
    routable = [r for r in rows if r["gold"] in ROUTABLE]
    success = [r for r in rows if r["label"] is not None]

    def pct(v, p):
        return sorted(v)[min(len(v) - 1, int((len(v) - 1) * p))] if v else None

    report = {
        "scope": "frozen holdout standalone decisions; shadow does not change routing; synthetic/AI labels, not human",
        "model": "jev-1.14.0",
        "deadline_ms": 350,
        "dataset_sha256": hashlib.sha256(
            (root / "eval/decision_cases_vi.jsonl").read_bytes()
        ).hexdigest(),
        "n": len(rows),
        "routable_n": len(routable),
        "baseline_correct": sum(r["baseline"] == r["gold"] for r in routable),
        "jev_correct": sum(r["label"] == r["gold"] for r in routable),
        "responses": len(success),
        "min_responses": args.min_responses,
        "response_p50_ms": pct([r["latency_ms"] for r in success], 0.5),
        "response_p95_ms": pct([r["latency_ms"] for r in success], 0.95),
        "all_p95_ms": pct([r["latency_ms"] for r in rows], 0.95),
        "input_tokens": sum(r["input_tokens"] or 0 for r in rows),
        "rows": rows,
    }
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n")
    print(json.dumps({k: v for k, v in report.items() if k != "rows"}))
    return 0 if len(success) >= args.min_responses else 1


if __name__ == "__main__":
    raise SystemExit(main())

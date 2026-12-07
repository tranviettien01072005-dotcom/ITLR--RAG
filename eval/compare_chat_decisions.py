"""Compare actual hybrid-chat outputs at the decision seam with Typesafe Jev and generation off.

Run one process per mode; compare response hashes, evidence IDs and intent, without logging text.
"""
import argparse
from collections import Counter
import hashlib
import json
import os
from pathlib import Path
import sys
import time
from unittest.mock import patch
from urllib.parse import urlparse

import numpy as np

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from eval.eval_quality_vi import check, load_cases
from itlr.decision import runtime


def compare_routing(engine, mode, split):
    """Paired final chat intents and latency, including queries that bypass Jev."""
    from eval.eval_decision_routing import CASES, load_cases as routing_cases
    from itlr.chatbot.intent_router import slots_for_intent
    from itlr.decision.contracts import DIRECT_LABELS

    cases = [c for c in routing_cases() if c["split"] == split]
    rows = []
    activate = runtime.activate
    for case in cases:
        def chat():
            started = time.perf_counter()
            result = engine.chat(case["query"], history=case.get("history") or [])
            return result["intent"], (time.perf_counter() - started) * 1000

        with patch.dict(os.environ, ITLR_DECISION_MODE="off"):
            baseline, baseline_ms = chat()
        observations = []

        def record(result, query):
            route = activate(result, query)
            observations.append({
                "label": result.label if result else None,
                "probabilities": dict(result.probabilities) if result else None,
                "calibration_version": result.calibration_version if result else None,
                "policy_accepted": bool(result and result.accepted),
                "slots_available": bool(result and result.label in DIRECT_LABELS
                                        and slots_for_intent(result.label, query) is not None),
                "activated": route is not None,
            })
            return route

        with patch.object(runtime, "activate", side_effect=record):
            final, final_ms = chat()
        # A generic RAG response has several modes. Keep these raw for inspection.
        # Only compare exact intents where the dataset specifies a named handler.
        gold = {"injection": "prompt_injection"}.get(case["label"], case["label"])
        rows.append(dict(id=case["id"], family=case["family"], gold=gold, baseline=baseline, final=final,
                         baseline_ms=baseline_ms, final_ms=final_ms, decisions=observations))
    named = [r for r in rows if r["gold"] != "other"]
    decisions = [d for r in rows for d in r["decisions"]]
    candidates = [(r, d) for r in rows for d in r["decisions"]
                  if d["slots_available"] and d["policy_accepted"]]
    return dict(
        scope="paired final chat intents, synthetic/AI judgments; serial warm process, off first",
        mode=mode, split=split, release=engine.artifact_fingerprint, total=len(rows),
        dataset_sha256=hashlib.sha256(CASES.read_bytes()).hexdigest(),
        named_intents=len(named), newly_correct=sum(r["baseline"] != r["gold"] == r["final"] for r in named),
        newly_wrong=sum(r["baseline"] == r["gold"] != r["final"] for r in named),
        wrong_direct_changes=sum(r["baseline"] != r["final"] and r["final"] in DIRECT_LABELS
                                 and r["final"] != r["gold"] for r in rows),
        changed=sum(r["baseline"] != r["final"] for r in rows), eligible_calls=len(decisions),
        returned=sum(d["label"] is not None for d in decisions), activated=sum(d["activated"] for d in decisions),
        policy_and_slot_cases=len(candidates), policy_and_slot_families=len({r["family"] for r, _ in candidates}),
        policy_and_slot_correct=sum(d["label"] == r["gold"] for r, d in candidates),
        p95_ms={k:float(np.percentile([r[k] for r in rows], 95)) for k in ("baseline_ms", "final_ms")},
        rows=rows)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--mode', choices=['off', 'shadow', 'assist'], required=True)
    parser.add_argument('--out', type=Path, required=True)
    parser.add_argument("--allow-paid", action="store_true", help="Explicit authorization for Typesafe inference")
    parser.add_argument("--routing-split", choices=["C", "D", "H"],
                        help="Compare actual final chat intents against off on one frozen routing split")
    args = parser.parse_args()
    if args.mode != 'off' and not args.allow_paid:
        parser.error('Enabled Jev modes require --allow-paid')
    if args.mode != 'off' and urlparse(os.getenv('ITLR_DECISION_URL', 'https://api.typesafe.ai')).hostname != 'api.typesafe.ai':
        parser.error('Jev requires the official HTTPS endpoint')
    for key in ('OPENAI_API_KEY', 'DEEPSEEK_API_KEY'):
        os.environ.pop(key, None)
    os.environ.update(ITLR_DECISION_MODE=args.mode, USE_OLLAMA='0', ITLR_LLM_LOCAL_ONLY='0',
                      DISABLE_RERANKER='1', HF_HUB_OFFLINE='1', TRANSFORMERS_OFFLINE='1')
    from itlr.engine import load_engine
    engine = load_engine()
    runtime.startup()
    if args.routing_split:
        try:
            report = compare_routing(engine, args.mode, args.routing_split)
        finally:
            runtime.shutdown()
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
        observed = args.mode == 'off' or report['returned'] > 0
        compatible = not report['changed'] if args.mode != 'assist' else (
            report['newly_correct'] > 0 and not report['newly_wrong'] and not report['wrong_direct_changes'])
        return 0 if observed and compatible else 1
    classify = runtime.classify
    observations = []

    def record(query):
        result = classify(query)
        observations.append(None if result is None else
                            {'label': result.label, 'accepted': result.accepted, 'cache_hit': result.cache_hit})
        return result

    rows = []
    try:
        with patch.object(runtime, 'classify', side_effect=record):
            for case in load_cases():
                observations.clear()
                started = time.perf_counter()
                result = engine.chat(case['query'], history=case.get('history', []))
                text = result['response']
                sources = result.get('sources', [])
                row = check(case, dict(ok=True, mode=result.get('generation_mode'), response=text,
                                       sources=len(sources), citation_validation=result.get('citation_validation'),
                                       latency_s=round(time.perf_counter() - started, 4)))
                rows.append({**row, 'response_sha256': hashlib.sha256(text.encode()).hexdigest(),
                             'intent': result.get('intent'),
                             'source_ids': [source.get('chunk_id') for source in sources],
                             'decisions': list(observations)})
    finally:
        runtime.shutdown()
    status = Counter('returned' if obs else 'no_model_result' for row in rows for obs in row['decisions'])
    report = {'mode': args.mode, 'release': engine.artifact_fingerprint,
              'generation': 'no provider, template or extractive', 'model_results': dict(status),
              'quality_fixture_sha256': hashlib.sha256((ROOT / 'eval/quality_cases_vi.jsonl').read_bytes()).hexdigest(),
              'passed': sum(row['pass'] for row in rows), 'total': len(rows), 'rows': rows}
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2, allow_nan=False) + '\n')
    return 0 if rows and report['passed'] == len(rows) and (args.mode == 'off' or status['returned']) else 1


if __name__ == '__main__':
    raise SystemExit(main())

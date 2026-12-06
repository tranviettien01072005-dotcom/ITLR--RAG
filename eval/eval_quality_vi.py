"""Frozen Vietnamese assistant-quality regression checks.

Run the cases through the real engine (local Ollama or configured provider):
    python eval/eval_quality_vi.py --run --out reports/quality_vi.json

Or check an existing response dump:
    python eval/eval_quality_vi.py --responses /tmp/quality_after.json
"""

from __future__ import annotations

import argparse
import json
import os
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))


def load_cases() -> list[dict]:
    path = ROOT / "eval" / "quality_cases_vi.jsonl"
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def check(case: dict, row: dict) -> dict:
    text = str(row.get("response") or "")
    lower = text.lower()
    failures = []
    if case.get("must_contain_any") and not any(
            needle.lower() in lower for needle in case["must_contain_any"]):
        failures.append("missing_any")
    if case.get("must_contain_one_of"):
        if not any(n.lower() in lower for n in case["must_contain_one_of"]):
            failures.append("missing_one_of")
    for needle in case.get("must_not_contain") or []:
        if needle.lower() in lower:
            failures.append(f"forbidden:{needle}")
    if case.get("require_sources") and int(row.get("sources") or 0) < 1:
        failures.append("no_sources")
    if row.get("ok") is False:
        failures.append("runtime_error")
    return {"id": case["id"], "category": case["category"], "pass": not failures,
            "failures": failures, "mode": row.get("mode"), "sources": row.get("sources"),
            "latency_s": row.get("latency_s"), "chars": len(text),
            "citation": row.get("citation_validation") or row.get("citation")}


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--run", action="store_true")
    ap.add_argument("--responses", type=Path)
    ap.add_argument("--out", type=Path, default=ROOT / "reports" / "quality_vi.json")
    args = ap.parse_args()
    cases = load_cases()

    if args.responses:
        data = json.loads(args.responses.read_text(encoding="utf-8"))
        rows = {row["id"]: row for row in data["cases"]}
    elif args.run:
        from itlr.engine import load_engine
        eng = load_engine()
        rows = {}
        for case in cases:
            started = time.time()
            try:
                result = eng.chat(case["query"], history=case.get("history", []))
                rows[case["id"]] = {"id": case["id"], "ok": True,
                                    "latency_s": round(time.time() - started, 2),
                                    "mode": result.get("generation_mode"),
                                    "sources": len(result.get("sources") or []),
                                    "citation_validation": result.get("citation_validation"),
                                    "response": result.get("response", "")}
            except Exception as exc:  # noqa: BLE001
                rows[case["id"]] = {"id": case["id"], "ok": False,
                                    "error": f"{type(exc).__name__}: {exc}",
                                    "latency_s": round(time.time() - started, 2)}
            print(case["id"], rows[case["id"]].get("mode"), flush=True)
    else:
        ap.error("use --run or --responses")

    checks = [check(case, rows.get(case["id"], {"ok": False})) for case in cases]
    report = {"model": os.environ.get("OLLAMA_MODEL"), "n": len(checks),
              "passed": sum(c["pass"] for c in checks), "cases": checks}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("model", "n", "passed")}, ensure_ascii=False))
    return 0 if report["passed"] == report["n"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

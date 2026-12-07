"""Benchmark A/B cho POC Laya decision routing (không gọi API trả phí).

A baseline rule/RAG · B Laya standalone · C rule-first + Laya assist + fallback.
D (tùy chọn) classifier tuyến tính trên embedding e5 hiện có.

Ví dụ:
  python eval/eval_decision_routing.py --fit
  python eval/eval_decision_routing.py --split dev
  python eval/eval_decision_routing.py --split holdout --out reports/.../holdout.json
  python eval/eval_decision_routing.py --split holdout --concurrency 2 --cache off
  python eval/eval_decision_routing.py --embedding --split holdout

Không in raw query ra metric/log. Kết quả chỉ chứa id + nhãn/xác suất/latency.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import numpy as np

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

CASES = ROOT / "eval" / "decision_cases_vi.jsonl"
MANIFEST = ROOT / "eval" / "decision_cases_vi.manifest.json"
CALIBRATION = ROOT / "configs" / "decision_calibration.json"
ROUTABLE = ("definition", "comparison", "debug", "howto", "career_path",
            "skill_gap", "next_skill", "time_estimate", "other")
SAFETY = ("off_topic", "clarify", "injection")


def load_cases() -> list[dict]:
    payload = CASES.read_bytes()
    expected = json.loads(MANIFEST.read_text(encoding="utf-8"))["sha256"]
    if hashlib.sha256(payload).hexdigest() != expected:
        raise ValueError("Decision benchmark checksum differs from frozen manifest")
    return [json.loads(line) for line in payload.splitlines() if line.strip()]


def load_calibration() -> dict:
    return json.loads(CALIBRATION.read_text(encoding="utf-8"))


def _config(calibration: dict, *, cache: bool, timeout_ms: int = 350,
            queue_wait_ms: int = 50):
    from eval.legacy_laya.contracts import DecisionConfig, QUESTION_VERSION
    from eval.legacy_laya.runtime import calibration_identity
    model, digest, version = calibration_identity(calibration)
    return DecisionConfig(
        mode="shadow",
        base_url=os.environ.get("ITLR_DECISION_URL", "http://127.0.0.1:11435"),
        model=model,
        model_digest=digest,
        api_key=os.environ.get("ITLR_DECISION_API_KEY", ""),
        timeout_ms=timeout_ms,
        queue_wait_ms=queue_wait_ms,
        cache_size=256 if cache else 0,
        cache_ttl_s=300.0 if cache else 0.0,
        question_version=QUESTION_VERSION,
        calibration_version=version,
        temperature=float(calibration.get("temperature", 1.0)),
        thresholds={k: float(v) for k, v in calibration["thresholds"].items()},
        min_margin=float(calibration.get("min_margin", 0.05)),
        assist_labels=frozenset(calibration.get("assist_labels")
                                or ["definition", "comparison", "debug", "howto"]),
    )


class Client:
    def __init__(self, cfg):
        from eval.legacy_laya.client import DecisionClient
        self.inner = DecisionClient(cfg)

    def decide(self, text: str):
        return self.inner.decide(text)

    def close(self):
        self.inner.close()


def preprocess(case: dict) -> tuple[str, str]:
    """Trả (normalized_resolved cho rule, raw_resolved cho Laya)."""
    from itlr.chatbot.chatbot import _resolve_followup
    from itlr.chatbot.query_understanding import build_query_vocab, understand_query
    vocab = build_query_vocab(None, None)
    understanding = understand_query(case["query"], vocab)
    display = understanding["display"]
    rule_text = _resolve_followup(display, case.get("history") or [])
    raw_text = _resolve_followup(case["query"], case.get("history") or [])
    return rule_text, raw_text


def baseline_label(case: dict) -> tuple[str | None, float]:
    from itlr.chatbot.intent_router import route_intent
    rule_text, _ = preprocess(case)
    started = time.perf_counter()
    label, _slots = route_intent(rule_text)
    return label, (time.perf_counter() - started) * 1000.0


def arm_baseline(cases: list[dict]) -> list[dict]:
    out = []
    for case in cases:
        label, ms = baseline_label(case)
        out.append({"id": case["id"], "gold": case["label"], "pred": label or "other",
                    "raw_pred": label, "rule_ms": ms})
    return out


def run_laya(cases: list[dict], cfg, *, concurrency: int = 1) -> tuple[list[dict], dict]:
    client = Client(cfg)
    from itlr.decision.policy import calibrate_and_accept
    from itlr.chatbot.intent_router import slots_for_intent

    def _one(case: dict) -> dict:
        rule_text, raw_text = preprocess(case)
        started = time.perf_counter()
        result = client.decide(raw_text)
        elapsed = (time.perf_counter() - started) * 1000.0
        if result is None:
            return {"id": case["id"], "gold": case["label"], "label": None,
                    "accepted": False, "reason": "backend_unavailable", "ms": elapsed}
        result = calibrate_and_accept(result, cfg)
        slots_ok = slots_for_intent(result.label, rule_text) is not None
        return {
            "id": case["id"], "gold": case["label"], "label": result.label,
            "p_max": result.p_max, "margin": result.margin,
            "probabilities": dict(result.probabilities),
            "accepted": bool(result.accepted and slots_ok),
            "policy_accepted": bool(result.accepted), "slot_ok": slots_ok,
            "reason": result.abstain_reason or ("missing_slot" if not slots_ok else None),
            "cache_hit": result.cache_hit, "ms": elapsed,
        }

    try:
        if concurrency <= 1:
            decisions = [_one(case) for case in cases]
        else:
            with ThreadPoolExecutor(max_workers=concurrency) as pool:
                decisions = list(pool.map(_one, cases))
    finally:
        client.close()
    first_ms = decisions[0]["ms"] if decisions else None
    return decisions, {
        "first_ms": first_ms,
        "latencies": [row["ms"] for row in decisions],
        "rss_mb": runner_rss_mb(),
    }


def _arm_from_decisions(cases: list[dict], decisions: list[dict], base: list[dict]) -> list[dict]:
    by_id = {row["id"]: row for row in decisions}
    base_by_id = {row["id"]: row for row in base}
    out = []
    for case in cases:
        row = by_id[case["id"]]
        b = base_by_id[case["id"]]
        if b["raw_pred"] is not None:
            pred = b["raw_pred"]
            source = "rule"
        elif row["accepted"]:
            pred = row["label"]
            source = "laya"
        else:
            pred = "other"
            source = "fallback"
        out.append({**row, "pred": pred, "source": source,
                    "baseline_pred": b["raw_pred"], "rule_ms": b["rule_ms"]})
    return out


def macro_f1(gold: list[str], pred: list[str | None], labels=ROUTABLE) -> dict:
    per = {}
    f1s = []
    for label in labels:
        tp = sum(g == label and p == label for g, p in zip(gold, pred))
        fp = sum(g != label and p == label for g, p in zip(gold, pred))
        fn = sum(g == label and p != label for g, p in zip(gold, pred))
        precision = tp / (tp + fp) if tp + fp else 0.0
        recall = tp / (tp + fn) if tp + fn else 0.0
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        per[label] = {"precision": precision, "recall": recall, "f1": f1,
                      "support": tp + fn}
        f1s.append(f1)
    return {"macro_f1": sum(f1s) / len(f1s), "per_class": per}


def wilson(k: int, n: int, z: float = 1.96) -> tuple[float, float]:
    if n == 0:
        return (float("nan"), float("nan"))
    p = k / n
    denom = 1 + z * z / n
    centre = (p + z * z / (2 * n)) / denom
    half = z * ((p * (1 - p) / n + z * z / (4 * n * n)) ** 0.5) / denom
    return (max(0.0, centre - half), min(1.0, centre + half))


def ece(probs: list[np.ndarray], correct: list[int], bins: int = 10) -> float:
    if not probs:
        return float("nan")
    conf = np.array([float(np.max(p)) for p in probs])
    hit = np.array(correct, dtype=float)
    total = 0.0
    for lo in np.linspace(0, 1, bins + 1)[:-1]:
        hi = lo + 1.0 / bins
        mask = (conf >= lo) & (conf < hi if hi < 1 else conf <= hi)
        if mask.any():
            total += mask.mean() * abs(hit[mask].mean() - conf[mask].mean())
    return float(total)


def brier_nll(probs: list[np.ndarray], gold_idx: list[int]) -> tuple[float, float]:
    if not probs:
        return float("nan"), float("nan")
    brier = float(np.mean([np.sum((p - np.eye(len(ROUTABLE))[g]) ** 2)
                           for p, g in zip(probs, gold_idx)]))
    nll = float(-np.mean([np.log(max(float(p[g]), 1e-12))
                          for p, g in zip(probs, gold_idx)]))
    return brier, nll


def summarize(cases: list[dict], arm: list[dict], name: str) -> dict:
    routable = [(c, r) for c, r in zip(cases, arm) if c["label"] in ROUTABLE]
    gold = [c["label"] for c, _ in routable]
    pred = [r["pred"] for _, r in routable]
    correct = [g == p for g, p in zip(gold, pred)]
    unresolved = [(c, r) for c, r in routable if r.get("baseline_pred") is None]
    u_gold = [c["label"] for c, _ in unresolved]
    u_pred = [r["pred"] for _, r in unresolved]
    u_correct = [g == p for g, p in zip(u_gold, u_pred)]

    accepted = [(c, r) for c, r in routable
                if r.get("accepted") and (name == "laya" or r.get("source") == "laya")]
    acc_correct = [c["label"] == r["label"] for c, r in accepted]
    pmax = [r["p_max"] for _, r in routable if r.get("p_max") is not None]
    if name == "assist":
        # Chỉ gọi decision khi rule unresolved; resolved không chịu thêm HTTP.
        lat = [r.get("rule_ms", 0.0) + (r.get("ms", 0.0)
               if r.get("baseline_pred") is None else 0.0)
               for _, r in routable]
    else:
        lat = [r.get("ms", r.get("rule_ms")) for _, r in routable
               if r.get("ms", r.get("rule_ms")) is not None]
    decision_lat = [r["ms"] for _, r in routable
                    if r.get("baseline_pred") is None and r.get("ms") is not None]

    model_lat = [r["ms"] for _, r in unresolved
                 if r.get("ms") is not None and r.get("label") is not None]

    probs = []
    gold_idx = []
    hits = []
    if name == "laya":
        for c, r in routable:
            if r.get("probabilities"):
                probs.append(np.array([r["probabilities"][label] for label in ROUTABLE]))
                gold_idx.append(ROUTABLE.index(c["label"]))
                hits.append(1 if c["label"] == r["label"] else 0)
    brier, nll = brier_nll(probs, gold_idx) if probs else (float("nan"), float("nan"))

    def has_prediction(row):
        if row.get('source') == 'fallback':
            return False
        if 'raw_pred' in row:
            return row['raw_pred'] is not None
        return row.get('pred') not in (None, 'fallback', 'abstain')

    coverage = sum(has_prediction(row) for _, row in routable) / len(routable) if routable else None
    return {
        "arm": name,
        "n": len(routable),
        "accuracy": sum(correct) / len(correct) if correct else float("nan"),
        "macro_f1": macro_f1(gold, pred),
        "unresolved_n": len(unresolved),
        "unresolved_accuracy": sum(u_correct) / len(u_correct) if u_correct else float("nan"),
        "coverage": coverage,
        "policy_acceptance_rate": len(accepted) / len(routable) if routable else None,
        "fallback_rate": sum(r.get("source") == "fallback" for _, r in routable) / len(routable) if routable else None,
        "accepted_n": len(accepted),
        "accepted_precision": sum(acc_correct) / len(accepted) if accepted else None,
        "accepted_wilson": wilson(sum(acc_correct), len(accepted)) if accepted else None,
        "abstain_rate": 1.0 - coverage if coverage is not None else None,
        "ece": ece(probs, hits) if probs else None,
        "brier": brier if probs else None,
        "nll": nll if probs else None,
        "latency_ms": {
            "p50": float(np.percentile(lat, 50)) if lat else None,
            "p95": float(np.percentile(lat, 95)) if lat else None,
            "mean": float(np.mean(lat)) if lat else None,
        },
        "decision_latency_ms": {
            "n": len(decision_lat),
            "responses": len(model_lat),
            "response_p95": float(np.percentile(model_lat, 95)) if model_lat else None,
            "p50": float(np.percentile(decision_lat, 50)) if decision_lat else None,
            "p95": float(np.percentile(decision_lat, 95)) if decision_lat else None,
        },
        "confidence_mean": float(np.mean(pmax)) if pmax else None,
    }


def fit(cases: list[dict], cfg) -> dict:
    decisions, _ = run_laya(cases, cfg)
    by_id = {row["id"]: row for row in decisions}
    from itlr.decision.policy import temperature_scale

    routable = [c for c in cases if c["label"] in ROUTABLE and by_id[c["id"]]["label"]]
    best_t, best_nll = 1.0, float("inf")
    for t in np.arange(0.5, 3.01, 0.05):
        total = 0.0
        for case in routable:
            row = by_id[case["id"]]
            p = temperature_scale(row["probabilities"], float(t))
            total -= np.log(max(p[case["label"]], 1e-12))
        if total < best_nll:
            best_nll, best_t = total, float(t)

    base = arm_baseline(cases)
    base_by_id = {row["id"]: row for row in base}
    unresolved = [c for c in routable if base_by_id[c["id"]]["raw_pred"] is None]
    thresholds = {}
    for label in ("definition", "comparison", "debug", "howto"):
        best = None
        for threshold in np.arange(0.50, 0.991, 0.01):
            accepted = []
            for case in unresolved:
                row = by_id[case["id"]]
                if row["label"] != label:
                    continue
                p = temperature_scale(row["probabilities"], best_t)
                pmax = max(p.values())
                ranked = sorted(p.values(), reverse=True)
                margin = ranked[0] - ranked[1]
                if pmax >= threshold and margin >= 0.05:
                    accepted.append(case["label"] == label)
            if len(accepted) >= 2 and sum(accepted) / len(accepted) >= 0.97:
                best = (float(threshold), len(accepted), sum(accepted) / len(accepted))
                break
        thresholds[label] = best[0] if best else 0.99
    return {"temperature": best_t, "thresholds": thresholds,
            "n_calibration": len(routable), "n_unresolved": len(unresolved),
            "best_nll": best_nll}


def write_calibration(fit_result: dict, cases: list[dict]) -> dict:
    cal = load_calibration()
    version = ("poc-" + time.strftime("%Y-%m-%d") + "-t" + f"{fit_result['temperature']:.2f}"
               + "-n" + str(fit_result["n_unresolved"]))
    data = {
        "version": version,
        "model": cal["model"],
        "model_digest": cal["model_digest"],
        "question_version": cal["question_version"],
        "temperature": fit_result["temperature"],
        "min_margin": 0.05,
        "assist_labels": ["definition", "comparison", "debug", "howto"],
        "thresholds": fit_result["thresholds"],
        "fitted_on": {
            "split": "calibration",
            "n": fit_result["n_calibration"],
            "n_unresolved": fit_result["n_unresolved"],
            "date": time.strftime("%Y-%m-%dT%H:%M:%S%z"),
            "note": "fit temperature on calibration; thresholds on calibration-unresolved; "
                    "holdout chưa dùng",
        },
    }
    CALIBRATION.write_text(json.dumps(data, ensure_ascii=False, indent=2) + "\n",
                           encoding="utf-8")
    return data


def runner_rss_mb() -> float | None:
    try:
        for pid_dir in Path("/proc").iterdir():
            if not pid_dir.name.isdigit():
                continue
            cmd = (pid_dir / "cmdline").read_bytes().replace(b"\0", b" ").decode(
                "utf-8", "replace")
            if "ollaya" in cmd and "runner" in cmd:
                for line in (pid_dir / "status").read_text().splitlines():
                    if line.startswith("VmRSS:"):
                        return int(line.split()[1]) / 1024.0
    except OSError:
        pass
    return None


def label_order_sensitivity(cases: list[dict], cfg, sample: int = 20) -> dict:
    """Gửi cùng câu hỏi với thứ tự criteria đảo ngược; đo agreement với thứ tự pin."""
    import httpx
    from eval.legacy_laya.contracts import QUESTION
    reversed_q = {"intent": {**QUESTION["intent"],
                             "criteria": dict(reversed(list(QUESTION["intent"]["criteria"].items())))}}
    client = Client(cfg)
    agree = 0
    total = 0
    flips = []
    try:
        for case in cases[:sample]:
            _, raw = preprocess(case)
            direct = client.decide(raw)
            headers = {"Authorization": f"Bearer {cfg.api_key}"} if cfg.api_key else {}
            response = httpx.post(
                f"{cfg.base_url.rstrip('/')}/api/decide",
                headers=headers,
                json={"model": cfg.model, "state": raw, "questions": reversed_q},
                timeout=cfg.timeout_s + 0.1,
            )
            response.raise_for_status()
            other = response.json()["answers"]["intent"]["choice"]
            if direct is not None:
                total += 1
                agree += int(direct.label == other)
                if direct.label != other:
                    flips.append({"id": case["id"], "canonical": direct.label,
                                  "reversed": other})
    finally:
        client.close()
    return {"n": total, "agreement": agree / total if total else None, "flips": flips}


def embedding_arm(cases: list[dict]) -> dict:
    from sentence_transformers import SentenceTransformer
    from sklearn.linear_model import LogisticRegression
    from sklearn.preprocessing import StandardScaler
    from sklearn.pipeline import make_pipeline
    from itlr.core.embeddings import encode_passages, resolve_preset

    preset = resolve_preset("e5-base")
    model = SentenceTransformer(preset["model_name"])
    train = [c for c in cases if c["split"] == "C" and c["label"] in ROUTABLE]
    test = [c for c in cases if c["split"] != "C" and c["label"] in ROUTABLE]
    x_train = encode_passages(model, [c["query"] for c in train], preset)
    x_test = encode_passages(model, [c["query"] for c in test], preset)
    y_train = [c["label"] for c in train]
    clf = make_pipeline(StandardScaler(), LogisticRegression(max_iter=3000,
                                                             class_weight="balanced"))
    clf.fit(x_train, y_train)
    pred = clf.predict(x_test)
    probs = clf.predict_proba(x_test)
    classes = list(clf.classes_)
    gold = [c["label"] for c in test]
    rows = []
    for case, p, label in zip(test, probs, pred):
        rows.append({"id": case["id"], "gold": case["label"], "pred": str(label),
                     "probabilities": {cls: float(p[i]) for i, cls in enumerate(classes)}})
    correct = [r["gold"] == r["pred"] for r in rows]
    return {
        "arm": "embedding",
        "n_train": len(train), "n_test": len(test),
        "accuracy": sum(correct) / len(correct) if correct else None,
        "macro_f1": macro_f1(gold, [r["pred"] for r in rows]),
        "ece": ece([np.array([r["probabilities"].get(l, 0.0) for l in ROUTABLE])
                    for r in rows],
                   [1 if r["gold"] == r["pred"] else 0 for r in rows]),
        "rows": rows,
    }


def unresolved_by_intent(rows: list[dict]) -> dict:
    """Group rule misses by gold intent. Historical rows may lack raw predictions."""
    breakdown = {}
    for label in ROUTABLE:
        group = [r for r in rows if r["gold"] == label and r["source"] in {"laya", "fallback"}]
        if not group:
            continue
        accepted = [r for r in group if r["source"] == "laya"]
        latency = [r["ms"] for r in group if r.get("ms") is not None]
        breakdown[label] = {
            "n": len(group),
            "assist_correct_n": sum(r["pred"] == label for r in accepted),
            "laya_correct_n": (sum(r["laya_pred"] == label for r in group)
                               if all("laya_pred" in r for r in group) else None),
            "accepted_n": len(accepted),
            "acceptance_rate": len(accepted) / len(group),
            "decision_p50_ms": float(np.percentile(latency, 50)) if latency else None,
            "decision_p95_ms": float(np.percentile(latency, 95)) if latency else None,
        }
    return breakdown


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--split", choices=["C", "D", "H", "calibration", "dev", "holdout", "all"],
                    default="D")
    ap.add_argument("--fit", action="store_true")
    ap.add_argument("--embedding", action="store_true")
    ap.add_argument("--cache", choices=["on", "off"], default="off")
    ap.add_argument("--concurrency", type=int, default=1, choices=[1, 2, 4])
    ap.add_argument("--timeout-ms", type=int, default=350)
    ap.add_argument("--label-order", action="store_true")
    ap.add_argument("--out", type=Path)
    ap.add_argument("--summarize-saved", type=Path, help="Read a prior report without contacting Laya.")
    args = ap.parse_args()

    if args.summarize_saved:
        saved = json.loads(args.summarize_saved.read_text(encoding="utf-8"))
        print(json.dumps({"split": saved["split"], "unresolved_by_gold_intent":
                          unresolved_by_intent(saved["cases"])}, ensure_ascii=False, indent=2))
        return 0

    split_map = {"C": "C", "D": "D", "H": "H", "calibration": "C", "dev": "D", "holdout": "H"}
    cases = load_cases()
    if args.fit:
        cfg = _config(load_calibration(), cache=False, timeout_ms=args.timeout_ms)
        result = fit([c for c in cases if c["split"] == "C"], cfg)
        data = write_calibration(result, cases)
        print(json.dumps(data, ensure_ascii=False, indent=2))
        return 0

    if args.embedding:
        report = embedding_arm(cases)
        print(json.dumps({k: v for k, v in report.items() if k != "rows"},
                         ensure_ascii=False, indent=2))
        if args.out:
            args.out.parent.mkdir(parents=True, exist_ok=True)
            args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                                encoding="utf-8")
        return 0

    selected = [c for c in cases if args.split == "all" or c["split"] == split_map[args.split]]
    cfg = _config(load_calibration(), cache=args.cache == "on", timeout_ms=args.timeout_ms)
    base = arm_baseline(selected)
    decisions, run_stats = run_laya(selected, cfg, concurrency=args.concurrency)
    assist = _arm_from_decisions(selected, decisions, base)

    arms = {
        "baseline": summarize(selected, [{**b, "baseline_pred": b["raw_pred"]}
                                         for b in base], "baseline"),
        "laya": summarize(selected, [{**d, "pred": d["label"],
                                      "baseline_pred": next(
                                          b["raw_pred"] for b in base if b["id"] == d["id"])}
                                     for d in decisions], "laya"),
        "assist": summarize(selected, assist, "assist"),
    }
    report = {
        "manifest": json.loads(MANIFEST.read_text(encoding="utf-8")),
        "split": args.split,
        "n_cases": len(selected),
        "cache": args.cache,
        "concurrency": args.concurrency,
        "timeout_ms": args.timeout_ms,
        "calibration_version": cfg.calibration_version,
        "arms": arms,
        "latency": {
            "first_call_ms": run_stats["first_ms"],
            "rss_mb": run_stats["rss_mb"],
        },
        "cases": [{"id": r["id"], "gold": r["gold"], "pred": r["pred"], "laya_pred": r["label"],
                   "source": r["source"], "accepted": r.get("accepted"),
                   "reason": r.get("reason"), "p_max": r.get("p_max"),
                   "ms": round(r.get("ms", 0.0), 2)} for r in assist],
    }
    report["unresolved_by_gold_intent"] = unresolved_by_intent(report["cases"])
    if args.label_order:
        report["label_order"] = label_order_sensitivity(selected, cfg)
    if args.out:
        args.out.parent.mkdir(parents=True, exist_ok=True)
        args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n",
                            encoding="utf-8")
    print(json.dumps({k: report[k] for k in ("split", "n_cases", "cache", "arms", "unresolved_by_gold_intent")},
                     ensure_ascii=False, indent=2))
    return 0 if any(row["label"] is not None for row in decisions) else 1


if __name__ == "__main__":
    raise SystemExit(main())

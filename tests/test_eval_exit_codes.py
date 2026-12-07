"""Exercise failure exit codes using fixture inputs and provider doubles."""
import json
from types import SimpleNamespace

import pandas as pd
import pytest


def test_compare_retrieval_empty_selected_set_fails(monkeypatch, tmp_path):
    from eval import compare_retrieval as cli

    (tmp_path / "cases.jsonl").touch()
    monkeypatch.setattr(cli, "ROOT", tmp_path)
    monkeypatch.setattr(cli, "SETS", (("empty", "cases.jsonl"),))
    monkeypatch.setattr(cli, "load_items", lambda _: pd.DataFrame({"item_id": [1], "full_text": ["x"]}))
    monkeypatch.setattr(cli, "build_model", lambda _: None)
    monkeypatch.setattr(cli, "digest", lambda _: "fixture")
    out = tmp_path / "result.json"
    monkeypatch.setattr("sys.argv", ["compare_retrieval", "--arm", "lexical", "--out", str(out)])
    assert cli.main() == 1
    assert json.loads(out.read_text())["rows"] == []


def test_jev_zero_provider_responses_fails_but_keeps_report(monkeypatch, tmp_path):
    from eval import eval_jev_routing as cli

    root = tmp_path / "eval"
    root.mkdir()
    (root / "decision_cases_vi.jsonl").touch()
    monkeypatch.setattr(cli, "root", tmp_path)
    monkeypatch.setattr(cli, "load_cases", lambda: [{"id": "fixture", "split": "H", "label": "debug"}])
    monkeypatch.setattr(cli, "baseline_label", lambda _: (None, None))
    monkeypatch.setattr(cli, "preprocess", lambda _: ("fixture", "fixture"))
    monkeypatch.setattr(cli, "DecisionClient", lambda _: SimpleNamespace(decide=lambda _: None, close=lambda: None))
    monkeypatch.setenv("TYPESAFE_API_KEY", "test-only")
    out = tmp_path / "result.json"
    monkeypatch.setattr("sys.argv", ["eval_jev_routing", "--allow-paid", "--out", str(out)])
    assert cli.main() == 1
    assert json.loads(out.read_text())["responses"] == 0


@pytest.mark.parametrize(("mode", "accepted", "expected"), [("off", True, 0), ("off", False, 1), ("shadow", True, 1)])
def test_chat_comparison_requires_quality_and_model_results(monkeypatch, tmp_path, mode, accepted, expected):
    from eval import compare_chat_decisions as cli
    from itlr import engine

    class FixtureEngine:
        artifact_fingerprint = None

        def chat(self, query, **_):
            cli.runtime.classify(query)
            return {"response": "fixture"}

    monkeypatch.setattr(engine, "load_engine", FixtureEngine)
    monkeypatch.setattr(cli.runtime, "classify", lambda _: None)
    monkeypatch.setattr(cli.runtime, "startup", lambda: None)
    monkeypatch.setattr(cli.runtime, "shutdown", lambda: None)
    monkeypatch.setattr(cli, "load_cases", lambda: [{"query": "fixture"}])
    monkeypatch.setattr(cli, "check", lambda *_: {"pass": accepted})
    out = tmp_path / "result.json"
    monkeypatch.setattr("sys.argv", ["compare_chat_decisions", "--mode", mode, "--allow-paid", "--out", str(out)])
    assert cli.main() == expected
    assert json.loads(out.read_text())["total"] == 1

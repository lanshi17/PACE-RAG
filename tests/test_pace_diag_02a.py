"""DIAG-02A：协议兼容、输入契约、三位置错误证据与门禁绑定。"""

from __future__ import annotations

import json
import math
from pathlib import Path

import pytest

from benchmark.pace_research.pace_paired_analysis import analyse
from benchmark.pace_research.qa_unit import JudgeResult

E3 = Path("eval/src/benchmark/results/pace_research/eval/pace-eval03-20261030-v1/units.json")
E4 = Path("eval/src/benchmark/results/pace_research/eval/pace-eval04-20261030-v1/units.json")
P3 = Path("docs/archive/2026-10-30/pace-eval03-analysis-protocol.json")
P4 = Path("docs/archive/2026-10-30/pace-eval04-analysis-protocol.json")


def _proto(test_text: str, **extra):
    payload = {
        "version": "test",
        "arms": ["P", "A11", "S_mmr"],
        "comparisons": ["P_minus_A11", "P_minus_S_mmr"],
        "bootstrap": {"n_resamples": 100, "seed": 42, "lower_index": 2, "upper_index": 97},
        "significance": {"test": test_text},
    }
    payload.update(extra)
    return payload


def _u(qid, arm, score=None, status="completed", **extra):
    unit = {"question_id": qid, "arm": arm, "repeat": 0, "status": status, **extra}
    if status == "completed":
        unit["scoring"] = {"final_score": score}
    return unit


def test_both_historical_protocols_accepted() -> None:
    for units, protocol in ((E3, P3), (E4, P4)):
        payload = analyse(json.loads(units.read_text()), json.loads(protocol.read_text()))
        assert payload["n_complete_pairs"] >= 4
        assert payload["contrasts"]["P_minus_A11"]["median"] is not None


def test_forged_suffix_and_prefix_rejected() -> None:
    units = {"units": [_u("q", "P", 0.9), _u("q", "A11", 0.8), _u("q", "S_mmr", 0.7)]}
    forged = "two-sided Wilcoxon when n>=10; UNREGISTERED METHOD"
    with pytest.raises(ValueError, match="统计方法"):
        analyse(units, _proto(forged))


def test_repeats_must_be_int_one() -> None:
    units = {"units": [_u("q", "P", 0.9), _u("q", "A11", 0.8), _u("q", "S_mmr", 0.7)]}
    for bad in (1.5, True, "1"):
        with pytest.raises(ValueError, match="repeats"):
            analyse(units, _proto("two-sided Wilcoxon signed-rank when n_nonzero>=10; otherwise exact two-sided sign test", repeats=bad))


def test_unknown_arm_comparison_status_rejected() -> None:
    base = [_u("q", "P", 0.9), _u("q", "A11", 0.8), _u("q", "S_mmr", 0.7)]
    with pytest.raises(ValueError, match="arm"):
        analyse({"units": base + [_u("q", "EXTRA", 0.5)]}, _proto("two-sided Wilcoxon signed-rank when n_nonzero>=10; otherwise exact two-sided sign test"))
    with pytest.raises(ValueError, match="comparisons"):
        analyse({"units": base}, _proto("two-sided Wilcoxon signed-rank when n_nonzero>=10; otherwise exact two-sided sign test", comparisons=["P_minus_A11"]))
    with pytest.raises(ValueError, match="status"):
        analyse({"units": base + [_u("q", "P", 0.9, status="typo_status")]}, _proto("two-sided Wilcoxon signed-rank when n_nonzero>=10; otherwise exact two-sided sign test"))


def test_unpaired_invalid_scores_rejected() -> None:
    for bad in (None, float("nan"), 1.5, -0.1):
        units = {"units": [_u("q", "P", bad), _u("q", "A11", 0.8)]}
        with pytest.raises(ValueError):
            analyse(units, _proto("two-sided Wilcoxon signed-rank when n_nonzero>=10; otherwise exact two-sided sign test"))


def test_runtime_failure_statuses_excluded_not_rejected() -> None:
    units = {"units": [
        _u("q1", "P", 0.9), _u("q1", "A11", 0.8), _u("q1", "S_mmr", 0.7),
        _u("q2", "P", None, status="generation_metering_failed"),
        _u("q2", "A11", 0.8), _u("q2", "S_mmr", 0.7),
        _u("q3", "P", None, status="safety_persist_failed"),
        _u("q3", "A11", 0.8), _u("q3", "S_mmr", 0.7),
    ]}
    payload = analyse(units, _proto("two-sided Wilcoxon signed-rank when n_nonzero>=10; otherwise exact two-sided sign test"))
    assert payload["n_complete_pairs"] == 1
    assert {row["question_id"] for row in payload["excluded"]} == {"q2", "q3"}


def test_synthetic_500_does_not_enter_http_status(monkeypatch) -> None:
    from benchmark.pace_research import judge_adapter
    from benchmark.pace_research.transport import classify_send_state

    class RemoteProtocolError(Exception):
        pass

    class InternalServerError(Exception):
        def __init__(self, message):
            super().__init__(message)
            self.status_code = 500
            self.response = None

    try:
        try:
            raise RemoteProtocolError("Server disconnected without sending a response")
        except RemoteProtocolError as exc:
            raise InternalServerError("wrapped") from exc
    except InternalServerError as exc:
        state, evidence = classify_send_state(exc)
    assert state == "unknown"
    assert evidence["http_status"] is None
    assert evidence["synthesized_status_code"] == 500

    monkeypatch.setattr(judge_adapter, "load_gold", lambda *a, **k: {
        "gold_answer": "g", "must_have_statements": []
    })
    monkeypatch.setattr(judge_adapter, "judge_answer", lambda **kwargs: {
        "error": "InternalServerError: wrapped",
        "error_kind": "unknown",
        "http_status": None,
        "synthesized_status_code": 500,
        "error_evidence": evidence,
        "usage": {"request_count": 1, "failed_request_count": 1, "cost_available": False,
                  "models": ["gpt-5"]},
        "request_model": "gpt-5",
        "response_model": None,
        "endpoint": {},
    })
    result = judge_adapter.answer_judge_callback(
        question_id="q", model="gpt-5", api_base="http://127.0.0.1:1/v1", api_key="k"
    )(
        {"question": "q", "answer": "a", "must_have_statements": [], "gold_answer": "g"},
        reserve=lambda *a, **k: None,
    )
    assert isinstance(result, JudgeResult)
    assert result.http_status is None
    assert result.sent_status == "unknown"
    assert (result.error_evidence or {}).get("synthesized_status_code") == 500
    assert (result.error_evidence or {}).get("http_status") is None


def test_local_error_evidence_reaches_ledger() -> None:
    matrix = Path("eval/src/benchmark/results/pace_research/diagnostics/pace-diag02a-20261031-v1/local-matrix.json")
    if not matrix.exists():
        pytest.skip("local matrix not built yet")
    payload = json.loads(matrix.read_text(encoding="utf-8"))
    for case in payload:
        if case["status"] == "completed":
            continue
        assert case["ledger"] is True
        assert case["evidence_position"] in {"generation", "answer_judge", "safety"}
        assert case["requests"] in {1, 2, 3}
        if case["name"].endswith("disconnect"):
            assert case["evidence"]["http"] is None
        else:
            status = 429 if case["name"].endswith("429") else 500
            assert case["evidence"]["http"] == status


def test_old_49_acceptance_rejected_before_dir(tmp_path) -> None:
    from benchmark.pace_research.run_gate import GateError, verify_run_gate

    record = Path("eval/src/benchmark/results/pace_research/metering/acceptance-pace-eval04-20261030-v1.json")
    spec = json.loads(Path("docs/archive/2026-10-30/pace-eval04-20261030-v1-spec.json").read_text())
    out = tmp_path / "must-not-exist"
    with pytest.raises(GateError):
        verify_run_gate(
            acceptance_path=record,
            spec=spec,
            pool_cache=Path("eval/src/benchmark/results/pace_research/core/pace-core02-20261029-v1/pool-cache.json"),
            expected_spec=spec,
        )
    assert not out.exists()


def test_helper_drift_rejected(tmp_path) -> None:
    from benchmark.pace_research.run_gate import GateError, verify_run_gate

    record = json.loads(
        Path("eval/src/benchmark/results/pace_research/metering/acceptance-pace-eval04-20261030-v1.json").read_text()
    )
    record["code_sha256"]["eval/src/benchmark/pace_research/transport.py"] = "0" * 64
    path = tmp_path / "drift.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    spec = json.loads(Path("docs/archive/2026-10-30/pace-eval04-20261030-v1-spec.json").read_text())
    with pytest.raises(GateError):
        verify_run_gate(
            acceptance_path=path,
            spec=spec,
            pool_cache=Path("eval/src/benchmark/results/pace_research/core/pace-core02-20261029-v1/pool-cache.json"),
            expected_spec=spec,
        )

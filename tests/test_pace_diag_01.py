"""DIAG-01：分析契约、verified 端点校验与发送状态三态。"""

from __future__ import annotations

import json
from pathlib import Path

import httpx
import pytest

from benchmark.pace_research.pace_paired_analysis import analyse, holm
from prenatal_rag.evidence.metadata import MetadataError, load_metadata
from prenatal_rag.evidence_store import EvidenceStore

V3 = Path("eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata")


def _unit(qid: str, arm: str, score: float | None, status: str = "completed"):
    unit = {"question_id": qid, "arm": arm, "repeat": 0, "status": status}
    if status == "completed":
        unit["scoring"] = {"final_score": score}
    return unit


def _protocol():
    return {
        "version": "test",
        "arms": ["P", "A11", "S_mmr"],
        "comparisons": ["P_minus_A11", "P_minus_S_mmr"],
        "bootstrap": {"n_resamples": 100, "seed": 42, "lower_index": 2, "upper_index": 97},
        "significance": {"test": "two-sided Wilcoxon when n>=10; otherwise exact two-sided sign test"},
    }


def test_holm_cumulative_max() -> None:
    assert holm({"x": 0.03, "y": 0.04}) == {"x": 0.06, "y": 0.06}
    assert holm({"x": 0.04, "y": 0.03}) == {"x": 0.06, "y": 0.06}
    assert holm({"x": 0.02, "y": 0.02}) == {"x": 0.04, "y": 0.04}
    assert holm({"x": 0.03, "y": None}) == {"x": 0.06, "y": None}
    assert holm({"x": None, "y": None}) == {"x": None, "y": None}


def test_duplicate_units_rejected() -> None:
    units = {"units": [_unit("q", "P", 0.9), _unit("q", "P", 0.1), _unit("q", "A11", 0.8), _unit("q", "S_mmr", 0.7)]}
    with pytest.raises(ValueError, match="重复单元"):
        analyse(units, _protocol())


def test_invalid_scores_rejected() -> None:
    units = {"units": [_unit("q", "P", None), _unit("q", "A11", 0.8), _unit("q", "S_mmr", 0.7)]}
    with pytest.raises(ValueError, match="final_score"):
        analyse(units, _protocol())
    bad = {"units": [_unit("q", "P", 1.5), _unit("q", "A11", 0.8), _unit("q", "S_mmr", 0.7)]}
    with pytest.raises(ValueError, match="越界"):
        analyse(bad, _protocol())


def test_unknown_test_rule_rejected() -> None:
    protocol = _protocol()
    protocol["significance"] = {"test": "bootstrap-t"}
    with pytest.raises(ValueError, match="统计方法"):
        analyse({"units": []}, protocol)


def test_empty_pairs_and_all_ties() -> None:
    empty = analyse({"units": []}, _protocol())
    assert empty["contrasts"]["P_minus_A11"]["median"] is None
    assert empty["contrasts"]["P_minus_A11"]["p_value"] is None
    tied = analyse(
        {"units": [_unit("q", "P", 0.5), _unit("q", "A11", 0.5), _unit("q", "S_mmr", 0.5)]},
        _protocol(),
    )
    assert tied["contrasts"]["P_minus_A11"]["p_value"] == 1.0
    assert tied["contrasts"]["P_minus_A11"]["test"] == "all_ties"


def test_negative_safety_zero_is_quality_not_failure() -> None:
    payload = analyse(
        {
            "units": [
                _unit("q", "P", 0.0),
                _unit("q", "A11", 0.8),
                _unit("q", "S_mmr", 0.7),
                _unit("q2", "P", 0.9, status="answer_judge_failed"),
                _unit("q2", "A11", 0.8),
                _unit("q2", "S_mmr", 0.7),
            ]
        },
        _protocol(),
    )
    assert payload["n_complete_pairs"] == 1
    assert payload["excluded"][0]["question_id"] == "q2"


def test_verified_target_missing_new_side_hash_required(tmp_path) -> None:
    store = EvidenceStore("eval/src/benchmark/data/evidence_store", read_only=True)
    try:
        for name in ("schema.json", "anchor-metadata.jsonl", "relations.jsonl", "comparison-config.json"):
            (tmp_path / name).write_bytes((V3 / name).read_bytes())
        rels = [json.loads(line) for line in (tmp_path / "relations.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
        target = next(r for r in rels if r["relation_id"] == "ispd-nipt-2023-supersedes-2015")
        target["new_side"].pop("text_sha256", None)
        (tmp_path / "relations.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rels) + "\n", encoding="utf-8")
        with pytest.raises(MetadataError, match="text_sha256"):
            load_metadata(tmp_path, store=store)

        target["new_side"]["text_sha256"] = "0" * 64
        (tmp_path / "relations.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rels) + "\n", encoding="utf-8")
        with pytest.raises(MetadataError, match="文本哈希"):
            load_metadata(tmp_path, store=store)
    finally:
        store.close()


def test_legal_v3_still_loads() -> None:
    store = EvidenceStore("eval/src/benchmark/data/evidence_store", read_only=True)
    try:
        index = load_metadata(V3, store=store)
        assert index.version.endswith("v3")
    finally:
        store.close()


def test_send_state_classification() -> None:
    from benchmark.pace_research.transport import classify_send_state

    class RemoteProtocolError(Exception):
        pass

    class InternalServerError(Exception):
        def __init__(self, message, status_code=None, response=None):
            super().__init__(message)
            self.status_code = status_code
            self.response = response

    try:
        try:
            raise RemoteProtocolError("Server disconnected without sending a response")
        except RemoteProtocolError as exc:
            raise InternalServerError("wrapped", status_code=500) from exc
    except InternalServerError as exc:
        state, evidence = classify_send_state(exc)
    assert state == "unknown"
    assert evidence["http_response_observed"] is False
    assert evidence["status_source"] == "sdk_synthesized_status"

    request = httpx.Request("POST", "http://127.0.0.1:1/v1/responses")

    class RateLimit(Exception):
        def __init__(self, message, response):
            super().__init__(message)
            self.response = response

    # 只有真实响应头观测才能证明收到了 HTTP 响应；裸 response 属性只是候选。
    bare, bare_evidence = classify_send_state(
        RateLimit(
            "429",
            httpx.Response(429, headers={"x-request-id": "candidate-only"}, request=request),
        )
    )
    assert bare == "unknown"
    assert bare_evidence["http_response_observed"] is False
    assert bare_evidence["http_status"] is None
    assert bare_evidence["status_source"] == "unobserved_response_object"
    assert bare_evidence["upstream_request_id"] is None
    assert bare_evidence["candidate_status_code"] == 429
    assert bare_evidence["candidate_request_id"] == "candidate-only"

    from benchmark.pace_research.transport import ObservationSink

    sink = ObservationSink()
    sink.hook(httpx.Response(429, headers={"x-request-id": "actual-header"}, request=request))
    sent, evidence = classify_send_state(RateLimit("429", None), observation=sink.snapshot())
    assert sent == "sent" and evidence["http_status"] == 429
    assert evidence["upstream_request_id"] == "actual-header"
    assert evidence["observation_source"] == "httpx_response_hook"

    assert classify_send_state(ValueError("bad config"))[0] == "unknown"
    assert classify_send_state(ValueError("bad config"), phase="preflight")[0] == "not_sent"

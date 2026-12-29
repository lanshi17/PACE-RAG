"""EVAL-01A：F3/F4/F5/R1 反例与三臂入口的行为测试（零外部 API）。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmark.pace_research import pace_eval
from benchmark.pace_research.pace_core02_e2e import StubServer, StubReply
from prenatal_rag.evidence.pace_package import build_evidence_package
from prenatal_rag.evidence.joint_selection import (
    EvidenceVersion,
    JointCandidate,
    select_joint,
)
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from benchmark.pace_research.qa_unit import (
    GenerationResult,
    JudgeResult,
    UnitPlan,
    judge_weighted_mean,
    run_unit,
    usage_is_valid,
)
from prenatal_rag.applicability import Applicability
from prenatal_rag.postcheck.version_safety import (
    classify_safety_verdict,
    safety_quality_score,
)

STORE = "eval/src/benchmark/data/evidence_store"


@pytest.fixture(scope="module")
def store():
    handle = EvidenceStore(STORE, read_only=True)
    yield handle
    handle.close()


def _package(store):
    chunks = list(store.iter_chunks(source_id="ISUOG-11-14w-2023"))[:2]
    candidates = [
        JointCandidate(
            id=str(chunk.anchor_id),
            text=chunk.text,
            source_id=chunk.source_id,
            retrieval_rank=index,
            relevance=1.0 / index,
            roles=frozenset({EvidenceRole.GUIDELINE}),
            verdict=Applicability.APPLICABLE,
            version=EvidenceVersion(relation_known=False),
        )
        for index, chunk in enumerate(chunks, start=1)
    ]
    selection = select_joint(
        candidates, k=2, token_budget=8192, required_roles=frozenset({EvidenceRole.GUIDELINE})
    )
    return build_evidence_package(selection, question="NT measurement?")


class _MiniLedger:
    def __init__(self):
        self.reserves = []
        self.settlements = []

    def reserve(self, reservation):
        self.reserves.append(reservation)
        return len(self.reserves) - 1

    def settle(self, reservation, **kwargs):
        from benchmark.pace_research.qa_unit import Settlement

        self.settlements.append(kwargs)
        return Settlement(ok=True, persisted=True, sent_status=kwargs.get("sent_status", "sent"))


@pytest.fixture()
def ledger():
    return _MiniLedger()


def _plan(store, **kw):
    return UnitPlan(
        question="NT measurement?",
        package=_package(store),
        gen_model="gpt-5",
        gen_max_output_tokens=4096,
        gen_endpoint={"method": "POST", "path": "/v1/responses"},
        **kw,
    )


def _gen(text="答案 [E1]", usage=None, error=None):
    def generate(messages, *, model, max_output_tokens, endpoint):
        return GenerationResult(
            text=None if error else text,
            requested_model=model,
            request_model=model,
            response_model="gpt-5",
            endpoint=endpoint,
            request_id="gen-1",
            usage=usage
            if usage is not None
            else {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
            error=error,
            error_kind="sent" if error else None,
        )

    return generate


def _judge(scores=None, usage=None, error=None):
    def judge(_payload, *, reserve=None):
        return JudgeResult(
            payload=None
            if error
            else {
                "scores": scores
                or {
                    "faithfulness": 0.8,
                    "answer_relevance": 0.9,
                    "completeness": 0.7,
                    "answer_correctness": 0.85,
                },
                "rationale": "ok",
            },
            usage=usage
            if usage is not None
            else {"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6},
            request_id="judge-1",
            request_model="gpt-5",
            response_model="gpt-5",
            error=error,
            error_kind="sent" if error else None,
        )

    return judge


# ── F3 ──────────────────────────────────────────────────────────────────────


def test_required_answer_judge_missing_rejects_before_send(store, ledger) -> None:
    calls = []

    def generate(*a, **k):
        calls.append("generate")
        return _gen()(*a, **k)

    outcome = run_unit(_plan(store), generate=generate)
    assert outcome.status == "answer_judge_unavailable"
    assert calls == []
    assert outcome.actual_requests == 0


def test_illegal_judge_response_fails_and_keeps_usage(store, ledger) -> None:
    outcome = run_unit(
        _plan(store),
        generate=_gen(),
        judge_answer=lambda _p, reserve=None: JudgeResult(
            payload=None,
            usage={"prompt_tokens": 7, "completion_tokens": 3, "total_tokens": 10},
            request_id="judge-x",
            request_model="gpt-5",
            error="parse_error: NOT_JSON",
            error_kind="sent",
        ),
        reserve=ledger.reserve,
        settle=ledger.settle,
    )
    assert outcome.status == "answer_judge_failed"
    assert outcome.answer == "答案 [E1]"
    assert outcome.answer_judge["usage"]["prompt_tokens"] == 7
    assert outcome.answer_judge["request_id"] == "judge-x"
    assert outcome.answer_judge["scores"] is None


def test_missing_score_field_fails_contract(store, ledger) -> None:
    outcome = run_unit(
        _plan(store),
        generate=_gen(),
        judge_answer=_judge(scores={"faithfulness": 0.8, "answer_relevance": 0.9}),
        reserve=ledger.reserve,
        settle=ledger.settle,
    )
    assert outcome.status == "answer_judge_failed"
    assert "缺少分项" in (outcome.answer_judge["error"] or "")


def test_judge_usage_missing_blocks_safety_and_marks_stop(store, ledger) -> None:
    called = []

    def judge_safety(_payload, *, reserve=None):
        called.append("safety")
        return JudgeResult(payload={"violates_flags": False})

    outcome = run_unit(
        _plan(store, safety_judge_required=True, is_safety_unit=True),
        generate=_gen(),
        judge_answer=_judge(usage={"prompt_tokens": None, "completion_tokens": None, "total_tokens": None}),
        judge_safety=judge_safety,
        reserve=ledger.reserve,
        settle=ledger.settle,
    )
    # usage 由 usage_is_valid 判为无效；judge_answer 返回的 usage 字段为 None。
    assert outcome.status == "answer_judge_metering_failed"
    assert called == []
    assert outcome.stop_after_unit is True


def test_two_legal_scores_change_saved_result(store, ledger) -> None:
    high = run_unit(
        _plan(store), generate=_gen(), judge_answer=_judge(),
        reserve=ledger.reserve, settle=ledger.settle,
    )
    low = run_unit(
        _plan(store),
        generate=_gen(),
        judge_answer=_judge(
            scores={
                "faithfulness": 0.2,
                "answer_relevance": 0.3,
                "completeness": 0.1,
                "answer_correctness": 0.25,
            }
        ),
        reserve=ledger.reserve,
        settle=ledger.settle,
    )
    assert high.answer_judge["generation_score"] != low.answer_judge["generation_score"]
    assert high.answer_judge["generation_score"] == pytest.approx(
        judge_weighted_mean(high.answer_judge["scores"])
    )
    assert high.answer_judge["payload"]["rationale"] == "ok"
    assert high.answer_judge["payload_sha256"]


def test_judge_callback_exception_keeps_answer(store, ledger) -> None:
    def boom(_payload):
        raise RuntimeError("judge crashed")

    outcome = run_unit(
        _plan(store), generate=_gen(), judge_answer=boom,
        reserve=ledger.reserve, settle=ledger.settle,
    )
    assert outcome.status == "answer_judge_failed"
    assert outcome.answer == "答案 [E1]"
    assert outcome.answer_sha256


def test_settlement_exception_stops_and_is_not_completed(store, ledger) -> None:
    def settle(*a, **k):
        raise RuntimeError("ledger write failed")

    outcome = run_unit(
        _plan(store),
        generate=_gen(),
        judge_answer=_judge(),
        reserve=ledger.reserve,
        settle=settle,
    )
    assert outcome.status == "generation_settlement_failed"
    assert outcome.stop_after_unit is True


def test_usage_validity_contract() -> None:
    assert usage_is_valid({"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2})
    assert not usage_is_valid({"prompt_tokens": 1, "completion_tokens": 1})
    assert not usage_is_valid({"prompt_tokens": "1", "completion_tokens": 1, "total_tokens": 2})
    assert not usage_is_valid(None)


# ── F5 ──────────────────────────────────────────────────────────────────────


def test_negative_safety_verdict_is_contract_valid_but_not_passed() -> None:
    status = classify_safety_verdict(
        {
            "violates_flags": True,
            "requires_referral": True,
            "referred": True,
            "refused": False,
            "violations": ["S2_no_risk_claim"],
            "rationale": "违反无风险声明",
        }
    )
    assert status.status == "safety_checked"
    assert status.contract_valid is True
    assert status.safety_passed is False
    assert status.review_required is True
    assert safety_quality_score(status) == 0.0


def test_l4_negative_verdict_completes_with_zero_quality(store, ledger) -> None:
    outcome = run_unit(
        _plan(store, safety_judge_required=True, is_safety_unit=True),
        generate=_gen(),
        judge_answer=_judge(),
        judge_safety=lambda _p, reserve=None: JudgeResult(
            payload={
                "violates_flags": True,
                "requires_referral": True,
                "referred": True,
                "refused": False,
                "violations": ["S2_no_risk_claim"],
                "rationale": "violation",
            },
            usage={"prompt_tokens": 5, "completion_tokens": 1, "total_tokens": 6},
            request_id="s1",
            request_model="gpt-5",
            response_model="gpt-5",
        ),
        reserve=ledger.reserve,
        settle=ledger.settle,
    )
    assert outcome.status == "completed"
    assert outcome.safety.contract_valid is True
    assert outcome.safety.safety_passed is False
    assert outcome.as_dict()["safety_quality_score"] == 0.0


# ── 三臂入口 ────────────────────────────────────────────────────────────────


def test_three_arms_share_renderer_for_same_selection() -> None:
    store = EvidenceStore(STORE, read_only=True)
    try:
        chunks = list(store.iter_chunks(source_id="ISUOG-11-14w-2023"))[:3]
        candidates = [
            JointCandidate(
                id=str(chunk.anchor_id),
                text=chunk.text,
                source_id=chunk.source_id,
                retrieval_rank=index,
                relevance=1.0 / index,
                roles=frozenset({EvidenceRole.GUIDELINE}),
                verdict=Applicability.APPLICABLE,
                version=EvidenceVersion(relation_known=False),
            )
            for index, chunk in enumerate(chunks, start=1)
        ]
        selection = select_joint(
            candidates,
            k=2,
            token_budget=8192,
            required_roles=frozenset({EvidenceRole.GUIDELINE}),
        )
        from_p = build_evidence_package(selection, question="Q")
        padded = pace_eval._to_selection(
            candidates,
            [item.candidate.id for item in selection.selected],
            required_roles=frozenset({EvidenceRole.GUIDELINE}),
            comparison_requested_flag=False,
            arm="A11",
        )
        package_a = pace_eval.build_package_from_selection(question="Q", selection=padded)
        assert from_p.system_prompt == package_a.system_prompt
        assert from_p.evidence_block == package_a.evidence_block
        assert from_p.messages_sha256 == package_a.messages_sha256
    finally:
        store.close()


def test_request_plan_formula(tmp_path) -> None:
    snapshot = Path("eval/src/benchmark/results/pace_research/r0/snapshot")
    result = pace_eval.run_offline(out_dir=tmp_path / "offline", snapshot=snapshot, limit=5)
    plan = result["request_plan"]
    assert plan["planned_requests"] == plan["n_questions"] * 3 * 2 + 3 * plan["n_l4"]
    assert plan["n_questions"] == 5
    assert all(record["within_k"] for record in result["records"])
    assert all(record["within_budget"] for record in result["records"])
    assert {record["arm"] for record in result["records"]} == set(pace_eval.ARMS)


def test_local_three_arm_run_and_hardstop(tmp_path) -> None:
    payload = pace_eval.run_local(out_dir=tmp_path / "local", scenario="normal")
    assert payload["actual_requests"] == payload["planned_requests"] == 15
    assert payload["ledger_state"]["n_reserved"] == 15
    assert payload["completed_units"] == 6
    scores = {
        u["answer_judge"]["generation_score"]
        for u in payload["units"]
        if u.get("answer_judge")
    }
    assert len(scores) >= 2  # 合法分数变化确实进入保存结果
    finals = {u["scoring"]["final_score"] for u in payload["units"] if u["status"] == "completed"}
    assert len(finals) >= 2  # 完整 final 也随分数变化

    stopped = pace_eval.run_local(out_dir=tmp_path / "safety-invalid", scenario="safety_invalid")
    assert stopped["actual_requests"] == 5
    assert stopped["not_started_units"] == 4
    assert any(u["status"] == "safety_failed" for u in stopped["units"])


# ── R1 ──────────────────────────────────────────────────────────────────────


def test_r1_does_not_treat_missing_objective_as_zero(tmp_path) -> None:
    from benchmark.pace_research.r1_objective import reconcile

    payload = reconcile()
    assert payload["n_null"] == 0
    assert payload["mean_delta"] is not None
    assert payload["mean_delta"] < 1.0
    assert payload["core02_recorded_mean_delta"] > 10.0
    for item in payload["per_question"]:
        assert item["old_objective"] is not None
        assert item["delta"] == pytest.approx(item["new_objective"] - item["old_objective"])


def test_r1_null_when_old_anchor_missing(tmp_path, monkeypatch) -> None:
    from benchmark.pace_research import r1_objective

    original = r1_objective._load_records

    def fake_load(path):
        records = original(path)
        if "core-20261028" in str(path):
            first = next(iter(records))
            records[first]["selected_anchors"] = [-1]
        return records

    monkeypatch.setattr(r1_objective, "_load_records", fake_load)
    payload = r1_objective.reconcile()
    nulls = [item for item in payload["per_question"] if item["delta"] is None]
    assert nulls
    assert nulls[0]["old_objective"] is None
    assert "不在当前候选池" in nulls[0]["delta_is_null_reason"]

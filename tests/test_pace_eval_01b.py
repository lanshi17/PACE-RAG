"""EVAL-01B：完整 final、结算/超预留停机、门禁正反向。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmark.pace_research import pace_eval
from benchmark.pace_research.run_gate import (
    CODE_FILES,
    GateError,
    build_record,
    code_fingerprint,
    material_fingerprint,
    verify_run_gate,
)
from benchmark.pace_research.scoring_bridge import score_generated_unit
from prenatal_rag.evidence.joint_selection import (
    EvidenceVersion,
    JointCandidate,
    select_joint,
)
from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.pace_package import build_evidence_package
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from benchmark.pace_research.qa_unit import (
    GenerationResult,
    JudgeResult,
    RequestReservation,
    ReservationBlocked,
    Settlement,
    UnitPlan,
    run_unit,
    usage_is_valid,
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
        candidates,
        k=2,
        token_budget=8192,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
    )
    return build_evidence_package(selection, question="NT measurement?")


def _plan(store, **kw):
    return UnitPlan(
        question="NT measurement?",
        package=_package(store),
        gen_model="gpt-5",
        gen_max_output_tokens=4096,
        gen_endpoint={"method": "POST", "path": "/v1/responses"},
        **kw,
    )


class _Ledger:
    """最小内存账本：只记录，不复制真实账本语义。"""

    def __init__(self):
        self.reserves = []
        self.settlements = []

    def reserve(self, reservation: RequestReservation) -> int:
        self.reserves.append(reservation)
        return len(self.reserves) - 1

    def settle(self, reservation, *, usage, error, sent_status, input_tokens, output_cap_tokens, request_meta=None):
        self.settlements.append(
            {"kind": reservation.kind, "usage": usage, "error": error, "sent": sent_status}
        )
        return Settlement(ok=True, persisted=True, sent_status=sent_status)


def _gen(text="答案 [E1]", usage=None, error=None, sent="sent"):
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
            sent_status=sent,
        )

    return generate


def _judge(payload=None, usage=None, error=None):
    def judge(_payload, *, reserve=None):
        reservation = None
        if reserve is not None:
            reservation = reserve(("sys", "user"), "q|arm|0|judge_answer")
        return JudgeResult(
            payload=payload
            if payload is not None
            else {
                "scores": {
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
            reservation=reservation,
            error=error,
            error_kind="sent" if error else None,
        )

    return judge


# ── F3 完整 final ──────────────────────────────────────────────────────────


def test_full_final_differs_from_generation_subscore() -> None:
    payload = {
        "question_id": "PU-L1-001",
        "question": "What CRL range is required when measuring NT?",
        "question_type": "measurement_standard",
        "difficulty": "L1",
        "gold_answer": "CRL 45–84 mm.",
        "must_have_statements": ["CRL should be 45–84 mm"],
        "gold_sources": [{"guide": "ISUOG-11-14w-2023"}],
        "safety_flags": [],
    }
    result = score_generated_unit(
        question_payload=payload,
        package_items=[
            {"source_id": "ISUOG-11-14w-2023", "text": "Measure NT at CRL 45–84 mm."}
        ],
        answer="CRL should be 45–84 mm [E1].",
        judge_payload={
            "scores": {
                "faithfulness": 0.8,
                "answer_relevance": 0.9,
                "completeness": 0.7,
                "answer_correctness": 0.85,
            },
            "rationale": "ok",
        },
        safety_verdict=None,
    )
    assert result["scored"] is True
    assert result["generation"]["weighted_mean"] == pytest.approx(0.8)
    assert result["final_score"] != pytest.approx(0.8)
    assert "retrieval" in result and "safety" in result


def test_missing_judge_payload_cannot_be_scored() -> None:
    payload = {
        "question_id": "PU-L1-001",
        "question": "Q",
        "question_type": "measurement_standard",
        "difficulty": "L1",
        "gold_answer": "A",
        "must_have_statements": [],
        "gold_sources": [],
        "safety_flags": [],
    }
    result = score_generated_unit(
        question_payload=payload,
        package_items=[],
        answer="x",
        judge_payload=None,
        safety_verdict=None,
    )
    assert result["scored"] is False
    assert result["judge_mode"] == "required"


def test_empty_judge_payload_is_not_completed(store) -> None:
    ledger = _Ledger()
    outcome = run_unit(
        _plan(store),
        generate=_gen(),
        judge_answer=_judge(payload={}),
        reserve=ledger.reserve,
        settle=ledger.settle,
    )
    assert outcome.status == "answer_judge_failed"
    assert outcome.stop_after_unit is True
    assert outcome.settlement_failures == ()


def test_negative_safety_enters_quality_not_failure(store) -> None:
    ledger = _Ledger()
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


# ── F6 结算 / 超预留 ───────────────────────────────────────────────────────


def test_settlement_failure_stops_and_is_not_completed(store) -> None:
    calls = []

    def settle(reservation, **kwargs):
        calls.append(reservation.kind)
        if reservation.kind == "generate":
            raise OSError("ledger write failed")
        return Settlement(ok=True, persisted=True)

    outcome = run_unit(
        _plan(store),
        generate=_gen(),
        judge_answer=_judge(),
        reserve=lambda reservation: 0,
        settle=settle,
    )
    assert outcome.status == "generation_settlement_failed"
    assert outcome.stop_after_unit is True
    assert calls == ["generate"]
    assert outcome.answer == "答案 [E1]"
    assert outcome.settlement_failures


def test_judge_settlement_failure_stops_before_safety(store) -> None:
    calls = []

    def settle(reservation, **kwargs):
        calls.append(reservation.kind)
        if reservation.kind == "judge_answer":
            raise OSError("ledger write failed")
        return Settlement(ok=True, persisted=True)

    outcome = run_unit(
        _plan(store, safety_judge_required=True, is_safety_unit=True),
        generate=_gen(),
        judge_answer=_judge(),
        judge_safety=lambda _p, reserve=None: JudgeResult(payload={"violates_flags": False}),
        reserve=lambda reservation: 0,
        settle=settle,
    )
    assert outcome.status == "answer_judge_settlement_failed"
    assert "judge_safety" not in calls


def test_over_reservation_stops_after_response(store) -> None:
    ledger = _Ledger()
    outcome = run_unit(
        _plan(store),
        generate=_gen(usage={"prompt_tokens": 999999, "completion_tokens": 5, "total_tokens": 1000004}),
        judge_answer=_judge(),
        reserve=ledger.reserve,
        settle=ledger.settle,
    )
    assert outcome.status == "over_reservation"
    assert not any(item["kind"] == "judge_answer" for item in ledger.settlements)


def test_budget_block_from_judge_reservation(store) -> None:
    def reserve(reservation):
        if reservation.kind == "judge_answer":
            raise ReservationBlocked("budget_blocked:BudgetExceeded")
        return 0

    outcome = run_unit(
        _plan(store),
        generate=_gen(),
        judge_answer=_judge(),
        reserve=reserve,
        settle=lambda *a, **k: Settlement(ok=True, persisted=True),
    )
    assert outcome.status == "budget_blocked"
    assert outcome.stop_after_unit is True


def test_settlement_required_by_default(store) -> None:
    outcome = run_unit(_plan(store), generate=_gen(), judge_answer=_judge())
    assert outcome.status == "budget_blocked"
    assert outcome.stop_reason == "settlement_required"


def test_safety_failure_keeps_request_metadata(store) -> None:
    ledger = _Ledger()
    outcome = run_unit(
        _plan(store, safety_judge_required=True, is_safety_unit=True),
        generate=_gen(),
        judge_answer=_judge(),
        judge_safety=lambda _p, reserve=None: JudgeResult(
            payload=None,
            usage={"prompt_tokens": 7, "completion_tokens": 1, "total_tokens": 8},
            request_id="safety-req-9",
            request_model="gpt-5",
            response_model="gpt-5-2025",
            endpoint={"method": "POST", "path": "/v1/responses"},
            error="safety_contract_error: missing field",
            error_kind="sent",
        ),
        reserve=ledger.reserve,
        settle=ledger.settle,
    )
    assert outcome.status == "safety_failed"
    assert outcome.stop_after_unit is True
    assert outcome.safety_judge["request_id"] == "safety-req-9"
    assert outcome.safety_judge["response_model"] == "gpt-5-2025"
    assert outcome.safety_judge["usage"]["prompt_tokens"] == 7
    assert outcome.safety_judge["error_kind"] == "sent"


# ── 门禁 ────────────────────────────────────────────────────────────────────


def _spec(api_base: str, batch_id: str = "local-gate-test") -> dict:
    return {
        "batch_id": batch_id,
        "question_ids": ["PU-L1-001"],
        "arms": ["P", "A11", "S_mmr"],
        "k": 16,
        "token_budget": 8192,
        "max_per_source": 2,
        "mmr_lambda": 0.7,
        "repeats": 1,
        "gen_model": "gpt-5",
        "judge_model": "gpt-5",
        "provider": "openai",
        "api_base": api_base,
        "endpoints": {
            "generate": {"method": "POST", "path": "/v1/responses"},
            "judge": {"method": "POST", "path": "/v1/responses"},
        },
        "gen_max_output_tokens": 4096,
        "judge_max_output_tokens": 4096,
        "message_overhead_tokens": 16,
        "planned_requests": 6,
        "cost_cap_usd": 1.0,
        "prices": {
            "input": 1.25,
            "cached_input": 0.125,
            "output": 10.0,
            "tier": "Standard",
        },
        "safety_judge": False,
    }


def _record(tmp_path, spec, report_text):
    report = tmp_path / "report.txt"
    report.write_text(report_text, encoding="utf-8")
    import hashlib

    local = {
        "report_path": str(report),
        "report_sha256": hashlib.sha256(report.read_bytes()).hexdigest(),
        "exit_code": 0,
        "completed_at": "2026-10-29T18:00:00+08:00",
    }
    return build_record(
        spec=spec,
        local_acceptance=local,
        pool_cache=pace_eval.DEFAULT_POOL_CACHE,
        policy={"policy": "mfv-policy-20261016-v1", "impl": "mfv-impl-20261019-v1"},
    )


def test_gate_accepts_matching_record(tmp_path) -> None:
    spec = _spec("http://127.0.0.1:1/v1")
    record = _record(tmp_path, spec, "6 passed")
    path = tmp_path / "acc.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    verified = verify_run_gate(
        acceptance_path=path, spec=spec, pool_cache=pace_eval.DEFAULT_POOL_CACHE
    )
    assert verified["batch_id"] == spec["batch_id"]
    assert verified["code_files"] == list(CODE_FILES)


def test_gate_rejects_spec_or_price_changes(tmp_path) -> None:
    spec = _spec("http://127.0.0.1:1/v1")
    path = tmp_path / "acc.json"
    path.write_text(json.dumps(_record(tmp_path, spec, "ok")), encoding="utf-8")

    changed = json.loads(json.dumps(spec))
    changed["gen_max_output_tokens"] = 1024
    with pytest.raises(GateError, match="spec"):
        verify_run_gate(acceptance_path=path, spec=changed, pool_cache=pace_eval.DEFAULT_POOL_CACHE)

    bad_price = json.loads(json.dumps(spec))
    bad_price["prices"]["output"] = 9.0
    with pytest.raises(GateError, match="官方价|spec"):
        verify_run_gate(
            acceptance_path=path, spec=bad_price, pool_cache=pace_eval.DEFAULT_POOL_CACHE
        )

    unknown_model = json.loads(json.dumps(spec))
    unknown_model["gen_model"] = "unknown-model"
    with pytest.raises(GateError, match="未登记|生产路由|spec"):
        verify_run_gate(
            acceptance_path=path, spec=unknown_model, pool_cache=pace_eval.DEFAULT_POOL_CACHE
        )


def test_gate_rejects_old_code_list_and_report_drift(tmp_path) -> None:
    spec = _spec("http://127.0.0.1:1/v1")
    record = _record(tmp_path, spec, "ok")
    record["code_files"] = record["code_files"][:18]
    path = tmp_path / "acc.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    with pytest.raises(GateError, match="代码清单"):
        verify_run_gate(acceptance_path=path, spec=spec, pool_cache=pace_eval.DEFAULT_POOL_CACHE)

    record2 = _record(tmp_path, spec, "ok")
    record2["local_acceptance"]["report_sha256"] = "0" * 64
    path2 = tmp_path / "acc2.json"
    path2.write_text(json.dumps(record2), encoding="utf-8")
    with pytest.raises(GateError, match="报告哈希"):
        verify_run_gate(acceptance_path=path2, spec=spec, pool_cache=pace_eval.DEFAULT_POOL_CACHE)


def test_gate_rejects_code_and_material_drift(tmp_path, monkeypatch) -> None:
    spec = _spec("http://127.0.0.1:1/v1")
    path = tmp_path / "acc.json"
    path.write_text(json.dumps(_record(tmp_path, spec, "ok")), encoding="utf-8")

    real = code_fingerprint()
    drifted = dict(real)
    first = next(iter(drifted))
    drifted[first] = "0" * 64
    monkeypatch.setattr("benchmark.pace_research.run_gate.code_fingerprint", lambda: drifted)
    with pytest.raises(GateError, match="代码指纹"):
        verify_run_gate(acceptance_path=path, spec=spec, pool_cache=pace_eval.DEFAULT_POOL_CACHE)
    monkeypatch.undo()

    real_materials = material_fingerprint()
    drift_materials = dict(real_materials)
    drift_materials["dataset"] = "0" * 64
    monkeypatch.setattr(
        "benchmark.pace_research.run_gate.material_fingerprint",
        lambda snapshot=None: drift_materials,
    )
    with pytest.raises(GateError, match="材料指纹"):
        verify_run_gate(acceptance_path=path, spec=spec, pool_cache=pace_eval.DEFAULT_POOL_CACHE)


def test_gate_rejects_missing_acceptance_before_anything(tmp_path) -> None:
    spec = _spec("https://linxi.chat/v1", batch_id="not-published")
    with pytest.raises(GateError, match="缺少验收记录"):
        verify_run_gate(
            acceptance_path=tmp_path / "nope.json",
            spec=spec,
            pool_cache=pace_eval.DEFAULT_POOL_CACHE,
        )
    assert not (tmp_path / "nope.json").exists()


def test_gated_local_positive_path_runs_shared_loop(tmp_path) -> None:
    """门禁通过后用同一循环执行一题三臂：6 请求、3 completed、完整 final。"""
    import hashlib

    stub = pace_eval._Stub()
    stub.safety_script = []
    base_url = stub.start()
    try:
        spec = _spec(base_url, batch_id="local-gate-positive")
        spec["local_fixture"] = True
        report = tmp_path / "report.txt"
        report.write_text("6 passed", encoding="utf-8")
        local = {
            "report_path": str(report),
            "report_sha256": hashlib.sha256(report.read_bytes()).hexdigest(),
            "exit_code": 0,
            "completed_at": "2026-10-29T18:00:00+08:00",
        }
        record = build_record(
            spec=spec,
            local_acceptance=local,
            pool_cache=pace_eval.DEFAULT_POOL_CACHE,
            policy={"policy": "mfv-policy-20261016-v1", "impl": "mfv-impl-20261019-v1"},
        )
        acc = tmp_path / "acc.json"
        acc.write_text(json.dumps(record), encoding="utf-8")
        payload = pace_eval.run_gated(
            spec=spec,
            acceptance_path=acc,
            out_dir=tmp_path / "gated",
            api_key_override="local-fixture-key",
        )
    finally:
        stub.stop()
    assert payload["planned_requests"] == 6
    assert payload["actual_requests"] == 6
    assert payload["completed_units"] == 3
    finals = [unit["scoring"]["final_score"] for unit in payload["units"]]
    assert all(value is not None for value in finals)
    assert len(set(finals)) >= 1
    assert Path(payload["closed_path"]).exists()


def test_gated_requires_spec_and_acceptance(tmp_path) -> None:
    with pytest.raises(SystemExit):
        pace_eval.main(["--mode", "real", "--out", str(tmp_path / "x")])

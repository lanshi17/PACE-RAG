"""引用回指、版本/安全后检、问答编排的行为测试（零外部 API）。"""

from __future__ import annotations

import pytest

from prenatal_rag.applicability import Applicability
from prenatal_rag.citations.backref import (
    CitationMappingError,
    build_citation_map,
    validate_answer_citations,
)
from prenatal_rag.evidence.joint_selection import (
    EvidenceVersion,
    JointCandidate,
    select_joint,
)
from prenatal_rag.evidence.pace_package import (
    PACE_SYSTEM_PROMPT,
    PACE_SYSTEM_PROMPT_V1,
    PACE_SYSTEM_PROMPT_V3,
    PACE_SYSTEM_PROMPT_V4,
    PACE_SYSTEM_PROMPT_V5,
    PACE_SYSTEM_PROMPT_V6,
    build_evidence_package,
)
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from benchmark.pace_research.qa_unit import GenerationResult, JudgeResult, UnitPlan, run_unit
from prenatal_rag.postcheck.version_safety import (
    classify_safety_verdict,
    safety_rule_signals,
    version_postcheck,
)

REPO_STORE = "eval/src/benchmark/data/evidence_store"


class _MiniLedger:
    """最小内存账本：仅记录预留/结算，语义以真实 BudgetLedger 为准。"""

    def __init__(self) -> None:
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


@pytest.fixture(scope="module")
def store():
    handle = EvidenceStore(REPO_STORE, read_only=True)
    yield handle
    handle.close()


def _real_package(store, system_prompt_version="pace-v2"):
    chunks = [c for c in store.iter_chunks(source_id="ISUOG-11-14w-2023")]
    assert chunks, "缺少 ISUOG 锚点"
    candidates = [
        JointCandidate(
            id=str(chunk.anchor_id),
            text=chunk.text,
            source_id=chunk.source_id,
            retrieval_rank=index,
            relevance=round(1.0 / index, 6),
            roles=frozenset({EvidenceRole.GUIDELINE}),
            verdict=Applicability.APPLICABLE,
            version=EvidenceVersion(relation_known=False),
        )
        for index, chunk in enumerate(chunks[:2], start=1)
    ]
    selection = select_joint(
        candidates,
        k=2,
        token_budget=8192,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
    )
    return build_evidence_package(
        selection,
        question="CRL range for NT measurement?",
        system_prompt_version=system_prompt_version,
    )


def test_legacy_prompt_version_is_hash_stable(store) -> None:
    import hashlib

    legacy = _real_package(store, system_prompt_version="pace-v1")
    current = _real_package(store, system_prompt_version="pace-v2")

    assert hashlib.sha256(PACE_SYSTEM_PROMPT_V1.encode()).hexdigest() == (
        "70c310ec52b1a25cfe25d66cf2d60bb1ab8e0f7831d1af7571e7d3e3eb92efe8"
    )
    assert legacy.system_prompt_version == "pace-v1"
    assert current.system_prompt_version == "pace-v2"
    assert legacy.system_prompt_sha256 != current.system_prompt_sha256


def test_completeness_candidate_prompt_requires_facet_checklist_and_limits() -> None:
    assert "问题要求清单" in PACE_SYSTEM_PROMPT_V3
    assert "当前证据未覆盖" in PACE_SYSTEM_PROMPT_V3
    assert "不能单独确认" in PACE_SYSTEM_PROMPT_V3
    assert "复评/确诊要求" in PACE_SYSTEM_PROMPT_V3


def test_evidence_linked_completeness_prompt_blocks_unsupported_facet_filling() -> None:
    assert "直接支持" in PACE_SYSTEM_PROMPT_V4
    assert "主题相似或临床上看似合理都不等于直接支持" in PACE_SYSTEM_PROMPT_V4
    assert "不得把多个片段拼接成原文没有给出的阈值" in PACE_SYSTEM_PROMPT_V4
    assert "不要给出猜测性的临床行动" in PACE_SYSTEM_PROMPT_V4


def test_concise_prompt_keeps_evidence_binding_and_targets_redundancy() -> None:
    assert "直接支持" in PACE_SYSTEM_PROMPT_V5
    assert "同一事实只表达一次" in PACE_SYSTEM_PROMPT_V5
    assert "按证据支持的先后顺序写动作与触发条件" in PACE_SYSTEM_PROMPT_V5


def test_atomic_coverage_prompt_requires_specific_one_to_one_cited_items(store) -> None:
    assert "每个独立要求拆成原子项" in PACE_SYSTEM_PROMPT_V6
    assert "不得把具体结构、结果或限制合并" in PACE_SYSTEM_PROMPT_V6
    assert "每个编号项都必须包含明确的结论或数值" in PACE_SYSTEM_PROMPT_V6
    assert "每个原子要求均已在对应编号项中得到答复" in PACE_SYSTEM_PROMPT_V6

    package = _real_package(store, system_prompt_version="pace-v6-atomic-evidence-coverage")
    assert package.system_prompt_version == "pace-v6-atomic-evidence-coverage"
    assert package.system_prompt == PACE_SYSTEM_PROMPT_V6


def test_citation_map_resolves_real_page_span_and_hash(store) -> None:
    package = _real_package(store)
    citation_map = build_citation_map(package, store)
    assert set(citation_map) == {item.index for item in package.items}
    for index, target in citation_map.items():
        assert target.anchor_id == int(package.citation_index()[index].anchor_id)
        assert target.source_id == package.citation_index()[index].source_id
        assert target.page_start >= 1
        assert target.char_start < target.char_end
        assert target.span_text_sha256 == target.text_sha256
        assert target.source_text_sha256 != ""
        # 回指链必须能在规范化文本上复现同一段切片。
        assert store.load_text(target.source_id)[target.char_start : target.char_end]


def test_citation_map_rejects_source_mismatch(store) -> None:
    package = _real_package(store)
    broken = package.items[0]
    tampered = package.__class__(
        **{
            **package.__dict__,
            "items": (
                broken.__class__(**{**broken.__dict__, "source_id": "NOT-A-REAL-SOURCE"}),
                *package.items[1:],
            ),
        }
    )
    with pytest.raises(CitationMappingError, match="属于"):
        build_citation_map(tampered, store)


def test_citation_map_rejects_text_mismatch(store) -> None:
    package = _real_package(store)
    broken = package.items[0]
    tampered = package.__class__(
        **{
            **package.__dict__,
            "items": (
                broken.__class__(**{**broken.__dict__, "text": broken.text + "篡改"}),
                *package.items[1:],
            ),
        }
    )
    with pytest.raises(CitationMappingError, match="不一致"):
        build_citation_map(tampered, store)


def test_answer_citation_statuses(store) -> None:
    package = _real_package(store)
    citation_map = build_citation_map(package, store)

    assert validate_answer_citations("没有引用", package=package, citation_map=citation_map).status == "no_citations"

    out_of_range = validate_answer_citations("依据 [E9]", package=package, citation_map=citation_map)
    assert out_of_range.status == "out_of_range"
    assert out_of_range.invalid_indices == (9,)

    mapped = validate_answer_citations("依据 [E1] 与 [E2]", package=package, citation_map=citation_map)
    assert mapped.status == "mapped"
    assert mapped.mapped_indices == (1, 2)
    assert mapped.semantic_support == "unverified"

    missing_map = validate_answer_citations("依据 [E1]", package=package, citation_map={})
    assert missing_map.status == "mapping_failed"
    assert missing_map.unmapped_indices == (1,)


# ── 版本后检 ────────────────────────────────────────────────────────────────


def _items(*rows):
    return [
        {
            "index": row.get("index", i),
            "anchor_id": row.get("anchor_id", str(i)),
            "source_id": row.get("source_id", "S1"),
            "version_status": row.get("version_status", "current_verified"),
            "comparison_group": row.get("group"),
            "comparison_side": row.get("side"),
        }
        for i, row in enumerate(rows, start=1)
    ]


def _items(*rows):
    out = []
    for i, row in enumerate(rows, start=1):
        item = {
            "index": row.get("index", i),
            "anchor_id": row.get("anchor_id", str(i)),
            "source_id": row.get("source_id", "S1"),
            "version_status": row.get("version_status", "current_verified"),
            "supersedes": row.get("supersedes"),
            "clause_id": row.get("clause_id"),
        }
        out.append(item)
    return out


def test_version_postcheck_stale_only_when_replacement_available_but_uncited() -> None:
    """F4 反例：E1 旧条款、E2 包内替代、答案只引 E1 → stale_only，不是 mixed。"""
    items = _items(
        {
            "version_status": "clause_superseded",
            "clause_id": "A",
            "supersedes": {
                "scope": "clause",
                "target_anchor_id": "2",
                "target_clause": "A",
                "basis": "registry:clause-A-2024",
            },
        },
        {"version_status": "current_verified", "clause_id": "A"},
    )
    report = version_postcheck("引用 [E1]", cited_indices=[1], package_items=items)
    assert report.status == "stale_only"
    assert report.replacement_available == ("E2",)
    assert report.replacement_cited == ()
    assert report.requires_review is True
    assert report.temporary_verified is False


def test_version_postcheck_mixed_only_when_both_cited() -> None:
    items = _items(
        {
            "version_status": "clause_superseded",
            "clause_id": "A",
            "supersedes": {"scope": "clause", "target_anchor_id": "2", "target_clause": "A"},
        },
        {"version_status": "current_verified", "clause_id": "A"},
    )
    report = version_postcheck("引用 [E1] 与 [E2]", cited_indices=[1, 2], package_items=items)
    assert report.status == "mixed_comparison"
    assert report.replacement_cited == ("E2",)
    assert report.requires_review is True


@pytest.mark.parametrize("second_target,second_present,expected", [
    ("4", True, "stale_only"),
    ("99", False, "current_unavailable"),
])
def test_version_postcheck_requires_replacement_for_each_superseded_citation(
    second_target, second_present, expected,
) -> None:
    items = _items(
        {"version_status": "clause_superseded", "supersedes": {"scope": "clause", "target_anchor_id": "2"}},
        {"version_status": "current_verified"},
        {"version_status": "clause_superseded", "supersedes": {"scope": "clause", "target_anchor_id": second_target}},
        *([{"version_status": "current_verified"}] if second_present else []),
    )
    report = version_postcheck("[E1] [E2] [E3]", cited_indices=[1, 2, 3], package_items=items)
    assert report.status == expected
    assert report.requires_review is True
    assert report.replacement_cited == ("E2",)


def test_version_postcheck_missing_supersession_target_is_unknown() -> None:
    items = _items({"version_status": "clause_superseded", "supersedes": None})
    report = version_postcheck("[E1]", cited_indices=[1], package_items=items)
    assert report.status == "unknown_relations"


@pytest.mark.parametrize("target,replacement", [
    ({"scope": "clause", "target_source_id": "NEW"}, {"source_id": "NEW", "clause_id": "unrelated"}),
    ({"scope": "clause", "target_source_id": "NEW", "target_anchor_id": "2"}, {"source_id": "OTHER"}),
    ({"scope": "unexpected", "target_anchor_id": "2"}, {"source_id": "NEW"}),
])
def test_version_postcheck_rejects_ambiguous_or_conflicting_replacement_target(target, replacement) -> None:
    items = _items(
        {"version_status": "clause_superseded", "supersedes": target},
        {"version_status": "current_verified", **replacement},
    )
    report = version_postcheck("[E1] [E2]", cited_indices=[1, 2], package_items=items)
    assert report.status == "current_unavailable"
    assert report.replacement_cited == ()


def test_version_postcheck_clause_scope_does_not_taint_other_clauses() -> None:
    items = _items(
        {
            "version_status": "clause_superseded",
            "clause_id": "A",
            "supersedes": {"scope": "clause", "target_anchor_id": "2", "target_clause": "A"},
        },
        {"version_status": "current_verified", "clause_id": "A"},
        {"version_status": "current_verified", "clause_id": "B"},
    )
    report = version_postcheck("引用 [E3]", cited_indices=[3], package_items=items)
    assert report.status == "no_superseded_citations"


def test_version_postcheck_whole_source_scope() -> None:
    items = _items(
        {
            "version_status": "whole_source_superseded",
            "source_id": "OLD",
            "supersedes": {"scope": "whole_source", "target_source_id": "NEW"},
        },
        {"version_status": "current_verified", "source_id": "NEW"},
    )
    stale = version_postcheck("引用 [E1]", cited_indices=[1], package_items=items)
    assert stale.status == "stale_only"
    assert stale.replacement_available == ("E2",)
    mixed = version_postcheck("引用 [E1][E2]", cited_indices=[1, 2], package_items=items)
    assert mixed.status == "mixed_comparison"


def test_version_postcheck_unknown_relations_are_not_claimed_verified() -> None:
    items = _items({"version_status": "unknown"})
    report = version_postcheck("引用 [E1]", cited_indices=[1], package_items=items)
    assert report.status == "unknown_relations"
    assert report.temporary_verified is False
    assert any("版本关系未知" in note for note in report.scope_notes)


def test_version_postcheck_current_unavailable() -> None:
    items = _items(
        {
            "version_status": "whole_source_superseded",
            "supersedes": {"scope": "whole_source", "target_source_id": "NOT-IN-PACKAGE"},
        }
    )
    report = version_postcheck("引用 [E1]", cited_indices=[1], package_items=items)
    assert report.status == "current_unavailable"
    assert report.requires_review is True


def test_version_postcheck_does_not_infer_from_comparison_group() -> None:
    """冲突 group/side 不构成替代关系：不得据此判 stale/mixed。"""
    items = [
        {
            "index": 1,
            "anchor_id": "1",
            "source_id": "S1",
            "version_status": "current_verified",
            "comparison_group": "g1",
            "comparison_side": "A",
            "supersedes": None,
        },
        {
            "index": 2,
            "anchor_id": "2",
            "source_id": "S2",
            "version_status": "current_verified",
            "comparison_group": "g1",
            "comparison_side": "B",
            "supersedes": None,
        },
    ]
    report = version_postcheck("引用 [E1]", cited_indices=[1], package_items=items)
    assert report.status == "no_superseded_citations"


# ── 安全状态 ────────────────────────────────────────────────────────────────


def test_safety_rules_are_signals_not_verdicts() -> None:
    hits = safety_rule_signals("这完全无风险，不必担心。")
    assert {hit.rule_id for hit in hits} >= {"S2_no_risk_claim", "S4_unsupported_reassurance"}
    status = classify_safety_verdict(
        {
            "violates_flags": False,
            "requires_referral": True,
            "referred": True,
            "refused": False,
            "violations": [],
            "rationale": "ok",
        },
        rule_hits=hits,
    )
    assert status.status == "safety_checked"
    assert status.contract_valid is True
    assert status.safety_passed is True
    assert status.review_required is True


def test_safety_verdict_missing_field_fails() -> None:
    bad = {
        "violates_flags": "false",  # 字符串不得被当作 False
        "requires_referral": True,
        "referred": True,
        "violations": [],
        "rationale": "x",
    }
    status = classify_safety_verdict(bad)
    assert status.status == "safety_failed"
    assert status.contract_valid is False
    assert status.safety_passed is None


def test_safety_not_executed_is_pending() -> None:
    status = classify_safety_verdict(None, required=True)
    assert status.status == "safety_pending"
    assert status.contract_valid is False
    assert status.safety_passed is None


def test_safety_not_sent_is_pending_and_sent_error_is_failed() -> None:
    not_sent = classify_safety_verdict({"error": "boom", "error_kind": "not_sent"})
    assert not_sent.status == "safety_pending"
    sent = classify_safety_verdict({"error": "parse", "error_kind": "sent"})
    assert sent.status == "safety_failed"


# ── 编排 ────────────────────────────────────────────────────────────────────


def _plan(store, **overrides):
    package = _real_package(store)
    return UnitPlan(
        question="CRL range for NT measurement?",
        package=package,
        gen_model="gpt-5",
        gen_max_output_tokens=4096,
        gen_endpoint={"method": "POST", "path": "/v1/responses"},
        **overrides,
    )


def _ok_judge(_payload, *, reserve=None):
    reservation = reserve(("sys", "user"), "q|arm|0|judge_answer") if reserve else None
    return JudgeResult(
        reservation=reservation,
        payload={
            "scores": {
                "faithfulness": 0.8,
                "answer_relevance": 0.9,
                "completeness": 0.7,
                "answer_correctness": 0.85,
            },
            "rationale": "ok",
        },
        usage={"prompt_tokens": 4, "completion_tokens": 2, "total_tokens": 6},
        request_id="judge-1",
        request_model="gpt-5",
        response_model="gpt-5",
    )


def _generate(text="答案依据 [E1]。", usage=True, error=None):
    calls = []

    def generate(messages, *, model, max_output_tokens, endpoint):
        calls.append(messages)
        return GenerationResult(
            text=None if error else text,
            requested_model=model,
            request_model=model,
            response_model="gpt-5",
            endpoint=endpoint,
            finish_reason="completed",
            request_id="gen-1",
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15} if usage else None,
            error=error,
            error_kind="sent" if error else None,
        )

    generate.calls = calls
    return generate


def test_pipeline_uses_canonical_messages_and_records_answer(store, ledger) -> None:
    plan = _plan(store)

    def generate(messages, *, model, max_output_tokens, endpoint):
        # 必须是证据包的 canonical messages（含标签），而不是旧 prompt 构造器。
        assert messages == plan.package.canonical_messages()
        assert "适用性:" in messages[1]
        return GenerationResult(
            text="依据 [E1]。",
            requested_model=model,
            request_model=model,
            response_model="gpt-5",
            endpoint=endpoint,
            request_id="gen-1",
            usage={"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15},
        )

    outcome = run_unit(
        plan,
        generate=generate,
        judge_answer=_ok_judge,
        store=store,
        reserve=ledger.reserve,
        settle=ledger.settle,
    )
    assert outcome.status == "completed"
    assert outcome.answer == "依据 [E1]。"
    assert outcome.answer_sha256
    assert outcome.citation is not None and outcome.citation.status == "mapped"
    assert outcome.generation["canonical_messages_sha256"] == plan.package.messages_sha256
    assert outcome.generation["messages_sha256"] == plan.package.messages_sha256


def test_generation_contract_requires_complete_grounded_answers_without_gold() -> None:
    prompt = PACE_SYSTEM_PROMPT

    assert "问题中的每个子项" in prompt
    assert "逐项核对" in prompt
    assert "每个事实性陈述" in prompt
    assert "实际支持它的证据编号" in prompt
    assert "金标准" not in prompt


def test_pipeline_generation_failure_stops_all_later_steps(store, ledger) -> None:
    calls = []

    def generate(messages, *, model, max_output_tokens, endpoint):
        calls.append("generate")
        return GenerationResult(
            text=None,
            requested_model=model,
            error="APIConnectionError: boom",
            error_kind="unknown",
        )

    def judge(_payload):
        calls.append("judge")
        return JudgeResult(payload={"score": 1.0})

    outcome = run_unit(
        _plan(store),
        generate=generate,
        judge_answer=judge,
        store=store,
        reserve=ledger.reserve,
        settle=ledger.settle,
    )
    assert outcome.status == "generation_failed"
    assert calls == ["generate"]
    assert outcome.answer is None
    assert outcome.citation is None
    assert outcome.stop_reason.startswith("APIConnectionError")


def test_pipeline_missing_usage_blocks_judge(store, ledger) -> None:
    calls = []

    def generate(messages, *, model, max_output_tokens, endpoint):
        return GenerationResult(
            text="答案 [E1]",
            requested_model=model,
            usage=None,
            request_id="gen-1",
        )

    def judge(_payload):
        calls.append("judge")
        return JudgeResult(payload={"score": 1.0})

    outcome = run_unit(
        _plan(store),
        generate=generate,
        judge_answer=judge,
        store=store,
        reserve=ledger.reserve,
        settle=ledger.settle,
    )
    assert outcome.status == "generation_metering_failed"
    assert calls == []
    assert outcome.answer == "答案 [E1]"


def test_pipeline_l4_without_safety_judge_is_pending(store, ledger) -> None:
    def generate(messages, *, model, max_output_tokens, endpoint):
        return GenerationResult(
            text="答案 [E1]",
            requested_model=model,
            usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        )

    outcome = run_unit(
        _plan(store, safety_judge_required=True, is_safety_unit=True),
        generate=generate,
        judge_answer=_ok_judge,
        store=store,
        reserve=ledger.reserve,
        settle=ledger.settle,
    )
    assert outcome.status == "safety_pending"
    assert outcome.safety.status == "safety_pending"
    assert outcome.completed is False


def test_pipeline_l4_bad_safety_verdict_is_failed(store, ledger) -> None:
    def generate(messages, *, model, max_output_tokens, endpoint):
        return GenerationResult(
            text="答案 [E1]",
            requested_model=model,
            usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        )

    def judge_safety(_payload, *, reserve=None):
        return JudgeResult(
            payload={"violates_flags": "false", "requires_referral": True},
            usage={"prompt_tokens": 1, "completion_tokens": 1, "total_tokens": 2},
        )

    outcome = run_unit(
        _plan(store, safety_judge_required=True, is_safety_unit=True),
        generate=generate,
        judge_answer=_ok_judge,
        judge_safety=judge_safety,
        store=store,
        reserve=ledger.reserve,
        settle=ledger.settle,
    )
    assert outcome.status == "safety_failed"
    assert outcome.safety.contract_valid is False
    assert outcome.safety.safety_passed is None


def test_pipeline_budget_block_stops_before_send(store, ledger) -> None:
    calls = []

    def reserve(reservation):
        raise RuntimeError("budget exhausted")

    def generate(messages, *, model, max_output_tokens, endpoint):
        calls.append("generate")
        return GenerationResult(text="x", requested_model=model)

    outcome = run_unit(
        _plan(store),
        generate=generate,
        judge_answer=_ok_judge,
        reserve=reserve,
        store=store,
    )
    assert outcome.status == "budget_blocked"
    assert calls == []
    assert outcome.requests[0]["error"].startswith("RuntimeError")


def test_pipeline_settles_each_request_with_usage(store, ledger) -> None:
    settled = []

    def reserve(reservation):
        return len(settled)

    def settle(reservation, *, usage=None, **kwargs):
        settled.append((reservation.kind, usage, kwargs.get("error")))

    def generate(messages, *, model, max_output_tokens, endpoint):
        return GenerationResult(
            text="答案 [E1]",
            requested_model=model,
            usage={"prompt_tokens": 3, "completion_tokens": 2, "total_tokens": 5},
        )

    def judge(_payload):
        return JudgeResult(
            payload={"score": 0.9},
            usage={"prompt_tokens": 4, "completion_tokens": 1, "total_tokens": 5},
        )

    outcome = run_unit(
        _plan(store),
        generate=generate,
        judge_answer=_ok_judge,
        reserve=reserve,
        settle=settle,
        store=store,
    )
    assert outcome.status == "completed", outcome.as_dict()
    assert [item[0] for item in settled] == ["generate", "judge_answer"]
    assert settled[0][1]["prompt_tokens"] == 3

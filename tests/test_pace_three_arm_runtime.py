"""三臂运行时 stub 验证（零 API）：装包、渲染一致、臂分派、评分上下文、失败计数、重复独立。"""

from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from benchmark.pace_research.arm_contexts import build_arm_contexts, render_arm_report
from benchmark.pace_research.three_arm_runtime import run_three_arm
from prenatal_rag.applicability import Applicability

LONG = "长证据 " * 1500  # 远超小预算的完整锚点
SHORT = "短证据"

ANCHOR_TEXT = {1: LONG, 2: SHORT, 3: SHORT, 4: SHORT}
FUSED = [
    {"anchor_id": 1, "source_id": "S1"},
    {"anchor_id": 2, "source_id": "S2"},
    {"anchor_id": 3, "source_id": "S3"},
    {"anchor_id": 4, "source_id": "S4"},
]
VECTORS = {1: [1.0, 0.0], 2: [0.0, 1.0], 3: [0.7, 0.7], 4: [-1.0, 0.0]}


def _verdict(_row):
    return Applicability.UNKNOWN


def _question(qid: str = "q1"):
    return SimpleNamespace(question_id=qid, question="测试问题")


def test_over_budget_full_anchor_skipped_and_short_anchor_fits_for_arm_a00():
    built = build_arm_contexts(
        FUSED,
        arm="A00",
        k=16,
        max_per_source=2,
        token_budget=200,
        anchor_text=ANCHOR_TEXT,
        verdict_of=_verdict,
    )
    assert [c["anchor_id"] for c in built["contexts"]] == [2, 3, 4]
    reasons = {d["anchor_id"]: d.get("reason") for d in built["detail"]["dropped"]}
    assert reasons[1] == "token_budget"


def test_rendered_evidence_block_within_budget_and_cost_covers_it():
    built = build_arm_contexts(
        FUSED,
        arm="A11",
        k=16,
        max_per_source=2,
        token_budget=200,
        anchor_text=ANCHOR_TEXT,
        verdict_of=_verdict,
    )
    report = render_arm_report(_question(), built["contexts"], token_budget=200)
    assert report["within_budget"] is True
    assert report["packing_covers_rendered"] is True
    assert report["anchor_order"] == [2, 3, 4]


def test_smmr_requires_vectors():
    with pytest.raises(ValueError, match="vectors"):
        build_arm_contexts(
            FUSED,
            arm="S_mmr",
            k=16,
            max_per_source=2,
            token_budget=200,
            anchor_text=ANCHOR_TEXT,
            verdict_of=_verdict,
            vectors=None,
        )


def test_smmr_skips_over_budget_anchor_and_respects_budget():
    built = build_arm_contexts(
        FUSED,
        arm="S_mmr",
        k=16,
        max_per_source=2,
        token_budget=200,
        anchor_text=ANCHOR_TEXT,
        verdict_of=_verdict,
        vectors=VECTORS,
    )
    ids = [c["anchor_id"] for c in built["contexts"]]
    assert 1 not in ids
    assert set(ids) <= {2, 3, 4}
    report = render_arm_report(_question(), built["contexts"], token_budget=200)
    assert report["within_budget"] is True
    reasons = {d["anchor_id"]: d["reason"] for d in built["detail"]["dropped"]}
    assert reasons[1] == "token_budget"
    assert all(v == "not_selected" for k, v in reasons.items() if k != 1)


def test_unknown_arm_rejected():
    with pytest.raises(ValueError, match="未知臂"):
        build_arm_contexts(
            FUSED,
            arm="A10",
            k=16,
            max_per_source=2,
            token_budget=200,
            anchor_text=ANCHOR_TEXT,
            verdict_of=_verdict,
        )


def test_runtime_scores_the_same_contexts_that_were_generated():
    seen_generate: dict[str, list[str]] = {}
    seen_score: dict[str, list[int]] = {}

    async def generate(question, contexts, run_id):
        seen_generate.setdefault(f"{id(contexts)}", []).append(run_id)
        return f"answer-{run_id}"

    def score(question, answer, contexts, run_id):
        seen_score.setdefault(f"{id(contexts)}", []).append(0)
        return SimpleNamespace(final_score=1.0)

    report = asyncio.run(
        run_three_arm(
            questions=[_question()],
            fused_rows_by_q={"q1": FUSED},
            verdict_of_by_q={"q1": _verdict},
            anchor_text=ANCHOR_TEXT,
            vectors=VECTORS,
            token_budget=200,
            k=16,
            max_per_source=2,
            repeats=2,
            generate=generate,
            score=score,
        )
    )
    # 每臂一个 contexts 对象：生成与评分使用同一对象
    assert set(seen_generate) == set(seen_score)
    assert len(seen_generate) == 3
    for key in seen_generate:
        ids = seen_generate[key]
        assert len(ids) == 2 and ids[0].endswith("|0") and ids[1].endswith("|1")
        assert ids[0].split("|")[1] == ids[1].split("|")[1]
        assert len(seen_score[key]) == 2
    assert report["summary"]["S_mmr"]["n_scored_units"] == 2


def test_judge_failure_counted_and_excluded_from_mean():
    calls = {"n": 0}

    async def generate(question, contexts, repeat):
        return "ans"

    def score(question, answer, contexts, run_id):
        calls["n"] += 1
        if calls["n"] % 2 == 0:
            raise RuntimeError("judge down")
        return SimpleNamespace(final_score=0.5)

    report = asyncio.run(
        run_three_arm(
            questions=[_question()],
            fused_rows_by_q={"q1": FUSED},
            verdict_of_by_q={"q1": _verdict},
            anchor_text=ANCHOR_TEXT,
            vectors=VECTORS,
            token_budget=200,
            k=16,
            max_per_source=2,
            repeats=2,
            generate=generate,
            score=score,
        )
    )
    total_failed = sum(report["summary"][arm]["judge_failed"] for arm in ("A00", "A11", "S_mmr"))
    total_ok = sum(report["summary"][arm]["n_scored_units"] for arm in ("A00", "A11", "S_mmr"))
    assert total_failed == 3
    assert total_ok == 3
    assert report["summary"]["A00"]["mean_final_score_per_question"] in (0.5, None)


def test_generation_failure_recorded_per_repeat_without_reuse():
    async def generate(question, contexts, run_id):
        if run_id.endswith("|0"):
            raise TimeoutError("gateway")
        return f"answer-{run_id}"

    def score(question, answer, contexts, run_id):
        return SimpleNamespace(final_score=1.0)

    report = asyncio.run(
        run_three_arm(
            questions=[_question()],
            fused_rows_by_q={"q1": FUSED},
            verdict_of_by_q={"q1": _verdict},
            anchor_text=ANCHOR_TEXT,
            vectors=VECTORS,
            token_budget=200,
            k=16,
            max_per_source=2,
            repeats=2,
            generate=generate,
            score=score,
        )
    )
    assert report["summary"]["A11"]["generation_failed"] == 1
    runs = report["per_question"][0]["runs"]["A11"]
    assert runs["repeat_0"]["status"] == "generation_failed"
    assert runs["repeat_1"]["status"] == "ok"


def test_render_over_budget_fails_fast(monkeypatch):
    import benchmark.pace_research.three_arm_runtime as runtime

    real = runtime.render_arm_report

    def over(question, contexts, *, token_budget):
        report = real(question, contexts, token_budget=token_budget)
        return {**report, "within_budget": False}

    monkeypatch.setattr(runtime, "render_arm_report", over)
    with pytest.raises(ValueError, match="token 预算"):
        asyncio.run(
            run_three_arm(
                questions=[_question()],
                fused_rows_by_q={"q1": FUSED},
                verdict_of_by_q={"q1": _verdict},
                anchor_text=ANCHOR_TEXT,
                vectors=VECTORS,
                token_budget=200,
                k=16,
                max_per_source=2,
                repeats=1,
                generate=lambda q, c, r: asyncio.sleep(0, result="ans"),
                score=lambda q, a, c, rid: SimpleNamespace(final_score=1.0),
            )
        )


def test_empty_evidence_rule_shared_between_entries():
    """空包豁免与超 B 拒绝走同一校验函数;两入口(运行时/预算报告)语义一致。"""
    from benchmark.pace_research.arm_contexts import validate_render_report

    empty = render_arm_report(_question(), [], token_budget=200)
    assert empty["n_context"] == 0
    # 空包允许占位文本(装包代价 0),不视为装包覆盖失败。
    validate_render_report(empty, label="t", token_budget=200)
    # 但占位 token 超过 B 仍须失败:B=0 时 within_budget=False。
    empty_b0 = render_arm_report(_question(), [], token_budget=0)
    assert empty_b0["within_budget"] is False
    with pytest.raises(ValueError, match="token 预算"):
        validate_render_report(empty_b0, label="t", token_budget=0)
    # 非空包装包不覆盖渲染时同样拒绝(两入口共用该规则)。
    bad = {**empty, "n_context": 2, "packing_covers_rendered": False}
    with pytest.raises(ValueError, match="装包代价不一致"):
        validate_render_report(bad, label="t", token_budget=200)

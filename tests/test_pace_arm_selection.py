"""四臂上下文选取的行为测试（零 LLM）。

覆盖：四种 (过滤位置, 去冗余) 组合、后置过滤不补位、Unknown 保留、输入校验。
"""

from __future__ import annotations

import pytest

from benchmark.pace_research.arm_selection import select_arm
from prenatal_rag.applicability import Applicability

APP = Applicability.APPLICABLE
INAPP = Applicability.INAPPLICABLE
UNK = Applicability.UNKNOWN


def _rows(*specs: tuple[int, str]) -> list[dict]:
    return [{"anchor_id": a, "source_id": s} for a, s in specs]


def _run(rows, verdicts, arm, k=3, max_per_source=2, token_budget=float("inf"), cost=lambda row: 1):
    return select_arm(
        rows,
        arm=arm,
        k=k,
        max_per_source=max_per_source,
        token_budget=token_budget,
        cost_of=cost,
        verdict_of=lambda row: verdicts[row["anchor_id"]],
    )


def _kept(result) -> list[int]:
    return [e["anchor_id"] for e in result["kept"]]


def _reason(result, anchor) -> str | None:
    for e in result["dropped"]:
        if e["anchor_id"] == anchor:
            return e["reason"]
    return None


def test_post_filter_does_not_backfill_removed_inapplicable_slot():
    # 融合序 a1(INAPP) a2 a3 a4；k=3。后置：先取前 3 再剔除，不补位。
    rows = _rows((1, "S"), (2, "T"), (3, "U"), (4, "V"))
    verdicts = {1: INAPP, 2: APP, 3: APP, 4: APP}
    res = _run(rows, verdicts, "A00")
    assert _kept(res) == [2, 3]
    assert res["n_context"] == 2
    assert _reason(res, 1) == "inapplicable_post_filter"


def test_pre_filter_backfills_from_remaining_candidates():
    # 前置：先剔除 a1，再取前 3，a4 补位。
    rows = _rows((1, "S"), (2, "T"), (3, "U"), (4, "V"))
    verdicts = {1: INAPP, 2: APP, 3: APP, 4: APP}
    res = _run(rows, verdicts, "A10")
    assert _kept(res) == [2, 3, 4]
    assert res["n_context"] == 3
    assert _reason(res, 1) == "inapplicable"


def test_dedup_limits_same_source_and_keeps_later_distinct_source():
    # 同 source S 最多 2 条：a3 被跳过，a4(T) 补入。
    rows = _rows((1, "S"), (2, "S"), (3, "S"), (4, "T"))
    verdicts = {1: APP, 2: APP, 3: APP, 4: APP}
    assert _kept(_run(rows, verdicts, "A00")) == [1, 2, 3]
    res = _run(rows, verdicts, "A01")
    assert _kept(res) == [1, 2, 4]
    assert _reason(res, 3) == "source_cap"


def test_combined_arm_filters_before_dedup():
    # a1 INAPP(S)；前置剔除后 S 仅余 a2,a3,a4，去冗余限 2 → a4 跳过，a5(U) 入选。
    rows = _rows((1, "S"), (2, "S"), (3, "S"), (4, "S"), (5, "U"))
    verdicts = {1: INAPP, 2: APP, 3: APP, 4: APP, 5: APP}
    res = _run(rows, verdicts, "A11")
    assert _kept(res) == [2, 3, 5]
    assert res["n_context"] == 3
    assert _reason(res, 1) == "inapplicable"
    assert _reason(res, 4) == "source_cap"


def test_unknown_verdict_is_kept_under_pre_filter():
    rows = _rows((1, "S"), (2, "T"), (3, "U"))
    verdicts = {1: UNK, 2: INAPP, 3: APP}
    res = _run(rows, verdicts, "A10", k=2)
    assert _kept(res) == [1, 3]
    unk_entry = next(e for e in res["kept"] if e["anchor_id"] == 1)
    assert unk_entry["verdict"] == "UNKNOWN"


def test_over_budget_full_anchor_is_skipped_and_later_short_anchor_fits():
    # a1(8) 入选，累计 8；a2(5) 超限(13>10) 整条跳过；a3(2) 仍装入(10)。
    rows = _rows((1, "S"), (2, "T"), (3, "U"))
    costs = {1: 8, 2: 5, 3: 2}
    res = _run(rows, {1: APP, 2: APP, 3: APP}, "A00", token_budget=10, cost=lambda row: costs[row["anchor_id"]])
    assert _kept(res) == [1, 3]
    assert _reason(res, 2) == "token_budget"


def test_post_filter_spends_budget_before_removal_without_backfill():
    # 后置：a1(INAPP,6) 先占用预算；a2(5) 超限跳过；a3(4) 装入(累计 10)；剔除 a1 后不补位。
    rows = _rows((1, "S"), (2, "T"), (3, "U"))
    costs = {1: 6, 2: 5, 3: 4}
    res = _run(rows, {1: INAPP, 2: APP, 3: APP}, "A00", token_budget=10, cost=lambda row: costs[row["anchor_id"]])
    assert _kept(res) == [3]
    assert _reason(res, 1) == "inapplicable_post_filter"
    assert _reason(res, 2) == "token_budget"


@pytest.mark.parametrize("k", [0, -1])
def test_non_positive_k_is_rejected(k):
    rows = _rows((1, "S"))
    with pytest.raises(ValueError):
        _run(rows, {1: APP}, "A00", k=k)


def test_duplicate_anchor_ids_are_rejected():
    rows = _rows((1, "S"), (1, "T"))
    with pytest.raises(ValueError):
        _run(rows, {1: APP}, "A00")


def test_unknown_arm_is_rejected():
    rows = _rows((1, "S"))
    with pytest.raises(ValueError):
        _run(rows, {1: APP}, "A99")

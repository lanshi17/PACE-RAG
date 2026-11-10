"""MMR 选取的行为测试（零 LLM，纯数值）。"""

from __future__ import annotations

import math

import pytest

from benchmark.pace_research.s_variants import mmr_select

UNBOUNDED = float("inf")


def _rows(*anchors: int, ranks: dict[int, int] | None = None) -> list[dict]:
    ranks = ranks or {}
    return [
        {"anchor_id": a, **({"retrieval_rank": ranks[a]} if a in ranks else {})}
        for a in anchors
    ]


def _select(rows, emb, *, k, lambda_mult=0.7, token_budget=UNBOUNDED, costs=None, skip_reasons=None):
    cost = (lambda row: costs[row["anchor_id"]]) if costs else (lambda row: 1)
    return mmr_select(
        rows,
        emb,
        k=k,
        lambda_mult=lambda_mult,
        token_budget=token_budget,
        cost_of=cost,
        skip_reasons=skip_reasons,
    )


def _ids(picked: list[dict]) -> list[int]:
    return [row["anchor_id"] for row in picked]


def test_mmr_prefers_diverse_candidate_over_near_duplicate() -> None:
    # 1 与 2 同向量；λ=0.5 时，选 1 后 2 得分 0.25-0.5=-0.25，3 得分 0.5/3≈0.167
    rows = _rows(1, 2, 3)
    emb = {1: [1.0, 0.0], 2: [1.0, 0.0], 3: [0.0, 1.0]}
    assert _ids(_select(rows, emb, k=2, lambda_mult=0.5)) == [1, 3]


def test_mmr_lambda_one_is_pure_relevance_order() -> None:
    rows = _rows(1, 2, 3)
    emb = {1: [1.0, 0.0], 2: [1.0, 0.0], 3: [1.0, 0.0]}
    assert _ids(_select(rows, emb, k=3, lambda_mult=1.0)) == [1, 2, 3]


def test_mmr_relevance_uses_retrieval_rank_not_pick_count() -> None:
    # 正交向量无多样性惩罚；rank 决定顺序，与已选数量无关
    rows = _rows(7, 8, ranks={7: 5, 8: 1})
    emb = {7: [1.0, 0.0], 8: [0.0, 1.0]}
    assert _ids(_select(rows, emb, k=2, lambda_mult=1.0)) == [8, 7]


def test_mmr_tie_breaks_by_input_order() -> None:
    rows = _rows(5, 6, ranks={5: 2, 6: 2})
    emb = {5: [1.0, 0.0], 6: [0.0, 1.0]}
    assert _ids(_select(rows, emb, k=2, lambda_mult=1.0)) == [5, 6]


def test_mmr_k_nonpositive_or_empty_returns_empty() -> None:
    rows = _rows(1)
    emb = {1: [1.0, 0.0]}
    assert _select(rows, emb, k=0) == []
    assert _select(rows, emb, k=-3) == []
    assert _select([], {}, k=5) == []


def test_mmr_skips_over_budget_candidate_and_takes_later_short_one() -> None:
    # 相关性顺序 1,2,3；1 占 8，2 超限(8+5>10) 跳过，3 代价 2 装入(10)。
    rows = _rows(1, 2, 3)
    emb = {1: [1.0, 0.0], 2: [0.0, 1.0], 3: [-1.0, 0.0]}
    skips: dict[int, str] = {}
    picked = _select(
        rows, emb, k=3, lambda_mult=1.0, token_budget=10, costs={1: 8, 2: 5, 3: 2}, skip_reasons=skips
    )
    assert _ids(picked) == [1, 3]
    # 反例:长候选在循环中途被预算排除,短候选随后凑齐 —— 仍须留下预算触发记录。
    assert skips == {2: "token_budget"}


def test_mmr_does_not_record_budget_exclusion_after_k_reached() -> None:
    # k=1、B=10、两个候选代价均为 6:选中第一条后即达 k,第二条是 k 截断,不是预算排除。
    rows = _rows(1, 2)
    emb = {1: [1.0, 0.0], 2: [0.0, 1.0]}
    skips: dict[int, str] = {}
    picked = _select(rows, emb, k=1, token_budget=10, costs={1: 6, 2: 6}, skip_reasons=skips)
    assert _ids(picked) == [1]
    assert skips == {}


def test_mmr_records_budget_exclusion_before_first_pick_when_only_short_fits() -> None:
    # k=1、B=10、代价 11 与 6:第一条从未可加入,即使 k=1 也要留下预算排除记录。
    rows = _rows(1, 2)
    emb = {1: [1.0, 0.0], 2: [0.0, 1.0]}
    skips: dict[int, str] = {}
    picked = _select(rows, emb, k=1, token_budget=10, costs={1: 11, 2: 6}, skip_reasons=skips)
    assert _ids(picked) == [2]
    assert skips == {1: "token_budget"}


def test_mmr_missing_vector_raises() -> None:
    with pytest.raises(ValueError, match="缺少向量"):
        _select(_rows(1, 2), {1: [1.0, 0.0]}, k=2)


def test_mmr_zero_vector_raises() -> None:
    with pytest.raises(ValueError, match="零向量"):
        _select(_rows(1), {1: [0.0, 0.0]}, k=1)


def test_mmr_dimension_mismatch_raises() -> None:
    with pytest.raises(ValueError, match="维度不一致"):
        _select(_rows(1, 2), {1: [1.0, 0.0], 2: [1.0, 0.0, 0.0]}, k=2)


@pytest.mark.parametrize("bad", [math.nan, math.inf, -math.inf])
def test_mmr_nonfinite_vector_raises(bad: float) -> None:
    with pytest.raises(ValueError, match="非有限"):
        _select(_rows(1), {1: [bad, 1.0]}, k=1)


def test_mmr_duplicate_anchor_raises() -> None:
    with pytest.raises(ValueError, match="重复"):
        _select(_rows(1, 1), {1: [1.0, 0.0]}, k=2)


def test_mmr_rejects_rank_below_one() -> None:
    with pytest.raises(ValueError, match="retrieval_rank"):
        _select(_rows(1, ranks={1: 0}), {1: [1.0, 0.0]}, k=1)


def test_mmr_rejects_lambda_out_of_range() -> None:
    with pytest.raises(ValueError, match="lambda_mult"):
        _select(_rows(1), {1: [1.0, 0.0]}, k=1, lambda_mult=1.5)


def test_mmr_rejects_nonpositive_token_budget() -> None:
    with pytest.raises(ValueError, match="token_budget"):
        _select(_rows(1), {1: [1.0, 0.0]}, k=1, token_budget=0)

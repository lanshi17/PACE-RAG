"""四臂上下文选取的唯一实现（R0 与 R1 共用，零 LLM）。

臂 = (过滤位置, 去冗余)，以显式表给出，不从臂名字符串推导：

- A00：过滤后置、去冗余关闭（现状基线）
- A10：过滤前置、去冗余关闭
- A01：过滤后置、去冗余开启
- A11：过滤前置、去冗余开启

语义：
- 前置：先剔除 Inapplicable 候选，再在剩余候选中取前 k；
- 后置：先在全部候选中装包（至多 k 条、token ≤ B），再剔除入选行中的 Inapplicable，**不补位**（机制的一部分）；
- 装包：至多 k 条；去冗余开启时同 source 限额；累计证据 token ≤ B，超限的完整锚点跳过并继续；关闭去冗余时仅 k 与 B 约束；
- Unknown 恒保留；每条候选记录 kept / dropped 与原因。
"""

from __future__ import annotations

from collections.abc import Callable, Hashable, Sequence
from typing import Any

from prenatal_rag.applicability import Applicability

__all__ = ["ARMS", "ARM_FLAGS", "select_arm"]

ARMS = ("A00", "A10", "A01", "A11")

# arm -> (prefilter, dedup)
ARM_FLAGS: dict[str, tuple[bool, bool]] = {
    "A00": (False, False),
    "A10": (True, False),
    "A01": (False, True),
    "A11": (True, True),
}


def _pack(
    order: Sequence[Hashable],
    row_of: dict[Hashable, dict[str, Any]],
    *,
    k: int,
    dedup: bool,
    source_of: dict[Hashable, Hashable],
    max_per_source: int,
    token_budget: float,
    cost_of: Callable[[dict[str, Any]], int],
) -> tuple[list[Hashable], dict[Hashable, str]]:
    """按融合序装包：至多 k 条；去冗余开启时同来源至多 max_per_source 条；累计 token ≤ token_budget。

    完整锚点超预算则跳过并继续后续候选（不截断、不拆块、不改变已入选条目）。
    返回 (入选序列, 未入选原因)；原因取 source_cap / token_budget，超出 k 后未检查者为 over_k。
    """
    picked: list[Hashable] = []
    counts: dict[Hashable, int] = {}
    reject: dict[Hashable, str] = {}
    used = 0
    for anchor in order:
        if len(picked) >= k:
            break
        src = source_of[anchor]
        if dedup and max_per_source > 0 and counts.get(src, 0) >= max_per_source:
            reject[anchor] = "source_cap"
            continue
        cost = cost_of(row_of[anchor])
        if cost < 0:
            raise ValueError(f"anchor {anchor} 的 token 代价须非负，得到 {cost}")
        if used + cost > token_budget:
            reject[anchor] = "token_budget"
            continue
        used += cost
        counts[src] = counts.get(src, 0) + 1
        picked.append(anchor)
    return picked, reject


def select_arm(
    ranked_rows: Sequence[dict[str, Any]],
    *,
    arm: str,
    k: int,
    max_per_source: int,
    verdict_of: Callable[[dict[str, Any]], Applicability],
    token_budget: float,
    cost_of: Callable[[dict[str, Any]], int],
) -> dict[str, Any]:
    """按臂配置从融合排名选取上下文，返回 kept / dropped 明细。

    ``ranked_rows`` 按融合序排列，每行含 ``anchor_id`` 与 ``source_id``（anchor_id
    必须唯一）。``verdict_of`` 给出该行的三值适用性判断。
    """
    if arm not in ARM_FLAGS:
        raise ValueError(f"未知臂 {arm!r}，应为 {ARMS}")
    if k <= 0:
        raise ValueError(f"k 必须为正整数，得到 {k}")
    if token_budget <= 0:
        raise ValueError(f"token_budget 必须为正数，得到 {token_budget}")
    anchors = [row["anchor_id"] for row in ranked_rows]
    if len(set(anchors)) != len(anchors):
        raise ValueError("ranked_rows 含重复 anchor_id")

    prefilter, dedup = ARM_FLAGS[arm]
    source_of: dict[Hashable, Hashable] = {row["anchor_id"]: row.get("source_id") for row in ranked_rows}
    verdicts = {row["anchor_id"]: verdict_of(row) for row in ranked_rows}

    if prefilter:
        eligible = [
            row for row in ranked_rows if verdicts[row["anchor_id"]] is not Applicability.INAPPLICABLE
        ]
    else:
        eligible = list(ranked_rows)
    order = [row["anchor_id"] for row in eligible]
    row_of = {row["anchor_id"]: row for row in ranked_rows}
    picked, reject = _pack(
        order,
        row_of,
        k=k,
        dedup=dedup,
        source_of=source_of,
        max_per_source=max_per_source,
        token_budget=token_budget,
        cost_of=cost_of,
    )
    chosen_set = set(picked)

    kept: list[dict[str, Any]] = []
    dropped: list[dict[str, Any]] = []
    for row in ranked_rows:
        anchor = row["anchor_id"]
        verdict = verdicts[anchor]
        entry: dict[str, Any] = {
            "anchor_id": anchor,
            "source_id": row.get("source_id"),
            "verdict": verdict.name,
        }
        in_context = anchor in chosen_set
        inapplicable = verdict is Applicability.INAPPLICABLE
        if in_context and not inapplicable:
            kept.append(entry)
        elif inapplicable and in_context:
            entry["reason"] = "inapplicable_post_filter"
            dropped.append(entry)
        elif inapplicable:
            entry["reason"] = "inapplicable"
            dropped.append(entry)
        else:
            entry["reason"] = reject.get(anchor, "over_k")
            dropped.append(entry)
    return {
        "arm": arm,
        "kept": kept,
        "dropped": dropped,
        "n_context": len(kept),
        "n_inapplicable_dropped": sum(
            1 for d in dropped if d.get("reason") in ("inapplicable", "inapplicable_post_filter")
        ),
    }

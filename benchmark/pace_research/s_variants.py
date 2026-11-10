"""S 对照变体实现：metadata filter 与 MMR（预注册 pace-research-plan.md §6.2）。

S 冻结流程：先在开发集（62 题）离线比较各 S 候选的检索指标，选定一个配置，
再运行生成。本模块只做**检索层选取**（零 LLM），生成复用四臂管线的同一 prompt。

变体：
- ``S_metadata``：metadata filter —— 三值过滤（与前置过滤同语义）+ 普通 top-k。
  对应"用 LightRAG metadata 过滤就能解决"的简单假设。
- ``S_mmr``：MMR —— λ 加权的 relevance/diversity 平衡，无三值过滤、无来源限额。
  对应"多样性重排就能解决"的简单假设。
- ``S_both``：metadata filter + MMR。

装包口径与 arm_selection 一致：至多 k 条，累计 token ≤ token_budget，超限的完整锚点跳过并继续。
"""

from __future__ import annotations

import math
from collections.abc import Callable, Mapping, Sequence
from typing import Any


def metadata_filter(
    scored_rows: list[dict[str, Any]],
    inapplicable: set[int],
) -> list[dict[str, Any]]:
    """三值过滤（仅剔除明确 Inapplicable；Unknown 保留）。"""

    return [row for row in scored_rows if row["anchor_id"] not in inapplicable]


def mmr_select(
    scored_rows: list[dict[str, Any]],
    embeddings: Mapping[int, Sequence[float]],
    *,
    k: int,
    token_budget: float,
    cost_of: Callable[[dict[str, Any]], int],
    lambda_mult: float = 0.7,
    skip_reasons: dict[int, str] | None = None,
) -> list[dict[str, Any]]:
    """MMR 选取：λ×相关性 − (1−λ)×与已选集的最大余弦相似度。

    - 相关性固定为 ``1 / rank``：rank 取行内 ``retrieval_rank``，缺省为输入序位次（从 1 起）；
      与已选数量无关，尺度 (0, 1]。
    - 余弦相似度在 [-1, 1]；每个向量只归一化一次。
    - 装包：每步只在"加入后累计 token ≤ token_budget"的候选中取最优；无可加入候选即停止。
      token 已超出的候选不会因后续选择而变得可加入，故移出候选池是安全的。
    - 覆盖与合法性：每个候选必须有向量；向量须有限、非零、维度一致，否则 ValueError，
      不以 0 相似度静默放行。
    - 确定性：同分取输入序靠前者；``k <= 0`` 或无候选返回空列表。
    """
    if not 0.0 <= lambda_mult <= 1.0:
        raise ValueError(f"lambda_mult 须在 [0, 1]，得到 {lambda_mult}")
    if token_budget <= 0:
        raise ValueError(f"token_budget 必须为正数，得到 {token_budget}")
    anchors = [row["anchor_id"] for row in scored_rows]
    if len(set(anchors)) != len(anchors):
        raise ValueError("scored_rows 含重复 anchor_id")
    if k <= 0 or not scored_rows:
        return []

    unit: dict[int, list[float]] = {}
    dim: int | None = None
    for a in anchors:
        vec = embeddings.get(a)
        if vec is None:
            raise ValueError(f"候选 anchor {a} 缺少向量")
        if dim is None:
            dim = len(vec)
        elif len(vec) != dim:
            raise ValueError(f"维度不一致：anchor {a} 为 {len(vec)}，期望 {dim}")
        if not all(math.isfinite(x) for x in vec):
            raise ValueError(f"anchor {a} 向量含非有限值")
        norm = math.sqrt(math.fsum(x * x for x in vec))
        if norm == 0.0:
            raise ValueError(f"anchor {a} 为零向量")
        unit[a] = [x / norm for x in vec]

    rel: dict[int, float] = {}
    for pos, row in enumerate(scored_rows, start=1):
        rank = row.get("retrieval_rank", pos)
        if rank < 1:
            raise ValueError(f"anchor {row['anchor_id']} 的 retrieval_rank 须 ≥ 1，得到 {rank}")
        rel[row["anchor_id"]] = 1.0 / rank

    cost: dict[int, int] = {}
    for row in scored_rows:
        c = cost_of(row)
        if c < 0:
            raise ValueError(f"anchor {row['anchor_id']} 的 token 代价须非负，得到 {c}")
        cost[row["anchor_id"]] = c

    def _dot(a: list[float], b: list[float]) -> float:
        return math.fsum(x * y for x, y in zip(a, b))

    remaining = list(anchors)
    picked: list[int] = []
    used = 0
    while remaining and len(picked) < k:
        fits = [a for a in remaining if used + cost[a] <= token_budget]
        if skip_reasons is not None:
            # 每轮在选中候选前记录:装不下的候选在 used 单调递增下永远不会可加入。
            # 已达 k 时循环不再进入,剩余候选是 k 截断,不会被记录。
            for a in remaining:
                if a not in fits:
                    skip_reasons[a] = "token_budget"
        if not fits:
            break
        best, best_score = fits[0], float("-inf")
        for a in fits:
            max_sim = max((_dot(unit[a], unit[p]) for p in picked), default=0.0)
            score = lambda_mult * rel[a] - (1 - lambda_mult) * max_sim
            if score > best_score:
                best, best_score = a, score
        picked.append(best)
        used += cost[best]
        remaining.remove(best)

    by_anchor = {row["anchor_id"]: row for row in scored_rows}
    return [by_anchor[a] for a in picked]

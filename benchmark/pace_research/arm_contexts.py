"""三臂（A00 / A11 / S_mmr）上下文装包与渲染报告的共用入口（零 LLM、零 embedding API）。

- B（token_budget）与来源限额（max_per_source）显式传参，不读取模块常量。
- A00 / A11 经 ``arm_selection.select_arm``（过滤后置、不补位）；
  S_mmr 经 ``s_variants.mmr_select``（无三值过滤、无来源限额），两者装包代价同为 ``row_cost_fn``。
- 渲染统一调用 ``prompting.build_generation_messages``，即生成时使用的同一函数；
  证据块前缀由该函数的空证据探针推出，报告中的 token 取自实际渲染文本。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from benchmark.baseline.prenatal_rag_client.prompting import build_generation_messages
from benchmark.pace_research.arm_selection import select_arm
from benchmark.pace_research.evidence_budget import count_tokens, evidence_cost, row_cost_fn
from benchmark.pace_research.s_variants import mmr_select

ARMS_CORE = ("A00", "A11")
SMMR_ARM = "S_mmr"
ARMS_THREE = (*ARMS_CORE, SMMR_ARM)

EMPTY_BLOCK = "（无可用证据片段）"

def _sha256_json(obj: Any) -> str:
    return hashlib.sha256(json.dumps(obj, ensure_ascii=False, separators=(",", ":")).encode("utf-8")).hexdigest()


def build_arm_contexts(
    fused_rows: Sequence[dict[str, Any]],
    *,
    arm: str,
    k: int,
    max_per_source: int,
    token_budget: int,
    anchor_text: Mapping[int, str],
    verdict_of: Callable[[dict[str, Any]], Any],
    vectors: Mapping[int, Sequence[float]] | None = None,
    lambda_mult: float = 0.7,
) -> dict[str, Any]:
    """为一题的一臂选取上下文。

    ``fused_rows``: 融合序的 ``{"anchor_id", "source_id"}``，已排除无向量候选（三臂共用候选池）。
    返回 ``{"arm", "contexts", "detail"}``；``contexts`` 与生成、评分使用的记录完全相同。
    """
    if arm not in ARMS_THREE:
        raise ValueError(f"未知臂 {arm!r}，应为 {ARMS_THREE}")
    if token_budget <= 0:
        raise ValueError(f"token_budget 必须为正数，得到 {token_budget}")
    cost_of = row_cost_fn(anchor_text)

    if arm == SMMR_ARM:
        if vectors is None:
            raise ValueError("S_mmr 需要 vectors 映射（anchor_id -> 向量）")
        scored = [
            {"anchor_id": r["anchor_id"], "source_id": r.get("source_id"), "retrieval_rank": i}
            for i, r in enumerate(fused_rows, start=1)
        ]
        skip_reasons: dict[int, str] = {}
        picked = mmr_select(
            scored,
            vectors,
            k=k,
            token_budget=token_budget,
            cost_of=cost_of,
            lambda_mult=lambda_mult,
            skip_reasons=skip_reasons,
        )
        chosen = {p["anchor_id"] for p in picked}
        kept = [
            {"anchor_id": p["anchor_id"], "source_id": p.get("source_id"), "verdict": verdict_of(p).name}
            for p in picked
        ]
        dropped = [
            {
                "anchor_id": r["anchor_id"],
                "source_id": r.get("source_id"),
                "verdict": verdict_of(r).name,
                "reason": skip_reasons.get(r["anchor_id"], "not_selected"),
            }
            for r in scored
            if r["anchor_id"] not in chosen
        ]
        detail: dict[str, Any] = {
            "arm": arm,
            "kept": kept,
            "dropped": dropped,
            "n_context": len(kept),
            "n_inapplicable_dropped": 0,
        }
    else:
        if vectors is not None:
            raise ValueError("A00/A11 不使用 vectors；请勿传入")
        detail = select_arm(
            list(fused_rows),
            arm=arm,
            k=k,
            max_per_source=max_per_source,
            token_budget=token_budget,
            cost_of=cost_of,
            verdict_of=verdict_of,
        )

    contexts = [
        {
            "anchor_id": e["anchor_id"],
            "source_id": e["source_id"],
            "text": anchor_text.get(e["anchor_id"], ""),
        }
        for e in detail["kept"]
    ]
    return {"arm": arm, "contexts": contexts, "detail": detail}


def _evidence_prefix(question: Any) -> str:
    """由生成同一渲染函数的空证据探针推出证据块前缀（不硬编码全角标点）。"""
    _, probe = build_generation_messages(question, [])
    if not probe.endswith(EMPTY_BLOCK):
        raise ValueError("渲染函数的空证据占位已变更")
    return probe[: -len(EMPTY_BLOCK)]


def validate_render_report(report: dict[str, Any], *, label: str, token_budget: int) -> None:
    """装包与渲染一致性的**唯一**校验入口,运行时与预算报告共用。

    规则:实际证据块 token ≤ B;装包代价覆盖渲染代价。唯一豁免:空上下文(n_context == 0)
    渲染的是占位文本而非未装包证据,不要求覆盖;但占位 token 超过 B 仍须失败。
    """
    covers = report["packing_covers_rendered"] or report["n_context"] == 0
    if not (report["within_budget"] and covers):
        raise ValueError(f"{label}: 渲染证据包超出 token 预算 {token_budget} 或与装包代价不一致: {report}")


def render_arm_report(
    question: Any,
    contexts: list[dict[str, Any]],
    *,
    token_budget: int,
) -> dict[str, Any]:
    """用生成同一渲染函数输出装包代价、实际证据块与完整提示的 token 与哈希。"""
    prefix = _evidence_prefix(question)
    system_prompt, user_prompt = build_generation_messages(question, contexts)
    if not user_prompt.startswith(prefix):
        raise ValueError("渲染结果与探针前缀不一致，渲染函数已变更")
    evidence_block = user_prompt[len(prefix) :]
    packing_cost = sum(evidence_cost(c["text"], c["source_id"]) for c in contexts)
    order = [c["anchor_id"] for c in contexts]
    block_tokens = count_tokens(evidence_block)
    return {
        "n_context": len(contexts),
        "anchor_order": order,
        "anchor_order_sha256": _sha256_json(order),
        "packing_cost_tokens": packing_cost,
        "evidence_block_tokens": block_tokens,
        "evidence_block_sha256": hashlib.sha256(evidence_block.encode("utf-8")).hexdigest(),
        "full_prompt_tokens": count_tokens(system_prompt) + count_tokens(user_prompt),
        "within_budget": block_tokens <= token_budget,
        "packing_covers_rendered": packing_cost >= block_tokens,
    }

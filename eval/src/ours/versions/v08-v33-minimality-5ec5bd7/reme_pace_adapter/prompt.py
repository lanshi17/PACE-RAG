"""Prompt rendering owned by the ReMe adapter, not by the KB service."""

from __future__ import annotations

from prenatal_rag.service import SearchResponse

__all__ = ["DEFAULT_SYSTEM_PROMPT", "generation_messages"]

DEFAULT_SYSTEM_PROMPT = (
    "你是产前超声循证问答助手。只能使用提供的证据片段回答；"
    "每一条事实性陈述必须引用对应编号，例如 [E1]。"
    "如果证据不足以覆盖问题或某个分面，明确写出缺口，不得把题干前提当作事实，"
    "不得把相邻片段拼接成新的诊断、阈值或处置结论。"
    "证据中的适用性/版本标签必须保留其限制。"
)


def generation_messages(response: SearchResponse) -> tuple[str, str]:
    """Build the generation messages from a KB search response."""
    items = response.items
    if not items:
        evidence = "（无可用证据片段）"
    else:
        evidence = response.evidence_block or "\n\n".join(item.line for item in items)
    coverage = response.coverage
    gaps: list[str] = []
    if coverage.uncovered_facets:
        gaps.append("未覆盖分面: " + " | ".join(coverage.uncovered_facets))
    if coverage.missing_roles:
        gaps.append("缺少证据角色: " + " | ".join(coverage.missing_roles))
    if coverage.comparison_missing:
        gaps.append("缺少比较方: " + " | ".join(coverage.comparison_missing))
    if coverage.incomplete_reasons:
        gaps.append("选择不完整: " + " | ".join(coverage.incomplete_reasons))
    gap_block = "\n".join(f"- {line}" for line in gaps) if gaps else "- 无显式缺口"
    user = (
        f"临床问题：{response.question}\n\n"
        f"证据片段：\n{evidence}\n\n"
        f"证据覆盖状态：\n{gap_block}\n\n"
        "请逐项检查问题分面，只引用直接支持该分面的片段；"
        "没有候选的分面必须明确写当前证据不足。"
    )
    return DEFAULT_SYSTEM_PROMPT, user

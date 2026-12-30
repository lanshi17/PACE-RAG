"""PACE prompt rendering with explicit facet and evidence gaps."""

from __future__ import annotations

from collections.abc import Mapping

from prenatal_rag.service import SearchResponse
from prenatal_rag.application.coverage_ack import facet_gap_acknowledgement

__all__ = ["DEFAULT_SYSTEM_PROMPT", "generation_messages"]

DEFAULT_SYSTEM_PROMPT = (
    "你是产前超声循证问答助手。只能使用提供的证据片段回答；"
    "每一条事实性陈述必须引用对应编号，例如 [E1]。"
    "如果证据不足以覆盖问题或某个分面，明确写出缺口，不得把题干前提当作事实，"
    "不得把相邻片段拼接成新的诊断、阈值或处置结论。"
    "证据中的适用性/版本标签必须保留其限制。"
)


def _patient_block(patient_context: Mapping[str, object]) -> str:
    """Render non-evidence patient context for applicability constraints only."""
    lines = [
        "【患者上下文】（GA4GH Phenopacket v2；仅用于适用性约束，不是证据，"
        "不得引用为 [E#]，也不得据此新增证据片段之外的医学结论）"
    ]
    schema_version = str(patient_context.get("schema_version") or "")
    phenopacket_id = str(patient_context.get("phenopacket_id") or "")
    if schema_version or phenopacket_id:
        lines.append(
            "- Phenopacket " + f"{phenopacket_id} (schema {schema_version})".strip()
        )
    gestational_age = patient_context.get("gestational_age")
    if isinstance(gestational_age, Mapping):
        weeks = gestational_age.get("weeks")
        days = gestational_age.get("days")
        if weeks is not None and days is not None:
            lines.append(f"- 孕周：{weeks}周+{days}天")
    sex = patient_context.get("sex")
    if sex:
        lines.append(f"- 胎儿性别：{sex}")
    conditions = patient_context.get("conditions")
    if isinstance(conditions, Mapping):
        parts: list[str] = []
        ga = conditions.get("gestational_age")
        if ga:
            parts.append(f"gestational_age={ga}")
        for axis in ("population", "technique"):
            values = conditions.get(axis)
            if values:
                parts.append(f"{axis}={','.join(str(value) for value in values)}")
        if parts:
            lines.append("- 检索条件：" + "；".join(parts))
    mappings = patient_context.get("condition_mappings") or ()
    if mappings:
        mapped = [
            f"{item.get('axis')}={item.get('value')}（{item.get('label')}）"
            for item in mappings
            if isinstance(item, Mapping)
        ]
        if mapped:
            lines.append("- 条件来源：" + "；".join(mapped[:8]))
    for key, title in (("diseases", "疾病"), ("phenotypic_features", "表型")):
        terms = patient_context.get(key) or ()
        labels = [
            str(term.get("label") or term.get("id") or "")
            for term in terms
            if isinstance(term, Mapping)
        ]
        if labels:
            lines.append(f"- {title}：" + "；".join(labels[:8]))
    return "\n".join(lines)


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
    attribution = next(
        (
            step.get("facet_evidence_indices")
            for step in reversed(response.trace)
            if step.get("stage") == "facet_evidence_attribution"
        ),
        None,
    )
    routing_lines: list[str] = []
    if isinstance(attribution, Mapping):
        selected_indices = {item.index for item in items}
        for facet in coverage.facets:
            indices = attribution.get(facet)
            if facet in coverage.uncovered_facets or not isinstance(indices, (list, tuple)):
                continue
            labels = [
                f"[E{index}]" for index in indices
                if type(index) is int and index in selected_indices
            ]
            if labels:
                routing_lines.append(f"- {facet}: {', '.join(labels)}")
    routing_block = ""
    if routing_lines:
        routing_block = (
            "\n\n分面候选证据（仅供路由，不代表语义支持）：\n"
            + "\n".join(routing_lines)
            + "\n答案应逐项写明每个已覆盖分面，并在同一行引用该分面的候选；"
            "若候选不能直接支持，"
            "另起一行写‘当前证据不足（未覆盖分面）：’并原样附上该分面。"
        )
    acknowledgements: list[str] = []
    for facet in coverage.uncovered_facets:
        acknowledgements.append(
            f"{facet_gap_acknowledgement(facet)} 或 "
            f"{facet_gap_acknowledgement(facet, language='en')}"
        )
    for role in coverage.missing_roles:
        acknowledgements.append(
            f"缺少证据角色：{role} 或 Missing evidence role: {role}"
        )
    for side in coverage.comparison_missing:
        acknowledgements.append(
            f"缺少比较方：{side} 或 Missing comparison side: {side}"
        )
    acknowledgement_block = ""
    if acknowledgements:
        acknowledgement_block = (
            "\n\n答案末尾必须为每项缺口各写一行确认，按答案语言使用以下任一精确格式，"
            "保留冒号后的缺口文本，不得合并或省略：\n"
            + "\n".join(f"- {line}" for line in acknowledgements)
        )
    patient_block = (
        _patient_block(response.patient_context) + "\n\n"
        if response.patient_context is not None
        else ""
    )
    user = (
        f"临床问题：{response.question}\n\n"
        f"{patient_block}"
        f"证据片段：\n{evidence}\n\n"
        f"证据覆盖状态：\n{gap_block}\n\n"
        "请逐项检查问题分面，只引用直接支持该分面的片段；"
        "没有候选的分面必须明确写当前证据不足。"
        f"{routing_block}"
        f"{acknowledgement_block}"
    )
    system = DEFAULT_SYSTEM_PROMPT
    if response.patient_context is not None:
        system += (
            " 患者上下文（GA4GH Phenopacket v2）仅用于适用性约束，"
            "不是证据，不得引用为 [E#] 或据此新增证据片段之外的结论。"
        )
    return system, user

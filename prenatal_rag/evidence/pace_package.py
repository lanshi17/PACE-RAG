"""PACE 证据包与 canonical messages：选择结果的唯一渲染出口。

设计约束（CORE-02 §3）：

- **一份消息对象**：token 计费、证据块预算校验、提示哈希、API 输入与生成端
  日志都从同一个 :class:`PaceEvidencePackage` 派生；不得先算预算再追加未计数
  的标签。
- **不读 gold**：构造只接受问题文本、显式条件与选择结果；评估字段在生成后
  由评估层读取。
- **标签语义**：证据行含 bucket、适用性、开发角色、版本状态与比较用途；
  消息正文说明哪些可作直接支持、哪些只作比较/背景/条件解释。
- **未知分类**：适用性未知（``applicability_unknown`` 桶）与版本关系未知
  （``version_status=unknown``）是两个字段，不能合并成一句“未知”。

``prenatal_rag`` 内不依赖 ``benchmark.*``、不调用模型。
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from prenatal_rag.evidence.joint_selection import (
    JointSelection,
    SelectedItem,
    count_text_tokens,
)
from prenatal_rag.evidence.selection import EvidenceBucket

__all__ = [
    "EvidencePackageItem",
    "PaceEvidencePackage",
    "build_evidence_package",
    "build_package_from_selection",
    "PACE_SYSTEM_PROMPT",
    "EVIDENCE_LABEL_RULES",
]

EVIDENCE_LABEL_RULES = (
    "证据标签含义：适用性=适用/未知/不适用；角色=guideline/observation/background"
    "（开发规则推断，非专家标注）；版本=已核实的整文/条款关系，未核实记“版本关系未知”；"
    "比较=该证据所属冲突组与立场。"
)

PACE_SYSTEM_PROMPT = (
    "你是一名产前超声循证助手。只能依据【证据片段】回答临床问题，不得引入片段之外的知识。\n"
    "证据使用规则：\n"
    "1. 只有“适用性:适用”、角色与问题匹配、且版本未被标注替代的证据，可以作为个体化直接支持。\n"
    "2. “适用性:未知”表示条件不足或跨越边界：只能作条件解释，不得当作已满足的个体化结论。\n"
    "3. “适用性:不适用”只作比较或解释材料，不得用于支持当前个体的建议。\n"
    "4. “比较:组/立场”标记的材料用于呈现分歧或版本比较；双方同时出现不代表已取得共识。\n"
    "5. 回答需给出结论并引用证据编号 [E1]..[En]；证据不足时明确说明信息不充分，不得臆测。\n"
    + EVIDENCE_LABEL_RULES
)


@dataclass(frozen=True)
class EvidencePackageItem:
    """证据包中的一条：编号、锚点、来源、标签、正文与哈希。"""

    index: int
    anchor_id: str
    source_id: str
    bucket: str
    role_status: str
    applicability: str
    roles: tuple[str, ...]
    version_status: str
    version_basis: str
    comparison_group: str | None
    comparison_side: str | None
    supersedes: Mapping[str, Any] | None
    clause_id: str | None
    selection_step: int
    text: str
    text_sha256: str
    line: str
    line_tokens: int

    @property
    def direct_support(self) -> bool:
        return self.bucket == EvidenceBucket.PRIMARY_SUPPORT.value

    def as_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "anchor_id": self.anchor_id,
            "source_id": self.source_id,
            "bucket": self.bucket,
            "role_status": self.role_status,
            "applicability": self.applicability,
            "roles": list(self.roles),
            "version_status": self.version_status,
            "version_basis": self.version_basis,
            "comparison_group": self.comparison_group,
            "comparison_side": self.comparison_side,
            "supersedes": dict(self.supersedes) if self.supersedes else None,
            "clause_id": self.clause_id,
            "selection_step": self.selection_step,
            "direct_support": self.direct_support,
            "text": self.text,
            "text_sha256": self.text_sha256,
            "line_tokens": self.line_tokens,
        }


@dataclass(frozen=True)
class PaceEvidencePackage:
    """一次问答消费的唯一证据包与消息对象。"""

    question: str
    items: tuple[EvidencePackageItem, ...]
    comparison: Mapping[str, Any]
    missing: Mapping[str, Any]
    budget: Mapping[str, Any]
    trace: tuple[Mapping[str, Any], ...]
    config: Mapping[str, Any]
    system_prompt: str
    user_prompt: str
    evidence_block: str
    evidence_block_tokens: int
    full_prompt_tokens: int
    evidence_block_sha256: str
    system_prompt_sha256: str
    user_prompt_sha256: str
    messages_sha256: str

    @property
    def n_items(self) -> int:
        return len(self.items)

    def canonical_messages(self) -> tuple[str, str]:
        """发给模型的消息；与哈希/预算/日志同源。"""
        return (self.system_prompt, self.user_prompt)

    def citation_index(self) -> dict[int, EvidencePackageItem]:
        return {item.index: item for item in self.items}

    def as_dict(self) -> dict[str, Any]:
        return {
            "question": self.question,
            "n_items": self.n_items,
            "items": [item.as_dict() for item in self.items],
            "comparison": dict(self.comparison),
            "missing": dict(self.missing),
            "budget": dict(self.budget),
            "trace": [dict(step) for step in self.trace],
            "config": dict(self.config),
            "evidence_block_tokens": self.evidence_block_tokens,
            "full_prompt_tokens": self.full_prompt_tokens,
            "evidence_block_sha256": self.evidence_block_sha256,
            "system_prompt_sha256": self.system_prompt_sha256,
            "user_prompt_sha256": self.user_prompt_sha256,
            "messages_sha256": self.messages_sha256,
        }


def _sha256(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _item(selected: SelectedItem) -> EvidencePackageItem:
    candidate = selected.candidate
    return EvidencePackageItem(
        index=selected.index,
        anchor_id=candidate.id,
        source_id=candidate.source_id,
        bucket=selected.bucket.value,
        role_status=str(candidate.metadata.get("role_status") or "unknown"),
        applicability=candidate.verdict.value,
        roles=tuple(sorted(role.value for role in candidate.roles)),
        version_status=candidate.version.status,
        version_basis=candidate.version.basis or candidate.version.label,
        comparison_group=candidate.comparison_group,
        comparison_side=candidate.comparison_side,
        supersedes=candidate.version.supersedes_payload(),
        clause_id=candidate.version.clause_id,
        selection_step=selected.selection_step,
        text=candidate.text,
        text_sha256=hashlib.sha256(candidate.text.encode("utf-8")).hexdigest(),
        line=selected.render_line,
        line_tokens=selected.tokens,
    )


def build_package_from_selection(
    *,
    question: str,
    selection: JointSelection,
    token_budget: int | None = None,
    count_tokens=count_text_tokens,
) -> PaceEvidencePackage:
    """把任意三臂的选择结果渲染成同一份 canonical 消息。"""
    if not str(question).strip():
        raise ValueError("问题文本不得为空")
    budget = dict(selection.budget)
    limit = token_budget if token_budget is not None else int(budget["token_budget"])
    items = tuple(_item(selected) for selected in selection.selected)
    block = selection.evidence_block()
    if not items:
        block = "（无可用证据片段）"
    user_prompt = f"临床问题：{question}\n\n证据片段：\n{block}"
    block_tokens = count_tokens(block)
    full_tokens = count_tokens(PACE_SYSTEM_PROMPT) + count_tokens(user_prompt)
    if block_tokens > limit:
        raise ValueError(f"证据块 {block_tokens} tokens 超过预算 {limit}")
    if items and sum(item.line_tokens for item in items) < block_tokens:
        raise ValueError("装包代价未覆盖实际渲染 token")
    missing = {
        "roles": sorted(role.value for role in selection.missing_roles),
        "comparison": list(selection.comparison.missing),
        "incomplete_reasons": list(selection.incomplete_reasons),
    }
    return PaceEvidencePackage(
        question=str(question),
        items=items,
        comparison=selection.comparison.as_dict(),
        missing=missing,
        budget={
            **budget,
            "token_budget": limit,
            "evidence_block_tokens": block_tokens,
            "full_prompt_tokens": full_tokens,
            "within_budget": block_tokens <= limit,
        },
        trace=tuple(dict(step) for step in selection.trace),
        config=selection.config.as_dict(),
        system_prompt=PACE_SYSTEM_PROMPT,
        user_prompt=user_prompt,
        evidence_block=block,
        evidence_block_tokens=block_tokens,
        full_prompt_tokens=full_tokens,
        evidence_block_sha256=_sha256(block),
        system_prompt_sha256=_sha256(PACE_SYSTEM_PROMPT),
        user_prompt_sha256=_sha256(user_prompt),
        messages_sha256=_sha256(
            json.dumps(
                {"system": PACE_SYSTEM_PROMPT, "user": user_prompt},
                ensure_ascii=False,
                separators=(",", ":"),
            )
        ),
    )


def build_evidence_package(
    selection: JointSelection,
    *,
    question: str,
    token_budget: int | None = None,
    count_tokens=count_text_tokens,
) -> PaceEvidencePackage:
    """兼容入口：与 :func:`build_package_from_selection` 同一实现。"""
    return build_package_from_selection(
        question=question,
        selection=selection,
        token_budget=token_budget,
        count_tokens=count_tokens,
    )

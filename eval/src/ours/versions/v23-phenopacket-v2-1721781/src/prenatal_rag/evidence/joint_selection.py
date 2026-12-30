"""PACE 联合证据选择 v2：适用性 × 角色 × 版本 × 预算的集合优化。

相对 CORE-01 的两处契约修复（评审 F1/F2）：

**F1 比较覆盖按 ``(group, side)`` 记账。** 两个冲突组可以复用 ``A``/``B``
标签；覆盖身份是二元组，不能互相代替。比较需求由调用方显式登记
（``ComparisonRequirement``），并分别记录“预期 / 已召回 / 已入选”三方集合；
只有预期方全部入选**且**冲突关系已核实才算 ``complete_verified``。没有已核实
关系时状态为 ``unknown_metadata``，不返回完整通过。

**F2 贪心与登记目标共用同一个 ``F``。** ``_objective`` 是唯一目标实现；
``_marginal`` 直接取 ``F(S∪{x}) − F(S)``；轨迹记录同一差值。桶奖励、来源
多样性、新增角色数（按集合大小）、缺角色/缺比较方惩罚全部在 ``F`` 内。
``brute_force_best`` 接受同一 ``config``/比较需求/相似度，并把空集纳入可行域。

边界
----
- 只依赖 ``prenatal_rag``；不导入 ``benchmark.*``、不读 gold、不调用模型。
- 版本关系由调用方注入；缺失记 ``unknown``，不按年份/标题猜测。
- Unknown 与 Inapplicable 不删除：前者进 ``applicability_unknown``，后者进
  ``comparative``；预算不足时保留在 dropped 中并给出原因。
- 直接支持只来自 ``PRIMARY_SUPPORT``：Applicable + 角色匹配 + 锚点有效 +
  未被已核实的整文/条款替代。
- token 代价覆盖完整渲染行（编号、来源、适用性/角色/版本/比较标签、正文）；
  选择时用 ``[E99]`` 的保守编号宽度，最终实际渲染再核对 ≤ B。
"""

from __future__ import annotations

import itertools
import math
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from functools import lru_cache
from typing import Any

from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.selection import (
    EvidenceBucket,
    EvidenceLevel,
    EvidenceRole,
    evidence_level_for_roles,
    evidence_level_rank,
)

__all__ = [
    "comparison_coverage_for",
    "EvidenceVersion",
    "JointCandidate",
    "JointSelectionConfig",
    "ComparisonRequirement",
    "ComparisonCoverage",
    "SelectedItem",
    "DroppedItem",
    "JointSelection",
    "candidate_bucket",
    "candidate_token_cost",
    "render_candidate_line",
    "select_joint",
    "objective_value",
    "brute_force_best",
    "count_text_tokens",
    "CONFIG_VERSION",
    "OPTIMIZATION_BASELINE",
    "OPTIMIZATION_FACET_BALANCED_V1",
    "SUPPORTED_OPTIMIZATION_PROFILES",
]

CONFIG_VERSION = "pace-joint-selection-20261029-v2"
_EVIDENCE_LEVEL_BONUS = {
    EvidenceLevel.LEVEL_1: 0.5,
    EvidenceLevel.LEVEL_2: 0.1,
}

# Context-packing profiles.  ``baseline`` keeps the historical objective and
# is the default; ``facet_balanced_v1`` adds gold-blind query-term/facet
# coverage, redundancy and token-cost awareness without touching applicability,
# role, version or citation gates.
OPTIMIZATION_BASELINE = "baseline"
OPTIMIZATION_FACET_BALANCED_V1 = "facet_balanced_v1"
SUPPORTED_OPTIMIZATION_PROFILES = frozenset(
    {OPTIMIZATION_BASELINE, OPTIMIZATION_FACET_BALANCED_V1}
)


# ── 文本 token ──────────────────────────────────────────────────────────────


@lru_cache(maxsize=1)
def _encoder() -> Any:
    try:
        import tiktoken
    except ModuleNotFoundError:
        # ``tiktoken`` is an optional runtime dependency for local, offline
        # selector tests.  Keep the selector usable without it while callers
        # that perform cost accounting can still install the exact tokenizer.
        return None
    return tiktoken.get_encoding("o200k_base")


def count_text_tokens(text: str) -> int:
    """默认 token 计数器（o200k_base）；可由调用方注入替代。"""
    encoder = _encoder()
    if encoder is None:
        return max(1, (len(str(text)) + 3) // 4)
    return len(encoder.encode(text))


# ── 版本 / 候选 ─────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class EvidenceVersion:
    """一个候选的版本关系（由调用方注入，不由标题/年份猜测）。

    整文替代与条款替代分开：``source_superseded_by`` 只用于整份来源被新版
    取代；``clause_superseded_by`` 只使对应条款/锚点失去直接支持资格，同一
    旧来源的其他条款仍可支持。两者都缺失且 ``relation_known=False`` 时，
    报告为 ``unknown``，不伪称“未被替代”。
    """

    source_version: str | None = None
    clause_id: str | None = None
    source_superseded_by: str | None = None
    clause_superseded_by: str | None = None
    target_anchor_id: str | None = None
    relation_known: bool = False
    basis: str = ""

    @property
    def whole_source_superseded(self) -> bool:
        return self.source_superseded_by is not None

    @property
    def clause_superseded(self) -> bool:
        return self.clause_superseded_by is not None

    @property
    def direct_support_blocked(self) -> bool:
        return self.whole_source_superseded or self.clause_superseded

    @property
    def status(self) -> str:
        if self.whole_source_superseded:
            return "whole_source_superseded"
        if self.clause_superseded:
            return "clause_superseded"
        return "current_verified" if self.relation_known else "unknown"

    @property
    def scope(self) -> str | None:
        if self.whole_source_superseded:
            return "whole_source"
        if self.clause_superseded:
            return "clause"
        return None

    def supersedes_payload(self) -> dict[str, Any] | None:
        """后检使用的显式替代目标；无关系时返回 None，不做推断。"""
        scope = self.scope
        if scope is None:
            return None
        return {
            "scope": scope,
            "target_source_id": self.source_superseded_by or self.clause_superseded_by,
            "target_clause": self.clause_id if scope == "clause" else None,
            "target_anchor_id": self.target_anchor_id,
            "basis": self.basis,
        }

    @property
    def label(self) -> str:
        if self.whole_source_superseded:
            return f"整文已被 {self.source_superseded_by} 替代"
        if self.clause_superseded:
            return f"条款已被 {self.clause_superseded_by} 替代"
        if self.relation_known:
            return "版本关系已核实:未被替代"
        return "版本关系未知"


@dataclass(frozen=True)
class JointCandidate:
    """联合选择的输入候选；所有排序/标签均由调用方显式提供。"""

    id: str
    text: str
    source_id: str
    retrieval_rank: int
    relevance: float = 0.0
    roles: frozenset[EvidenceRole] = frozenset()
    verdict: Applicability = Applicability.UNKNOWN
    anchor_valid: bool = True
    version: EvidenceVersion = field(default_factory=EvidenceVersion)
    comparison_group: str | None = None
    comparison_side: str | None = None
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.id:
            raise ValueError("候选 id 不得为空")
        if not self.source_id:
            raise ValueError(f"候选 {self.id!r} 缺少 source_id")
        if self.retrieval_rank < 0:
            raise ValueError(f"候选 {self.id!r} 的 retrieval_rank 不得为负")
        if not math.isfinite(self.relevance):
            raise ValueError(f"候选 {self.id!r} 的 relevance 必须有限")
        if (self.comparison_group is None) != (self.comparison_side is None):
            raise ValueError(f"候选 {self.id!r} 的比较 group/side 必须同时给出或同时为空")

    @property
    def comparison_key(self) -> tuple[str, str] | None:
        if self.comparison_group is None or self.comparison_side is None:
            return None
        return (self.comparison_group, self.comparison_side)

    @property
    def evidence_level(self) -> EvidenceLevel | None:
        """证据分级；由角色推导，不读取 gold 或外部状态。"""
        return evidence_level_for_roles(self.roles)


@dataclass(frozen=True)
class JointSelectionConfig:
    """联合选择的目标权重与硬约束；显式登记，便于复现。"""

    k: int
    token_budget: int
    required_roles: frozenset[EvidenceRole]
    comparison_intent: bool = False
    role_weight: float = 6.0
    primary_bonus: float = 1.0
    source_diversity_weight: float = 0.4
    facet_reserve_bonus: float = 1.0
    source_penalty: float = 0.5
    similarity_penalty: float = 1.5
    comparison_bonus: float = 8.0
    missing_role_penalty: float = 100.0
    missing_comparison_penalty: float = 100.0
    exact_limit: int = 16
    stop_on_nonpositive: bool = True
    version: str = CONFIG_VERSION
    # Opt-in context-packing terms.  Coverage/cost weights default to zero and
    # relevance weight stays 1.0 so the baseline objective and every
    # historical replay remain byte-for-byte compatible.
    optimization_profile: str = OPTIMIZATION_BASELINE
    coverage_weight: float = 0.0
    facet_coverage_weight: float = 0.0
    token_cost_weight: float = 0.0
    relevance_weight: float = 1.0
    # Frozen pre-hierarchy replays used lines without the evidence-level label
    # and ranked only by relevance. New callers keep the hierarchy enabled.
    include_evidence_level: bool = True

    def __post_init__(self) -> None:
        if self.k <= 0:
            raise ValueError(f"k 必须为正整数，得到 {self.k}")
        if self.token_budget <= 0:
            raise ValueError(f"token_budget 必须为正数，得到 {self.token_budget}")
        if self.exact_limit < 0:
            raise ValueError("exact_limit 不得为负")
        if self.optimization_profile not in SUPPORTED_OPTIMIZATION_PROFILES:
            raise ValueError(
                "unknown optimization_profile: "
                f"{self.optimization_profile!r}; expected one of "
                f"{sorted(SUPPORTED_OPTIMIZATION_PROFILES)}"
            )
        for name in (
            "coverage_weight", "facet_coverage_weight", "token_cost_weight",
            "relevance_weight",
        ):
            value = getattr(self, name)
            if not math.isfinite(value) or value < 0:
                raise ValueError(f"{name} 必须为有限非负数，得到 {value!r}")

    def as_dict(self) -> dict[str, Any]:
        return {
            "version": self.version,
            "k": self.k,
            "token_budget": self.token_budget,
            "required_roles": sorted(role.value for role in self.required_roles),
            "comparison_intent": self.comparison_intent,
            "role_weight": self.role_weight,
            "primary_bonus": self.primary_bonus,
            "source_diversity_weight": self.source_diversity_weight,
            "facet_reserve_bonus": self.facet_reserve_bonus,
            "source_penalty": self.source_penalty,
            "similarity_penalty": self.similarity_penalty,
            "comparison_bonus": self.comparison_bonus,
            "missing_role_penalty": self.missing_role_penalty,
            "missing_comparison_penalty": self.missing_comparison_penalty,
            "exact_limit": self.exact_limit,
            "stop_on_nonpositive": self.stop_on_nonpositive,
            "optimization_profile": self.optimization_profile,
            "coverage_weight": self.coverage_weight,
            "facet_coverage_weight": self.facet_coverage_weight,
            "token_cost_weight": self.token_cost_weight,
            "relevance_weight": self.relevance_weight,
        }


@dataclass(frozen=True)
class ComparisonRequirement:
    """显式登记的待比较冲突组：``group -> 预期 side 列表``。

    预期方来自已核实的关系（人工/规则登记），**不能**从已召回候选反推——
    否则“召回时缺失的一方”永远发现不了。
    """

    groups: Mapping[str, tuple[str, ...]]
    relations_verified: bool = False
    basis: str = ""

    def __post_init__(self) -> None:
        if not self.groups:
            raise ValueError("比较需求不得为空；无比较时不要传入")
        for group, sides in self.groups.items():
            if not group:
                raise ValueError("比较组名不得为空")
            if not sides:
                raise ValueError(f"比较组 {group!r} 未登记预期 side")
            if len(set(sides)) != len(sides):
                raise ValueError(f"比较组 {group!r} 的 side 重复")

    @property
    def required(self) -> frozenset[tuple[str, str]]:
        return frozenset(
            (group, side) for group, sides in self.groups.items() for side in sides
        )

    def as_dict(self) -> dict[str, Any]:
        return {
            "groups": {group: list(sides) for group, sides in sorted(self.groups.items())},
            "relations_verified": self.relations_verified,
            "basis": self.basis,
        }


@dataclass(frozen=True)
class SelectedItem:
    candidate: JointCandidate
    bucket: EvidenceBucket
    index: int
    render_line: str
    tokens: int
    selection_step: int


@dataclass(frozen=True)
class DroppedItem:
    candidate: JointCandidate
    bucket: EvidenceBucket
    reason: str
    detail: str = ""


@dataclass(frozen=True)
class ComparisonCoverage:
    """比较覆盖：预期 / 已召回 / 已入选 三方集合与状态。"""

    requested: bool
    status: str
    required: tuple[tuple[str, str], ...]
    retrieved: tuple[tuple[str, str], ...]
    selected: tuple[tuple[str, str], ...]
    missing: tuple[tuple[str, str], ...]
    missing_not_retrieved: tuple[tuple[str, str], ...]
    missing_retrieved_not_selected: tuple[tuple[str, str], ...]
    relations_verified: bool

    @property
    def complete(self) -> bool | None:
        if not self.requested:
            return None
        return self.status == "complete_verified"

    def as_dict(self) -> dict[str, Any]:
        return {
            "requested": self.requested,
            "status": self.status,
            "relations_verified": self.relations_verified,
            "required_group_sides": [list(item) for item in self.required],
            "retrieved_group_sides": [list(item) for item in self.retrieved],
            "selected_group_sides": [list(item) for item in self.selected],
            "missing_group_sides": [list(item) for item in self.missing],
            "missing_not_retrieved": [list(item) for item in self.missing_not_retrieved],
            "missing_retrieved_not_selected": [
                list(item) for item in self.missing_retrieved_not_selected
            ],
            "complete": self.complete,
        }


@dataclass(frozen=True)
class JointSelection:
    selected: tuple[SelectedItem, ...]
    by_bucket: Mapping[EvidenceBucket, tuple[SelectedItem, ...]]
    dropped: tuple[DroppedItem, ...]
    role_coverage: frozenset[EvidenceRole]
    missing_roles: frozenset[EvidenceRole]
    version_status_counts: Mapping[str, int]
    comparison: ComparisonCoverage
    budget: Mapping[str, Any]
    objective: float
    trace: tuple[Mapping[str, Any], ...]
    config: JointSelectionConfig
    empty_pool: bool = False
    incomplete_reasons: tuple[str, ...] = ()

    @property
    def selected_ids(self) -> tuple[str, ...]:
        return tuple(item.candidate.id for item in self.selected)

    def evidence_block(self) -> str:
        return "\n\n".join(item.render_line for item in self.selected)


# ── 分桶 / 渲染 ─────────────────────────────────────────────────────────────


def candidate_bucket(
    candidate: JointCandidate,
    *,
    required_roles: frozenset[EvidenceRole],
) -> EvidenceBucket:
    """三值适用性 × 角色 × 版本门控；不删除任何候选。"""
    if candidate.verdict is Applicability.INAPPLICABLE:
        return EvidenceBucket.COMPARATIVE
    if candidate.verdict is Applicability.UNKNOWN:
        return EvidenceBucket.APPLICABILITY_UNKNOWN
    if candidate.version.direct_support_blocked:
        return EvidenceBucket.COMPARATIVE
    # 文本质量策略可显式把疑似纯参考文献片段降为 background；保留候选
    # 便于审计，且不把“文献页”误当成能直接支持命题的正文证据。
    if bool(candidate.metadata.get("reference_only")):
        return EvidenceBucket.BACKGROUND
    if candidate.anchor_valid and bool(candidate.roles & required_roles):
        return EvidenceBucket.PRIMARY_SUPPORT
    return EvidenceBucket.BACKGROUND


_VERDICT_LABEL = {
    Applicability.APPLICABLE: "适用",
    Applicability.UNKNOWN: "未知",
    Applicability.INAPPLICABLE: "不适用",
}


def render_candidate_line(
    candidate: JointCandidate, index: int, *, include_evidence_level: bool = True
) -> str:
    """完整渲染行：编号、来源、适用性、角色、版本、（比较用途）、正文。"""
    role_values = [
        "observation"
        if not include_evidence_level and role.value == EvidenceRole.CASE_DATA.value
        else role.value
        for role in candidate.roles
    ]
    roles = ",".join(sorted(role_values)) or "未标注"
    level = candidate.evidence_level
    level_part = (
        f"; 证据级别:{level.label}"
        if include_evidence_level and level is not None
        else ""
    )
    comparison = (
        f"; 比较:{candidate.comparison_group}/{candidate.comparison_side}"
        if candidate.comparison_key is not None
        else ""
    )
    return (
        f"[E{index}] (来源:{candidate.source_id}; "
        f"适用性:{_VERDICT_LABEL[candidate.verdict]}; "
        f"角色:{roles}{level_part}; 版本:{candidate.version.label}{comparison}) "
        f"{candidate.text.strip()}"
    )


def candidate_token_cost(
    candidate: JointCandidate,
    *,
    count_tokens: Callable[[str], int] = count_text_tokens,
    include_evidence_level: bool = True,
) -> int:
    """单条保守 token 代价（编号按 ``E99`` 的宽度；含块间分隔 2）。"""
    return (
        count_tokens(
            render_candidate_line(
                candidate, 99, include_evidence_level=include_evidence_level
            )
        )
        + 2
    )


# ── 目标 F ──────────────────────────────────────────────────────────────────


def _buckets_of(
    ids: Sequence[str],
    candidates: Mapping[str, JointCandidate],
    required_roles: frozenset[EvidenceRole],
) -> dict[str, EvidenceBucket]:
    return {
        id_: candidate_bucket(candidates[id_], required_roles=required_roles)
        for id_ in ids
    }


def _weighted_coverage_value(chosen: Sequence[JointCandidate], key: str) -> float:
    """Union of per-candidate coverage labels, counting each label once.

    Metadata may encode either ``{label: weight}`` or a plain sequence of
    labels.  Taking the maximum weight per label prevents a term/facet from
    being rewarded repeatedly by redundant passages.
    """
    weights: dict[str, float] = {}
    for candidate in chosen:
        raw = candidate.metadata.get(key)
        if isinstance(raw, Mapping):
            for label, weight in raw.items():
                try:
                    numeric = float(weight)
                except (TypeError, ValueError):
                    numeric = 1.0
                if not math.isfinite(numeric) or numeric < 0:
                    continue
                label_text = str(label)
                weights[label_text] = max(weights.get(label_text, 0.0), numeric)
        elif isinstance(raw, (tuple, list, set, frozenset)):
            for label in raw:
                label_text = str(label)
                weights[label_text] = max(weights.get(label_text, 0.0), 1.0)
    return math.fsum(weights.values())


def objective_value(
    ids: Sequence[str],
    *,
    candidates: Mapping[str, JointCandidate],
    config: JointSelectionConfig,
    similarity: Callable[[JointCandidate, JointCandidate], float] | None = None,
    comparison: ComparisonRequirement | None = None,
    token_costs: Mapping[str, int] | None = None,
) -> float:
    """登记目标 ``F(S)``——贪心、轨迹、最终报告与穷举的唯一实现。

    ``F(S) = Σ relevance + primary_bonus·|direct| + role_weight·|covered_roles|
    + source_diversity_weight·|sources| − source_penalty·重复数
    + coverage_weight·|new query terms| + facet_coverage_weight·|new facets|
    − token_cost_weight·Σ(tokens/1000)
    + comparison_bonus·|covered group-sides| − similarity_penalty·相似对之和
    − missing_role_penalty·|缺角色| − missing_comparison_penalty·|缺预期比较方|``

    The coverage and token-cost terms default to zero, preserving the original
    objective for every historical caller.
    """
    chosen = [candidates[id_] for id_ in ids]
    buckets = _buckets_of(ids, candidates, config.required_roles)
    primary = [c for c in chosen if buckets[c.id] is EvidenceBucket.PRIMARY_SUPPORT]
    covered = frozenset(role for c in primary for role in (c.roles & config.required_roles))
    source_counts: dict[str, int] = {}
    for candidate in chosen:
        source_counts[candidate.source_id] = source_counts.get(candidate.source_id, 0) + 1

    value = config.relevance_weight * math.fsum(c.relevance for c in chosen)
    value += config.primary_bonus * len(primary)
    value += config.facet_reserve_bonus * sum(
        bool(candidate.metadata.get("facet_reserve")) for candidate in chosen
    )
    value += config.role_weight * len(covered)
    value += config.source_diversity_weight * len(source_counts)
    value -= config.source_penalty * sum(max(0, n - 1) for n in source_counts.values())
    value -= config.missing_role_penalty * len(config.required_roles - covered)
    if config.include_evidence_level:
        for candidate in chosen:
            level = candidate.evidence_level
            if level is not None:
                value += _EVIDENCE_LEVEL_BONUS[level]
    if config.coverage_weight:
        value += config.coverage_weight * _weighted_coverage_value(
            chosen, "coverage_terms"
        )
    if config.facet_coverage_weight:
        value += config.facet_coverage_weight * _weighted_coverage_value(
            chosen, "facet_ids"
        )
    if config.token_cost_weight:
        if token_costs is None:
            token_sum = sum(
                candidate_token_cost(
                    candidate,
                    include_evidence_level=config.include_evidence_level,
                )
                for candidate in chosen
            )
        else:
            token_sum = sum(int(token_costs.get(candidate.id, 0)) for candidate in chosen)
        value -= config.token_cost_weight * (token_sum / 1000.0)

    if config.comparison_intent and comparison is not None:
        selected_keys = {c.comparison_key for c in chosen if c.comparison_key is not None}
        covered_keys = selected_keys & comparison.required
        value += config.comparison_bonus * len(covered_keys)
        value -= config.missing_comparison_penalty * len(comparison.required - covered_keys)

    if similarity is not None:
        pair_penalty = 0.0
        for a, b in itertools.combinations(chosen, 2):
            pair_penalty += max(0.0, min(1.0, float(similarity(a, b))))
        value -= config.similarity_penalty * pair_penalty
    return round(value, 9)


def _marginal(
    candidate: JointCandidate,
    *,
    selected: Sequence[JointCandidate],
    candidates: Mapping[str, JointCandidate],
    config: JointSelectionConfig,
    similarity: Callable[[JointCandidate, JointCandidate], float] | None,
    comparison: ComparisonRequirement | None,
    token_costs: Mapping[str, int] | None = None,
) -> float:
    """``F(S∪{x}) − F(S)``：与 ``objective_value`` 同一实现，不另写近似。"""
    before_ids = [c.id for c in selected]
    after_ids = before_ids + [candidate.id]
    before = objective_value(
        before_ids,
        candidates=candidates,
        config=config,
        similarity=similarity,
        comparison=comparison,
        token_costs=token_costs,
    )
    after = objective_value(
        after_ids,
        candidates=candidates,
        config=config,
        similarity=similarity,
        comparison=comparison,
        token_costs=token_costs,
    )
    return round(after - before, 9)


# ── 比较覆盖 ────────────────────────────────────────────────────────────────


def _comparison_coverage(
    *,
    requested: bool,
    requirement: ComparisonRequirement | None,
    candidates: Sequence[JointCandidate],
    selected_ids: Sequence[str],
) -> ComparisonCoverage:
    chosen = set(selected_ids)
    retrieved = tuple(
        sorted({c.comparison_key for c in candidates if c.comparison_key is not None})
    )
    selected = tuple(
        sorted(
            {
                c.comparison_key
                for c in candidates
                if c.comparison_key is not None and c.id in chosen
            }
        )
    )
    if not requested:
        return ComparisonCoverage(
            requested=False,
            status="not_requested",
            required=(),
            retrieved=retrieved,
            selected=selected,
            missing=(),
            missing_not_retrieved=(),
            missing_retrieved_not_selected=(),
            relations_verified=False,
        )
    if requirement is None:
        return ComparisonCoverage(
            requested=True,
            status="unknown_metadata",
            required=(),
            retrieved=retrieved,
            selected=selected,
            missing=(),
            missing_not_retrieved=(),
            missing_retrieved_not_selected=(),
            relations_verified=False,
        )
    required = tuple(sorted(requirement.required))
    selected_set = set(selected)
    missing = tuple(item for item in required if item not in selected_set)
    retrieved_set = set(retrieved)
    not_retrieved = tuple(item for item in missing if item not in retrieved_set)
    retrieved_not_selected = tuple(item for item in missing if item in retrieved_set)
    if missing:
        status = "incomplete"
    elif requirement.relations_verified:
        status = "complete_verified"
    else:
        status = "complete_unverified"
    return ComparisonCoverage(
        requested=True,
        status=status,
        required=required,
        retrieved=retrieved,
        selected=selected,
        missing=missing,
        missing_not_retrieved=not_retrieved,
        missing_retrieved_not_selected=retrieved_not_selected,
        relations_verified=requirement.relations_verified,
    )


def comparison_coverage_for(
    candidates: Sequence[JointCandidate],
    selected_ids: Sequence[str],
    *,
    requested: bool,
    requirement: ComparisonRequirement | None = None,
) -> ComparisonCoverage:
    """三臂共用：按同一 ``(group, side)`` 规则计算比较覆盖。"""
    return _comparison_coverage(
        requested=requested,
        requirement=requirement,
        candidates=candidates,
        selected_ids=selected_ids,
    )


# ── 选择 ────────────────────────────────────────────────────────────────────


def _resolved_config(
    *,
    config: JointSelectionConfig | None,
    k: int,
    token_budget: int,
    required_roles: frozenset[EvidenceRole],
    comparison_intent: bool,
) -> JointSelectionConfig:
    if config is None:
        return JointSelectionConfig(
            k=k,
            token_budget=token_budget,
            required_roles=required_roles,
            comparison_intent=comparison_intent,
        )
    if (
        config.k != k
        or config.token_budget != token_budget
        or config.required_roles != required_roles
    ):
        raise ValueError("config 与显式参数不一致")
    if config.comparison_intent != comparison_intent:
        raise ValueError("config 的 comparison_intent 与显式参数不一致")
    return config


def select_joint(
    candidates: Sequence[JointCandidate],
    *,
    k: int,
    token_budget: int,
    required_roles: frozenset[EvidenceRole],
    comparison_intent: bool = False,
    comparison: ComparisonRequirement | None = None,
    count_tokens: Callable[[str], int] = count_text_tokens,
    similarity: Callable[[JointCandidate, JointCandidate], float] | None = None,
    config: JointSelectionConfig | None = None,
) -> JointSelection:
    """在共享 k / token 预算下做确定性联合选择。

    贪心每步取 ``F(S∪{x}) − F(S)`` 最大的候选；并列按 relevance desc、
    retrieval_rank asc、anchor_id asc 稳定排序。
    """
    if comparison is not None:
        comparison_intent = True
    cfg = _resolved_config(
        config=config,
        k=k,
        token_budget=token_budget,
        required_roles=required_roles,
        comparison_intent=comparison_intent,
    )
    if len({c.id for c in candidates}) != len(candidates):
        raise ValueError("候选 id 必须唯一")

    by_id = {c.id: c for c in candidates}
    buckets = {c.id: candidate_bucket(c, required_roles=required_roles) for c in candidates}
    costs = {
        c.id: candidate_token_cost(
            c,
            count_tokens=count_tokens,
            include_evidence_level=cfg.include_evidence_level,
        )
        for c in candidates
    }
    ordered = sorted(
        candidates,
        key=lambda c: (
            evidence_level_rank(c.roles) if cfg.include_evidence_level else 0,
            -c.relevance,
            c.retrieval_rank,
            c.id,
        ),
    )
    selected: list[JointCandidate] = []
    selected_ids: set[str] = set()
    used = 0
    trace: list[dict[str, Any]] = []
    step = 0

    while len(selected) < cfg.k:
        best: JointCandidate | None = None
        best_gain = -math.inf
        for candidate in ordered:
            if candidate.id in selected_ids:
                continue
            if used + costs[candidate.id] > cfg.token_budget:
                continue
            gain = _marginal(
                candidate,
                selected=selected,
                candidates=by_id,
                config=cfg,
                similarity=similarity,
                comparison=comparison,
                token_costs=costs,
            )
            if gain > best_gain:
                best = candidate
                best_gain = gain
        if best is None:
            break
        # 默认允许空集胜出；实验配置可在硬预算内继续填充，以衡量
        # “上下文覆盖优先于目标函数净增益”的候选保留策略。
        if best_gain <= 0 and cfg.stop_on_nonpositive:
            break
        step += 1
        selected.append(best)
        selected_ids.add(best.id)
        used += costs[best.id]
        trace.append(
            {
                "step": step,
                "anchor_id": best.id,
                "source_id": best.source_id,
                "bucket": buckets[best.id].value,
                "marginal": best_gain,
                "objective_after": objective_value(
                    [c.id for c in selected],
                    candidates=by_id,
                    config=cfg,
                    similarity=similarity,
                    comparison=comparison,
                    token_costs=costs,
                ),
                "tokens": costs[best.id],
                "used_tokens": used,
                "source_count": sum(1 for c in selected if c.source_id == best.source_id),
            }
        )

    # 渲染顺序：直接支持 → 比较 → 未知 → 背景；同桶内一级证据先于二级，
    # 同级保持贪心选择顺序。
    bucket_order = {
        EvidenceBucket.PRIMARY_SUPPORT: 0,
        EvidenceBucket.COMPARATIVE: 1,
        EvidenceBucket.APPLICABILITY_UNKNOWN: 2,
        EvidenceBucket.BACKGROUND: 3,
    }
    selected_sorted = sorted(
        selected,
        key=lambda c: (
            bucket_order[buckets[c.id]],
            evidence_level_rank(c.roles) if cfg.include_evidence_level else 0,
            selected.index(c),
        ),
    )
    items: list[SelectedItem] = []
    actual_used = 0
    step_of = {t["anchor_id"]: t["step"] for t in trace}
    for index, candidate in enumerate(selected_sorted, start=1):
        line = render_candidate_line(
            candidate, index, include_evidence_level=cfg.include_evidence_level
        )
        tokens = count_tokens(line) + 2
        actual_used += tokens
        items.append(
            SelectedItem(
                candidate=candidate,
                bucket=buckets[candidate.id],
                index=index,
                render_line=line,
                tokens=tokens,
                selection_step=step_of[candidate.id],
            )
        )
    if actual_used > cfg.token_budget:
        raise ValueError(
            f"渲染 token {actual_used} 超过预算 {cfg.token_budget}（保守代价未覆盖）"
        )

    primary_items = tuple(i for i in items if i.bucket is EvidenceBucket.PRIMARY_SUPPORT)
    role_coverage = frozenset(
        role for item in primary_items for role in (item.candidate.roles & required_roles)
    )
    missing_roles = required_roles - role_coverage
    version_counts: dict[str, int] = {}
    for candidate in candidates:
        status = candidate.version.status
        version_counts[status] = version_counts.get(status, 0) + 1

    dropped: list[DroppedItem] = []
    for candidate in candidates:
        if candidate.id in selected_ids:
            continue
        cost = costs[candidate.id]
        if len(selected) >= cfg.k:
            reason, detail = "over_k", f"已选 {len(selected)}/{cfg.k}"
        elif cost > cfg.token_budget - used:
            reason, detail = "token_budget", f"候选代价 {cost} > 剩余 {cfg.token_budget - used}"
        else:
            reason, detail = "not_selected", "边际收益不高于已选集合或与已选证据冗余"
        dropped.append(
            DroppedItem(
                candidate=candidate,
                bucket=buckets[candidate.id],
                reason=reason,
                detail=detail,
            )
        )

    comparison_coverage = _comparison_coverage(
        requested=cfg.comparison_intent,
        requirement=comparison,
        candidates=candidates,
        selected_ids=[i.candidate.id for i in items],
    )

    incomplete: list[str] = []
    if not candidates:
        incomplete.append("empty_pool")
    if missing_roles:
        incomplete.append("missing_roles:" + ",".join(sorted(r.value for r in missing_roles)))
    if comparison_coverage.status == "unknown_metadata":
        incomplete.append("comparison_unknown_metadata")
    elif comparison_coverage.status == "incomplete":
        incomplete.append(
            "comparison_missing:"
            + "|".join(f"{group}:{side}" for group, side in comparison_coverage.missing)
        )
    elif comparison_coverage.status == "complete_unverified":
        incomplete.append("comparison_relations_unverified")
    if not items:
        incomplete.append("no_selected_evidence")

    objective = objective_value(
        [i.candidate.id for i in items],
        candidates=by_id,
        config=cfg,
        similarity=similarity,
        comparison=comparison,
        token_costs=costs,
    )
    by_bucket = {
        bucket: tuple(i for i in items if i.bucket is bucket)
        for bucket in (
            EvidenceBucket.PRIMARY_SUPPORT,
            EvidenceBucket.BACKGROUND,
            EvidenceBucket.APPLICABILITY_UNKNOWN,
            EvidenceBucket.COMPARATIVE,
        )
    }
    return JointSelection(
        selected=tuple(items),
        by_bucket=by_bucket,
        dropped=tuple(dropped),
        role_coverage=role_coverage,
        missing_roles=missing_roles,
        version_status_counts=version_counts,
        comparison=comparison_coverage,
        budget={
            "k": cfg.k,
            "token_budget": cfg.token_budget,
            "used_tokens": actual_used,
            "packing_cost_tokens": used,
            "packing_covers_rendered": used >= actual_used,
            "n_selected": len(items),
            "within_budget": actual_used <= cfg.token_budget,
            "within_k": len(items) <= cfg.k,
            "n_dropped_token_budget": sum(1 for d in dropped if d.reason == "token_budget"),
            "n_dropped_over_k": sum(1 for d in dropped if d.reason == "over_k"),
            "budget_binding": any(d.reason == "token_budget" for d in dropped),
        },
        objective=objective,
        trace=tuple(trace),
        config=cfg,
        empty_pool=not candidates,
        incomplete_reasons=tuple(incomplete),
    )


# ── 小池穷举校验 ────────────────────────────────────────────────────────────


def brute_force_best(
    candidates: Sequence[JointCandidate],
    *,
    k: int,
    token_budget: int,
    required_roles: frozenset[EvidenceRole],
    comparison_intent: bool = False,
    comparison: ComparisonRequirement | None = None,
    count_tokens: Callable[[str], int] = count_text_tokens,
    similarity: Callable[[JointCandidate, JointCandidate], float] | None = None,
    config: JointSelectionConfig | None = None,
    max_n: int = 16,
) -> dict[str, Any]:
    """n≤max_n 时独立穷举同一个 ``F``；空集计入可行域。"""
    if len(candidates) > max_n:
        raise ValueError(f"穷举仅支持 n≤{max_n}，得到 {len(candidates)}")
    if len({c.id for c in candidates}) != len(candidates):
        raise ValueError("候选 id 必须唯一")
    if comparison is not None:
        comparison_intent = True
    cfg = _resolved_config(
        config=config,
        k=k,
        token_budget=token_budget,
        required_roles=required_roles,
        comparison_intent=comparison_intent,
    )
    by_id = {c.id: c for c in candidates}
    costs = [
        candidate_token_cost(c, count_tokens=count_tokens) for c in candidates
    ]
    cost_by_id = {candidate.id: cost for candidate, cost in zip(candidates, costs, strict=True)}
    n = len(candidates)

    def value(ids: Sequence[str]) -> float:
        return objective_value(
            ids,
            candidates=by_id,
            config=cfg,
            similarity=similarity,
            comparison=comparison,
            token_costs=cost_by_id,
        )

    empty_value = value(())
    best_value = empty_value
    best_ids: tuple[str, ...] = ()
    best_tokens = 0
    n_feasible = 1  # 空集
    for mask in range(1, 1 << n):
        if mask.bit_count() > k:
            continue
        used = sum(costs[i] for i in range(n) if mask >> i & 1)
        if used > token_budget:
            continue
        n_feasible += 1
        ids = tuple(candidates[i].id for i in range(n) if mask >> i & 1)
        candidate_value = value(ids)
        tie = tuple(sorted(ids))
        best_tie = tuple(sorted(best_ids))
        if candidate_value > best_value or (
            candidate_value == best_value and tie < best_tie
        ):
            best_value = candidate_value
            best_ids = ids
            best_tokens = used
    return {
        "ids": list(best_ids),
        "objective": round(best_value, 9),
        "tokens": best_tokens,
        "empty_objective": round(empty_value, 9),
        "n_feasible": n_feasible,
        "n": n,
        "config": cfg.as_dict(),
    }

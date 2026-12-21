"""Local context-window optimization after PACE retrieval.

PACE owns the knowledge base, retrieval and evidence verification. ReMe only
receives already anchored fragments and packs them for a bounded generation
context; it is not a source of truth or a retrieval framework. The standard
QA path invokes this local optimizer before every generation. It does not
invoke the ReMe SDK or runtime.
"""

from __future__ import annotations

import hashlib
import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass, replace
from typing import Any, Protocol

from prenatal_rag.evidence.coverage_balance import profile_from_env
from prenatal_rag.evidence.joint_selection import (
    OPTIMIZATION_BASELINE,
    SUPPORTED_OPTIMIZATION_PROFILES,
    count_text_tokens,
)
from reme_pace_adapter.facets import (
    RemePlusConfig,
    RemePlusFragment,
    RemePlusResult,
    select_reme_plus,
)
from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.pace_package import EvidencePackageItem
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole
from prenatal_rag.retrieval.bm25 import tokenize
from prenatal_rag.service.contracts import Coverage, SearchResponse

__all__ = ["ContextWindowRequest", "ContextWindowOptimizer", "ReMeContextOptimizer"]


@dataclass(frozen=True)
class ContextWindowRequest:
    question: str
    fragments: tuple[RemePlusFragment, ...]
    config: RemePlusConfig | None = None
    protected_ids: frozenset[str] = frozenset()
    count_tokens: Callable[[str], int] | None = None

    def __post_init__(self) -> None:
        if not self.question.strip():
            raise ValueError("question must not be empty")
        if not self.fragments:
            raise ValueError("fragments must not be empty")


class ContextWindowOptimizer(Protocol):
    def optimize(self, request: ContextWindowRequest) -> RemePlusResult:
        """Pack anchored evidence without changing its identity or truth."""


class ReMeContextOptimizer:
    """Local ReMe+-inspired optimizer; no ReMe runtime integration.

    ``optimization_profile`` defaults to ``PACE_CONTEXT_OPTIMIZATION_PROFILE``
    (or ``baseline`` when unset).  Explicit request configs still take
    precedence when supplied to :meth:`optimize`.
    """

    def __init__(
        self,
        optimization_profile: str | None = None,
        *,
        count_tokens: Callable[[str], int] | None = None,
    ) -> None:
        if optimization_profile is None:
            optimization_profile = profile_from_env()
        if optimization_profile not in SUPPORTED_OPTIMIZATION_PROFILES:
            raise ValueError(
                f"unknown optimization_profile: {optimization_profile!r}"
            )
        self.optimization_profile = optimization_profile
        self.count_tokens = count_tokens or count_text_tokens

    def optimize(self, request: ContextWindowRequest) -> RemePlusResult:
        config = request.config
        if config is None:
            config = RemePlusConfig(optimization_profile=self.optimization_profile)
        return select_reme_plus(
            request.question,
            request.fragments,
            config=config,
            protected_ids=request.protected_ids,
            count_tokens=request.count_tokens or self.count_tokens,
        )

    def optimize_response(self, response: SearchResponse) -> SearchResponse:
        """Reorder a PACE response before prompt construction."""
        if not response.items:
            default_config = RemePlusConfig(
                optimization_profile=self.optimization_profile
            )
            coverage, coverage_changes = _coverage_after_optimization(response, ())
            budget = dict(response.budget)
            budget["reme_context"] = {
                "input_empty": True,
                "candidate_count": 0,
                "selected_count": 0,
                "token_budget": int(
                    response.budget.get("token_budget", default_config.token_budget)
                ),
                "within_budget": True,
                "optimization_profile": self.optimization_profile,
            }
            trace = (
                *response.trace,
                {
                    "stage": "context_optimization",
                    "optimizer": "ReMeContextOptimizer",
                    "optimization_profile": self.optimization_profile,
                    "evidence_label_policy": "preserve_package_indices",
                    "input_indices": [],
                    "selected_indices": [],
                    "evidence_block_indices": [],
                    "dropped_indices": [],
                    "coverage_changes": coverage_changes,
                },
            )
            optimized = replace(
                response,
                coverage=coverage,
                budget=budget,
                trace=trace,
                evidence_block="（无可用证据片段）",
            )
            return replace(
                optimized,
                fingerprint=_context_fingerprint(optimized, ()),
            )
        default_config = RemePlusConfig(
            optimization_profile=self.optimization_profile
        )
        requested_k = int(response.budget.get("k", default_config.k))
        token_budget = int(
            response.budget.get("token_budget", default_config.token_budget)
        )
        required_roles = frozenset(
            EvidenceRole(value)
            for value in response.budget.get(
                "required_roles",
                [role.value for role in default_config.required_roles],
            )
        )
        config = replace(
            default_config,
            k=requested_k,
            token_budget=token_budget,
            candidate_pool_limit=max(default_config.candidate_pool_limit, requested_k),
            required_roles=required_roles,
        )
        fragments = tuple(
            RemePlusFragment(
                id=f"{item.anchor_id}:{item.index}",
                text=item.text,
                source_id=item.source_id,
                retrieval_rank=item.selection_step or item.index,
                roles=frozenset(role for role in EvidenceRole if role.value in item.roles),
                verdict={
                    "Applicable": Applicability.APPLICABLE,
                    "Inapplicable": Applicability.INAPPLICABLE,
                }.get(item.applicability, Applicability.UNKNOWN),
                metadata={"item_index": item.index},
            )
            for item in response.items
        )
        if any(not item.line.strip() for item in response.items):
            raise ValueError("evidence item is missing its rendered line")
        by_id = {f"{item.anchor_id}:{item.index}": item for item in response.items}
        rendered_tokens = sum(
            max(
                max(0, int(item.line_tokens)),
                self.count_tokens(item.line) + 2,
            )
            for item in response.items
        )
        # PACE has already applied role/applicability/version gates and its
        # own token-budgeted selection.  When the complete package fits both
        # k and B, ReMe must not silently drop complementary evidence merely
        # because its own greedy tie-breaking differs.  Reordering/packing is
        # still allowed, but the set is preserved.  If the package does not
        # fit (or k is smaller), run the full ReMe selector and fail closed on
        # facets that the dropped items used to cover.
        preserve_fitting_set = (
            self.optimization_profile != OPTIMIZATION_BASELINE
            and requested_k >= len(response.items)
            and rendered_tokens <= token_budget
        )
        if preserve_fitting_set:
            ordered = tuple(response.items)
            selection_budget: dict[str, Any] = {
                "k": requested_k,
                "token_budget": token_budget,
                "used_tokens": rendered_tokens,
                "packing_cost_tokens": rendered_tokens,
                "packing_covers_rendered": True,
                "n_selected": len(ordered),
                "within_budget": True,
                "within_k": len(ordered) <= requested_k,
                "n_dropped_token_budget": 0,
                "n_dropped_over_k": 0,
                "budget_binding": False,
                "preserved_fitting_item_set": True,
                "optimization_profile": self.optimization_profile,
            }
        else:
            result = self.optimize(
                ContextWindowRequest(
                    response.question,
                    fragments,
                    config=config,
                    count_tokens=self.count_tokens,
                )
            )
            ordered = tuple(by_id[fragment.id] for fragment in result.selected)
            selection_budget = dict(result.selection.budget)
            selection_budget["preserved_fitting_item_set"] = False
        evidence_block = (
            "\n\n".join(item.line for item in ordered)
            if ordered
            else "（无可用证据片段）"
        )
        coverage, coverage_changes = _coverage_after_optimization(response, ordered)
        budget = dict(response.budget)
        budget["reme_context"] = selection_budget
        trace = (
            *response.trace,
            {
                "stage": "context_optimization",
                "optimizer": "ReMeContextOptimizer",
                "optimization_profile": self.optimization_profile,
                # Citation numbers remain the PACE package indices after
                # ReMe reorders items; the evidence block must use the same
                # numbers that PACE verify maps back to anchors.
                "evidence_label_policy": "preserve_package_indices",
                "input_indices": [item.index for item in response.items],
                "selected_indices": [item.index for item in ordered],
                "evidence_block_indices": [item.index for item in ordered],
                "dropped_indices": [
                    item.index for item in response.items if item not in ordered
                ],
                "coverage_changes": coverage_changes,
            },
        )
        optimized = replace(
            response,
            items=ordered,
            coverage=coverage,
            budget=budget,
            trace=trace,
            evidence_block=evidence_block,
        )
        return replace(
            optimized,
            fingerprint=_context_fingerprint(optimized, ordered),
        )


def _coverage_after_optimization(
    response: SearchResponse,
    selected: tuple[EvidencePackageItem, ...],
) -> tuple[Coverage, dict[str, list[str]]]:
    attribution = next(
        (
            step.get("facet_evidence_indices")
            for step in reversed(response.trace)
            if step.get("stage") == "facet_evidence_attribution"
        ),
        None,
    )
    if isinstance(attribution, Mapping):
        selected_indices = {item.index for item in selected}
        new_uncovered = [
            facet
            for facet in response.coverage.facets
            if facet not in response.coverage.uncovered_facets
            and not (
                _attributed_indices(attribution.get(facet)) & selected_indices
            )
        ]
        coverage_basis = "facet_evidence_attribution"
    elif response.schema_version == "pace-kb-v1":
        # Older PACE responses lack item-level facet provenance. Preserve their
        # previous behavior until the service returns the attribution trace.
        token_set = {
            token
            for item in selected
            for token in tokenize(item.text)
        }
        new_uncovered = [
            facet
            for facet in response.coverage.facets
            if facet not in response.coverage.uncovered_facets
            and not (set(tokenize(facet)) & token_set)
        ]
        coverage_basis = "legacy_token_overlap_fallback"
    else:
        # v2 promises item-level attribution. Missing provenance or an
        # unrecognized future schema must not silently revive the v1 heuristic.
        new_uncovered = [
            facet
            for facet in response.coverage.facets
            if facet not in response.coverage.uncovered_facets
        ]
        coverage_basis = "missing_facet_attribution_fail_closed"
    uncovered = tuple(dict.fromkeys((*response.coverage.uncovered_facets, *new_uncovered)))

    requested_roles = frozenset(
        EvidenceRole(value)
        for value in response.budget.get(
            "required_roles",
            [role.value for role in RemePlusConfig().required_roles],
        )
    )
    original_roles = {
        role
        for item in response.items
        if item.bucket == EvidenceBucket.PRIMARY_SUPPORT.value
        and item.applicability == Applicability.APPLICABLE.value
        for role in _known_roles(item.roles)
    }
    selected_roles = {
        role
        for item in selected
        if item.bucket == EvidenceBucket.PRIMARY_SUPPORT.value
        and item.applicability == Applicability.APPLICABLE.value
        for role in _known_roles(item.roles)
    }
    roles_lost = sorted(
        role.value for role in (original_roles & requested_roles) - selected_roles
    )
    missing_roles = tuple(dict.fromkeys((*response.coverage.missing_roles, *roles_lost)))

    source_sides: dict[str, set[str]] = {}
    selected_sides: dict[str, set[str]] = {}
    for item in response.items:
        if item.comparison_group and item.comparison_side:
            source_sides.setdefault(item.comparison_group, set()).add(item.comparison_side)
    for item in selected:
        if item.comparison_group and item.comparison_side:
            selected_sides.setdefault(item.comparison_group, set()).add(item.comparison_side)
    comparison_lost = sorted(
        f"{group}/{side}"
        for group, sides in source_sides.items()
        if len(sides) > 1
        for side in sides - selected_sides.get(group, set())
    )
    comparison_missing = tuple(
        dict.fromkeys((*response.coverage.comparison_missing, *comparison_lost))
    )

    incomplete_reasons = list(response.coverage.incomplete_reasons)
    if new_uncovered:
        if coverage_basis == "missing_facet_attribution_fail_closed":
            incomplete_reasons.append(
                "reme_context_optimization_facet_attribution_missing"
            )
        else:
            incomplete_reasons.append("reme_context_optimization_removed_facet_evidence")
    if roles_lost:
        incomplete_reasons.append("reme_context_optimization_removed_required_role")
    if comparison_lost:
        incomplete_reasons.append("reme_context_optimization_removed_comparison_side")

    changes = {
        "facet_coverage_basis": coverage_basis,
        "newly_uncovered_facets": new_uncovered,
        "newly_missing_roles": roles_lost,
        "newly_missing_comparison_sides": comparison_lost,
    }
    return (
        replace(
            response.coverage,
            uncovered_facets=uncovered,
            missing_roles=missing_roles,
            incomplete_reasons=tuple(dict.fromkeys(incomplete_reasons)),
            comparison_missing=comparison_missing,
        ),
        changes,
    )


def _attributed_indices(value: object) -> set[int]:
    if not isinstance(value, (list, tuple)):
        return set()
    return {index for index in value if type(index) is int and index > 0}


def _known_roles(values: tuple[str, ...]) -> frozenset[EvidenceRole]:
    roles: set[EvidenceRole] = set()
    for value in values:
        try:
            roles.add(EvidenceRole(value))
        except ValueError:
            continue
    return frozenset(roles)


def _context_fingerprint(
    response: SearchResponse,
    items: tuple[EvidencePackageItem, ...],
) -> str:
    payload = {
        "schema_version": response.schema_version,
        "question": response.question,
        "items": [item.as_dict() for item in items],
        "coverage": response.coverage.as_dict(),
        "budget": dict(response.budget),
        "trace": [dict(step) for step in response.trace],
    }
    canonical = json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")
    return hashlib.sha256(canonical).hexdigest()

"""Arm-blind rendering for offline parity checks on unfragmented P/S pools."""

from collections.abc import Mapping, Sequence
from hashlib import sha256
import json

from prenatal_rag.evidence.joint_selection import (
    JointCandidate,
    SelectedItem,
    candidate_bucket,
    candidate_token_cost,
    comparison_coverage_for,
    count_text_tokens,
    render_candidate_line,
)
from prenatal_rag.evidence.pace_package import _item
from prenatal_rag.service import Coverage, SearchRequest, SearchResponse


def common_response(
    request: SearchRequest,
    pool: Sequence[JointCandidate],
    selected_ids: Sequence[str],
    facet_ids: Mapping[str, set[str]],
) -> SearchResponse:
    """Recompute evidence, eligibility and gaps solely from the selected IDs and common inputs."""
    by_id = {c.id: c for c in pool}
    if request.fragment_threshold_tokens is not None or any(c.metadata.get("fragment_id") for c in pool):
        raise ValueError("unfragmented baseline only")
    if (
        len(by_id) != len(pool)
        or len(set(selected_ids)) != len(selected_ids)
        or set(selected_ids) - by_id.keys()
    ):
        raise ValueError("duplicate or out-of-pool ID")
    queries = request.all_queries()
    if set(queries) != set(facet_ids):
        raise ValueError("missing or extra facet")
    chosen = [by_id[a] for a in selected_ids]
    if len(chosen) > request.k or sum(map(candidate_token_cost, chosen)) > request.token_budget:
        raise ValueError("selection exceeds common budget")
    items = []
    for i, c in enumerate(chosen, 1):
        line = render_candidate_line(c, i)
        items.append(
            _item(
                SelectedItem(
                    c,
                    candidate_bucket(c, required_roles=request.required_roles),
                    i,
                    line,
                    count_text_tokens(line) + 2,
                    i,
                )
            )
        )
    block = "\n\n".join(item.line for item in items) or "（无可用证据片段）"
    tokens = count_text_tokens(block)
    if tokens > request.token_budget:
        raise ValueError("evidence exceeds rendered budget")
    attribution = {q: [i.index for i in items if i.anchor_id in facet_ids[q]] for q in queries}
    covered = {role for item in items if item.direct_support for role in item.roles}
    missing_roles = tuple(sorted(role.value for role in request.required_roles if role.value not in covered))
    comparison = comparison_coverage_for(
        pool, selected_ids, requested=request.comparison_intent, requirement=request.comparison
    )
    reasons = []
    if not pool:
        reasons.append("empty_pool")
    if missing_roles:
        reasons.append("missing_roles:" + ",".join(missing_roles))
    if comparison.status == "unknown_metadata":
        reasons.append("comparison_unknown_metadata")
    elif comparison.status == "incomplete":
        reasons.append("comparison_missing:" + "|".join(f"{a}:{b}" for a, b in comparison.missing))
    elif comparison.status == "complete_unverified":
        reasons.append("comparison_relations_unverified")
    if not items:
        reasons.append("no_selected_evidence")
    coverage = Coverage(
        facets=queries,
        uncovered_facets=tuple(q for q in queries if not attribution[q]),
        missing_roles=missing_roles,
        incomplete_reasons=tuple(reasons),
        comparison_missing=tuple(f"{a}/{b}" for a, b in comparison.missing),
    )
    trace = ({"stage": "facet_evidence_attribution", "facet_evidence_indices": attribution},)
    budget = {"k": request.k, "token_budget": request.token_budget, "evidence_block_tokens": tokens}
    encoded = json.dumps(
        [request.as_dict(), [i.as_dict() for i in items], coverage.as_dict(), trace],
        sort_keys=True,
        ensure_ascii=False,
    ).encode()
    return SearchResponse(
        question=request.question,
        items=tuple(items),
        coverage=coverage,
        budget=budget,
        trace=trace,
        fingerprint=sha256(encoded).hexdigest(),
        evidence_block=block,
    )

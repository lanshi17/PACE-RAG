"""Gold-blind coverage annotation for context-packing optimization.

The selector already receives retrieval ranks, roles, applicability verdicts
and version metadata.  This module adds two optional signals derived only
from the question/query text and candidate text:

* ``coverage_terms`` -- query content terms whose marginal union should be
  rewarded (IDF-weighted and normalized to a total mass of one per question);
* ``facet_ids`` -- which planned query/facet rankings retrieved each candidate.

It also provides a deterministic text-overlap similarity used by the existing
``similarity_penalty`` objective term.  Nothing here reads gold answers,
must-have statements, source-quality labels or judge output.

All functions are pure/offline and never mutate their inputs.
"""

from __future__ import annotations

import math
import os
import re
from collections import Counter
from collections.abc import Collection, Mapping, Sequence
from dataclasses import replace
from functools import lru_cache
from typing import Any

from prenatal_rag.evidence.joint_selection import (
    OPTIMIZATION_BASELINE,
    OPTIMIZATION_FACET_BALANCED_V1,
    SUPPORTED_OPTIMIZATION_PROFILES,
    JointCandidate,
    JointSelectionConfig,
)
from prenatal_rag.retrieval.bm25 import Bm25Index

__all__ = [
    "PROFILE_ENV_VAR",
    "annotate_coverage_metadata",
    "apply_optimization_profile",
    "content_terms",
    "profile_from_env",
    "term_jaccard_similarity",
]

PROFILE_ENV_VAR = "PACE_CONTEXT_OPTIMIZATION_PROFILE"

# English stopwords shared by the offline coverage audits.  CJK text is
# tokenized into contiguous runs/bigrams by ``_TOKEN_RE`` so a single Chinese
# character does not become a meaningful facet by itself.
_STOPWORDS = frozenset(
    "a an and are as at be been being but by can could did do does for from "
    "had has have he her hers him his how i if in into is it its may might "
    "must no not of on or our should so than that the their them then there "
    "these they this those through to under was we were what when where which "
    "who will with would you your".split()
)
_TOKEN_RE = re.compile(r"[a-z0-9]+(?:[-'][a-z0-9]+)*|[一-鿿]{2,}", re.IGNORECASE)
_CJK_RUN_RE = re.compile(r"[一-鿿]+")

# Fixed development profile.  Values were selected on the frozen 50-question
# replay, without reading gold during candidate construction.  The baseline
# profile leaves all objective additions at zero.
_PROFILE_WEIGHTS: dict[str, dict[str, float]] = {
    OPTIMIZATION_BASELINE: {
        "coverage_weight": 0.0,
        "facet_coverage_weight": 0.0,
        "token_cost_weight": 0.0,
        "relevance_weight": 1.0,
    },
    OPTIMIZATION_FACET_BALANCED_V1: {
        "coverage_weight": 12.0,
        "facet_coverage_weight": 8.0,
        "token_cost_weight": 0.0,
        "relevance_weight": 4.0,
        "similarity_penalty": 0.0,
        "source_diversity_weight": 1.5,
        "source_penalty": 1.5,
    },
}


@lru_cache(maxsize=4096)
def content_terms(text: str) -> frozenset[str]:
    """Deterministic content terms for coverage/redundancy bookkeeping."""
    folded = str(text).casefold()
    terms = {
        token.strip("-'")
        for token in _TOKEN_RE.findall(folded)
        if token.strip("-'") and token.strip("-'") not in _STOPWORDS
    }
    for run in _CJK_RUN_RE.findall(folded):
        if len(run) > 1:
            terms.add(run)
            terms.update(run[index : index + 2] for index in range(len(run) - 1))
    return frozenset(terms)


def _candidate_keys(candidate: JointCandidate) -> frozenset[str]:
    keys = {str(candidate.id)}
    for field in ("anchor_id", "fragment_id"):
        value = candidate.metadata.get(field)
        if value is not None:
            keys.add(str(value))
    return frozenset(keys)


def _normalise_membership(
    facet_membership: Mapping[Any, Collection[Any]] | None,
    queries: Sequence[str],
) -> dict[int, set[str]]:
    if not facet_membership:
        return {}
    query_index = {query: index for index, query in enumerate(queries)}
    normalized: dict[int, set[str]] = {}
    for key, values in facet_membership.items():
        index: int | None = None
        if isinstance(key, int) and not isinstance(key, bool):
            index = key
        elif isinstance(key, str):
            if key.isdigit():
                index = int(key)
            elif key in query_index:
                index = query_index[key]
        if index is None or not 0 <= index < len(queries):
            continue
        normalized.setdefault(index, set()).update(str(value) for value in values)
    return normalized


def annotate_coverage_metadata(
    candidates: Sequence[JointCandidate],
    queries: Sequence[str],
    *,
    facet_membership: Mapping[Any, Collection[Any]] | None = None,
    facet_top_n: int = 4,
    whole_query_weight: float = 0.25,
) -> list[JointCandidate]:
    """Return candidates with ``coverage_terms`` and ``facet_ids`` metadata.

    ``facet_membership`` may come from the service's per-query RRF rankings.
    Its keys are query indices or exact query strings; values may contain
    candidate IDs, anchor IDs or fragment IDs.  Missing query rankings fall
    back to a deterministic BM25 top-``facet_top_n`` over the candidate pool.
    """
    if facet_top_n <= 0:
        raise ValueError("facet_top_n must be positive")
    if whole_query_weight < 0:
        raise ValueError("whole_query_weight must be non-negative")
    if not candidates or not queries:
        return list(candidates)

    candidate_terms = [content_terms(candidate.text) for candidate in candidates]
    query_terms = [content_terms(query) for query in queries]
    all_query_terms = frozenset().union(*query_terms) if query_terms else frozenset()
    if not all_query_terms:
        return list(candidates)

    document_frequency: Counter[str] = Counter()
    for terms in candidate_terms:
        document_frequency.update(terms)
    n_candidates = len(candidates)
    idf = {
        term: math.log((n_candidates + 1.0) / (document_frequency.get(term, 0) + 1.0)) + 1.0
        for term in all_query_terms
    }
    total_weight = math.fsum(idf.values())
    if total_weight <= 0:
        return list(candidates)

    normalized_membership = _normalise_membership(facet_membership, queries)
    fallback_index: Bm25Index | None = None
    if len(normalized_membership) < len(queries):
        fallback_index = Bm25Index.build(
            (index, candidate.source_id, candidate.text)
            for index, candidate in enumerate(candidates)
        )

    membership_by_facet: dict[int, set[int]] = {}
    for facet_index, query in enumerate(queries):
        explicit = normalized_membership.get(facet_index)
        if explicit is not None:
            members: set[int] = set()
            for index, candidate in enumerate(candidates):
                if _candidate_keys(candidate) & explicit:
                    members.add(index)
            membership_by_facet[facet_index] = members
            continue
        assert fallback_index is not None
        hits = fallback_index.search(query, k=facet_top_n)
        membership_by_facet[facet_index] = {int(hit.chunk_id) for hit in hits[:facet_top_n]}

    annotated: list[JointCandidate] = []
    for index, candidate in enumerate(candidates):
        coverage = {
            term: idf[term] / total_weight
            for term in sorted(all_query_terms & candidate_terms[index])
        }
        facet_ids = {
            str(facet_index): (
                whole_query_weight if facet_index == 0 else 1.0
            )
            for facet_index, members in membership_by_facet.items()
            if index in members
        }
        metadata = dict(candidate.metadata)
        metadata["coverage_terms"] = coverage
        metadata["facet_ids"] = facet_ids
        annotated.append(replace(candidate, metadata=metadata))
    return annotated


def term_jaccard_similarity(a: JointCandidate, b: JointCandidate) -> float:
    """Jaccard overlap of candidate content terms, in ``[0, 1]``."""
    left = content_terms(a.text)
    right = content_terms(b.text)
    if not left and not right:
        return 1.0
    union = left | right
    if not union:
        return 0.0
    return len(left & right) / len(union)


def apply_optimization_profile(
    config: JointSelectionConfig,
    profile: str,
) -> JointSelectionConfig:
    """Return a config with the named gold-blind packing profile applied."""
    if profile not in SUPPORTED_OPTIMIZATION_PROFILES:
        raise ValueError(
            f"unsupported optimization_profile {profile!r}; expected one of "
            f"{sorted(SUPPORTED_OPTIMIZATION_PROFILES)}"
        )
    weights = _PROFILE_WEIGHTS[profile]
    return replace(
        config,
        optimization_profile=profile,
        coverage_weight=float(weights["coverage_weight"]),
        facet_coverage_weight=float(weights["facet_coverage_weight"]),
        token_cost_weight=float(weights["token_cost_weight"]),
        relevance_weight=float(weights["relevance_weight"]),
        **(
            {"similarity_penalty": float(weights["similarity_penalty"])}
            if "similarity_penalty" in weights
            else {}
        ),
        **(
            {"source_diversity_weight": float(weights["source_diversity_weight"])}
            if "source_diversity_weight" in weights
            else {}
        ),
        **(
            {"source_penalty": float(weights["source_penalty"])}
            if "source_penalty" in weights
            else {}
        ),
    )


def profile_from_env(environ: Mapping[str, str] | None = None) -> str:
    """Read the opt-in profile switch; missing/empty means baseline."""
    source = os.environ if environ is None else environ
    profile = str(source.get(PROFILE_ENV_VAR, OPTIMIZATION_BASELINE)).strip()
    if not profile:
        profile = OPTIMIZATION_BASELINE
    if profile not in SUPPORTED_OPTIMIZATION_PROFILES:
        raise ValueError(
            f"{PROFILE_ENV_VAR}={profile!r} is not supported; expected one of "
            f"{sorted(SUPPORTED_OPTIMIZATION_PROFILES)}"
        )
    return profile

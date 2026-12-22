"""Shared exact-text contract for acknowledging retrieval coverage gaps."""

from __future__ import annotations

from collections.abc import Mapping
import re

from prenatal_rag.citation_syntax import extract_citations
from prenatal_rag.service import Coverage
from prenatal_rag.service import SearchResponse

__all__ = [
    "coverage_publication_block_reason",
    "facet_gap_acknowledgement",
    "unacknowledged_coverage_gaps",
    "unrouted_covered_facets",
    "unrouted_facet_lines",
]

_GAP_MARKERS = {
    "facet": (
        "当前证据不足（未覆盖分面）：",
        "证据缺口（未覆盖分面）：",
        "uncovered facet (insufficient evidence):",
        "evidence gap (facet):",
    ),
    "role": ("缺少证据角色：", "missing evidence role:"),
    "comparison": ("缺少比较方：", "missing comparison side:"),
}
_FACET_STOPWORDS = frozenset(
    {
        "a", "an", "and", "are", "as", "at", "be", "before", "between",
        "can", "could", "did", "do", "does", "for", "from", "how", "in",
        "into", "is", "it", "of", "on", "or", "the", "their", "there",
        "these", "this", "those", "to", "under", "what", "when", "where",
        "which", "while", "who", "why", "with", "would",
        "according", "described", "describes", "describe", "given", "include",
        "included", "includes", "including", "measure", "measured", "reported",
        "show", "showed", "shown", "shows", "supported", "use", "used", "using",
    }
)


def facet_gap_acknowledgement(facet: str, *, language: str = "zh") -> str:
    """Render the canonical answer line for one uncovered question facet."""
    value = str(facet).strip()
    if language == "zh":
        return f"当前证据不足（未覆盖分面）：{value}"
    if language == "en":
        return f"Uncovered facet (insufficient evidence): {value}"
    raise ValueError("language must be 'zh' or 'en'")


def _normalize_line(value: str) -> str:
    return " ".join(value.casefold().split()).rstrip(" .。!?！？;；")


def _has_gap_line(lines: tuple[str, ...], kind: str, value: str) -> bool:
    expected = _normalize_line(value)
    for line in lines:
        candidate = line.strip().lstrip("-*• ")
        normalized = candidate.casefold().strip()
        for marker in _GAP_MARKERS[kind]:
            prefix = marker.casefold()
            if normalized.startswith(prefix) and _normalize_line(
                candidate[len(marker) :]
            ) == expected:
                return True
    return False


def unacknowledged_coverage_gaps(
    answer: str, coverage: Coverage | None
) -> tuple[str, ...]:
    """Return visible retrieval gaps lacking a matching explicit answer line."""
    if coverage is None:
        return ("coverage:missing_metadata",)
    lines = tuple(str(answer).splitlines())
    missing: list[str] = []
    for kind, values in (
        ("facet", coverage.uncovered_facets),
        ("role", coverage.missing_roles),
        ("comparison", coverage.comparison_missing),
    ):
        for value in values:
            if not _has_gap_line(lines, kind, value):
                missing.append(f"{kind}:{value}")
    return tuple(missing)


def unrouted_covered_facets(response: SearchResponse | None, answer: str) -> tuple[str, ...]:
    """Return covered facets with no cited item in their PACE attribution map.

    A v2 response promises an attribution event. Missing or malformed v2 maps
    fail closed. Legacy v1 responses without the event retain their earlier
    citation policy because they cannot support item-to-facet routing checks.
    """
    if response is None:
        return ("coverage:missing_metadata",)
    if not response.coverage.facets:
        return ()

    attribution = next(
        (
            step.get("facet_evidence_indices")
            for step in reversed(response.trace)
            if step.get("stage") == "facet_evidence_attribution"
        ),
        None,
    )
    if not isinstance(attribution, Mapping):
        if response.schema_version == "pace-kb-v1":
            return ()
        return ("coverage:facet_attribution_missing",)

    item_indices = {
        item.index
        for item in response.items
        if type(getattr(item, "index", None)) is int and item.index > 0
    }
    cited_indices = set(extract_citations(answer))
    uncovered = set(response.coverage.uncovered_facets)
    uncited: list[str] = []
    for facet in response.coverage.facets:
        if facet in uncovered:
            continue
        raw_indices = attribution.get(facet)
        if not isinstance(raw_indices, (list, tuple)):
            return ("coverage:facet_attribution_invalid",)
        indices = {
            index for index in raw_indices if type(index) is int and index > 0
        }
        if len(indices) != len(raw_indices):
            return ("coverage:facet_attribution_invalid",)
        selected_indices = indices.intersection(item_indices)
        if not selected_indices:
            return ("coverage:facet_attribution_invalid",)
        acknowledged = not unacknowledged_coverage_gaps(
            answer, Coverage(facets=(facet,), uncovered_facets=(facet,))
        )
        if not selected_indices.intersection(cited_indices) and not acknowledged:
            uncited.append(facet)
    return tuple(uncited)


def _facet_terms(value: str) -> set[str]:
    # Citation labels identify evidence but are not semantic facet terms.
    text = re.sub(
        r"\[\s*E\d+(?:\s*[,;]\s*E\d+)*\s*\]",
        " ",
        str(value),
        flags=re.IGNORECASE,
    )
    terms = {
        token.casefold()
        for token in re.findall(r"[a-z0-9]+|[\u4e00-\u9fff]", text, flags=re.IGNORECASE)
        if len(token) > 1 and token.casefold() not in _FACET_STOPWORDS
    }
    terms.update(token.casefold() for token in re.findall(r"\b[A-Z]\b", text))
    for run in re.findall(r"[\u4e00-\u9fff]+", text):
        if len(run) > 1:
            terms.add(run.casefold())
            terms.update(run[index : index + 2].casefold() for index in range(len(run) - 1))
    return terms


def unrouted_facet_lines(response: SearchResponse | None, answer: str) -> tuple[str, ...]:
    """Return facets whose cited evidence appears only on unrelated lines."""
    if response is None or response.schema_version == "pace-kb-v1":
        return ()
    attribution = next(
        (
            step.get("facet_evidence_indices")
            for step in reversed(response.trace)
            if step.get("stage") == "facet_evidence_attribution"
        ),
        None,
    )
    if not isinstance(attribution, Mapping):
        return ()
    lines = tuple(str(answer).splitlines())
    routed: list[str] = []
    for facet in response.coverage.facets:
        if facet in response.coverage.uncovered_facets:
            continue
        if not unacknowledged_coverage_gaps(
            answer, Coverage(facets=(facet,), uncovered_facets=(facet,))
        ):
            continue
        raw = attribution.get(facet)
        if not isinstance(raw, (list, tuple)):
            continue
        allowed = {index for index in raw if type(index) is int and index > 0}
        terms = _facet_terms(facet)
        if not terms:
            continue
        required_terms = (
            1
            if len(terms) == 1
            else max(2, (len(terms) + 1) // 2)
        )
        has_line = any(
            set(extract_citations(line)).intersection(allowed)
            and len(terms & _facet_terms(line)) >= required_terms
            for line in lines
        )
        if not has_line:
            routed.append(facet)
    return tuple(routed)


def coverage_publication_block_reason(
    answer: str, response: SearchResponse
) -> str | None:
    if unacknowledged_coverage_gaps(answer, response.coverage):
        return "coverage:unacknowledged_gaps"
    # A comparison can have both sides selected while its relation metadata is
    # still unverified.  This is distinct from a missing side (which can be
    # acknowledged in the answer) and must remain review-blocked.
    if any(
        str(reason).startswith("comparison_")
        and str(reason) not in {"comparison_not_requested"}
        for reason in response.coverage.incomplete_reasons
    ):
        return "coverage:comparison_incomplete"
    unrouted = unrouted_covered_facets(response, answer)
    if unrouted:
        if unrouted[0].startswith("coverage:"):
            return unrouted[0]
        return "coverage:facet_not_cited"
    if unrouted_facet_lines(response, answer):
        return "coverage:facet_line_not_routed"
    return None

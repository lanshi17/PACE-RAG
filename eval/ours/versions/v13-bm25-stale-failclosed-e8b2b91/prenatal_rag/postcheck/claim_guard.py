"""Deterministic evidence-binding checks for generated answers.

The guard is deliberately conservative: it reports risks but never rewrites an
answer or treats lexical overlap as semantic entailment.  It is safe to run in
production after generation because it does not call a model or read gold
labels.
"""
from __future__ import annotations

import re
import unicodedata
from collections.abc import Mapping, Sequence
from typing import Any

from prenatal_rag.citation_syntax import CITATION_RE as _CITATION_RE, extract_citations

__all__ = [
    "extract_citations",
    "split_claims",
    "audit_answer_claim_binding",
    "audit_indexed_answer_claim_binding",
]

# Accept the formats emitted by the paired prompts: ``[E1]``, ``[E1,E2]``,
# and the Chinese full-width equivalent ``【E1】``. Bare ``E1`` remains
# supported for legacy answers.
_NUMBER_RE = re.compile(
    r"(?<![0-9.])(?:[<>≤≥]=?\s*[-−]?\d+(?:\.\d+)?|"
    r"(?<![A-Za-z])(?:\d+\s*(?:周|weeks?)\s*加\s*(?:\d+|零)\s*(?:天|days?)|"
    r"\d+(?:\.\d+)?\s*[+＋]\s*\d+|[-−]?\d+(?:\.\d+)?))"
    r"\s*(?:%|mm|毫米|cm|厘米|周|weeks?|days?|天|周岁|bpm|次/分钟)?",
    re.IGNORECASE,
)
_CONTENT_RE = re.compile(r"[A-Za-z\u3400-\u9fff]{2,}|\d")
_HEADING_RE = re.compile(
    r"^\s*(?:[#>*•·\-]|\d+[.)、])?\s*"
    r"(?:问题(?:要求)?|相关证据|依据证据|答案(?:如下)?|综上|总结(?:回答)?|结论|"
    r"参考文献|引用证据)\s*[:：]?\s*$"
)
_FRAME_RE = re.compile(r"^\s*(?:问题(?:要求)?|相关证据|依据证据|答案(?:如下)?)\s*[:：]")
_ACTION_RE = re.compile(
    r"\b(measure(?:d|s|ment)?|recommend(?:ed|s|ation)?|offer(?:ed|s)?|"
    r"perform(?:ed|s|ance)?|require(?:d|s|ment)?|use(?:d|s)?|screen(?:ed|s|ing)?|"
    r"administer(?:ed|s)?|prescrib(?:e|ed|es|ing)|refer(?:red|s)?|"
    r"indicat(?:e|ed|es|ing)|detect(?:ed|s|ion)?|contraindicat(?:ed|es|ion)?)\b"
    r"|测量|筛查|推荐|建议|提供|进行|需要|要求|使用|给药|服用|转诊|指示|提示|发现|禁忌"
    r"|\b(?:should|must|may|can)\b",
    re.IGNORECASE,
)
_ENGLISH_NEGATION_RE = re.compile(
    r"\b(?:not|never|no|without|cannot|can't|shouldn't|mustn't|doesn't|don't|"
    r"didn't|isn't|aren't|neither)\b",
    re.IGNORECASE,
)
_ENGLISH_NUMBER_NEGATION_RE = re.compile(
    r"(?:\b(?:not|never)\s+(?:(?:at|in|on|during)\s+)?"
    r"(?:the\s+)?(?:weeks?\s*)?|"
    r"\b(?:not|never|no|isn't|aren't|wasn't|weren't|cannot|can't|shouldn't|mustn't)\s*)$",
    re.IGNORECASE,
)
_CHINESE_NUMBER_NEGATION_RE = re.compile(
    r"(?:并非|不是|不能|不可|不得|无需|没有|禁止|避免|不|未|无|非|否)"
    r"(?:应|可|得|能|宜|要|会)?\s*(?:在|于|处)?(?:第)?\s*$"
)
_ENGLISH_ACTIONS = {
    "measure": "measure", "measured": "measure", "measures": "measure", "measurement": "measure",
    "recommend": "recommend", "recommended": "recommend", "recommends": "recommend", "recommendation": "recommend",
    "offer": "offer", "offered": "offer", "offers": "offer",
    "perform": "perform", "performed": "perform", "performs": "perform", "performance": "perform",
    "require": "require", "required": "require", "requires": "require", "requirement": "require",
    "use": "use", "used": "use", "uses": "use",
    "screen": "screen", "screened": "screen", "screens": "screen", "screening": "screen",
    "administer": "administer", "administered": "administer", "administers": "administer",
    "prescribe": "prescribe", "prescribed": "prescribe", "prescribes": "prescribe", "prescribing": "prescribe",
    "refer": "refer", "referred": "refer", "refers": "refer",
    "indicate": "indicate", "indicated": "indicate", "indicates": "indicate", "indicating": "indicate",
    "detect": "detect", "detected": "detect", "detects": "detect", "detection": "detect",
    "contraindicated": "contraindicate", "contraindicates": "contraindicate", "contraindication": "contraindicate",
}


def _normalize(value: str) -> str:
    value = unicodedata.normalize("NFKC", str(value or ""))
    value = value.replace("–", "-").replace("—", "-").replace("−", "-")
    value = re.sub(r"\s+", " ", value)
    return value.strip().casefold()


def _normalize_numeric_text(value: str) -> str:
    """Normalize equivalent numeric/unit spellings without doing arithmetic."""
    value = _normalize(value)
    value = value.replace("零", "0")
    value = re.sub(r"(\d+)\s*周\s*加\s*(\d+)\s*天", r"\1+\2", value)
    value = re.sub(r"(\d+)\s*weeks?\s*\+\s*(\d+)\s*days?", r"\1+\2", value)
    value = re.sub(r"(\d+)\s*\+\s*(\d+)\s*(?:weeks?|周)", r"\1+\2", value)
    value = re.sub(r"(?<!\d)(\d+)(?:week|day)(?![A-Za-z])", r"\1", value)
    value = value.replace("毫米", "mm").replace("厘米", "cm")
    value = value.replace("weeks", "week").replace("week", "week")
    value = value.replace("周", "week").replace("days", "day").replace("天", "day")
    value = value.replace("次/分钟", "bpm")
    value = value.replace("≤", "<=").replace("≥", ">=")
    value = re.sub(r"\s*([+<>]=?)\s*", r"\1", value)
    value = re.sub(r"\s*(mm|cm|week|day|bpm|%)\b", r"\1", value)
    return value


def split_claims(answer: str) -> tuple[str, ...]:
    """Split an answer into auditable claim-like lines/sentences."""
    claims: list[str] = []
    for part, _ in _iter_claim_units(answer):
        part = part.strip()
        if not part or _HEADING_RE.match(part):
            continue
        # Citation-only tails are bookkeeping, not independent claims.
        if not _CONTENT_RE.search(_CITATION_RE.sub("", part)):
            continue
        claims.append(part)
    return tuple(claims)


def _iter_claim_units(answer: str) -> tuple[tuple[str, tuple[int, ...]], ...]:
    """Yield sentence claims with citations inherited from their paragraph."""
    units: list[tuple[str, tuple[int, ...]]] = []
    for paragraph in re.split(r"\n\s*\n+", str(answer or "")):
        paragraph = paragraph.strip()
        if not paragraph:
            continue
        paragraph_citations = extract_citations(paragraph)
        paragraph = re.sub(r"(?m)^\s*\d+[.)、]\s+", "", paragraph)
        raw = re.split(
            r"\n+|(?<=[。！？!?])\s*|(?<=[.!?])\s+(?=[A-Z\u3400-\u9fff])",
            paragraph,
        )
        for part in raw:
            part = part.strip()
            if _FRAME_RE.match(part):
                # A framing label can prefix substantive text. Skipping the
                # whole line would bypass numeric and citation checks.
                part = _FRAME_RE.sub("", part, count=1).strip()
            if (
                part
                and not _HEADING_RE.match(part)
                and _CONTENT_RE.search(_CITATION_RE.sub("", part))
            ):
                units.append((part, paragraph_citations))
    return tuple(units)


def _claim_numbers(claim: str) -> tuple[str, ...]:
    without_citations = _CITATION_RE.sub(" ", claim)
    # Remove enumeration markers explicitly; punctuation after a real value
    # must not cause that value to disappear from the audit.
    without_citations = re.sub(r"(?m)^\s*\d+[.)、]\s+", "", without_citations)
    return tuple(
        _normalize_numeric_text(match.group(0))
        for match in _NUMBER_RE.finditer(without_citations)
    )


def _segments(value: str) -> tuple[str, ...]:
    """Split text into small enough spans for a conservative polarity cue."""
    return tuple(
        segment.strip()
        for segment in re.split(
            r"(?<=[。！？!?])\s*|(?<=[.!?])\s+|[;；\n]+|"
            r",\s*(?=(?:but|however|whereas)\b)|[，,](?=但|然而|不过|而)",
            str(value or ""),
            flags=re.IGNORECASE,
        )
        if segment.strip()
    )


def _action_polarities(value: str) -> tuple[tuple[str, bool], ...]:
    """Extract explicit negation immediately governing known action words.

    This is a triage cue, not a semantic parser. It intentionally covers only
    explicit, short-range negation around a small action vocabulary.
    """
    text = unicodedata.normalize("NFKC", str(value or "")).casefold()
    result: list[tuple[str, bool]] = []
    for match in _ACTION_RE.finditer(text):
        token = match.group(0).casefold()
        action = _ENGLISH_ACTIONS.get(token, token)
        prefix = text[max(0, match.start() - 48) : match.start()]
        english_negations = list(_ENGLISH_NEGATION_RE.finditer(prefix))
        english_negated = False
        for negation in english_negations:
            between = prefix[negation.end() :]
            # Limit scope to a few intervening words; a negation in another
            # clause must not flip an unrelated action.
            if (
                len(re.findall(r"[A-Za-z]+", between)) <= 3
                and "not only" not in prefix[negation.start() :]
                and not re.search(r"[,;:]|\b(?:but|however|whereas)\b", between, re.IGNORECASE)
            ):
                english_negated = True
        chinese_prefix = prefix[-8:]
        chinese_negated = bool(
            re.search(r"不|未|无|非|否|禁止|避免|不能|不可|不得|无需|并非|没有", chinese_prefix)
            and not re.search(r"，|；|但|然而|不过|而", chinese_prefix)
        )
        result.append((action, english_negated or chinese_negated))
    return tuple(result)


def _number_polarities(value: str) -> tuple[tuple[str, bool], ...]:
    """Extract explicit negation immediately governing a numeric span.

    Unlike action polarity, a number can be near unrelated negation in the
    same claim (for example, "kidneys are not visible; spine at 3 o'clock").
    Only direct value negation or a short locative cue such as "not at 11
    weeks" is treated as numeric polarity. Comparisons such as "no longer
    than 5 minutes" and Chinese "不超过5分钟" remain bounds, not negation.
    """
    text = _CITATION_RE.sub(" ", unicodedata.normalize("NFKC", str(value or "")).casefold())
    result: list[tuple[str, bool]] = []
    for match in _NUMBER_RE.finditer(text):
        prefix = re.sub(r"\s+", " ", text[max(0, match.start() - 48) : match.start()])
        english_negated = bool(_ENGLISH_NUMBER_NEGATION_RE.search(prefix))
        chinese_negated = bool(_CHINESE_NUMBER_NEGATION_RE.search(prefix[-20:]))
        result.append((_normalize_numeric_text(match.group(0)), english_negated or chinese_negated))
    return tuple(result)


def _possible_polarity_conflicts(
    claim: str,
    citations: Sequence[int],
    evidence_by_index: Mapping[int, str],
) -> list[dict[str, Any]]:
    """Flag opposite explicit polarity for the same action and numeric span."""
    claim_numbers = set(_claim_numbers(claim))
    if not claim_numbers or not citations:
        return []
    claim_actions = set(_action_polarities(claim))
    if not claim_actions:
        return []
    conflicts: list[dict[str, Any]] = []
    action_conflict_keys: set[tuple[int, tuple[str, ...]]] = set()
    for index in citations:
        cited = evidence_by_index.get(index)
        if cited is None:
            continue
        for segment in _segments(cited):
            segment_numbers = {
                _normalize_numeric_text(match.group(0))
                for match in _NUMBER_RE.finditer(_CITATION_RE.sub(" ", segment))
            }
            shared_numbers = claim_numbers & segment_numbers
            if not shared_numbers:
                continue
            for action, claim_negated in claim_actions:
                if (action, not claim_negated) in _action_polarities(segment):
                    conflicts.append(
                        {
                            "citation": index,
                            "action": action,
                            "claim_polarity": "negative" if claim_negated else "positive",
                            "evidence_polarity": "positive" if claim_negated else "negative",
                            "shared_numbers": sorted(shared_numbers),
                        }
                    )
                    action_conflict_keys.add((index, tuple(sorted(shared_numbers))))
    claim_number_polarities = _number_polarities(claim)
    for index in citations:
        cited = evidence_by_index.get(index)
        if cited is None:
            continue
        for segment in _segments(cited):
            evidence_number_polarities = _number_polarities(segment)
            for number, claim_negated in claim_number_polarities:
                matching = [negated for candidate, negated in evidence_number_polarities if candidate == number]
                if not matching or all(negated == claim_negated for negated in matching):
                    continue
                if (index, (number,)) in action_conflict_keys:
                    continue
                conflicts.append(
                    {
                        "citation": index,
                        "action": "numeric_or_temporal_boundary",
                        "claim_polarity": "negative" if claim_negated else "positive",
                        "evidence_polarity": "positive" if claim_negated else "negative",
                        "shared_numbers": [number],
                    }
                )
    return conflicts


def _numeric_core(value: str) -> str:
    return re.sub(r"[^0-9+<>=.-]", "", value)


def audit_answer_claim_binding(
    answer: str,
    package_items: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Audit citations and numeric/time-boundary binding against one context.

    Evidence uses its one-based sequence position, matching rendered labels.
    The result is a triage report; ``safe_to_publish`` is false when a claim is
    uncited, cites an unavailable item, or contains a number absent from all of
    its cited evidence.
    """
    claim_rows = _build_claim_audit_rows(answer, package_items)
    return _claim_binding_report(answer, claim_rows)


def audit_indexed_answer_claim_binding(
    answer: str,
    package_items: Sequence[Mapping[str, Any]],
) -> dict[str, Any]:
    """Audit a PACE package whose items retain explicit citation indices."""
    claim_rows = _build_claim_audit_rows_by_index(answer, package_items)
    return _claim_binding_report(answer, claim_rows)


def _claim_binding_report(
    answer: str,
    claim_rows: list[dict[str, Any]],
) -> dict[str, Any]:
    summary = _summarize_claim_rows(claim_rows)
    return {
        "status": "pass" if not summary["n_risky_claims"] else "review_required",
        "safe_to_publish": summary["n_risky_claims"] == 0,
        "citations": list(extract_citations(answer)),
        "summary": summary,
        "claims": claim_rows,
    }


def _build_claim_audit_rows(
    answer: str,
    package_items: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    evidence_by_index = {
        index: str(item.get("text", ""))
        for index, item in enumerate(package_items, 1)
        if item
    }
    return _build_claim_audit_rows_from_evidence(answer, evidence_by_index)


def _build_claim_audit_rows_by_index(
    answer: str,
    package_items: Sequence[Mapping[str, Any]],
) -> list[dict[str, Any]]:
    evidence_by_index = {
        int(item["index"]): str(item.get("text", ""))
        for item in package_items
        if item and item.get("index") is not None
    }
    return _build_claim_audit_rows_from_evidence(answer, evidence_by_index)


def _build_claim_audit_rows_from_evidence(
    answer: str,
    evidence_by_index: Mapping[int, str],
) -> list[dict[str, Any]]:
    return [
        _audit_claim(claim, inherited_citations, evidence_by_index)
        for claim, inherited_citations in _iter_claim_units(answer)
    ]


def _audit_claim(
    claim: str, inherited_citations: tuple[int, ...], evidence_by_index: Mapping[int, str]
) -> dict[str, Any]:
    citations = extract_citations(claim) or inherited_citations
    cited_text = "\n".join(
        evidence_by_index[index] for index in citations if index in evidence_by_index
    )
    missing_numbers = _missing_numeric_support(_claim_numbers(claim), cited_text, citations)
    polarity_conflicts = _possible_polarity_conflicts(claim, citations, evidence_by_index)
    unavailable = [index for index in citations if index not in evidence_by_index]
    reasons = _claim_risk_reasons(citations, unavailable, missing_numbers)
    if polarity_conflicts:
        reasons.append("possible_polarity_conflict")
    return {
        "claim": claim,
        "citations": list(citations),
        "unavailable_citations": unavailable,
        "numbers": list(_claim_numbers(claim)),
        "missing_numbers": missing_numbers,
        "possible_polarity_conflicts": polarity_conflicts,
        "risk_reasons": reasons,
        "supported_by_cited_text": not reasons,
    }


def _missing_numeric_support(
    claim_numbers: Sequence[str], cited_text: str, citations: Sequence[int]
) -> list[str]:
    context_numbers = {
        _normalize_numeric_text(match.group(0))
        for match in _NUMBER_RE.finditer(cited_text)
    }
    def matches(claim: str, evidence: str) -> bool:
        # Compare complete extracted numeric tokens: substring matching would
        # incorrectly accept 5 mm from 15 mm or 1 mm from 11 mm. Preserve
        # operators, and never equate different explicitly stated units.
        if _numeric_core(claim) != _numeric_core(evidence):
            return False
        unit_pattern = r"(?:mm|cm|week|day|bpm|%)$"
        claim_unit = re.search(unit_pattern, claim)
        evidence_unit = re.search(unit_pattern, evidence)
        return not (claim_unit and evidence_unit and claim_unit.group() != evidence_unit.group())

    return [
        value for value in claim_numbers
        if citations and not any(matches(value, evidence) for evidence in context_numbers)
    ]


def _claim_risk_reasons(
    citations: Sequence[int], unavailable: Sequence[int], missing_numbers: Sequence[str]
) -> list[str]:
    reasons: list[str] = []
    if not citations:
        reasons.append("missing_citation")
    if unavailable:
        reasons.append("citation_out_of_range")
    if missing_numbers:
        reasons.append("numeric_or_boundary_support_gap")
    return reasons


def _summarize_claim_rows(claim_rows: Sequence[Mapping[str, Any]]) -> dict[str, int]:
    return {
        "n_claims": len(claim_rows),
        "n_claims_with_citations": sum(bool(row["citations"]) for row in claim_rows),
        "n_uncited_claims": sum("missing_citation" in row["risk_reasons"] for row in claim_rows),
        "n_out_of_range_citations": sum(bool(row["unavailable_citations"]) for row in claim_rows),
        "n_numeric_or_boundary_gaps": sum(
            "numeric_or_boundary_support_gap" in row["risk_reasons"]
            for row in claim_rows
        ),
        "n_possible_polarity_conflicts": sum(
            "possible_polarity_conflict" in row["risk_reasons"]
            for row in claim_rows
        ),
        "n_risky_claims": sum(bool(row["risk_reasons"]) for row in claim_rows),
    }

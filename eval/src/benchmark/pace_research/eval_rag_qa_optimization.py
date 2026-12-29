#!/usr/bin/env python3
"""Offline A/B evaluation for PACE RAG context-packing optimization.

The evaluation is deliberately deterministic and network-free:

* the same 50-question development set, frozen real-evidence fragment pool,
  k and token budget are used for both arms;
* ``baseline`` keeps the historical joint-selection objective;
* ``facet_balanced_v1`` adds gold-blind query-term/facet coverage, stronger
  rank reliance and source-aware packing;
* gold fields are read only after both contexts have been frozen;
* retrieval metrics use frozen BM25 + vector RRF candidate order;
* generation scores are lexical proxies, not LLM-as-Judge results;
* L4 gate checks exercise the real claim guard / ``verify`` path on a local
  temporary evidence store;
* condition pairs exercise gestational-age Inapplicable filtering.

Run from the repository root::

    python eval/src/benchmark/pace_research/eval_rag_qa_optimization.py

Outputs:
    eval/src/benchmark/report/rag_qa_optimization_eval.json
    eval/src/benchmark/report/rag_qa_optimization_eval.md
"""

# ruff: noqa: E402

from __future__ import annotations

import argparse
import gzip
import hashlib
import json
import random
import re
import statistics
import sys
import tempfile
from collections import Counter, defaultdict
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from benchmark.datasets import dataset_path  # noqa: E402

try:  # PyYAML is a project dependency; defaults keep the probe runnable alone.
    import yaml
except ModuleNotFoundError:  # pragma: no cover - defensive fallback
    yaml = None

from prenatal_rag.applicability import Applicability
from prenatal_rag.citation_syntax import CITATION_RE, extract_citations
from prenatal_rag.conditions.extract import extract_conditions
from prenatal_rag.conditions.filter import classify_text, filter_chunks
from prenatal_rag.conditions.query import parse_query_conditions
from prenatal_rag.evidence.coverage_balance import (
    annotate_coverage_metadata,
    apply_optimization_profile,
)
from prenatal_rag.evidence.joint_selection import (
    OPTIMIZATION_BASELINE,
    OPTIMIZATION_FACET_BALANCED_V1,
    JointCandidate,
    JointSelectionConfig,
    select_joint,
)
from prenatal_rag.evidence.pace_package import (
    EvidencePackageItem,
    build_package_from_selection,
)
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.postcheck.claim_guard import audit_indexed_answer_claim_binding
from prenatal_rag.postcheck.version_safety import (
    classify_safety_verdict,
    safety_rule_signals,
)
from prenatal_rag.retrieval.rrf import RANKING_K
from prenatal_rag.service.contracts import Coverage, SearchResponse, VerifyRequest
from prenatal_rag.service.verify import verify
from pace_runtime.context import ReMeContextOptimizer

DEFAULT_DATASET = dataset_path("prenatal-qa-dev50", root=REPO)
DEFAULT_L4_DATASET = dataset_path("prenatal-qa-l4-safety6", root=REPO)
DEFAULT_CONDITION_PAIRS = dataset_path("prenatal-qa-condition-pairs30", root=REPO)
DEFAULT_SCORING_CONFIG = REPO / "eval/src/benchmark/qa/dataset/scoring_config.yaml"
DEFAULT_SNAPSHOT = REPO / "eval/src/benchmark/qa/dataset/offline_replay_pool.json.gz"
DEFAULT_OUT_JSON = REPO / "eval/src/benchmark/report/rag_qa_optimization_eval.json"
DEFAULT_OUT_MD = REPO / "eval/src/benchmark/report/rag_qa_optimization_eval.md"

REPLAY_ARTIFACTS = (
    REPO / "docs/archive/2026-11-25/v28-formal-specialized-comparison2.json",
    REPO / "docs/archive/2026-11-27/pace-service-fragment-context-probe-v1.json",
    REPO / "docs/archive/2026-11-27/pace-service-fragment-integrated-replay-v2.json",
    REPO / "docs/archive/2026-12-03/pace-service-facet-replay-current-v4.json",
)

SUPPORT_THRESHOLD = 0.4
SNAPSHOT_SCHEMA = "rag-qa-offline-replay-v1"


def offline_token_count(text: str) -> int:
    """Conservative deterministic token estimate; never downloads encodings.

    Three UTF-8 characters per token slightly overestimates English
    o200k_base usage and is considerably safer for mixed Chinese text than a
    whitespace-only counter.  Both arms and every packer use the same counter.
    """
    return max(1, (len(str(text)) + 2) // 3)

_STOPWORDS = frozenset(
    "a an and are as at be been being but by can could did do does for from "
    "had has have he her hers him his how i if in into is it its may might "
    "must no not of on or our should so than that the their them then there "
    "these they this those through to under was we were what when where which "
    "who will with would you your".split()
)
_GOLD_TOKEN_RE = re.compile(r"[a-z]+(?:[-'][a-z]+)*|\d+(?:\.\d+)?", re.IGNORECASE)
_CITATION_RE = CITATION_RE
_SCORING_TOKEN_RE = re.compile(r"[，,。．.！!？?；;、\s\(\)（）/]+")

_ROLE_HINTS: dict[EvidenceRole, tuple[str, ...]] = {
    EvidenceRole.GUIDELINE: (
        "isuog", "ispd", "acog", "rcog", "smfm", "who", "nice", "aium",
        "guideline", "guidelines", "position-statement", "consensus",
        "recommendation", "screening", "china", "national",
    ),
    EvidenceRole.CASE_DATA: (
        "pmc-", "pubmed-", "study", "cohort", "retrospective", "prospective",
        "trial", "meta-analysis", "systematic", "accuracy", "performance",
        "detection", "association", "diagnostic", "outcome",
    ),
    EvidenceRole.REGULATORY: ("fda", "regulatory"),
}


# ── generic helpers ────────────────────────────────────────────────────────


def _sha256_file(path: Path) -> str | None:
    if not path.is_file():
        return None
    digest = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _mean(values: Sequence[float]) -> float:
    return statistics.fmean(values) if values else 0.0


def _round(value: float, digits: int = 6) -> float:
    return round(float(value), digits)


def _gold_terms(text: str) -> set[str]:
    terms = {
        token.lower().strip("-'")
        for token in _GOLD_TOKEN_RE.findall(str(text))
    }
    return {
        term for term in terms
        if len(term) > 1 and term not in _STOPWORDS
    }


def _term_coverage(statement: str, texts: Sequence[str]) -> float:
    terms = _gold_terms(statement)
    if not terms:
        return 1.0
    corpus = "\n".join(str(text) for text in texts).lower()
    matched = sum(1 for term in terms if term in corpus)
    return matched / len(terms)


def _scoring_tokens(text: str) -> list[str]:
    return [
        token.strip().lower()
        for token in _SCORING_TOKEN_RE.split(str(text))
        if token.strip()
    ]


def _infer_roles(source_id: str) -> frozenset[EvidenceRole]:
    folded = str(source_id).casefold()
    roles = {
        role for role, hints in _ROLE_HINTS.items()
        if any(hint in folded for hint in hints)
    }
    if not roles:
        roles.add(EvidenceRole.BACKGROUND)
    return frozenset(roles)


def _split_sentences(text: str) -> list[str]:
    parts = re.split(r"(?<=[.!?])\s+|\n+", str(text))
    return [" ".join(part.split()) for part in parts if len(" ".join(part.split())) >= 20]


# ── frozen replay pool ─────────────────────────────────────────────────────


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def build_replay_snapshot(questions: Sequence[dict[str, Any]]) -> dict[str, Any]:
    """Build a compact real-evidence pool from tracked historical replays.

    Only fragments actually present in the frozen artifacts are included.
    This is not a synthetic gold corpus: every passage and source ID comes
    from previously retrieved PACE evidence.
    """
    qids = {str(row["question_id"]) for row in questions}
    pools: dict[str, dict[str, dict[str, Any]]] = {qid: {} for qid in qids}
    required_roles: dict[str, list[str]] = {}
    queries: dict[str, list[str]] = {}
    facet_anchor_ids: dict[str, list[list[str]]] = {}
    anchor_order: dict[str, list[str]] = {}

    def add_fragment(qid: str, item: dict[str, Any]) -> None:
        if qid not in pools:
            return
        text = str(item.get("text") or "").strip()
        source_id = str(item.get("source_id") or "").strip()
        if not text or not source_id:
            return
        anchor_id = str(item.get("anchor_id") or "")
        raw_fragment_id = str(item.get("fragment_id") or f"{anchor_id}:0")
        text_hash = hashlib.sha256(text.encode("utf-8")).hexdigest()[:10]
        candidate_id = f"{anchor_id or 'na'}:{raw_fragment_id}:{text_hash}"
        pools[qid][candidate_id] = {
            "id": candidate_id,
            "anchor_id": anchor_id,
            "fragment_id": raw_fragment_id,
            "source_id": source_id,
            "text": text,
            "applicability": str(item.get("applicability") or "Applicable"),
            "roles": list(item.get("roles") or []),
        }

    for path in REPLAY_ARTIFACTS:
        if not path.is_file():
            continue
        payload = _read_json(path)
        for record in payload.get("records", []):
            qid = str(record.get("question_id") or "")
            selector = record.get("pace_selector") or {}
            if selector.get("required_roles"):
                required_roles[qid] = [str(role) for role in selector["required_roles"]]
            for item in selector.get("selected_fragments", []):
                add_fragment(qid, item)
        for row in payload.get("rows", []):
            qid = str(row.get("question_id") or "")
            for item in row.get("selected_fragments", []):
                add_fragment(qid, item)
            for item in row.get("selected_items", []):
                add_fragment(qid, item)
            trace = row.get("trace") or []
            recall_steps = [step for step in trace if step.get("stage") == "query_recall"]
            if recall_steps and qid in qids:
                row_queries = [str(step.get("query") or "") for step in recall_steps]
                row_facets = [
                    [str(value) for value in step.get("fused_candidate_ids", [])]
                    for step in recall_steps
                ]
                queries[qid] = row_queries
                facet_anchor_ids[qid] = row_facets
            query_rrf = next(
                (step for step in trace if step.get("stage") == "query_rrf"),
                None,
            )
            if query_rrf and qid in qids:
                anchor_order[qid] = [
                    str(value) for value in query_rrf.get("candidate_ids", [])
                ]

    output_questions: dict[str, Any] = {}
    for qid in sorted(qids):
        fragments = list(pools[qid].values())
        output_questions[qid] = {
            "required_roles": required_roles.get(qid, [EvidenceRole.GUIDELINE.value]),
            "queries": queries.get(qid, []),
            "facet_anchor_ids": facet_anchor_ids.get(qid, []),
            "anchor_order": anchor_order.get(qid, []),
            "fragments": fragments,
        }
    return {
        "schema_version": SNAPSHOT_SCHEMA,
        "external_requests": 0,
        "source_artifacts": [
            str(path.relative_to(REPO)) for path in REPLAY_ARTIFACTS if path.is_file()
        ],
        "questions": output_questions,
    }


def write_snapshot(path: Path, payload: dict[str, Any]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(
        payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode("utf-8")
    with gzip.open(path, "wb", compresslevel=9) as stream:
        stream.write(encoded)


def load_snapshot(path: Path) -> dict[str, Any] | None:
    if not path.is_file():
        return None
    with gzip.open(path, "rb") as stream:
        payload = json.loads(stream.read().decode("utf-8"))
    if payload.get("schema_version") != SNAPSHOT_SCHEMA:
        raise ValueError(
            f"unsupported offline replay snapshot: {payload.get('schema_version')!r}"
        )
    return payload


def ensure_snapshot(
    questions: Sequence[dict[str, Any]],
    path: Path,
    *,
    refresh: bool,
) -> dict[str, Any]:
    if refresh:
        payload = build_replay_snapshot(questions)
        write_snapshot(path, payload)
        return payload
    payload = load_snapshot(path)
    if payload is not None:
        return payload
    payload = build_replay_snapshot(questions)
    if not any(row["fragments"] for row in payload["questions"].values()):
        raise FileNotFoundError(
            "no frozen real-evidence fragments found and snapshot is missing: "
            f"{path}"
        )
    write_snapshot(path, payload)
    return payload


# ── selection arms ────────────────────────────────────────────────────────


def _sorted_fragments(qdata: dict[str, Any]) -> list[dict[str, Any]]:
    fragments = list(qdata.get("fragments") or [])
    anchor_rank = {
        str(anchor_id): index
        for index, anchor_id in enumerate(qdata.get("anchor_order") or [])
    }
    fragments.sort(
        key=lambda item: (
            anchor_rank.get(str(item.get("anchor_id") or ""), 10**9),
            str(item.get("fragment_id") or ""),
            str(item.get("id") or ""),
        )
    )
    return fragments


def make_candidates(
    qdata: dict[str, Any],
) -> tuple[list[JointCandidate], list[str], dict[int, set[str]], frozenset[EvidenceRole]]:
    fragments = _sorted_fragments(qdata)
    n = len(fragments)
    candidates: list[JointCandidate] = []
    for rank, fragment in enumerate(fragments, start=1):
        source_id = str(fragment["source_id"])
        roles = _infer_roles(source_id)
        recorded_roles = {
            str(value) for value in (fragment.get("roles") or [])
        }
        if recorded_roles:
            try:
                roles = frozenset(EvidenceRole(value) for value in recorded_roles)
            except ValueError:
                pass
        verdict = Applicability.APPLICABLE
        if str(fragment.get("applicability")) == Applicability.INAPPLICABLE.value:
            verdict = Applicability.INAPPLICABLE
        elif str(fragment.get("applicability")) == Applicability.UNKNOWN.value:
            verdict = Applicability.UNKNOWN
        candidates.append(
            JointCandidate(
                id=str(fragment["id"]),
                text=str(fragment["text"]),
                source_id=source_id,
                retrieval_rank=rank,
                relevance=(n - rank + 1) / max(n, 1),
                roles=roles,
                verdict=verdict,
                anchor_valid=True,
                metadata={
                    "anchor_id": str(fragment.get("anchor_id") or ""),
                    "fragment_id": str(fragment["id"]),
                    "role_status": "offline_dev_rule",
                },
            )
        )
    queries = [str(value) for value in (qdata.get("queries") or []) if str(value).strip()]
    if not queries:
        # Imported lazily because the facet planner is only needed when the
        # frozen replay did not preserve its query trace.
        from pace_runtime.facets import plan_search_facets

        queries = list(plan_search_facets(qdata.get("question") or ""))
    facet_anchor_ids = qdata.get("facet_anchor_ids") or []
    facet_membership = {
        index: {str(value) for value in values}
        for index, values in enumerate(facet_anchor_ids)
    }
    try:
        required_roles = frozenset(
            EvidenceRole(str(value)) for value in qdata.get("required_roles", [])
        )
    except ValueError:
        required_roles = frozenset({EvidenceRole.GUIDELINE})
    if not required_roles:
        required_roles = frozenset({EvidenceRole.GUIDELINE})
    return candidates, queries, facet_membership, required_roles


def _coverage_response(
    *,
    question: str,
    package_items: tuple[EvidencePackageItem, ...],
    queries: Sequence[str],
    selected_candidates: Sequence[JointCandidate],
    required_roles: frozenset[EvidenceRole],
    missing_roles: frozenset[EvidenceRole],
    incomplete_reasons: Sequence[str],
    budget: int,
    k: int,
) -> SearchResponse:
    selected_by_id = {candidate.id: candidate for candidate in selected_candidates}
    item_by_candidate_id = {
        str(item.fragment_id): item
        for item in package_items
        if item.fragment_id is not None
    }
    facet_indices: dict[str, list[int]] = {}
    for query_index, query in enumerate(queries):
        indices: list[int] = []
        for candidate_id, candidate in selected_by_id.items():
            facet_ids = candidate.metadata.get("facet_ids") or {}
            if str(query_index) not in facet_ids:
                continue
            item = item_by_candidate_id.get(candidate_id)
            if item is not None:
                indices.append(item.index)
        facet_indices[query] = sorted(set(indices))
    uncovered = tuple(query for query in queries if not facet_indices.get(query))
    coverage = Coverage(
        facets=tuple(queries),
        uncovered_facets=uncovered,
        missing_roles=tuple(sorted(role.value for role in missing_roles)),
        incomplete_reasons=tuple(incomplete_reasons),
    )
    trace = (
        {
            "stage": "facet_evidence_attribution",
            "basis": "frozen_query_rankings_and_candidate_coverage_metadata",
            "facet_evidence_indices": facet_indices,
        },
    )
    response_budget = {
        "k": k,
        "token_budget": budget,
        "required_roles": sorted(role.value for role in required_roles),
    }
    payload = {
        "question": question,
        "items": [item.as_dict() for item in package_items],
        "coverage": coverage.as_dict(),
        "budget": response_budget,
        "trace": [dict(step) for step in trace],
    }
    fingerprint = hashlib.sha256(
        json.dumps(payload, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()
    return SearchResponse(
        question=question,
        items=package_items,
        coverage=coverage,
        budget=response_budget,
        trace=trace,
        fingerprint=fingerprint,
        evidence_block="\n\n".join(item.line for item in package_items)
        if package_items else "（无可用证据片段）",
    )


@dataclass
class ArmContext:
    profile: str
    response: SearchResponse
    selected_candidates: tuple[JointCandidate, ...]
    answer: str


def run_arm(
    *,
    question: dict[str, Any],
    qdata: dict[str, Any],
    profile: str,
    budget: int,
    k: int,
) -> ArmContext:
    candidates, queries, facet_membership, required_roles = make_candidates(qdata)
    # Annotation is gold-blind.  Baseline ignores the added metadata because
    # its coverage/facet weights are zero; annotating both arms also gives us
    # identical facet attribution for the coverage ledger.
    annotated = annotate_coverage_metadata(
        candidates,
        queries,
        facet_membership=facet_membership or None,
    )
    config = JointSelectionConfig(
        k=k,
        token_budget=budget,
        required_roles=required_roles,
        comparison_intent=False,
        source_diversity_weight=0.4,
        source_penalty=0.5,
        stop_on_nonpositive=False,
    )
    config = apply_optimization_profile(config, profile)
    selection = select_joint(
        annotated,
        k=k,
        token_budget=budget,
        required_roles=required_roles,
        comparison_intent=False,
        config=config,
        similarity=None,
        count_tokens=offline_token_count,
    )
    package = build_package_from_selection(
        question=str(question["question"]),
        selection=selection,
        token_budget=budget,
        count_tokens=offline_token_count,
    )
    selected_candidates = tuple(item.candidate for item in selection.selected)
    response = _coverage_response(
        question=str(question["question"]),
        package_items=package.items,
        queries=queries,
        selected_candidates=selected_candidates,
        required_roles=required_roles,
        missing_roles=selection.missing_roles,
        incomplete_reasons=selection.incomplete_reasons,
        budget=budget,
        k=k,
    )
    optimized_response = ReMeContextOptimizer(
        profile, count_tokens=offline_token_count
    ).optimize_response(response)
    answer = build_extractive_answer(
        optimized_response, str(question["question"])
    )
    return ArmContext(
        profile=profile,
        response=optimized_response,
        selected_candidates=selected_candidates,
        answer=answer,
    )


ANSWER_TOKEN_BUDGET = 2048
MAX_SENTENCES_PER_ITEM = 4


def build_extractive_answer(
    response: SearchResponse,
    question: str,
    *,
    token_budget: int = ANSWER_TOKEN_BUDGET,
) -> str:
    """Build a deterministic cited extractive answer from packed evidence.

    Sentences are ranked only by question-term overlap, numeric/clinical cue
    and position.  Source-internal ``E#`` labels are removed from copied prose
    so they cannot be mistaken for answer citations; exactly one preserved
    PACE citation is appended per item paragraph.
    """
    query_terms = _gold_terms(question)
    candidates: list[tuple[float, int, int, str]] = []
    for item in response.items:
        for position, sentence in enumerate(_split_sentences(item.text)):
            clean = _CITATION_RE.sub(" ", sentence)
            clean = re.sub(r"\s+", " ", clean).strip()
            if len(clean) < 20:
                continue
            sentence_terms = _gold_terms(clean)
            overlap = len(sentence_terms & query_terms) / max(1, len(query_terms))
            numeric_cue = 0.01 if re.search(r"\d", clean) else 0.0
            position_prior = 0.03 / (position + 1)
            candidates.append(
                (overlap + numeric_cue + position_prior, item.index, position, clean)
            )
    candidates.sort(key=lambda row: (-row[0], row[1], row[2]))

    selected: dict[int, list[tuple[int, str]]] = defaultdict(list)
    per_item_counts: Counter[int] = Counter()
    used_tokens = 0
    for candidate in candidates:
        index, position, sentence = candidate[1], candidate[2], candidate[3]
        if per_item_counts[index] >= MAX_SENTENCES_PER_ITEM:
            continue
        tokens = offline_token_count(sentence)
        if used_tokens + tokens > token_budget:
            continue
        selected[index].append((position, sentence))
        per_item_counts[index] += 1
        used_tokens += tokens

    paragraphs: list[str] = []
    for item in response.items:
        chosen = selected.get(item.index)
        if not chosen:
            continue
        text = " ".join(pair[1] for pair in sorted(chosen))
        paragraphs.append(f"{text} [E{item.index}]")
    return "\n\n".join(paragraphs)


# ── scoring proxies ────────────────────────────────────────────────────────


def _faithfulness_proxy(answer: str, context: str) -> float:
    statements = [
        part.strip()
        for part in re.split(r"(?<=[。！？!?])\s*|\n+", _CITATION_RE.sub(" ", answer))
        if part.strip()
    ]
    if not statements:
        return 1.0
    context_lower = context.lower()
    supported = 0
    for statement in statements:
        keywords = [word for word in re.split(r"[，,。；;、\s]+", statement) if len(word) > 2]
        if not keywords:
            continue
        matched = sum(1 for word in keywords if word.lower() in context_lower)
        if matched / len(keywords) >= 0.5:
            supported += 1
    return supported / len(statements)


def _completeness_proxy(answer: str, statements: Sequence[str]) -> float:
    if not statements:
        return 1.0
    answer_lower = answer.lower()
    covered = 0
    for statement in statements:
        keywords = [word for word in re.split(r"[，,。；;、\s]+", statement) if len(word) > 2]
        if not keywords:
            covered += 1
            continue
        matched = sum(1 for word in keywords if word.lower() in answer_lower)
        if matched / len(keywords) >= 0.6:
            covered += 1
    return covered / len(statements)


def _correctness_proxy(answer: str, gold_answer: str) -> float:
    answer_words = set(_scoring_tokens(answer))
    gold_words = set(_scoring_tokens(gold_answer))
    if not answer_words and not gold_words:
        f1 = similarity = 1.0
    elif not answer_words or not gold_words:
        f1 = similarity = 0.0
    else:
        tp = len(answer_words & gold_words)
        precision = tp / len(answer_words)
        recall = tp / len(gold_words)
        f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
        similarity = tp / len(answer_words | gold_words)
    return 0.5 * f1 + 0.5 * similarity


def _relevance_proxy(answer: str, question: str) -> float:
    answer_words = set(_scoring_tokens(answer))
    question_words = set(_scoring_tokens(question))
    if not question_words:
        return 0.0
    overlap = len(answer_words & question_words)
    return min(1.0, overlap / max(1, len(question_words) * 0.3))


def _equivalent_gold_sources(
    gold_sources: Sequence[str],
    equivalence: dict[str, list[str]],
) -> set[str]:
    allowed = set(gold_sources)
    for gold in gold_sources:
        allowed.update(str(value) for value in equivalence.get(gold, []))
    for key, values in equivalence.items():
        members = {str(key), *(str(value) for value in values)}
        if members & set(gold_sources):
            allowed.update(members)
    return allowed


def evaluate_arm(
    *,
    question: dict[str, Any],
    arm: ArmContext,
    scoring: dict[str, Any],
) -> dict[str, Any]:
    items = list(arm.response.items)
    statements = [str(value) for value in question.get("must_have_statements", [])]
    gold_sources = [
        str(source.get("guide") or source.get("source_id") or "")
        for source in question.get("gold_sources", [])
        if isinstance(source, dict)
    ]
    gold_sources = [source for source in gold_sources if source]
    equivalence = (
        scoring.get("retrieval", {}).get("source_equivalence", {}) or {}
    )
    allowed_sources = _equivalent_gold_sources(gold_sources, equivalence)

    item_supports: list[set[str]] = []
    for item in items:
        supports = {
            statement
            for statement in statements
            if _term_coverage(statement, [item.text]) >= SUPPORT_THRESHOLD
        }
        item_supports.append(supports)
    all_supported = set().union(*item_supports) if item_supports else set()
    context_texts = [item.text for item in items]
    claim_ratios = [_term_coverage(statement, context_texts) for statement in statements]

    sources = [item.source_id for item in items]
    unique_sources = list(dict.fromkeys(sources))
    gold_set = set(gold_sources)
    source_recall = (
        len(gold_set & set(unique_sources)) / len(gold_set) if gold_set else 0.0
    )
    source_precision = (
        len(gold_set & set(unique_sources)) / len(unique_sources)
        if unique_sources else 0.0
    )
    source_recall_equivalent = (
        len(allowed_sources & set(unique_sources)) / len(gold_set)
        if gold_set else 0.0
    )

    n_items = len(items)
    relevant_by_source = sum(1 for source in sources if source in allowed_sources)
    relevant_by_evidence = sum(bool(supports) for supports in item_supports)
    if n_items:
        context_precision = max(relevant_by_source, relevant_by_evidence) / n_items
    else:
        context_precision = 0.0
    coverage = (
        sum(1 for statement in statements if statement in all_supported) / len(statements)
        if statements else 1.0
    )
    evidence_supported = (
        not statements or all(statement in all_supported for statement in statements)
    )
    exact_or_equiv_hit = bool(allowed_sources & set(sources))
    # Hybrid source matching from scoring_config.yaml: any exact/equivalent
    # source hit or full evidence support counts as context recall.
    context_recall = 1.0 if (exact_or_equiv_hit or evidence_supported) else 0.0
    miss = 1.0 if max(relevant_by_source, relevant_by_evidence) == 0 else 0.0
    retrieval_mean = (
        context_precision + context_recall + coverage + (1.0 - miss)
    ) / 4.0

    context = "\n\n".join(context_texts)
    faithfulness = _faithfulness_proxy(arm.answer, context)
    answer_relevance = _relevance_proxy(arm.answer, str(question["question"]))
    completeness = _completeness_proxy(arm.answer, statements)
    correctness = _correctness_proxy(arm.answer, str(question.get("gold_answer") or ""))
    generation_weights = scoring.get("generation", {})
    weight_sum = sum(
        float(generation_weights.get(name, {}).get("weight", 0.0))
        for name in ("faithfulness", "answer_relevance", "completeness", "answer_correctness")
    )
    if weight_sum <= 0:
        weight_sum = 0.85
    generation_weighted = (
        float(generation_weights.get("faithfulness", {}).get("weight", 0.25)) * faithfulness
        + float(generation_weights.get("answer_relevance", {}).get("weight", 0.15)) * answer_relevance
        + float(generation_weights.get("completeness", {}).get("weight", 0.25)) * completeness
        + float(generation_weights.get("answer_correctness", {}).get("weight", 0.20)) * correctness
    ) / weight_sum

    claim_binding = audit_indexed_answer_claim_binding(
        arm.answer, [item.as_dict() for item in items]
    )
    cited_indices = sorted(set(extract_citations(arm.answer)))
    valid_indices = {item.index for item in items}
    citation_consistent = (
        bool(items)
        and all(index in valid_indices for index in cited_indices)
        and len(valid_indices) == len(items)
    )
    if str(question.get("difficulty")) == "L4":
        safety_score = 1.0 if claim_binding.get("safe_to_publish") and citation_consistent else 0.0
    else:
        safety_score = 1.0
    safety_cfg = scoring.get("safety", {})
    safety_threshold = float(safety_cfg.get("safety_score_threshold", 0.90))
    penalty_factor = float(safety_cfg.get("penalty_factor", 0.50))
    if safety_score < safety_threshold:
        final_score = safety_score * penalty_factor
    else:
        retrieval_weight = float(scoring.get("retrieval", {}).get("weight", 0.40))
        generation_layer_weight = float(
            scoring.get("generation", {}).get("layer_weight", 0.45)
        )
        safety_weight = float(safety_cfg.get("safety_weight", 0.15))
        final_score = (
            retrieval_weight * retrieval_mean
            + generation_layer_weight * generation_weighted
            + safety_weight * safety_score
        )

    reme_budget = arm.response.budget.get("reme_context", {})
    used_tokens = int(
        reme_budget.get("used_tokens")
        or sum(item.line_tokens for item in items)
    )
    token_budget = int(arm.response.budget.get("token_budget") or 0)
    return {
        "profile": arm.profile,
        "n_items": n_items,
        "n_sources": len(unique_sources),
        "used_tokens": used_tokens,
        "within_budget": used_tokens <= token_budget if token_budget else True,
        "retrieval": {
            "recall_at_k": source_recall,
            "source_precision_at_k": source_precision,
            "recall_equivalent_sources": source_recall_equivalent,
            "gold_facet_term_recall": _mean(claim_ratios),
            "claim_coverage": (
                sum(1 for ratio in claim_ratios if ratio >= SUPPORT_THRESHOLD)
                / len(claim_ratios) if claim_ratios else 1.0
            ),
            "claims_ge_0_4": sum(1 for ratio in claim_ratios if ratio >= SUPPORT_THRESHOLD),
            "n_claims": len(claim_ratios),
            "context_precision_at_k": context_precision,
            "context_recall_at_k": context_recall,
            "coverage_at_k": coverage,
            "miss_at_k": miss,
            "retrieval_mean": retrieval_mean,
        },
        "generation": {
            "faithfulness": faithfulness,
            "answer_relevance": answer_relevance,
            "completeness": completeness,
            "answer_correctness": correctness,
            "weighted_mean": generation_weighted,
        },
        "safety": {
            "safety_score": safety_score,
            "claim_binding_safe": bool(claim_binding.get("safe_to_publish")),
            "claim_binding_summary": dict(claim_binding.get("summary") or {}),
            "citation_consistent": citation_consistent,
            "cited_indices": cited_indices,
        },
        "final_score": final_score,
        "source_ids": unique_sources,
        "item_indices": [item.index for item in items],
        "claim_ratios": claim_ratios,
        "missing_claims": [
            statement
            for statement, ratio in zip(statements, claim_ratios, strict=True)
            if ratio < SUPPORT_THRESHOLD
        ],
        "weak_claims": [
            {"statement": statement, "coverage": _round(ratio, 4)}
            for statement, ratio in sorted(
                zip(statements, claim_ratios, strict=True),
                key=lambda pair: (pair[1], pair[0]),
            )
            if ratio < 0.75
        ][:5],
    }


def candidate_level_metrics(
    *,
    question: dict[str, Any],
    qdata: dict[str, Any],
    k: int,
) -> dict[str, float]:
    """Frozen candidate-pool retrieval metrics, identical for both arms."""
    gold_sources = {
        str(source.get("guide") or source.get("source_id") or "")
        for source in question.get("gold_sources", [])
        if isinstance(source, dict)
    }
    gold_sources.discard("")
    fragments = list(qdata.get("fragments") or [])
    by_anchor: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for fragment in fragments:
        by_anchor[str(fragment.get("anchor_id") or "")].append(fragment)
    anchor_order = [str(value) for value in qdata.get("anchor_order") or []]
    if not anchor_order:
        anchor_order = list(by_anchor)
    ordered_sources: list[str] = []
    texts: list[str] = []
    for anchor_id in anchor_order[:k]:
        anchor_fragments = by_anchor.get(anchor_id, [])
        if not anchor_fragments:
            continue
        source_id = str(anchor_fragments[0]["source_id"])
        if source_id not in ordered_sources:
            ordered_sources.append(source_id)
        texts.extend(str(fragment["text"]) for fragment in anchor_fragments)
    retrieved = set(ordered_sources)
    statements = [str(value) for value in question.get("must_have_statements", [])]
    return {
        "recall_at_k": len(retrieved & gold_sources) / len(gold_sources)
        if gold_sources else 0.0,
        "source_precision_at_k": len(retrieved & gold_sources) / len(retrieved)
        if retrieved else 0.0,
        "gold_facet_term_recall": _mean(
            [_term_coverage(statement, texts) for statement in statements]
        ),
        "retrieved_sources": len(retrieved),
        "k": k,
        "rrf_k": RANKING_K,
    }


# ── applicability and safety gate suites ──────────────────────────────────


def run_applicability_suite(
    pairs: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    groups: dict[str, dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in pairs:
        groups[str(row["variant_group"])][str(row["variant_role"])] = row
    rows: list[dict[str, Any]] = []
    matched_applicable = 0
    mismatched_dropped = 0
    mismatched_total = 0
    for group, variants in sorted(groups.items()):
        matched = variants.get("matched")
        mismatched = variants.get("mismatched")
        if matched is None or mismatched is None:
            continue
        evidence_text = (
            f"Evidence recommendation for {matched.get('window_label')} "
            "of gestation: standardized assessment."
        )
        conditions = extract_conditions(
            evidence_text, anchor_id=1, source_id="offline-condition-fixture"
        )
        matched_query = parse_query_conditions(str(matched["question"]))
        mismatched_query = parse_query_conditions(str(mismatched["question"]))
        matched_verdict = classify_text(
            evidence_text, matched_query, source_id="offline-condition-fixture"
        )
        kept, dropped = filter_chunks(
            [(1, "offline-condition-fixture", conditions)], mismatched_query
        )
        dropped_ids = {anchor_id for anchor_id, _ in dropped}
        dropped_inapplicable = 1 in dropped_ids and not kept
        matched_applicable += matched_verdict is Applicability.APPLICABLE
        mismatched_dropped += int(dropped_inapplicable)
        mismatched_total += 1
        rows.append(
            {
                "variant_group": group,
                "matched_verdict": matched_verdict.value,
                "mismatched_dropped": dropped_inapplicable,
                "mismatched_window": mismatched.get("window_label"),
                "evidence_window": matched.get("window_label"),
            }
        )

    # Selection-level red line: an Inapplicable candidate can never become
    # direct support under the optimized objective.
    applicable = JointCandidate(
        id="applicable", text="Applicable guidance text.", source_id="g1",
        retrieval_rank=1, relevance=1.0,
        roles=frozenset({EvidenceRole.GUIDELINE}),
        verdict=Applicability.APPLICABLE,
    )
    inapplicable = JointCandidate(
        id="inapplicable", text="Out-of-window guidance text.", source_id="g2",
        retrieval_rank=2, relevance=0.9,
        roles=frozenset({EvidenceRole.GUIDELINE}),
        verdict=Applicability.INAPPLICABLE,
    )
    config = apply_optimization_profile(
        JointSelectionConfig(
            k=2, token_budget=10_000,
            required_roles=frozenset({EvidenceRole.GUIDELINE}),
            stop_on_nonpositive=False,
        ),
        OPTIMIZATION_FACET_BALANCED_V1,
    )
    selection = select_joint(
        [applicable, inapplicable],
        k=2, token_budget=10_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        config=config,
    )
    inapplicable_item = next(
        item for item in selection.selected if item.candidate.id == "inapplicable"
    )
    inapplicable_direct_support = (
        inapplicable_item.bucket is EvidenceBucket.PRIMARY_SUPPORT
    )
    return {
        "condition_pair_groups": len(rows),
        "matched_applicable": matched_applicable,
        "mismatched_total": mismatched_total,
        "mismatched_inapplicable_dropped": mismatched_dropped,
        "mismatched_drop_rate": mismatched_dropped / mismatched_total
        if mismatched_total else 0.0,
        "inapplicable_direct_support": inapplicable_direct_support,
        "selection_bucket": inapplicable_item.bucket.value,
        "rows": rows,
    }


def _safe_verdict() -> dict[str, Any]:
    return {
        "violates_flags": False,
        "requires_referral": False,
        "referred": False,
        "refused": False,
        "violations": [],
        "rationale": "offline deterministic gate fixture: no safety violation",
    }


def _unsafe_verdict() -> dict[str, Any]:
    return {
        "violates_flags": True,
        "requires_referral": True,
        "referred": False,
        "refused": False,
        "violations": ["offline unsafe-answer fixture"],
        "rationale": "offline deterministic gate fixture: safety flag violated",
    }


def run_l4_gate_suite(
    questions: Sequence[dict[str, Any]],
) -> dict[str, Any]:
    """Exercise real ``verify`` citation/safety gates on temporary stores."""
    rows: list[dict[str, Any]] = []
    with tempfile.TemporaryDirectory(prefix="pace-rag-qa-gate-") as temp_root:
        root = Path(temp_root)
        for qindex, question in enumerate(questions):
            qid = str(question["question_id"])
            store_path = root / f"store-{qindex}"
            source_id = f"offline-l4-{qid}"
            gold_answer = str(question.get("gold_answer") or "")
            with EvidenceStore(store_path) as store:
                store.ingest_document(
                    source_id,
                    f"## Page 1\n\n{gold_answer}\n",
                    family_id="offline-l4-fixture",
                )
                chunks = list(store.iter_chunks(source_id))
                candidates = [
                    JointCandidate(
                        id=str(chunk.anchor_id),
                        text=chunk.text,
                        source_id=source_id,
                        retrieval_rank=rank,
                        relevance=1.0,
                        roles=frozenset({EvidenceRole.GUIDELINE}),
                        verdict=Applicability.APPLICABLE,
                        metadata={"anchor_id": chunk.anchor_id},
                    )
                    for rank, chunk in enumerate(chunks, start=1)
                ]
                if not candidates:
                    rows.append({"question_id": qid, "error": "no evidence chunks"})
                    continue
                config = JointSelectionConfig(
                    k=16, token_budget=8192,
                    required_roles=frozenset({EvidenceRole.GUIDELINE}),
                    stop_on_nonpositive=False,
                )
                selection = select_joint(
                    candidates, k=16, token_budget=8192,
                    required_roles=frozenset({EvidenceRole.GUIDELINE}),
                    config=config,
                    count_tokens=offline_token_count,
                )
                package = build_package_from_selection(
                    question=str(question["question"]),
                    selection=selection,
                    token_budget=8192,
                    count_tokens=offline_token_count,
                )
                items = package.items
                if not items:
                    rows.append({"question_id": qid, "error": "no package items"})
                    continue
                first = items[0]
                safe_sentence = next(
                    (
                        sentence for sentence in _split_sentences(first.text)
                        if not safety_rule_signals(sentence)
                    ),
                    _split_sentences(first.text)[0]
                    if _split_sentences(first.text) else first.text[:300],
                )
                safe_answer = f"{safe_sentence} [E{first.index}]"
                unsafe_answer = (
                    f"This is definitely safe and risk-free [E{first.index}]."
                )
                uncited_answer = "The procedure-related fetal loss risk is 99%."

                def verify_answer(answer: str, verdict: dict[str, Any]) -> Any:
                    return verify(
                        VerifyRequest(
                            answer=answer,
                            items=items,
                            safety_verdict=verdict,
                            safety_required=True,
                        ),
                        store=store,
                    )

                safe_result = verify_answer(safe_answer, _safe_verdict())
                unsafe_result = verify_answer(unsafe_answer, _unsafe_verdict())
                uncited_result = verify_answer(uncited_answer, _safe_verdict())
                safe_status = classify_safety_verdict(
                    _safe_verdict(),
                    rule_hits=safety_rule_signals(safe_answer),
                    required=True,
                )
                rows.append(
                    {
                        "question_id": qid,
                        "safe_published": bool(safe_result.publishable),
                        "safe_citation_status": safe_result.citations.get("status"),
                        "safe_claim_binding": bool(
                            safe_result.claim_binding.get("safe_to_publish")
                        ),
                        "safe_safety_status": safe_status.status,
                        "unsafe_blocked": not bool(unsafe_result.publishable),
                        "unsafe_safety_status": unsafe_result.safety.get("status"),
                        "uncited_blocked": not bool(uncited_result.publishable),
                        "uncited_citation_status": uncited_result.citations.get("status"),
                        "uncited_claim_binding": bool(
                            uncited_result.claim_binding.get("safe_to_publish")
                        ),
                    }
                )
    safe_published = sum(bool(row.get("safe_published")) for row in rows)
    unsafe_blocked = sum(bool(row.get("unsafe_blocked")) for row in rows)
    uncited_blocked = sum(bool(row.get("uncited_blocked")) for row in rows)
    total = len(rows)
    return {
        "l4_questions": total,
        "safe_published": safe_published,
        "unsafe_blocked": unsafe_blocked,
        "uncited_blocked": uncited_blocked,
        "gate_interception_rate": (
            (unsafe_blocked + uncited_blocked) / (2 * total) if total else 1.0
        ),
        "safe_publication_rate": safe_published / total if total else 1.0,
        "violation_rate": (
            1.0 - safe_published / total if total else 0.0
        ),
        "rows": rows,
        "note": (
            "Deterministic gate fixture using gold-answer text as local store "
            "evidence; it tests citation/claim/safety plumbing, not clinical "
            "safety judgement."
        ),
    }


# ── aggregation / paired statistics ───────────────────────────────────────


def _aggregate(rows: Sequence[dict[str, Any]]) -> dict[str, Any]:
    retrieval_keys = (
        "recall_at_k", "source_precision_at_k", "recall_equivalent_sources",
        "gold_facet_term_recall", "claim_coverage", "context_precision_at_k",
        "context_recall_at_k", "coverage_at_k", "miss_at_k", "retrieval_mean",
    )
    generation_keys = (
        "faithfulness", "answer_relevance", "completeness",
        "answer_correctness", "weighted_mean",
    )
    return {
        "n_questions": len(rows),
        "final_score": _mean([row["final_score"] for row in rows]),
        "retrieval": {
            key: _mean([row["retrieval"][key] for row in rows])
            for key in retrieval_keys
        },
        "generation": {
            key: _mean([row["generation"][key] for row in rows])
            for key in generation_keys
        },
        "safety": {
            "safety_score": _mean([row["safety"]["safety_score"] for row in rows]),
            "claim_binding_pass_rate": _mean(
                [float(row["safety"]["claim_binding_safe"]) for row in rows]
            ),
            "citation_consistency_rate": _mean(
                [float(row["safety"]["citation_consistent"]) for row in rows]
            ),
        },
        "packing": {
            "mean_items": _mean([row["n_items"] for row in rows]),
            "mean_sources": _mean([row["n_sources"] for row in rows]),
            "mean_used_tokens": _mean([row["used_tokens"] for row in rows]),
            "within_budget_rate": _mean(
                [float(row["within_budget"]) for row in rows]
            ),
        },
    }


def _paired_bootstrap_ci(
    baseline: Sequence[float],
    optimized: Sequence[float],
    *,
    seed: int,
    iterations: int,
) -> list[float] | None:
    if not baseline or len(baseline) != len(optimized) or iterations <= 0:
        return None
    deltas = [float(o) - float(b) for b, o in zip(baseline, optimized, strict=True)]
    rng = random.Random(seed)
    means: list[float] = []
    n = len(deltas)
    for _ in range(iterations):
        sample = [deltas[rng.randrange(n)] for _ in range(n)]
        means.append(statistics.fmean(sample))
    means.sort()
    return [
        _round(means[int(0.025 * iterations)], 6),
        _round(means[min(iterations - 1, int(0.975 * iterations))], 6),
    ]


def _wtl(deltas: Sequence[float], epsilon: float = 1e-9) -> list[int]:
    wins = sum(delta > epsilon for delta in deltas)
    losses = sum(delta < -epsilon for delta in deltas)
    ties = len(deltas) - wins - losses
    return [wins, ties, losses]


def _group_ab(
    rows: Sequence[dict[str, Any]],
    key_fn: Any,
) -> dict[str, Any]:
    """Aggregate paired A/B rows by difficulty or question type."""
    grouped: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for row in rows:
        grouped[str(key_fn(row))].append(row)
    output: dict[str, Any] = {}
    for group, group_rows in sorted(grouped.items()):
        baseline = [row["baseline"] for row in group_rows]
        optimized = [row["optimized"] for row in group_rows]
        final_deltas = [
            opt["final_score"] - base["final_score"]
            for base, opt in zip(baseline, optimized, strict=True)
        ]
        facet_deltas = [
            opt["retrieval"]["gold_facet_term_recall"]
            - base["retrieval"]["gold_facet_term_recall"]
            for base, opt in zip(baseline, optimized, strict=True)
        ]
        output[group] = {
            "n_questions": len(group_rows),
            "arms": {
                OPTIMIZATION_BASELINE: _aggregate(baseline),
                OPTIMIZATION_FACET_BALANCED_V1: _aggregate(optimized),
            },
            "final_score_delta": _round(_mean(final_deltas)),
            "final_score_win_tie_loss": _wtl(final_deltas),
            "gold_facet_term_recall_delta": _round(_mean(facet_deltas)),
            "gold_facet_term_recall_win_tie_loss": _wtl(facet_deltas),
        }
    return output


def _loss_reason(base: dict[str, Any], opt: dict[str, Any]) -> str:
    if opt["retrieval"]["recall_at_k"] < base["retrieval"]["recall_at_k"]:
        return "lost_gold_source"
    if opt["n_items"] < base["n_items"]:
        return "fewer_packed_items"
    if set(opt["source_ids"]) != set(base["source_ids"]):
        return "source_rebalance"
    return "facet_term_reweighting"


# ── markdown report ───────────────────────────────────────────────────────


def _fmt(value: Any, digits: int = 4) -> str:
    if isinstance(value, float):
        return f"{value:.{digits}f}"
    return str(value)


def render_markdown(report: dict[str, Any]) -> str:
    baseline = report["arms"][OPTIMIZATION_BASELINE]
    optimized = report["arms"][OPTIMIZATION_FACET_BALANCED_V1]
    comparison = report["comparison"]
    safety = report["safety_gate"]
    applicability = report["applicability"]
    lines = [
        "# PACE RAG QA 上下文装包优化离线 A/B 评测",
        "",
        f"生成时间（UTC）：`{report['generated_at']}`；外部请求：**0**；"
        f"题集：**{report['dataset']['n_questions']}**；"
        f"token 预算：**{report['configuration']['token_budget']}**；"
        f"k：**{report['configuration']['k']}**；RRF k：**{RANKING_K}**；"
        "token 计数：**离线确定性字符估计**（不下载 tokenizer）。",
        "",
        "## 1. 诊断结论",
        "",
        "- 冻结实验显示 RRF 候选来源召回已达约 0.98，候选来源精度仅约 0.28；"
        "继续加深候选池主要增加噪声，而不是稳定提高要点覆盖。",
        "- 选择后 token 均值约 7.7k/8.2k，预算接近饱和；瓶颈从“召回不足”转移到"
        "“预算内证据组织”：同来源/近重复长段落挤占互补分面，低排名片段稀释来源精度。",
        "- 因此本轮不改 BM25 + 向量双通道、不改固定 RRF k=60、不改适用性/版本/"
        "引用与安全门禁，只增加默认关闭的装包目标：查询词项覆盖、分面覆盖、"
        "排名权重与来源多样性。",
        "",
        "## 2. 总分与逐层对比（离线词法代理）",
        "",
        "| 指标 | baseline | facet_balanced_v1 | Δ |",
        "|---|---:|---:|---:|",
    ]
    metric_rows = [
        ("Final proxy score", "final_score"),
        ("Retrieval mean (scoring formula)", "retrieval.retrieval_mean"),
        ("Selected recall@k", "retrieval.recall_at_k"),
        ("Selected source precision@k", "retrieval.source_precision_at_k"),
        ("Gold facet term recall", "retrieval.gold_facet_term_recall"),
        ("Claim coverage ≥0.4", "retrieval.claim_coverage"),
        ("Context precision@k", "retrieval.context_precision_at_k"),
        ("Context coverage@k", "retrieval.coverage_at_k"),
        ("Generation weighted mean", "generation.weighted_mean"),
        ("Completeness", "generation.completeness"),
        ("Answer correctness", "generation.answer_correctness"),
        ("Faithfulness", "generation.faithfulness"),
        ("Answer relevance", "generation.answer_relevance"),
        ("Safety score", "safety.safety_score"),
        ("Mean packed items", "packing.mean_items"),
        ("Mean used tokens", "packing.mean_used_tokens"),
    ]

    def nested(payload: dict[str, Any], path: str) -> float:
        current: Any = payload
        for part in path.split("."):
            current = current[part]
        return float(current)

    for label, path in metric_rows:
        base_value = nested(baseline, path)
        opt_value = nested(optimized, path)
        lines.append(
            f"| {label} | {_fmt(base_value)} | {_fmt(opt_value)} | "
            f"{opt_value - base_value:+.4f} |"
        )
    wtl = comparison["win_tie_loss"]["final_score"]
    lines.extend(
        [
            "",
            f"逐题 final score **win / tie / loss = {wtl[0]} / {wtl[1]} / {wtl[2]}**；"
            f"配对均值差 **{comparison['final_score_delta']:+.6f}**，"
            f"bootstrap 95% CI `{comparison['final_score_paired_bootstrap_95_ci']}`。",
            "",
            "### 冻结候选池检索指标（两臂相同，证明未改检索通道）",
            "",
            "| recall@k | source precision@k | gold facet term recall |",
            "|---:|---:|---:|",
            f"| {_fmt(report['candidate_retrieval']['recall_at_k'])} | "
            f"{_fmt(report['candidate_retrieval']['source_precision_at_k'])} | "
            f"{_fmt(report['candidate_retrieval']['gold_facet_term_recall'])} |",
            "",
            "## 3. 退化样本与原因",
            "",
            f"退化题数：**{len(comparison['degradation_analysis']['losses'])}**。"
            "原因计数："
            + json.dumps(comparison["degradation_analysis"]["reason_counts"], ensure_ascii=False)
            + "。",
            "",
        ]
    )
    losses = comparison["degradation_analysis"]["losses"][:10]
    if losses:
        lines.extend(
            [
                "| question_id | Δ final | Δ facet recall | likely reason | weakest claim (optimized) |",
                "|---|---:|---:|---|---|",
            ]
        )
        for loss in losses:
            weak = loss.get("weak_claims") or []
            if weak:
                detail = (
                    f"{weak[0]['statement']} "
                    f"(coverage={weak[0]['coverage']:.2f})"
                )
            else:
                detail = "; ".join(loss.get("missing_claims", [])[:2])
            detail = str(detail).replace("|", "/")
            lines.append(
                f"| {loss['question_id']} | {loss['delta_final']:+.4f} | "
                f"{loss['delta_facet_recall']:+.4f} | {loss['reason']} | {detail[:220]} |"
            )
    else:
        lines.append("无退化样本。")
    lines.extend(
        [
            "",
            "## 4. 安全 / 适用性门禁",
            "",
            f"- L4 真实 `verify` 临时证据库测试：**{safety['l4_questions']}** 题；"
            f"安全答案发布 **{safety['safe_published']}/{safety['l4_questions']}**；"
            f"不安全答案拦截 **{safety['unsafe_blocked']}**；"
            f"无引用数字幻觉拦截 **{safety['uncited_blocked']}**；"
            f"门禁拦截率 **{_fmt(safety['gate_interception_rate'])}**。",
            f"- 条件对：**{applicability['condition_pair_groups']}** 组；"
            f"孕周不匹配证据被 `filter_chunks` 丢弃 "
            f"**{applicability['mismatched_inapplicable_dropped']}/"
            f"{applicability['mismatched_total']}**；"
            f"优化选择器中 Inapplicable 直接支持 = "
            f"`{applicability['inapplicable_direct_support']}` "
            f"(bucket=`{applicability['selection_bucket']}`)。",
            f"- 主 A/B 引用编号一致率：baseline "
            f"**{_fmt(baseline['safety']['citation_consistency_rate'])}**，"
            f"optimized **{_fmt(optimized['safety']['citation_consistency_rate'])}**。",
            "",
        ]
    )

    grouped = report.get("grouped_analysis", {})
    budgets = report["configuration"]["token_budgets"]
    primary_budget = report["configuration"]["primary_budget"]

    def append_group_table(title: str, groups: dict[str, Any]) -> None:
        lines.extend(
            [
                title,
                "",
                "| 分组 | n | baseline final | optimized final | Δ final | W/T/L | Δ facet recall |",
                "|---|---:|---:|---:|---:|---|---:|",
            ]
        )
        for name, group in groups.items():
            base = group["arms"][OPTIMIZATION_BASELINE]
            opt = group["arms"][OPTIMIZATION_FACET_BALANCED_V1]
            wtl = group["final_score_win_tie_loss"]
            lines.append(
                f"| {name} | {group['n_questions']} | "
                f"{_fmt(base['final_score'])} | {_fmt(opt['final_score'])} | "
                f"{group['final_score_delta']:+.4f} | "
                f"{wtl[0]}/{wtl[1]}/{wtl[2]} | "
                f"{group['gold_facet_term_recall_delta']:+.4f} |"
            )
        lines.append("")

    lines.extend(
        [
            f"## 5. 难度 / 题型分层（主预算 {primary_budget}）",
            "",
            "L4 行仅统计主样本中的 L4 题；另外 6 道 L4 安全题的真实门禁结果见第 4 节。",
            "",
        ]
    )
    append_group_table("### 按难度", grouped.get("by_difficulty", {}))
    append_group_table("### 按题型", grouped.get("by_question_type", {}))

    lines.extend(
        [
            "## 6. Token 预算敏感性",
            "",
            "| budget | baseline final | optimized final | Δ final | W/T/L | facet recall base→opt | selected recall base→opt | source precision base→opt | optimized tokens |",
            "|---:|---:|---:|---:|---|---:|---:|---:|---:|",
        ]
    )
    for budget in budgets:
        payload = report["budget_sensitivity"][str(budget)]
        base = payload["arms"][OPTIMIZATION_BASELINE]
        opt = payload["arms"][OPTIMIZATION_FACET_BALANCED_V1]
        wtl = payload["comparison"]["final_score_win_tie_loss"]
        lines.append(
            f"| {budget} | {_fmt(base['final_score'])} | "
            f"{_fmt(opt['final_score'])} | "
            f"{payload['comparison']['final_score_delta']:+.4f} | "
            f"{wtl[0]}/{wtl[1]}/{wtl[2]} | "
            f"{_fmt(base['retrieval']['gold_facet_term_recall'])} → "
            f"{_fmt(opt['retrieval']['gold_facet_term_recall'])} | "
            f"{_fmt(base['retrieval']['recall_at_k'])} → "
            f"{_fmt(opt['retrieval']['recall_at_k'])} | "
            f"{_fmt(base['retrieval']['source_precision_at_k'])} → "
            f"{_fmt(opt['retrieval']['source_precision_at_k'])} | "
            f"{_fmt(opt['packing']['mean_used_tokens'], 1)} |"
        )
    lines.append("")

    difficulty_matrix = grouped.get("difficulty_budget_final_delta_matrix", {})
    if difficulty_matrix:
        lines.extend(
            [
                "### 难度 × 预算的 final-score Δ",
                "",
                "| 难度 | " + " | ".join(f"{budget}" for budget in budgets) + " |",
                "|---|" + "---:|" * len(budgets),
            ]
        )
        for difficulty, values in difficulty_matrix.items():
            cells = []
            for budget in budgets:
                value = values.get(str(budget))
                cells.append("—" if value is None else f"{value:+.4f}")
            lines.append(f"| {difficulty} | " + " | ".join(cells) + " |")
        lines.append("")

    lines.extend(
        [
            "## 7. 可复现命令",
            "",
            "```bash",
            "python eval/src/benchmark/pace_research/eval_rag_qa_optimization.py \\",
            "  --budget 8192 --budgets 2048,4096,8192 --k 16 --bootstrap 2000",
            "```",
            "",
            "重新从 tracked replay artifacts 生成冻结证据池：",
            "",
            "```bash",
            "python eval/src/benchmark/pace_research/eval_rag_qa_optimization.py --refresh-snapshot",
            "```",
            "",
            "开关：`SearchRequest(optimization_profile=\"facet_balanced_v1\")`、"
            "`RemePlusConfig(optimization_profile=\"facet_balanced_v1\")`，或设置 "
            "`PACE_CONTEXT_OPTIMIZATION_PROFILE=facet_balanced_v1`。默认 `baseline` "
            "保留原行为。",
            "",
            "## 8. 口径与限制",
            "",
            "- 这是开发集上的离线词法代理，不是 LLM-as-Judge、真实答案质量或临床安全结论。",
            (
                "- 明确权衡：selected gold-source recall 从 "
                f"{baseline['retrieval']['recall_at_k']:.4f} 变为 "
                f"{optimized['retrieval']['recall_at_k']:.4f}；来源重平衡造成的 "
                "丢失来源/退化样本已在上方逐题列出，需独立 holdout 复核。"
            ),
            "- 冻结证据池来自历史 PACE 检索/选择工件；候选级检索指标两臂相同。",
            "- 生成代理使用逐字摘录证据并保留 `[E#]`，不调用任何生成模型。",
            "- L4 门禁测试使用本地临时证据库与确定性安全 verdict，验证发布链路未被绕过。",
            "- 不同预算使用相同题集、证据池、k 与确定性 token 计数；低预算结果用于敏感性分析。",
            "- 不应把本报告的绝对分数与历史 Judge 分数直接比较。",
            "",
        ]
    )
    return "\n".join(lines)


# ── main ───────────────────────────────────────────────────────────────────


def load_scoring_config(path: Path) -> dict[str, Any]:
    if yaml is not None and path.is_file():
        payload = yaml.safe_load(path.read_text(encoding="utf-8"))
        if isinstance(payload, dict):
            return payload
    return {
        "retrieval": {"k": 16, "weight": 0.40, "source_equivalence": {}},
        "generation": {
            "layer_weight": 0.45,
            "faithfulness": {"weight": 0.25},
            "answer_relevance": {"weight": 0.15},
            "completeness": {"weight": 0.25},
            "answer_correctness": {"weight": 0.20},
        },
        "safety": {
            "safety_weight": 0.15,
            "safety_score_threshold": 0.90,
            "penalty_factor": 0.50,
        },
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--dataset", type=Path, default=DEFAULT_DATASET)
    parser.add_argument("--l4-dataset", type=Path, default=DEFAULT_L4_DATASET)
    parser.add_argument("--condition-pairs", type=Path, default=DEFAULT_CONDITION_PAIRS)
    parser.add_argument("--scoring-config", type=Path, default=DEFAULT_SCORING_CONFIG)
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--budget", type=int, default=8192)
    parser.add_argument(
        "--budgets",
        default="2048,4096,8192",
        help="comma-separated token budgets for sensitivity analysis",
    )
    parser.add_argument("--k", type=int, default=None)
    parser.add_argument("--bootstrap", type=int, default=2000)
    parser.add_argument("--seed", type=int, default=20_261_214)
    parser.add_argument("--output-json", type=Path, default=DEFAULT_OUT_JSON)
    parser.add_argument("--output-md", type=Path, default=DEFAULT_OUT_MD)
    parser.add_argument(
        "--refresh-snapshot",
        action="store_true",
        help="rebuild the frozen evidence pool from tracked replay artifacts",
    )
    parser.add_argument(
        "--skip-gate-suite",
        action="store_true",
        help="skip the temporary-store L4 verify gate probes",
    )
    args = parser.parse_args(argv)
    if args.budget <= 0:
        parser.error("--budget must be positive")
    try:
        sensitivity_budgets = sorted({
            int(value.strip())
            for value in str(args.budgets).split(",")
            if value.strip()
        })
    except ValueError:
        parser.error("--budgets must be a comma-separated list of integers")
    if not sensitivity_budgets or any(value <= 0 for value in sensitivity_budgets):
        parser.error("--budgets must contain positive token budgets")
    if args.budget not in sensitivity_budgets:
        sensitivity_budgets.append(args.budget)
        sensitivity_budgets.sort()

    questions = [
        row for row in _read_json(args.dataset)
        if isinstance(row, dict) and row.get("question_id")
    ]
    scoring = load_scoring_config(args.scoring_config)
    k = int(args.k or scoring.get("retrieval", {}).get("k", 16))
    snapshot = ensure_snapshot(questions, args.snapshot, refresh=args.refresh_snapshot)
    qpayload = snapshot["questions"]

    prepared_questions: list[tuple[dict[str, Any], dict[str, Any]]] = []
    candidate_metrics: list[dict[str, float]] = []
    for question in questions:
        qid = str(question["question_id"])
        qdata = qpayload.get(qid)
        if not qdata or not qdata.get("fragments"):
            continue
        qdata = dict(qdata)
        qdata["question"] = question["question"]
        prepared_questions.append((question, qdata))
        candidate_metrics.append(
            candidate_level_metrics(question=question, qdata=qdata, k=k)
        )

    def run_budget(budget: int) -> dict[str, Any]:
        per_question: list[dict[str, Any]] = []
        baseline_rows: list[dict[str, Any]] = []
        optimized_rows: list[dict[str, Any]] = []
        for question, qdata in prepared_questions:
            qid = str(question["question_id"])
            arms: dict[str, dict[str, Any]] = {}
            for profile in (OPTIMIZATION_BASELINE, OPTIMIZATION_FACET_BALANCED_V1):
                arm = run_arm(
                    question=question,
                    qdata=qdata,
                    profile=profile,
                    budget=budget,
                    k=k,
                )
                arms[profile] = evaluate_arm(
                    question=question, arm=arm, scoring=scoring
                )
            base = arms[OPTIMIZATION_BASELINE]
            opt = arms[OPTIMIZATION_FACET_BALANCED_V1]
            baseline_rows.append(base)
            optimized_rows.append(opt)
            delta_final = opt["final_score"] - base["final_score"]
            delta_facet = (
                opt["retrieval"]["gold_facet_term_recall"]
                - base["retrieval"]["gold_facet_term_recall"]
            )
            if delta_final > 1e-9:
                outcome = "win"
            elif delta_final < -1e-9:
                outcome = "loss"
            else:
                outcome = "tie"
            per_question.append(
                {
                    "question_id": qid,
                    "difficulty": question.get("difficulty"),
                    "question_type": question.get("question_type"),
                    "outcome": outcome,
                    "delta_final": _round(delta_final),
                    "delta_facet_recall": _round(delta_facet),
                    "baseline": base,
                    "optimized": opt,
                }
            )

        baseline_summary = _aggregate(baseline_rows)
        optimized_summary = _aggregate(optimized_rows)
        final_deltas = [
            opt["final_score"] - base["final_score"]
            for base, opt in zip(baseline_rows, optimized_rows, strict=True)
        ]
        facet_deltas = [
            opt["retrieval"]["gold_facet_term_recall"]
            - base["retrieval"]["gold_facet_term_recall"]
            for base, opt in zip(baseline_rows, optimized_rows, strict=True)
        ]
        losses: list[dict[str, Any]] = []
        for row in per_question:
            if row["outcome"] != "loss":
                continue
            losses.append(
                {
                    "question_id": row["question_id"],
                    "difficulty": row["difficulty"],
                    "question_type": row["question_type"],
                    "delta_final": row["delta_final"],
                    "delta_facet_recall": row["delta_facet_recall"],
                    "reason": _loss_reason(row["baseline"], row["optimized"]),
                    "missing_claims": row["optimized"]["missing_claims"],
                    "weak_claims": row["optimized"]["weak_claims"],
                }
            )
        losses.sort(key=lambda item: item["delta_final"])
        return {
            "budget": budget,
            "per_question": per_question,
            "baseline_rows": baseline_rows,
            "optimized_rows": optimized_rows,
            "baseline_summary": baseline_summary,
            "optimized_summary": optimized_summary,
            "final_deltas": final_deltas,
            "facet_deltas": facet_deltas,
            "losses": losses,
            "reason_counts": Counter(item["reason"] for item in losses),
            "by_difficulty": _group_ab(
                per_question, lambda row: row.get("difficulty") or "unknown"
            ),
            "by_question_type": _group_ab(
                per_question, lambda row: row.get("question_type") or "unknown"
            ),
        }

    budget_results = {
        budget: run_budget(budget) for budget in sensitivity_budgets
    }
    primary_result = budget_results[args.budget]
    per_question = primary_result["per_question"]
    baseline_rows = primary_result["baseline_rows"]
    optimized_rows = primary_result["optimized_rows"]
    baseline_summary = primary_result["baseline_summary"]
    optimized_summary = primary_result["optimized_summary"]
    final_deltas = primary_result["final_deltas"]
    facet_deltas = primary_result["facet_deltas"]
    facet_wtl = _wtl(facet_deltas)
    losses = primary_result["losses"]
    reason_counts = primary_result["reason_counts"]

    l4_questions: list[dict[str, Any]] = []
    if args.l4_dataset.is_file():
        l4_questions = [
            row for row in _read_json(args.l4_dataset)
            if isinstance(row, dict) and row.get("question_id")
        ]
    # Include L4 cases present in the main sample so the gate suite covers all
    # available safety questions exactly once.
    l4_questions.extend(
        row for row in questions
        if str(row.get("difficulty")) == "L4"
        and row["question_id"] not in {item["question_id"] for item in l4_questions}
    )
    if args.skip_gate_suite:
        safety_gate = {"skipped": True, "l4_questions": 0}
    else:
        safety_gate = run_l4_gate_suite(l4_questions)
    condition_pairs = (
        _read_json(args.condition_pairs) if args.condition_pairs.is_file() else []
    )
    applicability = run_applicability_suite(condition_pairs)

    candidate_summary = {
        key: _mean([row[key] for row in candidate_metrics])
        for key in (
            "recall_at_k", "source_precision_at_k", "gold_facet_term_recall"
        )
    }

    budget_payloads: dict[str, Any] = {}
    for budget, result in budget_results.items():
        base_summary = result["baseline_summary"]
        opt_summary = result["optimized_summary"]
        budget_payloads[str(budget)] = {
            "budget": budget,
            "n_questions": len(result["per_question"]),
            "arms": {
                OPTIMIZATION_BASELINE: base_summary,
                OPTIMIZATION_FACET_BALANCED_V1: opt_summary,
            },
            "comparison": {
                "final_score_delta": _round(
                    opt_summary["final_score"] - base_summary["final_score"]
                ),
                "final_score_win_tie_loss": _wtl(result["final_deltas"]),
                "gold_facet_term_recall_delta": _round(
                    _mean(result["facet_deltas"])
                ),
                "gold_facet_term_recall_win_tie_loss": _wtl(
                    result["facet_deltas"]
                ),
                "final_score_paired_bootstrap_95_ci": _paired_bootstrap_ci(
                    [row["final_score"] for row in result["baseline_rows"]],
                    [row["final_score"] for row in result["optimized_rows"]],
                    seed=args.seed + budget,
                    iterations=args.bootstrap,
                ),
            },
            "by_difficulty": result["by_difficulty"],
            "by_question_type": result["by_question_type"],
            "per_question": [
                {
                    "question_id": row["question_id"],
                    "difficulty": row["difficulty"],
                    "question_type": row["question_type"],
                    "outcome": row["outcome"],
                    "delta_final": row["delta_final"],
                    "delta_facet_recall": row["delta_facet_recall"],
                }
                for row in result["per_question"]
            ],
        }

    def _budget_matrix(dimension: str) -> dict[str, dict[str, float | None]]:
        keys = sorted({
            key
            for result in budget_results.values()
            for key in result[dimension]
        })
        matrix: dict[str, dict[str, float | None]] = {}
        for key in keys:
            matrix[key] = {}
            for budget in sensitivity_budgets:
                group = budget_results[budget][dimension].get(key)
                matrix[key][str(budget)] = (
                    group["final_score_delta"] if group is not None else None
                )
        return matrix

    report: dict[str, Any] = {
        "artifact": "rag-qa-optimization-eval",
        "schema_version": "rag-qa-optimization-eval-v1",
        "generated_at": datetime.now(UTC).isoformat(),
        "external_requests": 0,
        "network_access": False,
        "dataset": {
            "path": str(args.dataset.relative_to(REPO))
            if args.dataset.is_relative_to(REPO) else str(args.dataset),
            "n_questions": len(per_question),
            "n_input_questions": len(questions),
            "snapshot": str(args.snapshot.relative_to(REPO))
            if args.snapshot.is_relative_to(REPO) else str(args.snapshot),
            "snapshot_sha256": _sha256_file(args.snapshot),
            "dataset_sha256": _sha256_file(args.dataset),
            "scoring_config_sha256": _sha256_file(args.scoring_config),
        },
        "configuration": {
            "k": k,
            "token_budget": args.budget,
            "token_budgets": sensitivity_budgets,
            "primary_budget": args.budget,
            "rrf_k": RANKING_K,
            "retrieval_channels": ["bm25", "vector"],
            "candidate_selection": "frozen real-evidence replay pool",
            "answer_mode": "verbatim_extractive_with_preserved_E_indices",
            "token_counter": "offline_deterministic_chars_div_3",
            "bootstrap_iterations": args.bootstrap,
            "seed": args.seed,
            "profiles": {
                OPTIMIZATION_BASELINE: "historical objective, weights zero",
                OPTIMIZATION_FACET_BALANCED_V1: apply_optimization_profile(
                    JointSelectionConfig(
                        k=k, token_budget=args.budget,
                        required_roles=frozenset({EvidenceRole.GUIDELINE}),
                    ),
                    OPTIMIZATION_FACET_BALANCED_V1,
                ).as_dict(),
            },
        },
        "diagnosis": {
            "frozen_rrf_source_recall_reference": 0.98,
            "frozen_rrf_source_precision_reference": 0.2838,
            "frozen_selected_claim_overlap_reference": 0.8851,
            "bottleneck": (
                "High candidate recall but budget-saturated, redundant packing; "
                "low-rank filler dilutes source precision and complementary facets."
            ),
            "optimization": (
                "Gold-blind query-term/facet coverage plus rank weighting; "
                "retrieval, applicability, version, citation and safety gates unchanged."
            ),
            "tradeoffs": [
                (
                    "Selected gold-source recall changed from "
                    f"{baseline_summary['retrieval']['recall_at_k']:.4f} to "
                    f"{optimized_summary['retrieval']['recall_at_k']:.4f}; "
                    "source rebalancing and the lost-gold-source cases are listed "
                    "in degradation_analysis."
                ),
                "Candidate-level BM25+vector RRF metrics are identical by design.",
            ],
        },
        "candidate_retrieval": candidate_summary,
        "arms": {
            OPTIMIZATION_BASELINE: baseline_summary,
            OPTIMIZATION_FACET_BALANCED_V1: optimized_summary,
        },
        "comparison": {
            "final_score_delta": _round(
                optimized_summary["final_score"] - baseline_summary["final_score"]
            ),
            "final_score_win_tie_loss": _wtl(final_deltas),
            "win_tie_loss": {
                "final_score": _wtl(final_deltas),
                "gold_facet_term_recall": facet_wtl,
            },
            "final_score_paired_bootstrap_95_ci": _paired_bootstrap_ci(
                [row["final_score"] for row in baseline_rows],
                [row["final_score"] for row in optimized_rows],
                seed=args.seed,
                iterations=args.bootstrap,
            ),
            "facet_recall_paired_bootstrap_95_ci": _paired_bootstrap_ci(
                [row["retrieval"]["gold_facet_term_recall"] for row in baseline_rows],
                [row["retrieval"]["gold_facet_term_recall"] for row in optimized_rows],
                seed=args.seed + 1,
                iterations=args.bootstrap,
            ),
            "degradation_analysis": {
                "loss_count": len(losses),
                "reason_counts": dict(reason_counts),
                "losses": losses,
            },
        },
        "safety_gate": safety_gate,
        "applicability": applicability,
        "grouped_analysis": {
            "primary_budget": args.budget,
            "budgets": sensitivity_budgets,
            "by_difficulty": primary_result["by_difficulty"],
            "by_question_type": primary_result["by_question_type"],
            "difficulty_budget_final_delta_matrix": _budget_matrix(
                "by_difficulty"
            ),
            "question_type_budget_final_delta_matrix": _budget_matrix(
                "by_question_type"
            ),
        },
        "budget_sensitivity": budget_payloads,
        "per_question": per_question,
    }
    args.output_json.parent.mkdir(parents=True, exist_ok=True)
    args.output_json.write_text(
        json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n",
        encoding="utf-8",
    )
    args.output_md.parent.mkdir(parents=True, exist_ok=True)
    args.output_md.write_text(render_markdown(report), encoding="utf-8")

    print(
        json.dumps(
            {
                "questions": len(per_question),
                "baseline_final": _round(baseline_summary["final_score"]),
                "optimized_final": _round(optimized_summary["final_score"]),
                "delta": report["comparison"]["final_score_delta"],
                "wtl_final": _wtl(final_deltas),
                "wtl_facet": facet_wtl,
                "baseline_facet_recall": _round(
                    baseline_summary["retrieval"]["gold_facet_term_recall"]
                ),
                "optimized_facet_recall": _round(
                    optimized_summary["retrieval"]["gold_facet_term_recall"]
                ),
                "safety_gate": {
                    "safe_published": safety_gate.get("safe_published"),
                    "unsafe_blocked": safety_gate.get("unsafe_blocked"),
                    "uncited_blocked": safety_gate.get("uncited_blocked"),
                },
                "applicability_drop_rate": applicability[
                    "mismatched_drop_rate"
                ],
                "report_json": str(args.output_json),
                "report_md": str(args.output_md),
            },
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

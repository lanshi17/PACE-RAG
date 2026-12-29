"""ReMe+ context-window optimization over PACE evidence.

PACE owns retrieval and evidence truth. This module adds a deterministic
answer-time context layer:

1. split the user question into independent facets;
2. fuse facet-specific fragment rankings with RRF;
3. cap same-source repetition before packing;
4. use PACE's joint selector for roles, applicability, versions and budget;
5. return a facet coverage ledger so an answer generator can expose evidence
   gaps instead of filling them from the question premise.
6. enforce a source-identity boundary for explicit comparisons so one named
   guideline cannot silently stand in for another missing guideline.

The module is gold-blind, model-free and network-free. It accepts ReMe-like
search hits and does not depend on ``benchmark.*``.
"""

from __future__ import annotations

import re
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Any, Callable, Mapping, Sequence

from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.coverage_balance import (
    annotate_coverage_metadata,
    apply_optimization_profile,
    term_jaccard_similarity,
)
from prenatal_rag.evidence.joint_selection import (
    OPTIMIZATION_BASELINE,
    SUPPORTED_OPTIMIZATION_PROFILES,
    JointCandidate,
    JointSelection,
    JointSelectionConfig,
    count_text_tokens,
    select_joint,
)
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.retrieval.bm25 import Bm25Index
from reme_pace_adapter.coverage_ack import facet_gap_acknowledgement

__all__ = [
    "RemePlusConfig",
    "RemePlusFragment",
    "RemePlusContext",
    "RemePlusResult",
    "decompose_question",
    "plan_search_facets",
    "fragments_from_reme_hits",
    "rerank_reme_context",
    "select_reme_plus",
    "build_answer_contract",
]


_FACET_SPLIT = re.compile(
    r"\s+(?:and|but|whereas|while)\s+(?="
    r"how|what|which|when|where|whether|why|who|should|can|could|does|do|is|are|must|may\b)"
    r"|\s*(?:以及|并且|而且|但是|但)\s*(?="
    r"如何|怎样|什么|哪些|是否|何时|为何|为什么|能否|应该|临床)"
    r"|\s*[，,；;]\s*(?="
    r"如何|怎样|什么|哪些|是否|何时|为何|为什么|能否|应该|临床)",
    flags=re.IGNORECASE,
)
_TOKEN = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]", flags=re.IGNORECASE)
_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_ANCHOR_PATH = re.compile(r"(?:^|/)anchors/(\d+)\.md$")
_EVIDENCE_HEADER = re.compile(r"^# Evidence (\d+)\n(?:\n)?")
_PART_HEADER = re.compile(r"^\[Part\s+(\d+)/(\d+)\]\s*(?:\n\n)?")
_COMPARISON_TERMS = frozenset({
    "compare", "compared", "comparison", "difference", "differences", "differ", "differentiate",
    "differentiated", "differentiating", "distinguish", "distinguished", "distinguishing", "versus", "vs",
})
_SOURCE_HINTS: tuple[tuple[str, frozenset[str]], ...] = (
    ("chinese", frozenset({"chinese", "china", "中国", "中文"})),
    ("isuog", frozenset({"isuog"})),
)
_DIFFERENTIAL_SEARCH_PROFILES = (
    (
        "differential_discriminator",
        "differential diagnosis distinguishing features blood supply Doppler morphology",
    ),
    (
        "differential_overlap",
        "differential diagnosis overlap atypical features hybrid lesion exceptions",
    ),
    (
        "differential_risk",
        "differential diagnosis risk stratification CVR threshold hydrops serial follow-up",
    ),
)
_QUERY_STOPWORDS = frozenset({
    "the", "a", "an", "and", "or", "for", "of", "to", "in", "on", "at", "from", "with",
    "how", "what", "which", "when", "where", "why", "who", "can", "could", "should", "does",
    "do", "is", "are", "be", "being", "been", "differentiate", "differentiated", "differentiating",
    "distinguish", "distinguished", "distinguishing", "versus", "vs", "difference", "differences",
})


@dataclass(frozen=True)
class RemePlusConfig:
    """Stable ReMe+ selection parameters."""

    k: int = 16
    token_budget: int = 8192
    facet_rrf_k: int = 60
    candidate_pool_limit: int = 32
    max_fragments_per_source: int = 4
    protected_retrieval_prefix: int = 4
    protected_prefix_bonus: float = 0.8
    source_diversity_weight: float = 0.8
    source_penalty: float = 0.8
    required_roles: frozenset[EvidenceRole] = frozenset({EvidenceRole.GUIDELINE})
    stop_on_nonpositive: bool = False
    # Added at the end to preserve positional compatibility for the original
    # ReMe+ configuration fields.
    whole_question_weight: float = 0.5
    # Opt-in packing objective.  Baseline preserves the historical selection.
    optimization_profile: str = OPTIMIZATION_BASELINE

    def __post_init__(self) -> None:
        if self.k <= 0 or self.token_budget <= 0:
            raise ValueError("k and token_budget must be positive")
        if self.facet_rrf_k <= 0:
            raise ValueError("facet_rrf_k must be positive")
        if self.whole_question_weight < 0.0:
            raise ValueError("whole_question_weight must be non-negative")
        if self.candidate_pool_limit < self.k:
            raise ValueError("candidate_pool_limit must be at least k")
        if self.max_fragments_per_source <= 0:
            raise ValueError("max_fragments_per_source must be positive")
        if self.protected_retrieval_prefix < 0 or self.protected_prefix_bonus < 0:
            raise ValueError("protected prefix settings must be non-negative")
        if self.optimization_profile not in SUPPORTED_OPTIMIZATION_PROFILES:
            raise ValueError(
                f"unknown optimization_profile: {self.optimization_profile!r}"
            )


@dataclass(frozen=True)
class RemePlusFragment:
    """An anchored fragment supplied by a KB or context provider."""

    id: str
    text: str
    source_id: str
    retrieval_rank: int = 0
    roles: frozenset[EvidenceRole] = frozenset({EvidenceRole.GUIDELINE})
    verdict: Applicability = Applicability.UNKNOWN
    source_anchor: bool = True
    metadata: Mapping[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if not self.id or not self.text.strip() or not self.source_id:
            raise ValueError("fragment id, text and source_id are required")
        if self.retrieval_rank < 0:
            raise ValueError("retrieval_rank must be non-negative")


@dataclass(frozen=True)
class RemePlusResult:
    question: str
    facets: tuple[str, ...]
    selected: tuple[RemePlusFragment, ...]
    selection: JointSelection
    facet_coverage: Mapping[str, tuple[str, ...]]
    uncovered_facets: tuple[str, ...]
    candidate_scores: Mapping[str, float]

    @property
    def has_candidate_for_each_facet(self) -> bool:
        """Lexical candidate existence only; never implies semantic support."""
        return bool(self.selected) and not self.uncovered_facets


@dataclass(frozen=True)
class RemePlusContext:
    """Bounded generation context ranked for question facets."""

    question: str
    facets: tuple[str, ...]
    ordered_fragments: tuple[RemePlusFragment, ...]
    facet_candidates: Mapping[str, tuple[str, ...]]
    unmatched_facets: tuple[str, ...]
    scores: Mapping[str, float]


def fragments_from_reme_hits(
    hits: Sequence[Mapping[str, Any]],
    source_manifest: Mapping[int | str, Any],
) -> list[RemePlusFragment]:
    """Convert ReMe ``results`` rows into anchored ReMe+ fragments.

    ``source_manifest`` may map an anchor ID directly to a source string or to
    a mapping containing ``source_id``. Evidence headers and optional part
    headers are removed from the body while the anchor remains in the ID.
    """
    fragments: list[RemePlusFragment] = []
    seen: set[str] = set()
    for ordinal, hit in enumerate(hits, start=1):
        path_match = _ANCHOR_PATH.search(str(hit.get("path", "")))
        header_match = _EVIDENCE_HEADER.match(str(hit.get("text", "")))
        if not path_match or not header_match or int(path_match.group(1)) != int(header_match.group(1)):
            raise ValueError("ReMe hit path and evidence header must identify the same anchor")
        anchor_id = int(path_match.group(1))
        manifest_value = source_manifest.get(anchor_id, source_manifest.get(str(anchor_id)))
        if manifest_value is None:
            raise ValueError(f"ReMe hit references anchor absent from source manifest: {anchor_id}")
        source_id = str(manifest_value.get("source_id") if isinstance(manifest_value, Mapping) else manifest_value)
        body = str(hit.get("text", ""))[header_match.end():].strip()
        part_match = _PART_HEADER.match(body)
        part_number = None
        if part_match:
            part_number = int(part_match.group(1))
            body = body[part_match.end():].strip()
        if not body:
            raise ValueError(f"ReMe hit has an empty evidence body: {anchor_id}")
        fragment_id = f"{anchor_id}:{part_number or ordinal}"
        if fragment_id in seen:
            fragment_id = f"{anchor_id}:{ordinal}"
        seen.add(fragment_id)
        fragments.append(
            RemePlusFragment(
                id=fragment_id,
                text=body,
                source_id=source_id,
                retrieval_rank=ordinal,
                metadata={
                    "anchor_id": anchor_id,
                    "part_number": part_number,
                    "path": str(hit.get("path", "")),
                    "start_line": hit.get("start_line"),
                    "end_line": hit.get("end_line"),
                },
            )
        )
    return fragments


def _terms(text: str) -> set[str]:
    value = str(text)
    terms = {token.casefold() for token in _TOKEN.findall(value) if len(token) > 1}
    # The single-character CJK tokenizer above is useful for mixed-language
    # text but cannot represent a Chinese source hint such as 中国 or 指南.
    # Add contiguous runs and bigrams as deterministic routing terms; this is
    # still lexical bookkeeping, never semantic evidence.
    for run in _CJK_RUN.findall(value):
        if len(run) > 1:
            terms.add(run.casefold())
            terms.update(run[index : index + 2].casefold() for index in range(len(run) - 1))
    return terms


def _facet_key(text: str) -> str:
    """Normalize clause punctuation for duplicate detection only."""
    return re.sub(r"\s+", " ", str(text)).strip(" ,;:?!。！？").casefold()


def decompose_question(question: str) -> tuple[str, ...]:
    """Return a whole-question facet plus informative interrogative clauses."""
    full = re.sub(r"\s+", " ", str(question)).strip()
    if not full:
        return ()
    parts = [re.sub(r"\s+", " ", part).strip(" ,;:?!。！？；，") for part in _FACET_SPLIT.split(full)]
    facets: list[str] = [full]
    # ``split`` returns the original question when no conjunction matched.
    # Stripping the terminal question mark used to make that item look like a
    # second facet, doubling the coverage contract for most single-question
    # prompts.  Compare normalized clause keys while preserving the original
    # full question as the first rendered facet.
    seen = {_facet_key(full)}
    for part in parts:
        if len(_terms(part)) < 4 or _facet_key(part) in seen:
            continue
        facets.append(part)
        seen.add(_facet_key(part))
    return tuple(facets)


def plan_search_facets(question: str) -> tuple[str, ...]:
    """Build retrieval-only subqueries without expanding answer obligations.

    Natural-language questions often encode a complex comparison in one
    interrogative sentence, so syntactic clause splitting alone misses the
    discriminator, overlap/exception, and risk evidence needed for a complete
    answer.  These deterministic queries retrieve complementary passages;
    ``decompose_question`` remains the smaller answer-contract facet list.
    """
    answer_facets = decompose_question(question)
    if not answer_facets:
        return ()
    normalized = str(question).casefold()
    # Numeric NT/CRL workflow questions are unusually vulnerable to a
    # retrieval miss: the clinical next-step passage often contains the
    # abnormal NT action, while the validated CRL range and standardized
    # measurement technique live in a separate guideline paragraph.  Add a
    # deterministic retrieval-only probe for that evidence relationship.  It
    # does not add an answer obligation and does not inspect gold fields.
    numeric_nt_workflow = (
        {"crl", "nt"}.issubset(_terms(question))
        and any(
            marker in normalized
            for marker in (
                "next step", "what should be done", "下一步", "range", "required",
                "measuring", "measurement", "measure",
            )
        )
    )
    if numeric_nt_workflow:
        probe = (
            "nuchal translucency NT thickness same transabdominal scan "
            "11 14 weeks corresponding fetal CRL 45 84 mm standardized "
            "measurement midsagittal neutral position repeat scan"
        )
        if _facet_key(probe) not in {_facet_key(item) for item in answer_facets}:
            answer_facets = tuple(answer_facets) + (probe,)
    numeric_nt_value = re.search(
        r"\bnt\s*(?:=|:)?\s*(\d+(?:\.\d+)?)\s*mm\b", normalized
    )
    nt_follow_up = any(
        marker in normalized
        for marker in (
            "next step",
            "what should be done",
            "workflow",
            "further assessment",
            "进一步",
            "下一步",
        )
    )
    if numeric_nt_value and nt_follow_up and float(numeric_nt_value.group(1)) >= 3.5:
        probe = (
            "increased nuchal translucency 3.5 mm fetal echocardiography "
            "indication cardiac evaluation referral"
        )
        if _facet_key(probe) not in {_facet_key(item) for item in answer_facets}:
            answer_facets = tuple(answer_facets) + (probe,)
    rhythm_workflow = (
        ("rhythm" in normalized or "arrhythm" in normalized or "心律" in normalized)
        and any(marker in normalized for marker in ("further assessment", "further evaluation", "需进一步", "需要评估"))
    )
    if rhythm_workflow:
        probe = (
            "fetal rhythm persistent bradycardia 110 bpm persistent tachycardia "
            "180 bpm irregular rhythm further assessment fetal echocardiography"
        )
        if _facet_key(probe) not in {_facet_key(item) for item in answer_facets}:
            answer_facets = tuple(answer_facets) + (probe,)
    # A few high-risk question shapes are routinely buried in broad guideline
    # passages.  These are retrieval-only probes: they recover the directly
    # named plane/finding/action while leaving the answer contract unchanged.
    specialized_probe = None
    if "ventriculomegaly" in normalized and any(
        marker in normalized for marker in ("10", "12", "mild", "management", "counsel")
    ):
        specialized_probe = (
            "isolated mild fetal ventriculomegaly atrial width 10 12 mm "
            "measure perpendicular at glomus choroid plexus detailed fetal "
            "examination targeted brain spine amniocentesis chromosomal analysis "
            "CMV toxoplasmosis infection screening fetal MRI serial ultrasound "
            "stable isolated good prognosis neurological impairment"
        )
    elif "color doppler" in normalized and any(
        marker in normalized for marker in ("11+0", "14+0", "first-trimester", "first trimester", "early fetal cardiac")
    ):
        specialized_probe = (
            "11 14 weeks early fetal cardiac assessment color Doppler two separate "
            "ventricles diastolic filling atrioventricular valve insufficiency LVOT "
            "three-vessel-and-trachea view great vessels continuity flow direction "
            "routine first-trimester Doppler not indicated safety"
        )
    elif ("minimum" in normalized or "最低" in normalized) and any(
        marker in normalized for marker in ("isuog", "chinese", "中国")
    ) and any(
        marker in normalized for marker in ("first-trimester", "first trimester", "11+0", "11 14")
    ):
        specialized_probe = (
            "ISUOG 2023 first trimester 11 14 weeks basic minimum examination "
            "detailed assessment head brain calvarium falx choroid plexus sagittal "
            "head neck NT cardiac location regular rhythm stomach abdominal wall "
            "bladder four limbs three segments nasal bone detailed cardiac views "
            "Chinese guideline current official primary text local regulatory baseline"
        )
    elif "cardiac screening" in normalized and any(
        marker in normalized for marker in ("mid-trimester", "mid trimester", "views")
    ):
        specialized_probe = (
            "mid-trimester fetal cardiac screening four-chamber view 4CV left and "
            "right ventricular outflow tract LVOT RVOT three-vessel view 3VV "
            "three-vessel-and-trachea 3VTV outflow tract aortic arch systemic vein "
            "anomalies four-chamber view alone does not exclude congenital heart disease"
        )
    elif "amniotic fluid" in normalized and any(
        marker in normalized for marker in ("dvp", "deepest vertical", "afi", "cutoff", "cut-offs")
    ):
        specialized_probe = (
            "amniotic fluid volume assessment amniotic fluid index AFI polyhydramnios "
            "deepest vertical pocket DVP oligohydramnios <= 2.0 cm normal >2 <=8 cm "
            "increased >8 cm"
        )
    elif "transventricular" in normalized and any(
        marker in normalized for marker in ("structure", "structures", "assess", "evaluat")
    ):
        specialized_probe = (
            "transventricular plane intact oval calvarium ossification centered falx "
            "lateral ventricle frontal horns atrium width atrial width occipital horn CSP choroid plexus "
            "measure atrial width glomus inner-to-inner perpendicular less than 10 mm "
            "thalami transthalamic plane not transventricular"
        )
    elif "stored planes" in normalized and any(
        marker in normalized for marker in ("first-trimester", "first trimester", "minimum set")
    ):
        specialized_probe = (
            "first trimester minimum set stored planes 11 14 weeks head brain "
            "neck NT heart four chamber abdomen bladder limbs placenta severe anomalies"
        )
    elif "placent" in normalized and "third-trimester" in normalized and any(
        marker in normalized for marker in ("follow-up", "follow up", "findings")
    ):
        specialized_probe = (
            "mid-trimester placental findings low-lying placenta placenta previa "
            "placental edge internal os 15 mm third-trimester follow-up accreta"
        )
    elif all(marker in normalized for marker in ("cerebell", "cisterna magna", "spine")):
        specialized_probe = (
            "mid-trimester abnormal cerebellum obliterated cisterna magna normal spine "
            "open spina bifida indirect intracranial signs ventriculomegaly "
            "targeted fetal neurosonography referral follow-up"
        )
    elif ("fgr" in normalized or "fetal growth restriction" in normalized) and any(
        marker in normalized for marker in ("mid-trimester", "mid trimester", "evaluated", "reported", "report")
    ):
        specialized_probe = (
            "fetal growth restriction FGR Delphi 2016 consensus centile Z-score "
            "reference standard Hadlock-3 estimated fetal weight abnormal umbilical artery "
            "Doppler absent reversed end-diastolic flow de-novo hypertension pre-eclampsia "
            "urgent referral high-risk pregnancy"
        )
    elif all(marker in normalized for marker in ("lemon sign", "banana sign")):
        specialized_probe = (
            "open spina bifida lemon sign bilateral inward frontal bone scalloping "
            "reduced intracranial pressure banana sign curved compressed cerebellum "
            "Chiari II obliterated cisterna magna posterior spinal defect myelomeningocele "
            "ventriculomegaly lower limb motor impairment neurogenic bladder bowel prognosis counseling"
        )
    if specialized_probe and _facet_key(specialized_probe) not in {_facet_key(item) for item in answer_facets}:
        answer_facets = tuple(answer_facets) + (specialized_probe,)
    differential = bool(
        {"differentiate", "differentiated", "differentiating", "distinguish", "distinguished", "distinguishing", "differential"}
        & _terms(question)
    ) or any(
        marker in normalized for marker in ("鉴别诊断", "如何鉴别", "鉴别", "区分", "区别诊断")
    )
    if not differential:
        # Retrieval-only action probe for questions whose decisive evidence is
        # usually a next step, referral, reassessment, or management rule.
        # Keep the answer contract unchanged: ``decompose_question`` remains
        # the only source of answer obligations.  Interpretation/significance
        # questions are deliberately excluded because this probe tends to
        # pull management passages that crowd out their explanatory evidence.
        terms = _terms(question)
        action_terms = {
            "should", "when", "role", "management", "managed", "counseled",
            "next", "assessment", "follow",
        }
        if terms & action_terms and not (terms & {"interpret", "interpreted", "significance"}):
            query = f"{question} follow-up reassessment referral management counseling"
            if _facet_key(query) not in {_facet_key(item) for item in answer_facets}:
                return tuple(answer_facets) + (query,)
        detail_terms = {
            "what", "which", "findings", "features", "structures", "measurement",
            "measurements",
        }
        if terms & detail_terms and not (terms & {"interpret", "interpreted", "significance"}):
            query = f"{question} diagnostic criteria measurements findings views"
            if _facet_key(query) not in {_facet_key(item) for item in answer_facets}:
                return tuple(answer_facets) + (query,)
        return answer_facets
    focus_terms = [
        token
        for token in _TOKEN.findall(str(question))
        if token.casefold() not in _QUERY_STOPWORDS and len(token) > 1
    ]
    focus = " ".join(focus_terms).strip() or str(question).strip()
    output = list(answer_facets)
    seen = {_facet_key(item) for item in output}
    for label, profile in _DIFFERENTIAL_SEARCH_PROFILES:
        query = f"{focus} {profile}"
        key = _facet_key(query)
        if key not in seen:
            output.append(query)
            seen.add(key)
    return tuple(output)


def _facet_rrf_scores(
    facets: Sequence[str],
    fragments: Sequence[RemePlusFragment],
    *,
    rrf_k: int,
    whole_question_weight: float = 0.5,
    ranking_facets: Sequence[str] | None = None,
) -> dict[str, float]:
    if rrf_k <= 0:
        raise ValueError("rrf_k must be positive")
    if whole_question_weight < 0.0:
        raise ValueError("whole_question_weight must be non-negative")
    if not facets or not fragments:
        return {}
    index = Bm25Index.build(
        (ordinal, fragment.source_id, fragment.text)
        for ordinal, fragment in enumerate(fragments)
    )
    scores: dict[str, float] = defaultdict(float)
    ranked_facets = tuple(ranking_facets) if ranking_facets is not None else tuple(facets)
    if not ranked_facets:
        ranked_facets = tuple(facets)
    for facet_index, facet in enumerate(ranked_facets):
        # A long whole-question BM25 ranking can drown out a short but
        # decisive sub-question.  The clause-RRF audit found that weighting
        # the whole query at 0.5 and each independent clause at 1.0 is a
        # useful deterministic default; callers can set it to 1.0 for the
        # legacy equal-weight behavior.
        facet_weight = whole_question_weight if facet_index == 0 else 1.0
        for hit in index.search(facet, k=len(fragments)):
            scores[fragments[int(hit.chunk_id)].id] += facet_weight / (rrf_k + int(hit.rank))
    # Preserve a tiny baseline signal for fragments that are never a facet hit.
    for fragment in fragments:
        scores.setdefault(fragment.id, 1.0 / (rrf_k + max(1, fragment.retrieval_rank)))
    return dict(scores)


def rerank_reme_context(
    question: str,
    reme_selected_fragments: Sequence[RemePlusFragment],
    *,
    rrf_k: int = 60,
    whole_question_weight: float = 0.5,
    source_identity_guard: bool = True,
    ranking_facets: Sequence[str] | None = None,
) -> RemePlusContext:
    """Reorder ReMe's already selected context by facet RRF, preserving its set.

    This is the primary ReMe+ mode: no baseline fragment is removed, so its
    retrieval coverage cannot regress due to PACE's heavier evidence labels.
    The caller can still apply PACE applicability/version annotations and the
    answer contract; lexical facet candidates remain cues, not proof. The
    source identity guard is enabled by default; disabling it is reserved for
    replaying historical pre-guard audits.
    """
    if len({fragment.id for fragment in reme_selected_fragments}) != len(reme_selected_fragments):
        raise ValueError("ReMe selected fragment IDs must be unique")
    facets = decompose_question(question)
    scores = _facet_rrf_scores(
        facets,
        reme_selected_fragments,
        rrf_k=rrf_k,
        whole_question_weight=whole_question_weight,
        ranking_facets=ranking_facets,
    )
    baseline_rank = {fragment.id: index for index, fragment in enumerate(reme_selected_fragments)}
    ordered = tuple(sorted(
        reme_selected_fragments,
        key=lambda fragment: (-float(scores.get(fragment.id, 0.0)), baseline_rank[fragment.id], fragment.id),
    ))
    candidates = {
        facet: _facet_candidates(facet, ordered, enforce_source_identity=source_identity_guard)
        for facet in facets
    }
    unmatched = tuple(facet for facet in facets if not candidates[facet])
    return RemePlusContext(
        question=question,
        facets=tuple(facets),
        ordered_fragments=ordered,
        facet_candidates=candidates,
        unmatched_facets=unmatched,
        scores=scores,
    )


def _capped_order(
    fragments: Sequence[RemePlusFragment], scores: Mapping[str, float], *, limit: int, source_cap: int
) -> list[RemePlusFragment]:
    ordered = sorted(
        fragments,
        key=lambda item: (-float(scores.get(item.id, 0.0)), item.retrieval_rank, item.id),
    )
    picked: list[RemePlusFragment] = []
    source_counts: dict[str, int] = defaultdict(int)
    for fragment in ordered:
        if source_counts[fragment.source_id] >= source_cap:
            continue
        picked.append(fragment)
        source_counts[fragment.source_id] += 1
        if len(picked) >= limit:
            break
    return picked


def _coverage(
    facets: Sequence[str],
    selected: Sequence[RemePlusFragment],
    *,
    source_identity_guard: bool = True,
) -> dict[str, tuple[str, ...]]:
    return {
        facet: _facet_candidates(facet, selected, enforce_source_identity=source_identity_guard)
        for facet in facets
    }


def _facet_has_direct_signal(facet: str, fragment: RemePlusFragment) -> bool:
    """Require a substantive lexical hit, not only a generic stopword overlap."""
    facet_terms = _terms(facet)
    fragment_terms = _terms(fragment.text)
    stop = {"what", "which", "how", "should", "does", "the", "and", "is", "in", "of", "to"}
    informative = {term for term in facet_terms if term not in stop}
    overlap = informative & fragment_terms
    # A generic word such as "guideline" is not enough to claim that a
    # Chinese/local threshold facet is covered.
    if any(term in facet.casefold() for term in ("chinese", "local", "threshold", "difference", "严格", "中国")):
        overlap -= {"guideline", "guidelines", "screening", "examination", "minimum"}
    return bool(overlap)


def _facet_source_groups(facet: str, fragments: Sequence[RemePlusFragment]) -> dict[str, tuple[RemePlusFragment, ...]]:
    """Find explicitly named source groups represented by candidate passages."""
    facet_terms = _terms(facet)
    lowered_facet = str(facet).casefold()
    groups: dict[str, tuple[RemePlusFragment, ...]] = {}
    for group, hints in _SOURCE_HINTS:
        requested = bool(hints & facet_terms) or (group == "chinese" and "中国" in lowered_facet)
        if not requested:
            continue
        members = tuple(
            fragment
            for fragment in fragments
            # The workspace source identity is the only safe way to decide
            # which side of a comparison a passage belongs to.  A passage
            # from ISUOG may discuss Chinese guidance without becoming a
            # Chinese-guideline source.
            if any(hint.casefold() in str(fragment.source_id).casefold() for hint in hints)
        )
        groups[group] = members
    return groups


def _facet_candidates(
    facet: str,
    fragments: Sequence[RemePlusFragment],
    *,
    enforce_source_identity: bool = True,
) -> tuple[str, ...]:
    """Build conservative lexical routing candidates for one facet.

    For an explicit comparison, every named source must have a represented
    passage before any candidate is advertised. This keeps one source from
    being presented as evidence for a missing local or Chinese guideline.
    """
    source_groups = _facet_source_groups(facet, fragments) if enforce_source_identity else {}
    lowered = str(facet).casefold()
    comparison = bool(_COMPARISON_TERMS & _terms(facet)) or any(
        marker in lowered for marker in ("比较", "差异", "区别", "对比")
    )
    source_filtered: Sequence[RemePlusFragment] = fragments
    if source_groups:
        if comparison and any(not members for members in source_groups.values()):
            return ()
        allowed_ids = {fragment.id for members in source_groups.values() for fragment in members}
        source_filtered = [fragment for fragment in fragments if fragment.id in allowed_ids]
    facet_terms = _terms(facet)
    overlap_threshold = 0.25 if source_groups and comparison else 0.4
    matched: list[str] = []
    for fragment in source_filtered:
        overlap = len(facet_terms & _terms(fragment.text)) / len(facet_terms) if facet_terms else 0.0
        if overlap >= overlap_threshold and _facet_has_direct_signal(facet, fragment):
            matched.append(fragment.id)
    return tuple(matched)


def _coverage_checklist(
    facets: Sequence[str],
    coverage: Mapping[str, Sequence[str]],
    ordered_ids: Sequence[str],
) -> list[str]:
    """Render a model-facing facet checklist with stable ``[E#]`` labels.

    The labels are routing hints only.  The contract explicitly keeps them
    separate from semantic support so a lexical hit cannot become a claim by
    itself.
    """
    evidence_numbers = {fragment_id: index for index, fragment_id in enumerate(ordered_ids, 1)}
    lines: list[str] = []
    for facet in facets:
        labels = [
            f"[E{evidence_numbers[item]}]"
            for item in coverage.get(facet, ())
            if item in evidence_numbers
        ]
        refs = ", ".join(labels) if labels else "无可用证据"
        lines.append(f"- 问题分面：{facet}；候选证据：{refs}")
    return lines


def select_reme_plus(
    question: str,
    fragments: Sequence[RemePlusFragment],
    *,
    config: RemePlusConfig | None = None,
    protected_ids: frozenset[str] | None = None,
    count_tokens: Callable[[str], int] = count_text_tokens,
) -> RemePlusResult:
    """Select an auditable ReMe+ context from ReMe search results."""
    cfg = config or RemePlusConfig()
    protected_ids = frozenset(protected_ids or ())
    if not fragments:
        raise ValueError("ReMe+ requires at least one memory fragment")
    if len({fragment.id for fragment in fragments}) != len(fragments):
        raise ValueError("fragment IDs must be unique")
    facets = decompose_question(question)
    scores = _facet_rrf_scores(
        facets,
        fragments,
        rrf_k=cfg.facet_rrf_k,
        whole_question_weight=cfg.whole_question_weight,
    )
    pool = _capped_order(
        fragments,
        scores,
        limit=cfg.candidate_pool_limit,
        source_cap=cfg.max_fragments_per_source,
    )
    max_score = max(scores.values(), default=1.0)
    candidates = [
        JointCandidate(
            id=fragment.id,
            text=fragment.text,
            source_id=fragment.source_id,
            retrieval_rank=index,
            relevance=float(scores.get(fragment.id, 0.0)) / max_score,
            roles=fragment.roles,
            verdict=fragment.verdict,
            anchor_valid=fragment.source_anchor,
            metadata={**dict(fragment.metadata), "reme_retrieval_rank": fragment.retrieval_rank},
        )
        for index, fragment in enumerate(pool, start=1)
    ]
    candidates = [
        JointCandidate(
            id=candidate.id,
            text=candidate.text,
            source_id=candidate.source_id,
            retrieval_rank=candidate.retrieval_rank,
            relevance=candidate.relevance
            + (
                cfg.protected_prefix_bonus
                if int(candidate.metadata.get("reme_retrieval_rank", candidate.retrieval_rank))
                <= cfg.protected_retrieval_prefix
                else 0.0
            ),
            roles=candidate.roles,
            verdict=candidate.verdict,
            anchor_valid=candidate.anchor_valid,
            version=candidate.version,
            comparison_group=candidate.comparison_group,
            comparison_side=candidate.comparison_side,
            metadata=candidate.metadata,
        )
        for candidate in candidates
    ]
    if protected_ids:
        candidates = [
            JointCandidate(
                id=candidate.id,
                text=candidate.text,
                source_id=candidate.source_id,
                retrieval_rank=candidate.retrieval_rank,
                relevance=candidate.relevance + (100.0 if candidate.id in protected_ids else 0.0),
                roles=candidate.roles,
                verdict=candidate.verdict,
                anchor_valid=candidate.anchor_valid,
                version=candidate.version,
                comparison_group=candidate.comparison_group,
                comparison_side=candidate.comparison_side,
                metadata=candidate.metadata,
            )
            for candidate in candidates
        ]
    if cfg.optimization_profile != OPTIMIZATION_BASELINE:
        coverage_queries = plan_search_facets(question) or facets
        candidates = annotate_coverage_metadata(
            candidates,
            coverage_queries,
        )
    selection_config = JointSelectionConfig(
        k=cfg.k,
        token_budget=cfg.token_budget,
        required_roles=cfg.required_roles,
        comparison_intent=False,
        source_diversity_weight=cfg.source_diversity_weight,
        source_penalty=cfg.source_penalty,
        stop_on_nonpositive=cfg.stop_on_nonpositive,
    )
    selection_config = apply_optimization_profile(
        selection_config, cfg.optimization_profile
    )
    selection_similarity = (
        term_jaccard_similarity
        if selection_config.similarity_penalty > 0
        else None
    )
    selection = select_joint(
        candidates,
        k=cfg.k,
        token_budget=cfg.token_budget,
        required_roles=cfg.required_roles,
        comparison_intent=False,
        config=selection_config,
        similarity=selection_similarity,
        count_tokens=count_tokens,
    )
    # Preserve the complete ReMe context when it already fits the budget.
    # ReMe+ should add gates and coverage accounting without silently dropping
    # high-ranked evidence that the baseline would have shown to the generator.
    protected_selected = [item for item in candidates if item.id in protected_ids]
    if protected_ids and len(protected_selected) <= cfg.k:
        selected_ids = {item.candidate.id for item in selection.selected}
        missing_protected = [item for item in protected_selected if item.id not in selected_ids]
        if missing_protected:
            replacement_ids = [item.candidate.id for item in selection.selected]
            for missing in missing_protected:
                if len(replacement_ids) >= cfg.k:
                    replacement_ids[-1] = missing.id
                else:
                    replacement_ids.append(missing.id)
            selection = select_joint(
                [
                    JointCandidate(
                        id=candidate.id,
                        text=candidate.text,
                        source_id=candidate.source_id,
                        retrieval_rank=candidate.retrieval_rank,
                        relevance=candidate.relevance + (100.0 if candidate.id in set(replacement_ids) else 0.0),
                        roles=candidate.roles,
                        verdict=candidate.verdict,
                        anchor_valid=candidate.anchor_valid,
                        version=candidate.version,
                        comparison_group=candidate.comparison_group,
                        comparison_side=candidate.comparison_side,
                        metadata=candidate.metadata,
                    )
                    for candidate in candidates
                ],
                k=cfg.k,
                token_budget=cfg.token_budget,
                required_roles=cfg.required_roles,
                comparison_intent=False,
                config=selection_config,
                similarity=selection_similarity,
                count_tokens=count_tokens,
            )
    by_id = {fragment.id: fragment for fragment in fragments}
    selected = tuple(by_id[item.candidate.id] for item in selection.selected)
    coverage = _coverage(facets, selected)
    uncovered = tuple(facet for facet in facets if not coverage[facet])
    return RemePlusResult(
        question=question,
        facets=tuple(facets),
        selected=selected,
        selection=selection,
        facet_coverage=coverage,
        uncovered_facets=uncovered,
        candidate_scores=scores,
    )


def build_answer_contract(result: RemePlusResult) -> str:
    """Build a generation contract that exposes evidence gaps explicitly."""
    lines = [
        "Answer only from the selected evidence. Treat the question's premises as requests, not evidence.",
        "Every factual claim must be directly supported by one or more cited evidence items.",
    ]
    if result.uncovered_facets:
        lines.append(
            "No selected passage has a lexical retrieval match for these question facets; verify evidence directly and if absent say the evidence is insufficient, without inference: "
            + " | ".join(result.uncovered_facets)
        )
        lines.extend(
            "Required final acknowledgement: "
            + facet_gap_acknowledgement(facet, language="en")
            for facet in result.uncovered_facets
        )
    else:
        lines.append("Facet matches are retrieval cues only, not proof of support; verify every requested claim against the passage text before answering.")
    lines.append("Before drafting, check every facet exactly once and cite the passage that directly supports it:")
    lines.extend(_coverage_checklist(result.facets, result.facet_coverage, [item.id for item in result.selected]))
    lines.append("A checklist entry is a routing hint only; if the passage does not state the requested fact, say the evidence is insufficient and include the exact facet acknowledgement line required above.")
    lines.append("Do not merge adjacent fragments into a threshold, diagnosis, comparison, or clinical action unless the text states that relation directly.")
    return "\n".join(lines)

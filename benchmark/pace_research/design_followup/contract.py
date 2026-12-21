"""Separate retrieval-only expansions from the terms that reach native answer checks."""

from __future__ import annotations

import json
import re
from collections import Counter
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmark.pace_research.design_review.audit import (
    BASE,
    R2,
    REPO,
    digest,
    read,
    require,
)
from benchmark.pace_research.design_review.controls import (
    ANSWER,
    TEXT,
    FixedResponseKB,
    fixture_safety,
)
from benchmark.pace_research.design_review.paired import common_response
from benchmark.pace_research.design_review.sampling import (
    CACHE,
    PRE,
    exposure_inventory,
    fingerprint,
    text_key,
)
from prenatal_rag.application import run_qa
from prenatal_rag.application.coverage_ack import facet_gap_acknowledgement
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval.bm25 import Bm25Index, tokenize
from prenatal_rag.service import SearchRequest
from prenatal_rag.service.candidates import build_joint_candidates
from reme_pace_adapter.facets import decompose_question, plan_search_facets


def answer_projection(request, facet_ids):
    """Project only *after* the pool and selections have been frozen. Never rerun retrieval."""
    allowed = decompose_question(request.question)
    require(
        allowed
        and set(facet_ids) == set(request.all_queries())
        and request.queries == tuple(plan_search_facets(request.question)[1:]),
        "unexpected planned queries",
    )
    contract_request = replace(request, queries=tuple(allowed[1:]))
    require(
        set(contract_request.all_queries()) <= set(facet_ids),
        "missing original question attribution",
    )
    return contract_request, {q: facet_ids[q] for q in contract_request.all_queries()}


def _fixed(store):
    store.ingest_document("fixture", f"## Page 1\n\n{TEXT}\n", family_id="fixture")
    (chunk,) = store.iter_chunks()
    anchor = chunk.anchor_id
    question = "Which marker is stored in the fixture record?"
    main, probe = plan_search_facets(question)
    require(
        main == question and decompose_question(main) == (main,),
        "changed synthetic probe",
    )
    request = SearchRequest(question=question, queries=(probe,))
    pool = build_joint_candidates(
        chunks=[chunk],
        ranking=[anchor],
        conditions=request.conditions,
        conditions_by_anchor={anchor: []},
        source_roles=lambda _: frozenset({EvidenceRole.GUIDELINE}),
    )
    results = {}
    for coverage in ("covered", "missing"):
        keys = {str(anchor)}
        facets = {main: keys, probe: keys if coverage == "covered" else set()}
        output = {}
        for name, (req, routes) in (
            ("all", (request, facets)),
            ("projected", answer_projection(request, facets)),
        ):
            response = common_response(req, pool, [str(anchor)], routes)
            for extra in (False, True):
                answer = ANSWER + (
                    "\n" + facet_gap_acknowledgement(probe) if extra else ""
                )
                calls = []

                def generate(system, user):
                    calls.append(user)
                    return answer

                result = run_qa(
                    FixedResponseKB(store, response),
                    req,
                    generate=generate,
                    check_safety=fixture_safety,
                )
                output[name + ("_ack" if extra else "_plain")] = {
                    "calls": len(calls),
                    "outcome": type(result).__name__,
                    "reason": getattr(result, "reason", None),
                    "probe_in_first_prompt": probe in calls[0],
                    "answer_sha256": fingerprint(answer),
                    "evidence_sha256": fingerprint(response.evidence_block),
                }
        require(
            len({r["evidence_sha256"] for r in output.values()}) == 1,
            "changed evidence",
        )
        results[coverage] = output
    return {"question": main, "probe": probe, "answer": ANSWER, "results": results}


def _variants():
    for family in read(R2 / "dev_families.json")["records"]:
        for row in family["variants"]:
            yield family, row


def exposure_keys():
    keys, previous = exposure_inventory()
    require(
        previous == read(REPO / "docs/2026-12-20/v3/exposure.json"),
        "v3 exposure registry drift",
    )
    plans = {
        text_key(q) for _, v in _variants() for q in plan_search_facets(v["question"])
    }
    extra = plans - keys
    keys.update(extra)
    return keys, {
        "v3_normalized_texts": previous["distinct_normalized_strings"],
        "additional_R2_queries": len(extra),
        "distinct_normalized_strings": previous["distinct_normalized_strings"]
        + len(extra),
        "sorted_exclusion_keys_sha256": fingerprint(sorted(keys)),
        "semantic_isolation_verified": False,
    }


def _r2(store):
    rows = list(_variants())
    cache_paths = sorted(CACHE.glob("*.json")) + [PRE / "pre_facet_embeddings.json"]
    caches = {q["text"] for path in cache_paths for q in read(path)["facets"]}
    ev = {r["evidence_id"]: r for r in read(R2 / "evidence_candidates.json")["records"]}
    index = Bm25Index.from_store(store)
    chunks = list(store.iter_chunks())
    inventory = {token for c in chunks for token in tokenize(c.text)}
    totals = Counter()
    plans, details = set(), []
    for family, row in rows:
        question = row["question"]
        planned = plan_search_facets(question)
        probes = set(planned) - set(decompose_question(question))
        plans.update(planned)
        totals["uses_cjk"] += int(bool(re.search(r"[一-鿿]", question)))
        totals["questions_with_expansions"] += int(bool(probes))
        totals["added_query_occurrences"] += len(probes)
        totals["planned_query_occurrences"] += len(planned)
        tokens = set(tokenize(question))
        matching = tokens & inventory
        hits = index.search(question, k=8)
        ascii_hits = index.search(re.sub(r"[\u4e00-\u9fff]", " ", question), k=8)
        require(ascii_hits == hits, "non-ASCII tokens changed the ranking")
        totals["empty_lexical_ranking"] += int(not hits)
        totals["hits_using_only_numbers"] += int(
            bool(matching) and all(t.isdigit() for t in matching)
        )
        totals["identical_top8_scores_after_dropping_CJK"] += int(ascii_hits == hits)
        # Original development anchors are locators only. Do not score version
        # changes against an all-years index.
        temporal = "knowledge_cutoff_year" in row["known_conditions"]
        anchors = {
            int(ev[k]["evidence_store_anchor_id"])
            for k in family["candidate_evidence_ids"]
        }
        selected = {hit.chunk_id for hit in hits}
        if not temporal:
            totals["without_cutoff"] += 1
            totals["any_author_anchor_in_raw_top8"] += int(bool(anchors & selected))
            totals["all_author_anchors_in_raw_top8"] += int(anchors <= selected)
        details.append(
            {
                "id": row["draft_question_id"],
                "raw_bm25_hits": len(hits),
                "search_only": len(probes),
                "raw_top8_same_after_dropping_CJK": hits == ascii_hits,
                "matching_terms": len(matching),
                "numeric_matching_terms": sum(t.isdigit() for t in matching),
                "non_temporal_author_anchor_hits": None
                if temporal
                else len(anchors & selected),
            }
        )
    return {
        "scope": "R2_only_lexical_channel_no_RRF_no_clinical_recall",
        "indexed_chunks": len(chunks),
        "chunks_with_any_CJK_token": sum(
            any(not t.isascii() for t in tokenize(c.text)) for c in chunks
        ),
        "questions": len(rows),
        "unique_planned_strings": len(plans),
        "vector_cache_files": len(cache_paths),
        "cached_question_or_facet_text_matches": len(plans & caches),
        "summary": totals,
        "records": details,
    }


def run():
    db = BASE / "evidence.sqlite3"
    before = digest(db)
    with TemporaryDirectory() as tmp, EvidenceStore(Path(tmp) / "fixture") as store:
        fixed = _fixed(store)
    with EvidenceStore(BASE, read_only=True) as store:
        lexical = _r2(store)
    require(before == digest(db), "source store changed")
    return {
        "scope": "development_only_fixed_response_and_channel_diagnostics",
        "safety": "fixture_only",
        "external_calls": 0,
        "hidden_execution_allowed": False,
        "base_store_sha256": before,
        "retrieval_only_control": fixed,
        "R2": lexical,
        "minimum_exclusion_registry": exposure_keys()[1],
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))

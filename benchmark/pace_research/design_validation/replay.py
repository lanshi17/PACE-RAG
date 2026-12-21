"""Re-run native two-channel search and P/S/D up to the first call, on exposed R2 only."""

from __future__ import annotations

from collections import Counter
from dataclasses import replace

from benchmark.pace_research.design_followup import contract
from benchmark.pace_research.design_review import fidelity as f
from benchmark.pace_research.design_review.audit import (
    BASE,
    R2,
    digest,
    read,
    require,
    structured,
)
from benchmark.pace_research.design_review.controls import FixedResponseKB
from benchmark.pace_research.design_review.paired import common_response
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_review.selection import from_trace
from benchmark.pace_research.design_validation import encode, snapshots
from benchmark.pace_research.strong_simple_s import select_strong_simple
from prenatal_rag.application import Abstained, Reason, run_qa
from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.evidence.joint_selection import candidate_token_cost, _encoder
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import SearchRequest, search
from reme_pace_adapter.facets import decompose_question, plan_search_facets

ARMS = ("P", "S", "D")
CONTROLS = (
    "primary",
    "erased_vector",
    "no_expansion",
    "no_structured_facts",
    "fallback_roles",
)


def _first(view, request, pool, ids, facets):
    response = common_response(request, pool, ids, facets)
    calls = []

    def stop(system, user):
        calls.append(fingerprint([system, user]))
        return "INSUFFICIENT EVIDENCE"

    decision = run_qa(FixedResponseKB(view, response), request, generate=stop)
    direct = [i.anchor_id for i in response.items if i.direct_support]
    require(
        decision == Abstained(Reason.MODEL if direct else Reason.NO_EVIDENCE)
        and len(calls) == int(bool(direct)),
        "unexpected native decision",
    )
    return {
        "selected": list(map(int, ids)),
        "direct": list(map(int, direct)),
        "prompt": calls[0] if calls else None,
        "selection": response.fingerprint,
        "tokens": response.budget["evidence_block_tokens"],
    }


def _select(candidates):
    return {
        "P": f._select(candidates),
        "S": [x.id for x in select_strong_simple(candidates).kept],
        "D": [x.id for x in select_strong_simple(f._direct_first(candidates)).kept],
    }


def _probe(view, meta, req, ids, reserve, routes, *, fallback=False, expand=True):
    pool = f._build(
        view, view.chunks, ids, req.conditions, metadata=meta, reserves=reserve
    )
    if fallback:
        # Only absent roles change, never a verified case-data role.
        pool = [
            c
            if c.roles
            else replace(
                c,
                roles=f.CONFIG.required_roles,
                metadata={**c.metadata, "role_status": "unreviewed_dev_rule"},
            )
            for c in pool
        ]
    direct = f._direct(pool)
    feasible = sorted(
        int(c.id)
        for c in pool
        if c.id in direct and candidate_token_cost(c) <= req.token_budget
    )
    choices = _select(pool)
    if expand:
        req, routes = contract.answer_projection(req, routes)
    else:
        require(
            req.all_queries() == decompose_question(req.question),
            "unexpected reduced query plan",
        )
    arms = {k: _first(view, req, pool, choices[k], routes) for k in ARMS}
    for k in ("P", "D"):
        require(
            bool(feasible) == bool(arms[k]["direct"]),
            "direct-first reachability mismatch",
        )
    require(not arms["S"]["direct"] or arms["P"]["direct"], "S-only generation")
    for k in ("S", "D"):
        if choices["P"] == choices[k]:
            require(arms["P"] == arms[k], "equal packages produced different inputs")
    return {
        "available": feasible,
        "fallback_candidates": sum(
            c.metadata["role_status"] == "unreviewed_dev_rule" for c in pool
        ),
        "verdicts": dict(Counter(c.verdict.value for c in pool)),
        **arms,
    }


def _run_condition(inputs, query_vectors, req, name):
    request = req
    if name == "no_expansion":
        request = replace(req, queries=tuple(decompose_question(req.question)[1:]))
    if name == "no_structured_facts":
        request = replace(req, conditions=QueryConditions())

    def embed(q):
        return query_vectors[
            encode.erased(q) if name == "erased_vector" and q == req.question else q
        ]

    fallback = name == "fallback_roles"
    result = search(
        request,
        **inputs,
        embed_query=embed,
        source_roles=(lambda _: frozenset({EvidenceRole.GUIDELINE}))
        if fallback
        else None,
    )
    ids, reserve = from_trace(result.trace)
    recalls = [t for t in result.trace if t.get("stage") == "query_recall"]
    require(
        tuple(t["query"] for t in recalls) == request.all_queries()
        and all(
            t["rrf_k"] == 60
            and t["channel_presence"] == {"bm25": True, "vector": True, "graph": False}
            and len(t["channel_top_ids"]["vector"]) == 8
            and len(t["channel_top_ids"]["bm25"]) <= 8
            and len(t["fused_candidate_ids"]) == 8
            for t in recalls
        ),
        "channel or depth drift",
    )
    routes = {t["query"]: set(map(str, t["fused_candidate_ids"])) for t in recalls}
    view = inputs["store"]
    primary = recalls[0]["channel_top_ids"]
    if name == "erased_vector":
        # Independent negative control, without feeding a modified string to the answer contract.
        require(
            inputs["bm25"].search(req.question, k=8)
            == inputs["bm25"].search(encode.erased(req.question), k=8),
            "lexical ranking changed after deleting CJK",
        )
    probe = _probe(
        view,
        inputs["metadata"],
        request,
        ids,
        reserve,
        routes,
        fallback=fallback,
        expand=name != "no_expansion",
    )
    require(
        probe["P"]["selected"] == [int(i.anchor_id) for i in result.items]
        and probe["P"]["direct"]
        == [int(i.anchor_id) for i in result.items if i.direct_support],
        "native P or role eligibility changed in reconstruction",
    )
    # Direction, query and expanded query identities are retained in a sealed digest.
    return {
        "bm25": primary["bm25"],
        "vector": primary["vector"],
        "fused": recalls[0]["fused_candidate_ids"],
        "other_queries_sha256": fingerprint(recalls[1:]),
        "query_count": len(recalls),
        "pool": ids,
        "reserves": sorted(reserve),
        **probe,
    }


def _case(inputs, query_vectors, req):
    results = {
        name: _run_condition(inputs, query_vectors, req, name) for name in CONTROLS
    }
    original = results["primary"]
    for name in ("no_structured_facts", "fallback_roles"):
        require(
            all(
                original[k] == results[name][k]
                for k in (
                    "bm25",
                    "vector",
                    "fused",
                    "pool",
                    "reserves",
                    "other_queries_sha256",
                )
            ),
            "fixed-pool intervention leaked upstream",
        )
    require(
        original["other_queries_sha256"]
        == results["erased_vector"]["other_queries_sha256"]
        and original["bm25"] == results["erased_vector"]["bm25"]
        and all(
            original[k] == results["no_expansion"][k]
            for k in ("bm25", "vector", "fused")
        ),
        "non-target query or ranking changed",
    )
    if req.conditions == QueryConditions():
        require(
            original == results["no_structured_facts"],
            "empty-input control changed the response",
        )
    if req.all_queries() == decompose_question(req.question):
        require(
            original == results["no_expansion"],
            "identical retrieval contract changed the response",
        )
    return results


def inputs_for_case(row):
    facts = row["known_conditions"]
    query = row["question"]
    return SearchRequest(
        question=query,
        queries=tuple(plan_search_facets(query)[1:]),
        conditions=structured(facts),
        as_of_year=facts.get("knowledge_cutoff_year"),
    )


def run_model(name, directory=encode.CACHE):
    require(_encoder() is not None, "exact tokenizer cache required")
    vectors, query_vectors, manifest = encode.load(name, directory)
    before = digest(BASE / "evidence.sqlite3")
    engines, views, records = {}, {}, {}
    with EvidenceStore(BASE, read_only=True) as store:
        for year in (None, 2020, 2024):
            view, meta, stats = snapshots.make(store, year)
            engines[year] = snapshots.engine(view, meta, vectors)
            views[str(year)] = stats
        for _, row in contract._variants():
            req = inputs_for_case(row)
            k = row["draft_question_id"]
            require(k not in records, "duplicate R2 question")
            record = _case(engines[req.as_of_year], query_vectors, req)
            if req.as_of_year is not None:
                # Deliberate pollution control. Keep the as-of field unchanged.
                record["all_years"] = _run_condition(
                    engines[None], query_vectors, req, "primary"
                )
                for name_, result in record.items():
                    if name_ != "all_years":
                        allowed = engines[req.as_of_year]["store"].conditions
                        require(
                            all(
                                set(result[key]) <= allowed.keys()
                                for key in ("bm25", "vector", "fused", "pool")
                            ),
                            "future or undated content leaked into screened index",
                        )
            records[k] = record
    require(
        len(records) == 27 and before == digest(BASE / "evidence.sqlite3"),
        "store or case drift",
    )
    return manifest, views, records


def targets():
    """Read author locators only for scoring completed diagnostic traces."""
    evidence = {
        r["evidence_id"]: r for r in read(R2 / "evidence_candidates.json")["records"]
    }
    result = {}
    for family, row in contract._variants():
        cutoff = row["known_conditions"].get("knowledge_cutoff_year")
        targets = [evidence[e] for e in family["candidate_evidence_ids"]]
        anchors = {
            int(t["evidence_store_anchor_id"])
            for t in targets
            if cutoff is None or int(t["document_version"]) <= cutoff
        }
        require(anchors, "missing author locator")
        result[row["draft_question_id"]] = (anchors, cutoff)
    return result

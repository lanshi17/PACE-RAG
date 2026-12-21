"""Test whether reaching the first generator can distinguish P from a direct-first simple policy.

Replay only previously exposed pools. Every attempted generation is an in-memory stop signal.
"""

from __future__ import annotations

import json
import shutil
from collections import Counter
from dataclasses import replace
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from benchmark.common.embeddings import decode_vector
from benchmark.pace_research.design_followup.contract import answer_projection
from benchmark.pace_research.design_review import fidelity as f
from benchmark.pace_research.design_review.audit import (
    BASE,
    OVERLAY,
    R2,
    REPLAY,
    REPO,
    digest,
    load_bundle,
    read,
    require,
    rows,
    structured,
)
from benchmark.pace_research.design_review.controls import FixedResponseKB
from benchmark.pace_research.design_review.paired import common_response
from benchmark.pace_research.design_review.sampling import PRE, fingerprint
from benchmark.pace_research.design_review.selection import from_trace
from benchmark.pace_research.service_facet_replay import (
    DEFAULT_CACHE,
    DEFAULT_CASES,
    DEFAULT_VDB,
)
from benchmark.pace_research.strong_simple_s import select_strong_simple
from prenatal_rag.applicability import Applicability
from prenatal_rag.application import Abstained, Reason, run_qa
from prenatal_rag.conditions import parse_query_conditions
from prenatal_rag.evidence.joint_selection import (
    JointCandidate,
    _encoder,
    candidate_token_cost,
    objective_value,
)
from prenatal_rag.evidence.metadata import load_metadata
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import Bm25Index, OverlapBridge, VectorIndex
from prenatal_rag.service import SearchRequest, search
from reme_pace_adapter.facets import plan_search_facets

CONFIG = f.CONFIG
SWITCHES = {
    "P": CONFIG,
    "without_role_coverage": f.NO_ROLE_REWARD,
    "without_primary_bonus": replace(CONFIG, primary_bonus=0),
    "without_both": replace(f.NO_ROLE_REWARD, primary_bonus=0),
    "without_similarity": f.NO_SIMILARITY,
}


def _first_gain(pool, direct):
    """Check the proof assumptions against each pool and actual first-step objective."""
    require(
        CONFIG.required_roles == {EvidenceRole.GUIDELINE}
        and not CONFIG.comparison_intent
        and all(0 <= c.relevance <= 1 for c in pool),
        "outside the baseline one-role bound",
    )
    by_id = {c.id: c for c in pool}
    feasible = set()
    empty = objective_value([], candidates=by_id, config=CONFIG)
    for c in pool:
        if candidate_token_cost(c) > CONFIG.token_budget:
            continue
        gain = objective_value([c.id], candidates=by_id, config=CONFIG) - empty
        if c.id in direct:
            require(gain >= 107.4 - 1e-8, "direct gain below its bound")
            feasible.add(c.id)
        else:
            require(gain <= 2.9 + 1e-8, "background gain above its bound")
    return feasible


def _simple(candidates, cap):
    return [c.id for c in select_strong_simple(candidates, max_per_source=cap).kept]


def capacity_control():
    """Identical call eligibility need not imply identical direct evidence."""
    pool = [
        JointCandidate(
            id=str(i),
            text=word,
            source_id="same",
            retrieval_rank=i,
            relevance=1.0,
            roles=CONFIG.required_roles,
            verdict=Applicability.APPLICABLE,
        )
        for i, word in enumerate(("green", "blue", "purple"), 1)
    ]
    direct = f._direct(pool)
    full = f._select(pool)
    capped, uncapped = (_simple(f._direct_first(pool), limit) for limit in (2, 0))
    require(
        _first_gain(pool, direct) == direct == set(full) == set(uncapped)
        and len(capped) == 2
        and len(full) == 3,
        "source capacity control did not separate direct sets",
    )
    return {
        "artificial": True,
        "P": full,
        "D": capped,
        "D_no_cap": uncapped,
        "costs": list(map(candidate_token_cost, pool)),
    }


def _route(response, direct):
    """Map display positions back to anchor IDs so mere renumbering does not change a set."""
    indices = response.trace[-1]["facet_evidence_indices"]
    by_index = {item.index: item.anchor_id for item in response.items}
    require(
        {item.anchor_id for item in response.items if item.direct_support}
        == set(direct),
        "item flag and direct bucket disagree",
    )
    routed = {
        q: sorted(by_index[i] for i in indices[q]) for q in response.coverage.facets
    }
    usable = {q: [key for key in ids if key in direct] for q, ids in routed.items()}
    explicit = sorted(q for q, ids in routed.items() if not ids)
    require(explicit == sorted(response.coverage.uncovered_facets), "unexplained gap")
    return {
        "routes": routed,
        "direct_routes": usable,
        "gaps": explicit,
        "only_indirect": sorted(q for q in routed if routed[q] and not usable[q]),
    }


def _probe(store, request, facets, pool, *, project=False):
    require(
        request.token_budget == CONFIG.token_budget
        and request.k == CONFIG.k
        and not request.comparison_intent
        and request.comparison is None
        and request.required_roles == CONFIG.required_roles,
        "search protocol drift",
    )
    direct = f._direct(pool)
    feasible = _first_gain(pool, direct)
    selected = {key: f._select(pool, cfg) for key, cfg in SWITCHES.items()}
    first = f._direct_first(pool)
    selected.update(
        S=_simple(pool, 2),
        S_no_cap=_simple(pool, 0),
        D=_simple(first, 2),
        D_no_cap=_simple(first, 0),
    )
    # Reorder only the original S package, preserving every ID and the complete selection cost.
    selected["S_reorder_only"] = sorted(
        selected["S"], key=lambda key: key not in direct
    )
    for policy in ("P", "S", "D"):
        # Drop other items, then independently restore the common retrieval order.
        # Neither operation adds a direct item that the arm did not select.
        kept = [key for key in selected[policy] if key in direct]
        selected[policy + "_direct_only"] = kept
        selected[policy + "_canonical"] = [c.id for c in first if c.id in kept]
    views = {}
    prompts = {}
    for policy, ids in selected.items():
        calls = []

        def stop(system, user):
            calls.append(fingerprint([system, user]))
            return "INSUFFICIENT EVIDENCE"

        response = common_response(request, pool, ids, facets)
        decision = run_qa(FixedResponseKB(store, response), request, generate=stop)
        dc = [i for i in ids if i in direct]
        require(
            decision == Abstained(Reason.MODEL if dc else Reason.NO_EVIDENCE)
            and len(calls) == int(bool(dc)),
            "native eligibility differs from direct support",
        )
        if policy in ("P", "D", "D_no_cap"):
            require(
                bool(dc) == bool(feasible),
                "counterexample to the single-role reachability bound",
            )
        require(
            prompts.setdefault(tuple(ids), tuple(calls)) == tuple(calls),
            "identical IDs changed the actual first prompt",
        )
        views[policy] = {
            "ids": ids,
            "direct": dc,
            "prompt": calls[0] if calls else None,
            "tokens": response.budget["evidence_block_tokens"],
            "other": [i for i in ids if i not in direct],
            "response": response.fingerprint,
            **_route(response, dc),
        }
        if project and policy in ("P", "S", "D"):
            req, routes = answer_projection(request, facets)
            probes = set(facets) - set(routes)
            projected = common_response(req, pool, ids, routes)
            require(
                projected.items == response.items
                and projected.evidence_block == response.evidence_block,
                "projection changed selected evidence",
            )
            old = views[policy]["prompt"]
            calls.clear()
            other = run_qa(FixedResponseKB(store, projected), req, generate=stop)
            require(
                other == decision and len(calls) == int(bool(dc)),
                "projection changed eligibility",
            )
            changed = bool(calls and calls[0] != old)
            require(changed == bool(probes and dc), "unexpected first-prompt exposure")
            views[policy]["contract"] = {
                "projected_prompt": calls[0] if calls else None,
                "projected_response": projected.fingerprint,
                "changed": changed,
                "probes": len(probes),
                "added_digits": int(
                    any(
                        set(re.findall(r"[0-9]+", q))
                        - set(re.findall(r"[0-9]+", request.question))
                        for q in probes
                    )
                ),
                "probe_without_direct": sum(
                    not views[policy]["direct_routes"][q] for q in probes
                ),
            }
    require(
        set(views["S"]["ids"]) == set(views["S_reorder_only"]["ids"])
        and bool(views["S"]["direct"]) == bool(views["S_reorder_only"]["direct"]),
        "post-selection control changed membership or call eligibility",
    )
    require(not views["S"]["direct"] or views["P"]["direct"], "S-only eligibility")
    for arm in ("S", "D"):
        if set(views[arm]["direct"]) == set(views["P"]["direct"]):
            require(
                views[arm + "_canonical"] == views["P_canonical"],
                "canonical difference",
            )
    return {"candidates": len(pool), "feasible": sorted(feasible), "policies": views}


def summarize(records):
    """Distinguish an order change, a change in the directly usable IDs, and a first-call change."""
    require(records, "empty diagnostic panel")
    pairs = [r["policies"] for r in records.values()]
    out = {
        "questions": len(pairs),
        "candidate_occurrences": sum(r["candidates"] for r in records.values()),
        "feasible_direct_counts": Counter(
            str(len(r["feasible"])) for r in records.values()
        ),
        "first_calls": {},
        "contrasts": {},
        "records_sha256": fingerprint(records),
    }
    for policy in pairs[0]:
        out["first_calls"][policy] = sum(bool(r[policy]["prompt"]) for r in pairs)
    for baseline, alternate in [
        *(("P", k) for k in (*SWITCHES, "D", "S") if k != "P"),
        ("S", "S_reorder_only"),
        ("S", "S_no_cap"),
        ("S", "D"),
        ("D", "D_no_cap"),
        ("without_role_coverage", "without_both"),
    ]:
        c = Counter()
        for row in pairs:
            a, b = row[baseline], row[alternate]
            x, y = bool(a["prompt"]), bool(b["prompt"])
            c.update(
                same_eligibility=x == y,
                baseline_only=x and not y,
                alternate_only=y and not x,
                different_ordered_ids=a["ids"] != b["ids"],
                different_sets=set(a["ids"]) != set(b["ids"]),
                both_reached=x and y,
                both_different_direct_sets=x
                and y
                and set(a["direct"]) != set(b["direct"]),
                both_different_direct_order_or_set=x
                and y
                and a["direct"] != b["direct"],
                both_different_actual_prompts=x and y and a["prompt"] != b["prompt"],
                both_same_length_in_tokens=x and y and a["tokens"] == b["tokens"],
            )
            if baseline == "P" and alternate in {"S", "D"} and x and y:
                same_others = set(a["other"]) == set(b["other"])
                c.update(
                    both_different_other_sets=not same_others,
                    both_same_other_set_different_order=same_others
                    and a["other"] != b["other"],
                    both_different_route_sets=a["routes"] != b["routes"],
                    both_different_direct_route_sets=a["direct_routes"]
                    != b["direct_routes"],
                    both_different_only_indirect_facets=a["only_indirect"]
                    != b["only_indirect"],
                    both_different_explicit_gaps=a["gaps"] != b["gaps"],
                    both_different_direct_only_prompts=(
                        row["P_direct_only"]["prompt"]
                        != row[alternate + "_direct_only"]["prompt"]
                    ),
                    both_different_canonical_prompts=(
                        row["P_canonical"]["prompt"]
                        != row[alternate + "_canonical"]["prompt"]
                    ),
                    both_different_response=a["response"] != b["response"],
                )
        out["contrasts"][baseline + "_vs_" + alternate] = c
    out["facets_on_reached_questions"] = {
        arm: {
            "all": sum(len(r[arm]["routes"]) for r in pairs if r[arm]["prompt"]),
            "explicit_gap": sum(len(r[arm]["gaps"]) for r in pairs if r[arm]["prompt"]),
            "covered_without_direct": sum(
                len(r[arm]["only_indirect"]) for r in pairs if r[arm]["prompt"]
            ),
            "covered_with_direct": sum(
                bool(ids)
                for r in pairs
                if r[arm]["prompt"]
                for ids in r[arm]["direct_routes"].values()
            ),
        }
        for arm in ("P", "S", "D")
    }
    if "contract" in pairs[0]["P"]:
        plans = [v["P"]["contract"] for v in pairs]
        out["answer_contract"] = {
            "questions_with_expansion": sum(bool(x["probes"]) for x in plans),
            "questions_with_new_digit_strings": sum(x["added_digits"] for x in plans),
            "expansion_occurrences": sum(x["probes"] for x in plans),
            "reached": {},
        }
        for policy in ("P", "S", "D"):
            actual = [v[policy]["contract"] for v in pairs if v[policy]["prompt"]]
            out["answer_contract"]["reached"][policy] = {
                "changed_first_prompt": sum(x["changed"] for x in actual),
                "questions_with_new_digit_strings": sum(
                    x["added_digits"] for x in actual
                ),
                "expansion_occurrences": sum(x["probes"] for x in actual),
                "expanded_facets_without_direct": sum(
                    x["probe_without_direct"] for x in actual
                ),
                "different_projected_prompts_vs_P_on_joint": sum(
                    v["P"]["contract"]["projected_prompt"]
                    != v[policy]["contract"]["projected_prompt"]
                    for v in pairs
                    if v["P"]["prompt"] and v[policy]["prompt"]
                ),
            }
    return out


def _historical(store):
    vdb = REPO / DEFAULT_VDB
    kv = vdb.with_name("kv_store_text_chunks.json")
    projection = {
        str(r["__id__"]): str(r.get("content", "")) for r in read(vdb)["data"]
    }
    projection.update(
        {
            str(k): str(v.get("content", "") if isinstance(v, dict) else v)
            for k, v in read(kv).items()
        }
    )
    meta = load_metadata(f.META, store=store)
    engine = dict(
        store=store,
        metadata=meta,
        bm25=Bm25Index.from_store(store),
        bridge=OverlapBridge.build(projection, store),
        vectors=VectorIndex.from_vdb_json(vdb),
    )
    inputs = read(REPO / "docs/2026-12-20/v3/fidelity.json")
    previous = inputs["isolated_condition_index_rebuild"]["service_replication"]
    for path, expected in {
        **inputs["inputs_sha256"],
        **previous["inputs_sha256"],
    }.items():
        require(digest(REPO / path) == expected, "pre-v4 input drift")
    chunks = list(store.iter_chunks())
    reference = {r["question_id"]: from_trace(r["trace"]) for r in read(REPLAY)["rows"]}
    changes, structured_records, panels = {}, {}, {}
    for row in read(R2.parent / "condition_pairs.json"):
        key = row["question_id"].split("-cp-")[0]
        changes.setdefault(key, {})[row["variant_role"]] = parse_query_conditions(
            row["question"]
        )
    require(
        len(changes) == 15
        and all(set(v) == {"matched", "mismatched"} for v in changes.values()),
        "GA intervention roster drift",
    )
    for name, cases, cache, n in (
        ("development50", REPO / DEFAULT_CASES, REPO / DEFAULT_CACHE, 50),
        (
            "exposed_PRE12",
            PRE / "pre_cases.jsonl",
            PRE / "pre_facet_embeddings.json",
            12,
        ),
    ):
        data = read(cache)
        require(data["cases_sha256"] == digest(cases), "unmatched vector cache")
        vectors = {
            r["text"]: decode_vector(data["vectors"][r["facet_id"]])
            for r in data["facets"]
        }
        records = {}
        for row in rows(cases):
            qid, query = row["question_id"], row["question"]
            request = SearchRequest(
                question=query, queries=tuple(plan_search_facets(query)[1:])
            )
            response = search(request, **engine, embed_query=vectors.__getitem__)
            ids, reserves = from_trace(response.trace)
            if name == "development50":
                require(
                    (ids, reserves) == reference[qid], "nonidentical historical ranking"
                )
            facets = {
                t["query"]: set(map(str, t["fused_candidate_ids"]))
                for t in response.trace
                if t.get("stage") == "query_recall"
            }
            for condition, facts in {
                "original_empty": request.conditions,
                **changes.get(qid, {}),
            }.items():
                pool = f._build(
                    store, chunks, ids, facts, metadata=meta, reserves=reserves
                )
                result = _probe(
                    store,
                    replace(request, conditions=facts),
                    facets,
                    pool,
                    project=True,
                )
                if condition == "original_empty":
                    require(
                        result["policies"]["P"]["ids"]
                        == [x.anchor_id for x in response.items],
                        "native P selection mismatch",
                    )
                    records[qid] = result
                else:
                    structured_records[qid + "/" + condition] = result
        require(len(records) == n, "missing historical cases")
        panels[name] = summarize(records)
        panels[name]["questions_with_CJK"] = sum(
            bool(re.search(r"[\u4e00-\u9fff]", r["question"])) for r in rows(cases)
        )
        require(
            panels[name]["candidate_occurrences"]
            == previous[name]["candidate_occurrences"],
            "changed archived pool length",
        )
    require(len(structured_records) == 30, "missing controlled comparisons")
    panels["same_15_original_pools_two_GA_inputs"] = summarize(structured_records)
    return panels


def _r2(store):
    bundle = load_bundle(R2)
    ev = {r["evidence_id"]: r for r in bundle["evidence"]["records"]}
    meta = load_metadata(f.META, store=store)
    records, chunks = {}, list(store.iter_chunks())
    for family in bundle["dev"]["records"]:
        for variant in family["variants"]:
            facts = variant["known_conditions"]
            ids = sorted(
                {
                    int(ev[eid]["evidence_store_anchor_id"])
                    for eid in family["candidate_evidence_ids"]
                    if int(ev[eid]["document_version"])
                    <= facts.get("knowledge_cutoff_year", 9999)
                }
            )
            query = variant["question"]
            request = SearchRequest(question=query, conditions=structured(facts))
            pool = f._build(store, chunks, ids, request.conditions, metadata=meta)
            records[variant["draft_question_id"]] = _probe(
                store, request, {query: set(map(str, ids))}, pool
            )
    require(len(records) == 27, "R2 fixed-pool roster drift")
    return summarize(records)


def run():
    require(_encoder() is not None, "cached tokenizer required for budget tests")
    before = {p: digest(p / "evidence.sqlite3") for p in (BASE, OVERLAY)}
    with TemporaryDirectory() as tmp:
        root = Path(tmp) / "index"
        shutil.copytree(OVERLAY, root)
        with EvidenceStore(root) as writable:
            writable.build_condition_index()
        with (
            EvidenceStore(root, read_only=True) as rebuilt,
            EvidenceStore(BASE, read_only=True) as base,
        ):
            f.check_index(base)
            f.check_index(rebuilt)
            panels = _historical(rebuilt)
            panels["R2_author_anchors_year_screen_only"] = _r2(base)
    require(
        all(digest(p / "evidence.sqlite3") == h for p, h in before.items()),
        "store changed",
    )
    return {
        "scope": "exposed_development_only_no_answers_no_medical_judgments",
        "external_calls": 0,
        "old_store_digests_unchanged": True,
        "cost_rule": "rendered_E99_plus_two_and_full_block_check",
        "single_role_lower_vs_other_upper_first_gain": [107.4, 2.9],
        "selection_counterexample": capacity_control(),
        "panels": panels,
        "hidden_execution_allowed": False,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))

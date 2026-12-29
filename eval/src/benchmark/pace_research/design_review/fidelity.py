"""Development-only tests of the shared P/S evidence path, stopping at the first generation call."""

from __future__ import annotations

import hashlib
import json
import shutil
from collections import Counter, defaultdict
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmark.common.embeddings import decode_vector
from benchmark.pace_research.design_review.audit import (
    BASE,
    OVERLAY,
    R2,
    REPLAY,
    REPO,
    bindings,
    digest,
    load_bundle,
    read,
    require,
    rows,
    structured,
)
from benchmark.pace_research.design_review.controls import FixedResponseKB
from benchmark.pace_research.design_review.paired import common_response
from benchmark.pace_research.design_review.sampling import PRE
from benchmark.pace_research.design_review.selection import from_trace
from benchmark.pace_research.service_facet_replay import DEFAULT_CACHE, DEFAULT_CASES, DEFAULT_VDB
from benchmark.pace_research.strong_simple_s import select_strong_simple
from prenatal_rag.applicability import Applicability
from prenatal_rag.application import Abstained, Reason, run_qa
from prenatal_rag.application.prompt import generation_messages
from prenatal_rag.conditions import parse_query_conditions
from prenatal_rag.conditions.extract import extract_conditions
from prenatal_rag.conditions.filter import QueryConditions, classify, classify_text
from prenatal_rag.evidence.coverage_balance import term_jaccard_similarity
from prenatal_rag.evidence.joint_selection import (
    ComparisonRequirement,
    JointCandidate,
    JointSelectionConfig,
    _encoder,
    candidate_bucket,
    candidate_token_cost,
    select_joint,
)
from prenatal_rag.evidence.metadata import load_metadata
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import Bm25Index, OverlapBridge, VectorIndex
from prenatal_rag.service import SearchRequest, search
from prenatal_rag.service.candidates import build_joint_candidates
from prenatal_rag.service.contracts import DEFAULT_REQUIRED_ROLES
from pace_runtime.facets import plan_search_facets

META = REPO / "eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata"
CONFIG = JointSelectionConfig(k=16, token_budget=8192, required_roles=DEFAULT_REQUIRED_ROLES)
NO_ROLE_REWARD = replace(CONFIG, role_weight=0, missing_role_penalty=0)
NO_SIMILARITY = replace(CONFIG, similarity_penalty=0)


def _select(pool, config=CONFIG, comparison=None):
    result = select_joint(
        pool,
        k=config.k,
        token_budget=config.token_budget,
        required_roles=config.required_roles,
        config=config,
        comparison=comparison,
        similarity=term_jaccard_similarity,
    )
    return [item.candidate.id for item in result.selected]


def switch_controls():
    """Positive and stable controls on artificial English tokens, no clinical examples."""
    require(_encoder() is not None, "exact cached tokenizer required")
    output = {}
    both = ComparisonRequirement({"group": ("A", "B")}, relations_verified=True, basis="fixture")
    compare = replace(CONFIG, comparison_intent=True)
    for label, role_size, side_size in (("tight", 4200, 3000), ("ample", 50, 50)):
        role = [
            JointCandidate(
                str(i),
                (word + " ") * role_size,
                word,
                i,
                relevance=(3 - i) / 2,
                roles=CONFIG.required_roles,
                verdict=status,
                metadata={"facet_reserve": i == 1},
            )
            for i, (word, status) in enumerate(
                [("green", Applicability.UNKNOWN), ("blue", Applicability.APPLICABLE)], 1
            )
        ]
        sides = [
            JointCandidate(
                str(i),
                (word + " ") * side_size,
                word,
                i,
                relevance=(4 - i) / 3,
                roles=CONFIG.required_roles,
                verdict=Applicability.APPLICABLE,
                comparison_group="group",
                comparison_side=side,
            )
            for i, (word, side) in enumerate([("green", "A"), ("blue", "A"), ("purple", "B")], 1)
        ]
        output[label] = {
            "role_costs": list(map(candidate_token_cost, role)),
            "role_on": _select(role),
            "role_off": _select(role, NO_ROLE_REWARD),
            "comparison_costs": list(map(candidate_token_cost, sides)),
            "comparison_on": _select(sides, compare, both),
            "comparison_off": _select(
                sides, replace(compare, comparison_bonus=0, missing_comparison_penalty=0), both
            ),
        }
    return output


def _direct(pool) -> set:
    return {
        c.id
        for c in pool
        if candidate_bucket(c, required_roles=CONFIG.required_roles) is EvidenceBucket.PRIMARY_SUPPORT
    }


def _direct_first(pool):
    eligible = _direct(pool)
    ordered = sorted(pool, key=lambda c: (c.id not in eligible, c.retrieval_rank))
    return [replace(c, retrieval_rank=i) for i, c in enumerate(ordered, 1)]


def _simple_diagnostics(pool):
    """Keep the signed S intact. Contrast cap removal and stable eligibility-first ranking."""
    eligible = _direct(pool)
    ranked = _direct_first(pool)
    counts = {}
    for name, source, cap in (
        ("no_cap", pool, 0),
        ("direct_first", ranked, 2),
        ("direct_first_no_cap", ranked, 0),
    ):
        items = select_strong_simple(source, max_per_source=cap).kept
        counts[f"S_{name}_any_direct_selected"] = bool(eligible.intersection(c.id for c in items))
    return counts


def _probe(store, pool, request, facets):
    """Check actual call eligibility. Never interpret the forced stop text as an outcome."""
    direct = _direct(pool)
    selected = {"P": _select(pool), "S": [c.id for c in select_strong_simple(pool).kept]}
    calls = defaultdict(list)
    for arm, ids in selected.items():
        response = common_response(request, pool, ids, facets)

        def stop(system, user):
            calls[arm].append((system, user))
            return "INSUFFICIENT EVIDENCE"

        decision = run_qa(FixedResponseKB(store, response), request, generate=stop)
        reached = bool(direct.intersection(ids))
        require(
            len(calls[arm]) == int(reached)
            and decision == Abstained(Reason.MODEL if reached else Reason.NO_EVIDENCE),
            "unexpected native call eligibility or stop reason",
        )
    if selected["P"] == selected["S"]:
        require(calls["P"] == calls["S"], "unequal actual prompts under identical evidence")
    return {
        "verdicts": [c.verdict.value for c in pool],
        "eligible_in_pool": sorted(direct),
        "selected": selected,
        "eligible_selected": {arm: sorted(direct.intersection(ids)) for arm, ids in selected.items()},
        "generation_reached": {arm: bool(calls[arm]) for arm in "PS"},
        "prompt_hash": {arm: hashlib.sha256(json.dumps(calls[arm]).encode()).hexdigest() for arm in "PS"},
    }


def _build(store, chunks, ids, conditions, *, metadata, reserves=frozenset()):
    pool = build_joint_candidates(
        chunks=chunks,
        ranking=ids,
        conditions=conditions,
        conditions_by_anchor={a: store.conditions_for(a) for a in ids},
        metadata=metadata,
        facet_reserve_ids=reserves,
    )
    require([c.id for c in pool] == list(map(str, ids)), "missing candidate in fixed pool")
    return pool


def _r2(store, meta):
    """The handpicked anchors are a diagnostic challenge, never a retrieval result."""
    bundle = load_bundle(R2)
    chunks = list(store.iter_chunks())
    evidence = {r["evidence_id"]: r for r in bundle["evidence"]["records"]}
    seen = {int(r["evidence_store_anchor_id"]) for r in evidence.values()}
    rows = {}
    for f in bundle["dev"]["records"]:
        if not f["variants"]:
            continue
        declared = [evidence[k] for k in f["candidate_evidence_ids"]]
        records = {}
        for variant in f["variants"]:
            facts = variant["known_conditions"]
            # Screening on document year is for the worksheet only. It does not establish validity.
            ids = sorted(
                {
                    int(r["evidence_store_anchor_id"])
                    for r in declared
                    if int(r["document_version"]) <= facts.get("knowledge_cutoff_year", 9999)
                }
            )
            request = SearchRequest(question=variant["question"], conditions=structured(facts))
            pool = _build(store, chunks, ids, request.conditions, metadata=meta)
            result = _probe(store, pool, request, {request.question: set(map(str, ids))})
            no_cap = select_strong_simple(pool, max_per_source=0)
            records[variant["variant_type"]] = {
                "candidate_ids": ids,
                "pack_cost_all": sum(map(candidate_token_cost, pool)),
                "P": result["selected"]["P"],
                "S": result["selected"]["S"],
                "S_no_source_cap": [c.id for c in no_cap.kept],
                "direct_in_pool": result["eligible_in_pool"],
                "generation_reached": result["generation_reached"],
            }
        require(records["base"] == records["invariant_control"], "fixed-pool paraphrase drift")
        rows[f["scenario_family_id"]] = records
    return {
        "scope": "fixed_author_anchors_ordered_by_id_no_retrieval_no_temporal_claim",
        "unique_anchors": len(seen),
        "role_status": Counter(meta.role_for(meta.source_of_anchor[a], a)[1] for a in seen),
        "with_version_exclusion": sum(bool(meta.version_for(meta.source_of_anchor[a], a)) for a in seen),
        "reached_per_arm": {
            arm: sum(v["generation_reached"][arm] for family in rows.values() for v in family.values())
            for arm in "PS"
        },
        "families": rows,
        "excerpt_checks": _excerpt_checks(store, bundle, evidence),
    }


def _excerpt_checks(store, bundle, evidence):
    """Only compare classifier outputs. Never index or present the constructed controls as sources."""
    by_family = {f["scenario_family_id"]: f for f in bundle["dev"]["records"] if f["variants"]}
    controls = {}
    total = different = 0
    for fid, row in by_family.items():
        facts = {v["variant_type"]: structured(v["known_conditions"]) for v in row["variants"]}
        for eid in row["candidate_evidence_ids"]:
            item = evidence[eid]
            text = item["excerpt"]
            conds = store.conditions_for(int(item["evidence_store_anchor_id"]))
            for query in facts.values():
                total += 1
                different += classify_text(text, query) != classify(conds, query)
            if fid not in ("R2-DEV-GA-01", "R2-DEV-GA-02", "R2-DEV-PM-01", "R2-DEV-UN-01"):
                continue

            def verdicts(content):
                return {key: classify_text(content, q).value for key, q in facts.items()}

            probes = {"raw_excerpt": verdicts(text)}
            if eid == "E-AMNIO":
                probes["synthetic_syntax_only"] = {
                    s: verdicts(s)
                    for s in (
                        "from 15 weeks",
                        "from 15 + 0 weeks",
                        "at or beyond 15 weeks",
                        "at least 15 weeks",
                        "at least 15 completed weeks",
                    )
                }
            elif eid in {"E-MRI23", "E-NIPT"}:
                first, second = text.split(". ")
                probes["sentence_1"] = verdicts(first + ".")
                probes["sentence_2"] = verdicts(second)
                if eid == "E-NIPT":
                    require(second.count("not be covered") == 1, "negation control no longer available")
                    probes["synthetic_sentence_2_without_negation"] = verdicts(
                        second.replace("not be covered", "be covered")
                    )
            else:
                require(text.count("•") == 1 and eid == "E-TWIN", "excerpt layout drift")
                part = text.split("•")[1]
                probes["second_bullet"] = verdicts(part)
                probes["second_bullet_population_only_varied"] = {
                    label: classify_text(
                        part, replace(facts["condition_change"], population=frozenset(label.split("+")))
                    ).value
                    for label in ("twin", "dichorionic", "twin+dichorionic", "twin+monochorionic")
                }
            controls[fid] = probes
    return {
        "scope": "development_classifier_only_sentence_probes_selected_after_inspection",
        "variant_span_comparisons": total,
        "different_excerpt_vs_anchor": different,
        "probes": controls,
    }


def _features(before, after):
    result = {
        "verdict_vector_changed": before["verdicts"] != after["verdicts"],
        "direct_pool_changed": before["eligible_in_pool"] != after["eligible_in_pool"],
    }
    for arm in "PS":
        for key in ("selected", "eligible_selected", "generation_reached"):
            result[f"{arm}_{key}_changed"] = before[key][arm] != after[key][arm]
        result[f"{arm}_reached_before"] = before["generation_reached"][arm]
        result[f"{arm}_reached_after"] = after["generation_reached"][arm]
    return result


def _index_snapshot(store):
    rows = sorted(c.to_row() for c in store.iter_conditions())
    return {
        "chunks": sum(1 for _ in store.iter_chunks()),
        "anchors_with_conditions": len({r[0] for r in rows}),
        "rows": len(rows),
        "by_type": Counter(r[1] for r in rows),
        "sorted_conditions_sha256": hashlib.sha256(
            json.dumps(rows, ensure_ascii=False).encode()
        ).hexdigest(),
    }


def check_index(store):
    """Fail on missing, extra or stale rows even if the chunk fingerprints still match."""
    expected = Counter(
        c.to_row()
        for chunk in store.iter_chunks()
        for c in extract_conditions(
            chunk.text, anchor_id=chunk.anchor_id, source_id=chunk.source_id, base_offset=chunk.char_start
        )
    )
    actual = Counter(c.to_row() for c in store.iter_conditions())
    require(bool(expected) and actual == expected, "condition index differs from current extractor")


def _historical(store, meta):
    cases = read(REPLAY)
    require(
        digest(OVERLAY / "evidence.sqlite3") == cases["input_binding"]["evidence_store_sha256"],
        "historical overlay changed",
    )
    chunks = list(store.iter_chunks())
    pairs = defaultdict(dict)
    for row in read(R2.parent / "condition_pairs.json"):
        base_id = row["question_id"].split("-cp-")[0]
        role = row["variant_role"]
        require(role not in pairs[base_id], "duplicate condition intervention")
        pairs[base_id][role] = parse_query_conditions(row["question"])
    require(
        len(pairs) == 15 and all(set(p) == {"matched", "mismatched"} for p in pairs.values()),
        "incomplete condition pair panel",
    )
    labels = ("legacy_roles", "archived_roles")
    totals = {label: Counter() for label in labels}
    changes = {label: Counter() for label in labels}
    paired = Counter()
    groups, empty_controls = {}, {}
    transitions, cost_effects = Counter(), []
    for row in cases["rows"]:
        qid = row["question_id"]
        ids, reserves = from_trace(row["trace"])
        facets = {
            t["query"]: set(map(str, t["fused_candidate_ids"]))
            for t in row["trace"]
            if t.get("stage") == "query_recall"
        }
        question, *other = facets
        req = SearchRequest(question=question, queries=tuple(other))
        once, pools = {}, {}
        for label in labels:

            def pool_for(conditions):
                pool = _build(store, chunks, ids, conditions, metadata=meta, reserves=reserves)
                if label == "legacy_roles":
                    # Same version, comparison and reference data. Only override roles in this control.
                    return [replace(c, roles=frozenset({EvidenceRole.GUIDELINE})) for c in pool]
                return pool

            pool = pool_for(QueryConditions())
            pools[label] = pool
            result = _probe(store, pool, req, facets)
            once[label] = result
            count = totals[label]
            count["questions"] += 1
            count["candidate_occurrences"] += len(pool)
            count["direct_occurrences"] += len(result["eligible_in_pool"])
            count["any_direct_in_pool"] += bool(result["eligible_in_pool"])
            count["version_blocked_occurrences"] += sum(c.version.direct_support_blocked for c in pool)
            checks = _simple_diagnostics(pool)
            count.update(checks)
            if label == "archived_roles":
                stage = [result["generation_reached"][a] for a in "PS"] + list(checks.values())
                transitions["".join(str(int(x)) for x in stage)] += 1
            for arm in "PS":
                count[arm + "_generation_reached"] += result["generation_reached"][arm]
            for switch, cfg in (("role_terms", NO_ROLE_REWARD), ("similarity_term", NO_SIMILARITY)):
                selected = result["selected"]["P"]
                off = _select(pool, cfg)
                count[f"P_{switch}_off_ordered_ids_changed"] += off != selected
                count[f"P_{switch}_off_set_changed"] += set(off) != set(selected)
            if qid in pairs:
                left, right = (pairs[qid][k] for k in ("matched", "mismatched"))
                require(
                    left.gestational_age != right.gestational_age
                    and replace(left, gestational_age=right.gestational_age) == right,
                    "pair does not isolate gestational window",
                )
                probes = [
                    _probe(store, pool_for(q), replace(req, conditions=q), facets) for q in (left, right)
                ]
                indicators = _features(*probes)
                indicators["candidate_occurrences"] = len(ids)
                indicators["changed_verdict_occurrences"] = sum(
                    x != y for x, y in zip(*(p["verdicts"] for p in probes), strict=True)
                )
                changes[label].update(indicators)
                groups.setdefault(qid, {})[label] = indicators
        empty_controls[qid] = once
        features = _features(*(once[label] for label in labels))
        paired.update(features)
        if features["S_selected_changed"]:
            # Isolate the budget consequence of changing the rendered role field.
            old, new = (pools[label] for label in labels)
            costs = {c.id: candidate_token_cost(c) for c in old}
            same_cost = select_strong_simple(new, cost_of=lambda c: costs[c.id])
            old_ids = once[labels[0]]["selected"]["S"]
            require([c.id for c in same_cost.kept] == old_ids, "unexplained S role rank drift")
            cost_effects.append(
                {
                    "question_id": qid,
                    "old_pack_cost": sum(costs[k] for k in old_ids),
                    "same_pack_new_cost": sum(candidate_token_cost(c) for c in new if c.id in old_ids),
                    "S_old_cost_control_restores_selection": True,
                }
            )
    require(
        set(groups) == set(pairs)
        and len({r["question_id"] for r in cases["rows"]}) == len(cases["rows"]) == 50,
        "development pool roster drift",
    )
    return {
        "scope": "overlay_fused_rankings_fixed_conditions_empty_except_for_condition_interventions",
        "roles_control": "all_guideline_vs_metadata_only_same_version_and_comparison_no_question_lookup",
        "marginal_counts": totals,
        "empty_input_per_item_sha256": hashlib.sha256(
            json.dumps(empty_controls, sort_keys=True).encode()
        ).hexdigest(),
        "archived_roles_direct_bits_P_S_uncapped_first_first_uncapped": transitions,
        "role_label_budget_diagnostics": cost_effects,
        "all_guideline_to_archived_roles": paired,
        "condition_pairs_on_original_question_pool": len(groups),
        "matched_to_mismatched": changes,
        "changed_verdict_pairs": sorted(
            k for k, v in groups.items() if v[labels[0]]["verdict_vector_changed"]
        ),
    }


def _service_replication(store, meta):
    """Repeat the role diagnostic on all 62 *development* stems with cached vectors."""
    vdb = REPO / DEFAULT_VDB
    kv = vdb.with_name("kv_store_text_chunks.json")
    projection = {str(r["__id__"]): str(r.get("content", "")) for r in read(vdb)["data"]}
    projection.update(
        {str(k): str(v.get("content", "") if isinstance(v, dict) else v) for k, v in read(kv).items()}
    )
    engine = dict(
        store=store,
        metadata=meta,
        bm25=Bm25Index.from_store(store),
        bridge=OverlapBridge.build(projection, store),
        vectors=VectorIndex.from_vdb_json(vdb),
    )
    chunks = list(store.iter_chunks())
    reference = {r["question_id"]: from_trace(r["trace"]) for r in read(REPLAY)["rows"]}
    all_ids = set()
    result = {"scope": "current_planned_facets_archived_metadata_empty_structured_input"}
    paths = [vdb, kv]
    for name, cases, cache, n in (
        ("development50", REPO / DEFAULT_CASES, REPO / DEFAULT_CACHE, 50),
        ("exposed_PRE12", PRE / "pre_cases.jsonl", PRE / "pre_facet_embeddings.json", 12),
    ):
        paths.extend([cases, cache])
        cached = read(cache)
        require(cached["cases_sha256"] == digest(cases), "query vector cache drift")
        vectors = {r["text"]: decode_vector(cached["vectors"][r["facet_id"]]) for r in cached["facets"]}
        summary, joint = Counter(), Counter()
        for row in rows(cases):
            qid, question = row["question_id"], row["question"]
            require(qid not in all_ids, "duplicate archived question")
            all_ids.add(qid)
            planned = plan_search_facets(question)
            req = SearchRequest(question=question, queries=tuple(planned[1:]))
            response = search(req, **engine, embed_query=vectors.__getitem__)
            ids, reserves = from_trace(response.trace)
            if name == "development50":
                require((ids, reserves) == reference[qid], "v4 ranking drift")
            pool = _build(store, chunks, ids, req.conditions, metadata=meta, reserves=reserves)
            facets = {
                t["query"]: set(map(str, t["fused_candidate_ids"]))
                for t in response.trace
                if t.get("stage") == "query_recall"
            }
            record = _probe(store, pool, req, facets)
            p, s = (record["selected"][a] for a in "PS")
            require(p == [x.anchor_id for x in response.items], "native P mismatch")
            view = common_response(req, pool, p, facets)
            require(generation_messages(view) == generation_messages(response), "native P prompt mismatch")
            first = [x.id for x in select_strong_simple(_direct_first(pool)).kept]
            eligible = _direct(pool)
            joint["".join(str(int(bool(eligible.intersection(seq)))) for seq in (p, s, first))] += 1
            summary.update(
                checked_service_pools=1,
                candidate_occurrences=len(pool),
                ordered_P_equals_direct_first=int(first == p),
                set_P_equals_direct_first=int(set(first) == set(p)),
                P_role_terms_off_order_changed=int(p != _select(pool, NO_ROLE_REWARD)),
                P_similarity_off_order_changed=int(p != _select(pool, NO_SIMILARITY)),
            )
        require(summary["checked_service_pools"] == n, "archived roster size drift")
        result[name] = {**summary, "direct_bits_P_S_Sdirectfirst": joint}
    result["inputs_sha256"] = {str(p.relative_to(REPO)): digest(p) for p in paths}
    return result


def _rebuild(base, overlay, original):
    with TemporaryDirectory() as tmp:
        root = Path(tmp) / "working-copy"
        shutil.copytree(OVERLAY, root)
        with EvidenceStore(root) as scratch:
            written = scratch.build_condition_index()
        with EvidenceStore(root, read_only=True) as rebuilt:
            check_index(rebuilt)
            before = {c.anchor_id: c for c in overlay.iter_chunks()}
            after = {c.anchor_id: c for c in rebuilt.iter_chunks()}
            require(before == after, "working copy altered source chunks")
            common = list(base.iter_chunks())
            require(all(after[c.anchor_id] == c for c in common), "nonidentical original anchors")
            index = _index_snapshot(rebuilt)
            require(index["rows"] == written, "index count mismatch")
            meta = load_metadata(META, store=rebuilt)
            replay = _historical(rebuilt, meta)
            require(
                original["empty_input_per_item_sha256"] == replay["empty_input_per_item_sha256"]
                and original["marginal_counts"] == replay["marginal_counts"]
                and original["all_guideline_to_archived_roles"]
                == replay["all_guideline_to_archived_roles"],
                "empty input negative control changed",
            )
            return {
                "original_index": _index_snapshot(base),
                "overlay_index": _index_snapshot(overlay),
                "rebuilt_overlay_index": index,
                "identical_source_chunks_in_all_three": len(common),
                "common_anchors_matching_base_conditions": sum(
                    Counter(base.conditions_for(c.anchor_id))
                    == Counter(rebuilt.conditions_for(c.anchor_id))
                    for c in common
                ),
                "empty_input_per_item_sha256": replay["empty_input_per_item_sha256"],
                "matched_to_mismatched": replay["matched_to_mismatched"],
                "changed_verdict_pairs": replay["changed_verdict_pairs"],
                "service_replication": _service_replication(rebuilt, meta),
            }


def run():
    require(_encoder() is not None, "exact cached tokenizer required")
    with EvidenceStore(BASE, read_only=True) as base, EvidenceStore(OVERLAY, read_only=True) as overlay:
        check_index(base)
        meta = load_metadata(META, store=base)
        other = load_metadata(META, store=overlay)
        original = _historical(overlay, other)
        hashes = {p: digest(p / "evidence.sqlite3") for p in (BASE, OVERLAY)}
        experiment = _rebuild(base, overlay, original)
        require(all(digest(p / "evidence.sqlite3") == h for p, h in hashes.items()), "source store drift")
        return {
            "scope": "offline_development_only_no_answers_no_expert_truth",
            "synthetic_switch_controls": switch_controls(),
            "external_calls": 0,
            "v1": bindings(),
            "inputs_sha256": {
                str(p.relative_to(REPO)): digest(p)
                for p in (
                    META / "schema.json",
                    META / "anchor-metadata.jsonl",
                    META / "relations.jsonl",
                    META / "comparison-config.json",
                    BASE / "evidence.sqlite3",
                    OVERLAY / "evidence.sqlite3",
                    R2 / "dev_families.json",
                    R2 / "evidence_candidates.json",
                    R2.parent / "condition_pairs.json",
                    REPLAY,
                )
            },
            "metadata": {
                "version": meta.version,
                "anchors": len(meta.anchors),
                "expert_reviewed": sum(a.expert_reviewed for a in meta.anchors.values()),
                "agent_authored": sum(a.agent_authored for a in meta.anchors.values()),
                "roles": Counter(",".join(a.roles) or "unknown" for a in meta.anchors.values()),
                "relations": Counter(r["type"] + "/" + r["status"] for r in meta.relations),
                "verified_comparisons": sum(c["verified"] for c in meta.comparison_groups),
            },
            "r2": _r2(base, meta),
            "historical": original,
            "isolated_condition_index_rebuild": experiment,
        }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2, sort_keys=True))

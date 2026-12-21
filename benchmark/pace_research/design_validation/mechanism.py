"""Fixed-pool tests of sixteen development policies, with binding to the prior dual replay."""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import product
import json
from math import ceil, prod

from benchmark.pace_research.design_followup import contract, opportunity, priority
from benchmark.pace_research.design_review import analysis as a
from benchmark.pace_research.design_review import fidelity as f
from benchmark.pace_research.design_review.audit import BASE, digest, read, require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_validation import encode, replay, snapshots
from benchmark.pace_research.strong_simple_s import select_strong_simple
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import search


def headroom(codes, changed_direct):
    """Arithmetic bounds only. No probability model, pilot response, or post-draw selection."""
    require(codes and all(len(x) == 3 and all(c in {"111", "101", "000"} for c in x) for x in codes),
            "each family needs base, condition and paraphrase gates under the single-role contract")
    counts = Counter(c for triple in codes for c in triple)
    n, b, e = 3 * len(codes), counts["111"], counts["101"]
    require(type(changed_direct) is int and 0 <= changed_direct <= b, "invalid direct-set count")
    reps = a.REPEATS
    result = {
        "families": len(codes), "questions": n,
        "gate_triples_in_variant_order": dict(Counter("/".join(x) for x in codes)),
        "families_with_any_joint_eligibility": sum("111" in x for x in codes),
        "both": b, "only_P": e, "neither": n - b - e,
        "scheduled_pairs": reps * n,
        "max_both_delivered_pairs": reps * b,
        "max_delivered_answers": reps * (2 * b + e),
        "max_initial_answer_reads": 2 * reps * (2 * b + e),
        "min_net_reductions_to_reach_point_target": ceil(reps * n * a.TARGET - a.EPS),
        "max_direction_product_for_misuse": prod(1 + a.STAKE * x.count("111") / 3 for x in codes),
        "joint_direct_set_changes": changed_direct,
        "max_expected_drop_if_only_direct_membership_matters": changed_direct / n,
        "minimum_expected_conditional_drop": [
            {"only_P_risk": risk, "all_both": opportunity.required_drop(n, b, e, risk),
             "only_if_direct_set_changed": opportunity.required_drop(n, b, e, risk, identical=b - changed_direct)}
            for risk in (0, 0.05, 0.10)
        ],
    }
    return result


def _cell(view, meta, primary, facts):
    pool = f._build(view, view.chunks, primary["pool"], facts, metadata=meta,
                    reserves=frozenset(primary["reserves"]))
    eligible = f._direct(pool)
    return {
        "verdict": {c.id: c.verdict.value for c in pool},
        **{arm: {"ordered": choices, "direct": sorted(set(choices) & eligible)}
           for arm, choices in replay._select(pool).items()},
    }


def _contrast(first, second):
    overlap = first["verdict"].keys() & second["verdict"].keys()
    return {
        "shared": len(overlap),
        "changed_verdict_on_shared": sum(first["verdict"][k] != second["verdict"][k] for k in overlap),
        **{
            arm: {
                "ordered_changed": first[arm]["ordered"] != second[arm]["ordered"],
                "set_changed": set(first[arm]["ordered"]) != set(second[arm]["ordered"]),
                "direct_changed": first[arm]["direct"] != second[arm]["direct"],
                "gate_changed": bool(first[arm]["direct"]) != bool(second[arm]["direct"]),
            }
            for arm in replay.ARMS
        },
    }


def _cross(view, meta, rows):
    base, changed, para = rows
    require(base[0].conditions == para[0].conditions, "paraphrase fact drift")
    cells = {
        (i, j): _cell(view, meta, rows[i][1], rows[j][0].conditions)
        for i, j in product(range(2), repeat=2)
    }
    cells[2, 0] = _cell(view, meta, para[1], para[0].conditions)
    for i, j in ((0, 0), (1, 1), (2, 0)):
        for arm in replay.ARMS:
            primary = rows[i][1][arm]
            require(
                cells[i, j][arm] == {
                    "ordered": list(map(str, primary["selected"])), "direct": sorted(map(str, primary["direct"]))
                }, "crossed pool and fact cells did not reproduce natural input",
            )
    output = {
        "structured_facts_differ": base[0].conditions != changed[0].conditions,
        "cells_sha256": fingerprint([cells[k] for k in sorted(cells)]),
        "fact_change_fixed_base_pool": _contrast(cells[0, 0], cells[0, 1]),
        "fact_change_fixed_changed_pool": _contrast(cells[1, 0], cells[1, 1]),
        "pool_change_fixed_base_facts": _contrast(cells[0, 0], cells[1, 0]),
        "pool_change_fixed_changed_facts": _contrast(cells[0, 1], cells[1, 1]),
        "pool_change_paraphrase": _contrast(cells[0, 0], cells[2, 0]),
    }
    for name, r in output.items():
        if name.startswith("fact_change") and not output["structured_facts_differ"]:
            require(not r["changed_verdict_on_shared"] and all(not any(r[k].values()) for k in replay.ARMS),
                    "null intervention changed a selection")
    return output


def _primary(engine, req, queries, record):
    view, meta = engine["store"], engine["metadata"]
    native = search(req, **engine, embed_query=queries.__getitem__)
    ids, reserve = replay.from_trace(native.trace)
    recalls = [t for t in native.trace if t.get("stage") == "query_recall"]
    routes = {t["query"]: set(map(str, t["fused_candidate_ids"])) for t in recalls}
    require(
        ids == record["pool"] and sorted(reserve) == record["reserves"]
        and fingerprint(recalls[1:]) == record["other_queries_sha256"]
        and recalls[0]["fused_candidate_ids"] == record["fused"],
        "pool or attribution drift",
    )
    pool = f._build(view, view.chunks, ids, req.conditions, metadata=meta, reserves=reserve)
    projected, routes = contract.answer_projection(req, routes)
    result = priority._probe(view, projected, routes, pool)
    policies = result["policies"]
    require(len(policies) == 16, "not all planned policy conditions ran")
    for arm in replay.ARMS:
        actual = policies[arm]
        require(
            {"selected": list(map(int, actual["ids"])), "direct": list(map(int, actual["direct"])),
             "selection": actual["response"], "tokens": actual["tokens"], "prompt": actual["prompt"]}
            == record[arm], "historical response or token accounting drift",
        )
    missed = [r["reason"] for r in select_strong_simple(pool).dropped if r["id"] in result["feasible"]]
    require(len(missed) + len(policies["S"]["direct"]) == len(result["feasible"]),
            "missing S drop reason or impossible eligibility")
    return result, missed


def _inventory(ids, meta, catalog):
    keys = {(meta.source_of_anchor[k], k) for k in ids}
    roles = [meta.anchors[k] for k in keys if k in meta.anchors]
    return {
        "distinct_anchors": len(keys), "documents": len({s for s, _ in keys}),
        "anchors_missing_role_row": len(keys) - len(roles),
        "anchors_unknown_document_year": sum(catalog[s]["publication_year"] is None for s, _ in keys),
        "expert_reviewed_role_rows": sum(r.expert_reviewed for r in roles),
        "anchor_set_sha256": fingerprint(sorted(ids)),
    }


def _sets(rows):
    sets = defaultdict(set)
    for _, primary in rows:
        sets["in_pool"].update(primary["pool"])
        for arm in replay.ARMS:
            item = primary[arm]
            if item["prompt"]:
                sets["selected_on_any_first_call"].update(item["selected"])
                sets["direct_on_any_first_call"].update(item["direct"])
    return sets


def _report(panel, drops, families, views, catalog, *, temporal):
    stats = priority.summarize(panel)
    require(len(families) == (1 if temporal else 8) and len(panel) == 3 * len(families), "panel mismatch")
    triples, breakdown, crossed = [], {}, {}
    for fam, rows in sorted(families.items()):
        ordered = [rows[v] for v in a.VARIANTS]
        triples.append(["".join(str(int(bool(r[arm]["prompt"]))) for arm in replay.ARMS) for _, r in ordered])
        if not temporal:
            crossed[fam] = _cross(*views[None][:2], ordered)
    count = stats["contrasts"]["P_vs_S"]["both_different_direct_sets"]
    counts = headroom(triples, count)
    for item in panel.values():
        policies = item["policies"]
        key = "".join(str(int(bool(policies[k]["direct"]))) for k in ("S", "S_no_cap", "D", "D_no_cap", "P"))
        breakdown[key] = breakdown.get(key, 0) + 1
    sets = _sets(item for group in families.values() for item in group.values())
    return {
        "selection_diagnostics": stats,
        "S_excluded_feasible_candidates_by_first_rule": dict(Counter(drops)),
        "gates_S_Suncapped_D_Duncapped_P": breakdown,
        "opportunity_ceiling_not_a_study": counts,
        "distinct_candidate_inventory": {
            k: _inventory(v, views[None][1], catalog) for k, v in sets.items()
        },
        "paired_factor_controls": None if temporal else crossed,
    }, sets


def run(directory=encode.CACHE):
    source = encode.PLAN.parent / "dual-replay.json"
    archive = read(source)
    before = digest(BASE / "evidence.sqlite3")
    reports, union = {}, defaultdict(set)
    with EvidenceStore(BASE, read_only=True) as store:
        views = {yr: snapshots.make(store, yr) for yr in (None, 2020, 2024)}
        catalog = snapshots.catalog(store)
        for name in encode.MODELS:
            model, _, records = replay.run_model(name, directory)
            require(model == archive["models"][name]["encoder_manifest"]
                    and fingerprint(records) == archive["models"][name]["traces_sha256"],
                    "previous dual replay is not reproducible")
            vectors, queries, _ = encode.load(name, directory)
            engines = {year: snapshots.engine(*view[:2], vectors) for year, view in views.items()}
            reports[name] = {}
            for temporal, label in ((False, "non_temporal"), (True, "year_screen_only")):
                panel, drops, groups = {}, [], defaultdict(dict)
                for family, row in contract._variants():
                    req = replay.inputs_for_case(row)
                    if (req.as_of_year is not None) != temporal:
                        continue
                    q = row["draft_question_id"]
                    primary = records[q]["primary"]
                    panel[q], excluded = _primary(engines[req.as_of_year], req, queries, primary)
                    drops.extend(excluded)
                    groups[family["scenario_family_id"]][row["variant_type"]] = (req, primary)
                report, seen = _report(panel, drops, groups, views, catalog, temporal=temporal)
                reports[name][label] = report
                for key, items in seen.items():
                    union[key].update(items)
    require(digest(BASE / "evidence.sqlite3") == before, "store drift")
    return {
        "scope": "post_replay_mechanism_and_workload_development_only",
        "supplementary_plan_sha256": digest(encode.PLAN.parent / "mechanism-plan.md"),
        "previous_replay_sha256": digest(source),
        "models": reports,
        "workload_union_all_panels_not_a_performance_estimate": {
            k: _inventory(v, views[None][1], catalog) for k, v in union.items()
        },
        "answers_generated": 0, "hidden_execution_allowed": False, "clinical_gold": 0,
    }


if __name__ == "__main__":
    print(json.dumps(run(), ensure_ascii=False, indent=2, sort_keys=True, allow_nan=False))

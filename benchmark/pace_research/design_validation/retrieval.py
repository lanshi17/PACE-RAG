"""Aggregate exposed R2 traces, after retrieval, without treating author locators as gold."""

from __future__ import annotations

from collections import Counter
import json

from benchmark.pace_research.design_followup import contract
from benchmark.pace_research.design_review.analysis import VARIANTS
from benchmark.pace_research.design_review.audit import BASE, require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_validation import census, encode, replay, snapshots
from prenatal_rag.evidence_store import EvidenceStore


def _pair(first, second):
    return {
        "same_vector_order": sum(
            a["vector"] == b["vector"] for a, b in zip(first, second, strict=True)
        ),
        "changed_vector_set": sum(
            set(a["vector"]) != set(b["vector"])
            for a, b in zip(first, second, strict=True)
        ),
        "shared_vector_top8_slots": sum(
            len(set(a["vector"]) & set(b["vector"]))
            for a, b in zip(first, second, strict=True)
        ),
        "changed_pool_set": sum(
            set(a["pool"]) != set(b["pool"]) for a, b in zip(first, second, strict=True)
        ),
        "changed_pool_order_or_set": sum(
            a["pool"] != b["pool"] for a, b in zip(first, second, strict=True)
        ),
        "changed_available_direct": sum(
            a["available"] != b["available"] for a, b in zip(first, second, strict=True)
        ),
        **{
            arm: _arm_pair([r[arm] for r in first], [r[arm] for r in second])
            for arm in ("P", "S")
        },
    }


def _arm_pair(first, second):
    pairs = list(zip(first, second, strict=True))
    joint = [(a, b) for a, b in pairs if a["prompt"] and b["prompt"]]
    return {
        "both": len(joint),
        "first_only": sum(bool(a["prompt"]) and not b["prompt"] for a, b in pairs),
        "second_only": sum(bool(b["prompt"]) and not a["prompt"] for a, b in pairs),
        "different_direct_set_on_both": sum(
            set(a["direct"]) != set(b["direct"]) for a, b in joint
        ),
        "different_ordered_direct_on_both": sum(
            a["direct"] != b["direct"] for a, b in joint
        ),
        "different_prompt_on_both": sum(a["prompt"] != b["prompt"] for a, b in joint),
        "different_selection_on_both": sum(
            a["selection"] != b["selection"] for a, b in joint
        ),
    }


def _counts(pairs):
    rows = [r for r, _ in pairs]
    stages = {
        **{
            k: [r[k] for r in rows]
            for k in ("bm25", "vector", "fused", "pool", "available")
        },
        **{
            f"{arm}_{x}": [r[arm][x] for r in rows]
            for arm in replay.ARMS
            for x in ("selected", "direct")
        },
    }

    def hits(stage):
        matches = [
            (set(items) & loc, loc)
            for items, (_, loc) in zip(stage, pairs, strict=True)
        ]
        return {
            "all": sum(m == loc for m, loc in matches),
            "any": sum(bool(m) for m, _ in matches),
            "located_items": sum(len(m) for m, _ in matches),
        }

    return {
        "questions": len(rows),
        "queries": sum(r["query_count"] for r in rows),
        "questions_expanded_or_split": sum(r["query_count"] > 1 for r in rows),
        "pool_items": sum(len(r["pool"]) for r in rows),
        "fallback_candidates": sum(r["fallback_candidates"] for r in rows),
        "author_items": sum(len(loc) for _, loc in pairs),
        "locator_hits": {name: hits(v) for name, v in stages.items()},
        "feasible_direct_histogram": dict(
            Counter(str(len(r["available"])) for r in rows)
        ),
        "first_call": {a: sum(bool(r[a]["prompt"]) for r in rows) for a in replay.ARMS},
        "different_selections": sum(
            r["P"]["selection"] != r["S"]["selection"] for r in rows
        ),
        "P_vs_S": _arm_pair([r["P"] for r in rows], [r["S"] for r in rows]),
        "P_vs_D": _arm_pair([r["P"] for r in rows], [r["D"] for r in rows]),
    }


def _factor_counts(records, census_rows, keys):
    """Cross real ordered retrieval pools with base and changed facts. No generation or reselection."""
    pairs = {}
    first, second, same = [], [], []
    for family, row in contract._variants():
        q = row["draft_question_id"]
        if q in keys:
            pairs.setdefault(family["scenario_family_id"], {})[row["variant_type"]] = q
    data = {}
    for fam, ids in pairs.items():
        a, b, c = [ids[k] for k in VARIANTS]
        r1, r2, r3 = [records[k]["primary"] for k in (a, b, c)]
        first.append(r1)
        second.append(r2)
        same.append(r3)
        # Only the roster of directly eligible items is independent of retrieval order.
        # The single-role first-call theorem establishes the P/D gate for each cell.
        matrix = [
            [sorted(set(r["pool"]) & census_rows[k]["possible"]) for k in (a, b)]
            for r in (r1, r2)
        ]
        require(
            matrix[0][0] == r1["available"] and matrix[1][1] == r2["available"],
            "crossed eligibility disagrees with native calls",
        )
        data[fam] = {
            "eligible_counts_by_pool_then_facts": [
                [len(s) for s in row] for row in matrix
            ],
            "any_fact_only_set_change": any(x != y for x, y in matrix),
            "any_pool_only_set_change": matrix[0] != matrix[1],
            "any_fact_only_gate_change": any(bool(x) != bool(y) for x, y in matrix),
            "any_pool_only_gate_change": any(
                bool(x) != bool(y) for x, y in zip(*matrix, strict=True)
            ),
        }
    return {
        "families": len(pairs),
        "base_vs_condition": _pair(first, second),
        "base_vs_paraphrase": _pair(first, same),
        "crossed": data,
    }


def _panel(records, targets, census_rows, temporal):
    keys = sorted(
        k for k, (loc, cut) in targets.items() if (cut is not None) == temporal
    )
    names = (*replay.CONTROLS, "all_years") if temporal else replay.CONTROLS
    require(
        len(keys) == (3 if temporal else 24)
        and all(set(records[k]) == set(names) for k in keys),
        "wrong development cohort",
    )
    original = [records[q]["primary"] for q in keys]
    for q in keys:
        for name in names:
            row = records[q][name]
            if name in ("primary", "no_expansion", "erased_vector"):
                require(
                    set(row["available"])
                    == set(row["pool"]) & census_rows[q]["possible"],
                    "retrieval created or hid eligibility",
                )
    metrics = {}
    for name in names:
        pairs = [(records[k][name], targets[k][0]) for k in keys]
        metrics[name] = _counts(pairs)
        if name != "primary":
            metrics[name]["primary_first_vs_control_second"] = _pair(
                original, [r for r, _ in pairs]
            )
    detail = {
        k: {
            "calls_in_PSD_order": {
                name: "".join(
                    str(int(bool(records[k][name][a]["prompt"]))) for a in replay.ARMS
                )
                for name in names
            },
            "available_direct_count": len(records[k]["primary"]["available"]),
            "eligible_author_locators_selected_PS": [
                len(targets[k][0] & set(records[k]["primary"][a]["direct"]))
                for a in ("P", "S")
            ],
            "P_S_same_input": records[k]["primary"]["P"]["selection"]
            == records[k]["primary"]["S"]["selection"],
        }
        for k in keys
    }
    return {
        "conditions": metrics,
        "by_development_question": detail,
        "crossed_pool_and_facts": None
        if temporal
        else _factor_counts(records, census_rows, keys),
    }


def run(directory=encode.CACHE):
    runs = {k: replay.run_model(k, directory) for k in encode.MODELS}
    targets = replay.targets()
    with EvidenceStore(BASE, read_only=True) as store:
        versions = {yr: snapshots.make(store, yr) for yr in (None, 2020, 2024)}
        census_rows, _ = census._census(versions)
    report = {
        "scope": "R2_development_native_dual_channel_stopped_before_generation",
        "external_calls": 0,
        "clinical_gold": 0,
        "answers_generated": 0,
        "hidden_execution_allowed": False,
        "exposure": encode.exposure_keys()[1],
        "models": {},
    }
    for name, (manifest, views, records) in runs.items():
        require(
            views == {str(k): v[2] for k, v in versions.items()}
            and records.keys() == targets.keys(),
            "input drift",
        )
        report["models"][name] = {
            "encoder_manifest": manifest,
            "traces_sha256": fingerprint(records),
            "non_temporal": _panel(records, targets, census_rows, False),
            "year_screen_only": _panel(records, targets, census_rows, True),
        }
    a, b = [r[2] for r in runs.values()]
    keys = sorted(k for k, (_, cut) in targets.items() if cut is None)
    report["non_temporal_bge_first_qwen_second"] = _pair(
        [a[k]["primary"] for k in keys], [b[k]["primary"] for k in keys]
    )
    return report


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))

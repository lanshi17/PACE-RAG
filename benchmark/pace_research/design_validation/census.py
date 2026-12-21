"""Separate the inventory of potentially eligible items from their retrieval and use."""

from __future__ import annotations

from collections import Counter, defaultdict
import json

from benchmark.pace_research.design_followup import contract
from benchmark.pace_research.design_review import fidelity as f
from benchmark.pace_research.design_review.analysis import VARIANTS
from benchmark.pace_research.design_review.audit import BASE, digest, require
from benchmark.pace_research.design_validation import replay, snapshots
from prenatal_rag.evidence.joint_selection import candidate_token_cost
from prenatal_rag.evidence_store import EvidenceStore


def _potential(view, meta, req):
    ids = list(view.conditions)
    pool = f._build(view, view.chunks, ids, req.conditions, metadata=meta)
    direct = f._direct(pool)
    possible = {
        int(c.id)
        for c in pool
        if c.id in direct and candidate_token_cost(c) <= req.token_budget
    }
    return {
        "possible": possible,
        "verdict": {int(c.id): c.verdict.value for c in pool},
        "role": {int(c.id) for c in pool if c.roles & req.required_roles},
        "version_blocked": {
            int(c.id) for c in pool if c.version.direct_support_blocked
        },
        "reference_only": {int(c.id) for c in pool if c.metadata["reference_only"]},
    }


def _census(versions):
    # Identical encodable facts within a snapshot have identical eligibility.
    cache, families, cases = {}, defaultdict(dict), {}
    for fam, row in contract._variants():
        qid = row["draft_question_id"]
        req = replay.inputs_for_case(row)
        key = (req.as_of_year, req.conditions)
        if key not in cache:
            cache[key] = _potential(*versions[req.as_of_year][:2], req)
        cases[qid] = cache[key]
        families[fam["scenario_family_id"]][row["variant_type"]] = (qid, key)
    targets = replay.targets()
    changes = {}
    for family, group in families.items():
        (base, a), (change, b), (same, c) = [group[k] for k in VARIANTS]
        require(
            a == c and cases[base] == cases[same],
            "paraphrase silently changed structured input or eligibility",
        )
        x, y = cases[base], cases[change]
        common = x["verdict"].keys() & y["verdict"].keys()
        changed = {i for i in common if x["verdict"][i] != y["verdict"][i]}
        direct = x["possible"] ^ y["possible"]
        changes[family] = {
            "time_changed": a[0] != b[0],
            "structured_changed": a[1] != b[1],
            "anchors_in_both_snapshots": len(common),
            "verdict_changed": len(changed),
            "direct_changed_among_common": len(direct & common),
            "direct_changed_by_membership": len(direct - common),
            "author_locator_verdict_changed_among_common": len(
                changed & targets[base][0] & targets[change][0]
            ),
            "paraphrase_changed": False,
        }
    rows = {}
    for k, record in cases.items():
        locators, _ = targets[k]
        require(locators <= record["verdict"].keys(), "screened locator not visible")
        rows[k] = {
            "eligible_in_full_visible_index": len(record["possible"]),
            "eligible_locators": len(locators & record["possible"]),
            "author_locators": len(locators),
            "locators_with_guideline_role": len(locators & record["role"]),
            "locators_with_applicable_verdict": sum(
                record["verdict"][i] == "Applicable" for i in locators
            ),
            "version_blocked_locators": len(locators & record["version_blocked"]),
            "reference_only_locators": len(locators & record["reference_only"]),
        }
    return cases, {"by_family": changes, "by_question": rows}


def run():
    before = digest(BASE / "evidence.sqlite3")
    with EvidenceStore(BASE, read_only=True) as store:
        views = {y: snapshots.make(store, y) for y in (None, 2020, 2024)}
        _, summary = _census(views)
        catalog = snapshots.catalog(store)
        chains = {k: {k} for k in catalog}
        meta = views[None][1]
        for r in meta.relations:
            if (
                r["status"] == "verified_in_corpus"
                and r["type"] == "supersedes"
                and r["verified"]
            ):
                sides = [r[x]["source_id"] for x in ("old_side", "new_side")]
                group = set.union(*(chains[s] for s in sides))
                for s in group:
                    chains[s] = group
        group_of = {k: min(v) for k, v in chains.items()}
        counts = Counter(group_of.values())
        summary["inventory"] = {
            "documents": len(catalog),
            "distinct_pdf_hashes": len({x["pdf_sha256"] for x in catalog.values()}),
            "components_linked_by_verified_supersession": len(counts),
            "largest_component_in_documents": max(counts.values()),
            "unresolved_document_years": sum(
                x["publication_year"] is None for x in catalog.values()
            ),
            "clinical_capacity_by_stratum": None,
        }
        first, last = views[2020][1], views[2024][1]
        # The same earlier document must not disclose its later replacement.
        earlier = set(first.source_of_anchor.values())
        changed = [
            k
            for k in earlier
            if first.superseded_by_source.get(k) != last.superseded_by_source.get(k)
        ]
        require(
            changed
            and all(
                k not in first.superseded_by_source
                and last.superseded_by_source[k]["target_source_id"] not in earlier
                for k in changed
            ),
            "future supersession visible or time control uninformative",
        )
        summary["time_control"] = {
            "common_documents": len(earlier),
            "old_sources_gaining_visible_successor": len(changed),
            "unchanged_version_fields": len(earlier) - len(changed),
            "early_document_labels_affected_if_all_year_relations_used": sum(
                c.source_id in changed for c in views[2020][0].chunks
            ),
        }
    require(before == digest(BASE / "evidence.sqlite3"), "store drift")
    return {
        "scope": "inventory_bounds_only_no_expert_applicability_or_independent_sample_count",
        "views": {"all" if y is None else str(y): v[2] for y, v in views.items()},
        **summary,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))

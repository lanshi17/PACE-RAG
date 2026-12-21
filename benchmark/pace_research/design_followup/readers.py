"""Measure the limits of agreement on existing development items, without inferring clinical truth."""

from __future__ import annotations

import json
from collections import Counter
from datetime import datetime
from pathlib import Path

from benchmark.pace_research.design_review.audit import R2, REPO, digest, read, require
from benchmark.pace_research.design_review.recovery import RECOVERED, verify
from benchmark.qa.label_studio_review import build_r2_tasks

RECOVERY = REPO / "docs/2026-12-20/pace-review-recovery.json"


def linked_sets(source_sets: dict[str, set[str]]) -> list[list[str]]:
    """Connect families transitively under an explicit pessimistic dependence assumption."""
    groups: list[tuple[set[str], set[str]]] = []
    for family, keys in sorted(source_sets.items()):
        require(bool(keys), "missing candidate sources")
        members, sources = {family}, set(keys)
        for other, shared in list(groups):
            if sources & shared:
                members.update(other)
                sources.update(shared)
                groups.remove((other, shared))
        groups.append((members, sources))
    return sorted(sorted(families) for families, _ in groups)


def _profiles():
    recovery = read(RECOVERY)
    labels, times = {}, {}
    for slot in "AB":
        package = RECOVERED / f"review_package_{slot}_annotated.json"
        provenance = R2 / f"review_package_{slot}_provenance.json"
        hashes = recovery["packages"][slot]
        require(
            digest(package) == hashes["recovered_sha256"]
            and digest(provenance) == hashes["provenance_sha256"],
            "R2 package or provenance drift",
        )
        labels[slot] = {
            row["draft_question_id"]: row["clinical_fields"]["适用性判定"]
            for row in read(package)["rows"]
        }
        times[slot] = {
            row["draft_question_id"]: datetime.fromisoformat(row["created_at"])
            for row in read(provenance)
        }
        require(
            len(labels[slot]) == 27
            and labels[slot].keys() == times[slot].keys()
            and all(t.tzinfo for t in times[slot].values()),
            "incomplete reader history",
        )
    return labels, times


def _hints(expected):
    """Test a simple rival explanation of agreement about overlap, not the clinical fields."""
    reports, by_id = {}, {}
    for slot in "AB":
        path = R2 / f"review_package_{slot}.json"
        require(
            digest(path) == read(RECOVERY)["packages"][slot]["blank_sha256"],
            "hint file drift",
        )
        displayed = {
            t["data"]["draft_question_id"]: t["data"]["meta_text"]
            for t in build_r2_tasks(path)
        }
        rows = read(RECOVERED / f"review_package_{slot}_annotated.json")["rows"]
        require(displayed.keys() == expected, "hint roster drift")
        matching, mentioned, flags = 0, 0, {}
        for r in rows:
            key, rel = r["draft_question_id"], r["derived_relationship"]
            code = rel["closest_hist_id"]
            require(
                f"closest_hist_id={code}," in displayed[key], "historical hint mismatch"
            )
            require(
                rel["判断"] and rel["理由"], "missing overlap decision or rationale"
            )
            related = rel["判断"] != "无重叠（新题）"
            flags[key] = related
            matching += bool(code) == related
            mentioned += int(bool(code) and code in rel["理由"])
            require(by_id.setdefault(key, code) == code, "inconsistent reviewer cues")
        reports[slot] = {
            "any_overlap": sum(flags.values()),
            "hint_presence_matches_binary_decision": matching,
            "displayed_historical_id_in_rationale": mentioned,
        }
    flagged = set(read(R2 / "template_overlap_audit_v3.json")["flagged_families"])
    family_counts = Counter(
        r["family_id"] for r in rows if by_id[r["draft_question_id"]]
    )
    return {
        "questions_with_id": sum(bool(code) for code in by_id.values()),
        "questions_without_id": sum(not code for code in by_id.values()),
        "families_with_at_least_one_id": len(family_counts),
        "flagged_families": len(flagged),
        "unflagged_families_with_at_least_one_id": sorted(
            family_counts.keys() - flagged
        ),
        "by_reader": reports,
        "causal_hint_effect_identified": False,
    }


def audit():
    labels, times = _profiles()
    families = {
        f["scenario_family_id"]: f
        for f in read(R2 / "dev_families.json")["records"]
        if f["variants"]
    }
    question_ids = {
        key: {v["variant_type"]: v["draft_question_id"] for v in f["variants"]}
        for key, f in families.items()
    }
    expected = {
        qid for questions in question_ids.values() for qid in questions.values()
    }
    require(labels["A"].keys() == labels["B"].keys() == expected, "reader roster drift")
    evidence = {
        r["evidence_id"]: r for r in read(R2 / "evidence_candidates.json")["records"]
    }
    dependencies = {}
    for field in ("evidence_id", "evidence_store_anchor_id", "pdf_sha256"):
        keys = {
            fid: {str(evidence[k][field]) for k in f["candidate_evidence_ids"]}
            for fid, f in families.items()
        }
        components = linked_sets(keys)
        losses = []
        for group in components:
            retained = families.keys() - set(group)
            remaining_types = {families[f]["task_id"] for f in retained}
            losses.append(
                {
                    "omitted_families": group,
                    "remaining_families": len(retained),
                    "lost_task_types": sorted(
                        {f["task_id"] for f in families.values()} - remaining_types
                    ),
                }
            )
        dependencies[field] = {
            "distinct": len(set.union(*keys.values())),
            "components": components,
            "component_count": len(components),
            "single_group_omissions": losses,
        }
    table = Counter((labels["A"][k], labels["B"][k]) for k in expected)
    created = {side: list(entries.values()) for side, entries in times.items()}
    profiles = {}
    for slot, by_id in labels.items():
        counts = Counter(by_id.values())
        variants = [
            {k: by_id[qid] for k, qid in group.items()}
            for group in question_ids.values()
        ]
        profiles[slot] = {
            "counts": counts,
            "constant_Applicable_matches": counts["Applicable"],
            "family_with_any_non_Applicable": sum(
                any(s != "Applicable" for s in v.values()) for v in variants
            ),
            "changed_from_base": {
                k: sum(v["base"] != v[k] for v in variants)
                for k in ("condition_change", "invariant_control")
            },
            "Applicable_rate_range_after_omitting_one_family": [
                fn(
                    (counts["Applicable"] - list(v.values()).count("Applicable"))
                    / (len(by_id) - len(v))
                    for v in variants
                )
                for fn in (min, max)
            ],
        }
    return {
        "scope": "development_only_question_level_single_field_no_gold",
        "recovery_sha256": digest(RECOVERY),
        "questions": len(expected),
        "families": len(families),
        "created_at_windows_seconds": {
            s: (max(v) - min(v)).total_seconds() for s, v in created.items()
        },
        "A_last_to_B_first_seconds": (
            min(created["B"]) - max(created["A"])
        ).total_seconds(),
        "submission_times_estimate_work_duration": False,
        "independence_proven_by_timestamps": False,
        "applicability_joint": {f"{a}/{b}": n for (a, b), n in sorted(table.items())},
        "applicability_by_reader": profiles,
        "displayed_overlap_cues": _hints(expected),
        "sensitivity_if_shared_material_connects_families": dependencies,
        "hidden_capacity_inferred": False,
        "new_expert_decisions": 0,
    }


def cross_check_originals(raw_a: Path, raw_b: Path) -> None:
    require(
        verify(raw_a, raw_b) == read(RECOVERY),
        "original A/B exports no longer reproduce the recovery",
    )


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2, sort_keys=True))

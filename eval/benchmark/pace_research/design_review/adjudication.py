"""Prepare a non-clinical index for assigning third-review work. No labeling or string-based consensus."""

from __future__ import annotations

import json
from collections import Counter, defaultdict

from benchmark.pace_research.design_review.analysis import VARIANTS
from benchmark.pace_research.design_review.audit import R2, digest, read, require
from benchmark.pace_research.design_review.recovery import FIELDS, RECOVERED


def worklist() -> dict:
    grouped = {}
    flags = read(R2 / "template_overlap_audit_v3.json")["flagged_families"]
    pending = read(RECOVERED / "disagreement_log.json")["items"]
    by_qid = {r["draft_question_id"]: r for r in pending}
    require(len(by_qid) == len(pending) == 27, "queue is specific to the recovered pilot")
    evidence = {r["evidence_id"]: r for r in read(R2 / "evidence_candidates.json")["records"]}
    families = [f for f in read(R2 / "dev_families.json")["records"] if f["variants"]]
    path = {side: RECOVERED / f"review_package_{side}_annotated.json" for side in "AB"}
    records = {side: {r["draft_question_id"]: r for r in read(p)["rows"]} for side, p in path.items()}
    for data in records.values():
        require(data.keys() == by_qid.keys(), "unpaired arbitration package")

    fewer = Counter()
    lengths = Counter()
    sharing = defaultdict(list)
    for family in families:
        fid = family["scenario_family_id"]
        eids = family["candidate_evidence_ids"]
        for e in eids:
            sharing[e].append(fid)
        ids = {v["variant_type"]: v["draft_question_id"] for v in family["variants"]}
        cases = []
        for variant in VARIANTS:
            qid = ids[variant]
            require(by_qid[qid]["family_id"] == fid, "wrong arbitration family")
            sizes = {label: [len(records[s][qid][k][label]) for s in "AB"] for k, label in FIELDS.values()}
            unequal = [name for name, (a, b) in sizes.items() if a != b]
            if unequal:
                lengths[variant] += 1
            cases.append(
                {
                    "qid": qid,
                    "variant": variant,
                    "counts_A_B": sizes,
                    "different_lengths": unequal,
                    "literal_differences": [d["field"] for d in by_qid[qid]["items"]],
                }
            )
        for side in "AB":
            for k in ("必需陈述", "禁止断言"):
                counts = [
                    len(records[side][ids[v]]["clinical_fields"][k]) for v in (VARIANTS[0], VARIANTS[2])
                ]
                fewer[f"{side}_{k}"] += int(counts[0] > counts[1])
        grouped[fid] = {
            "priority_overlap_review": fid in flags,
            "axis": family["change_axis"],
            "cases": cases,
            "spans": eids,
            "anchor_ids": sorted({str(evidence[e]["evidence_store_anchor_id"]) for e in eids}),
        }
    return {
        "scope": "custodian_queue_for_development_only_not_blinded_do_not_score",
        "bindings": {p.name: digest(p) for p in (*path.values(), RECOVERED / "disagreement_log.json")},
        "pending_questions": len(pending),
        "priority_families": len(flags),
        "questions_with_any_different_length": {v: lengths[v] for v in VARIANTS},
        "invariant_shorter_than_base_by_reviewer_and_field": fewer,
        "shared_evidence_spans": {e: ids for e, ids in sharing.items() if len(ids) > 1},
        "families": grouped,
    }


if __name__ == "__main__":
    print(json.dumps(worklist(), ensure_ascii=False, indent=2, sort_keys=True))

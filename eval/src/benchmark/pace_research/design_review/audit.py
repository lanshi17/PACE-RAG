"""Recheck public development inputs and archived results. Never assigns expert labels."""

from __future__ import annotations

import hashlib
import json
from collections import Counter
from pathlib import Path
from statistics import mean
from typing import Any

from benchmark.pace_research.validate_r2_scaffold import (
    DEFAULT_BUNDLE as R2,
    REPO,
    load_bundle,
    validate_bundle,
)
from prenatal_rag.conditions import parse_query_conditions
from prenatal_rag.conditions.filter import QueryConditions, classify
from prenatal_rag.conditions.schema import GaWindow
from prenatal_rag.evidence_store import EvidenceStore

V1 = REPO / "docs/2026-12-18/pace-confirmatory-protocol-v1.json"
MED = REPO / "eval/src/benchmark/medical/results"
SHARED = MED / "shared_api_qa/b007e26413214ae5b4d728ccd76d43dd1dc28824c3d7398b05794a6dcf3a78d7"
BASE = REPO / "eval/src/benchmark/data/evidence_store"
REPLAY = REPO / "docs/archive/2026-12-03/pace-service-facet-replay-current-v4.json"
OVERLAY = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-evidence-store"


def read(path: Path) -> Any:
    return json.loads(path.read_bytes())


def rows(path: Path) -> list[dict]:
    return [json.loads(line) for line in path.read_bytes().splitlines() if line.strip()]


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def source_path(relative: str) -> Path:
    """Resolve a historical repository-relative path to its current location.

    Frozen design manifests predate the src layout and keep the original path
    labels in their hashes; packaged files now live under src/.
    """
    path = REPO / relative
    if path.is_file():
        return path
    if relative.startswith("benchmark/"):
        relocated = REPO / "eval" / "src" / relative
    elif relative.startswith("eval/benchmark/"):
        relocated = REPO / relative.replace(
            "eval/benchmark/", "eval/src/benchmark/", 1
        )
    else:
        relocated = REPO / "src" / relative
    return relocated if relocated.is_file() else path


def require(valid: bool, reason: str) -> None:
    if not valid:
        raise ValueError(reason)


def bindings() -> dict:
    v1 = read(V1)
    code = {**v1["full_implementation"]["code_sha256"], **v1["strong_simple_baseline_S"]["code_sha256"]}
    for name, value in code.items():
        require(digest(source_path(name)) == value, f"v1 code drift: {name}")
    packs = v1["review_artifacts"]["r2_review_package_sha256"]
    for name, value in packs.items():
        require(digest(R2 / name) == value, f"v1 review package drift: {name}")
    return {
        "protocol_sha256": digest(V1),
        "matched_code_files": len(code),
        "matched_blank_packages": len(packs),
    }


def review_export(bundle: dict) -> dict:
    expected = {v["draft_question_id"] for f in bundle["dev"]["records"] for v in f["variants"]}
    current = R2 / "expert_review_v2"
    recovery = read(REPO / "docs/2026-12-20/pace-review-recovery.json")
    gold = read(current / "gold_draft.json")
    validation = read(current / "validation_report.json")
    diffs = read(current / "disagreement_log.json")
    require(
        Counter((r["draft_question_id"], r["reviewer"]) for r in validation["rows"])
        == Counter((q, a) for q in expected for a in "AB"),
        "invalid validation roster",
    )
    require(
        Counter(r["draft_question_id"] for r in diffs["items"]) == Counter(expected),
        "development arbitration queue has changed",
    )
    accounts = {}
    decisions = {}
    lengths = {}
    for side in "AB":
        path = current / f"review_package_{side}_annotated.json"
        report_hashes = recovery["packages"][side]
        require(
            digest(path) == report_hashes["recovered_sha256"]
            and digest(R2 / path.name) == report_hashes["legacy_sha256"]
            and digest(R2 / f"review_package_{side}_provenance.json") == report_hashes["provenance_sha256"],
            "R2 recovery drift",
        )
        for report in (gold, validation, diffs):
            require(digest(path) == report[f"reviewer_{side}_file_sha256"], "unbound review export")
        provenance = read(R2 / f"review_package_{side}_provenance.json")
        package = read(path)
        require(package["reviewer_id"] == side, "R2 package ID mismatch")
        for name, item in package["material_version"]["files"].items():
            require(digest(R2 / name) == item["sha256"], f"R2 material drift: {name}")
        for records in (package["rows"], provenance):
            require(Counter(r["draft_question_id"] for r in records) == Counter(expected), "R2 ID drift")
        accounts[side] = {r["draft_question_id"]: r["completed_by"] for r in provenance}
        decisions[side] = {
            r["draft_question_id"]: r["clinical_fields"]["适用性判定"] for r in package["rows"]
        }
        lengths[side] = {
            field: {r["draft_question_id"]: len(r[key][field]) for r in package["rows"]}
            for key, fields in (
                ("clinical_fields", ("必需陈述", "禁止断言")),
                ("conditional_fields", ("应变项", "应保持项")),
            )
            for field in fields
        }
        for label, counts in lengths[side].items():
            require(sum(counts.values()) == report_hashes["lists"][label]["recovered"], "R2 list size drift")
    overlap = read(R2 / "template_overlap_audit_v3.json")
    return {
        "structurally_complete": sum(r["complete"] is True for r in validation["rows"]),
        "same_nonempty_account_pairs": sum(
            accounts["A"][q] is not None and accounts["A"][q] == accounts["B"][q] for q in expected
        ),
        "account_scope": "platform_identifier_only_not_a_count_of_humans",
        "applicability_A_then_B": Counter(f"{decisions['A'][q]}/{decisions['B'][q]}" for q in expected),
        "review_package_directory": str(current.relative_to(REPO)),
        "list_counts_per_side": {s: {k: sum(v.values()) for k, v in lengths[s].items()} for s in "AB"},
        "different_list_lengths": {
            k: sum(lengths["A"][k][q] != lengths["B"][k][q] for q in expected) for k in lengths["A"]
        },
        "recovery_manifest": recovery["totals_including_explicit_none"],
        "statuses": gold["summary"]["status_counts"],
        "literal_differences": Counter(d["field"] for r in diffs["items"] for d in r["items"]),
        "flagged_for_overlap": {"families": overlap["n_flagged_families"], "rows": overlap["n_flagged_rows"]},
        "gold_rows": len(gold["questions"]),
        "gold_frozen": gold["gold_frozen"],
    }


def structured(facts: dict) -> QueryConditions:
    """Probe only directly encodable public input facts. Never read the answer or proposed relation."""
    days = facts.get("gestational_age_days")
    interval = facts.get("gestational_age_interval_days")
    ga = GaWindow.closed(days, days) if days is not None else GaWindow.closed(*interval) if interval else None
    population = set()
    if "fetal_count" in facts:
        population.add({1: "singleton", 2: "twin"}[facts["fetal_count"]])
    if facts.get("chorionicity"):
        population.add(facts["chorionicity"])
    return QueryConditions(gestational_age=ga, population=frozenset(population))


def activation(bundle: dict) -> dict:
    """Fixed draft anchors are a probe of the classifier, never an E2E retrieval pool."""
    anchors = read(R2 / "anchor_verification_v3.json")["results"]
    index = {r["evidence_id"]: r["declared_anchor_id"] for r in anchors}
    checks = []
    with EvidenceStore(BASE, read_only=True) as store:
        chunks = {c.anchor_id: c for c in store.iter_chunks()}
        for r in anchors:
            chunk = chunks[r["declared_anchor_id"]]
            ref = r["anchor_chunk"]
            require(
                chunk.source_id == ref["source_id"]
                and hashlib.sha256(chunk.text.encode()).hexdigest() == ref["text_sha256"],
                "R2 anchor drift",
            )
        for family in bundle["dev"]["records"]:
            if not family["variants"]:
                continue
            variants = {v["variant_type"]: v for v in family["variants"]}
            ordered = [variants[k] for k in bundle["tasks"]["variants"]]
            anchors_in_family = sorted({index[k] for k in family["candidate_evidence_ids"]})
            probe = {
                "family_id": family["scenario_family_id"],
                "change_axis": family["change_axis"],
                "spans": len(family["candidate_evidence_ids"]),
                "unique_anchors": len(anchors_in_family),
            }
            probe["indexed_conditions"] = {
                str(a): sorted({(str(c.condition_type), c.value) for c in store.conditions_for(a)})
                for a in anchors_in_family
            }
            for mode, inputs in (
                ("text", [parse_query_conditions(v["question"]) for v in ordered]),
                ("structured", [structured(v["known_conditions"]) for v in ordered]),
            ):
                verdicts = [
                    [classify(store.conditions_for(a), c).value for a in anchors_in_family] for c in inputs
                ]
                probe[mode] = {
                    "empty": inputs.count(QueryConditions()),
                    "input_changed": inputs[0] != inputs[1],
                    "verdict_changed": verdicts[0] != verdicts[1],
                    "invariant_input_changed": inputs[0] != inputs[2],
                    "invariant_verdict_changed": verdicts[0] != verdicts[2],
                    "verdict_counts": Counter(v for row in verdicts for v in row),
                }
            checks.append(probe)
    result = {
        "public_drafts_only": True,
        "families": checks,
        "spans_checked": len(anchors),
        "unique_anchors_checked": len(set(index.values())),
        "store_anchors": len(chunks),
        "store_sources": len({c.source_id for c in chunks.values()}),
    }
    for mode in ("text", "structured"):
        result[mode] = {k: sum(f[mode][k] for f in checks) for k in checks[0][mode] if k != "verdict_counts"}
    return result


def check_panel(data: list[dict], n: int, expected_systems: set[str] | None = None) -> None:
    """Reject missing, repeated and unpaired records, even when marginal counts match."""
    ids = {r["qid"] for r in data}
    systems = {r["system"] for r in data}
    if expected_systems is not None:
        require(systems == expected_systems, "missing or unexpected system")
    require(len(ids) == n and {r["k"] for r in data} == {5}, "unexpected cohort or cutoff")
    expected = Counter((s, q, i) for s in systems for q in ids for i in range(3))
    require(Counter((r["system"], r["qid"], r["repeat"]) for r in data) == expected, "unpaired panel")
    require(len({(r["qid"], r["gold"], r["gold_text"]) for r in data}) == n, "paired gold drift")


def external() -> dict:
    e1 = rows(SHARED / "e1/e1_raw.jsonl") + rows(SHARED / "e1/medqa_baseline_extension/items.jsonl")
    e3 = rows(SHARED / "e3/e3_raw.jsonl")
    shared = {"bm25", "dense", "hybrid", "lightrag"}
    check_panel(e1, 500, shared | {"ours", "medrag"})
    check_panel(e3, 342, shared | {"bgrag", "hipporag2", "imedrag"})
    e6 = MED / "e6/paired_review"
    answers = rows(e6 / "answerability_reviewer1.jsonl")
    cites = rows(e6 / "citations_reviewer1.jsonl")
    expected = [r["audit_id"] for r in rows(e6 / "answerability.jsonl")]
    occurrences = [
        (r["audit_id"], len(r["citation_occurrences"]))
        for r in rows(e6 / "answers.jsonl")
        if r["citation_occurrences"]
    ]
    require(
        len(set(expected)) == len(expected) and Counter(expected) == Counter(r["audit_id"] for r in answers),
        "E6 answerability roster changed",
    )
    require(
        len(dict(occurrences)) == len(occurrences)
        and Counter(occurrences) == Counter((r["audit_id"], len(r["supports"])) for r in cites),
        "E6 citation occurrence drift",
    )
    require(
        all(type(r["answerable"]) is bool for r in answers)
        and all(type(v) is bool for r in cites for v in r["supports"]),
        "invalid E6 label",
    )
    return {
        "protocol": SHARED.name,
        "k": 5,
        "repeats": 3,
        "e1": {
            s: {
                "records": len(cell),
                "answered": sum(not r["abstained"] for r in cell),
                "correct": sum(r["acc"] for r in cell),
            }
            for s in sorted({r["system"] for r in e1})
            if (cell := [r for r in e1 if r["system"] == s])
        },
        "e3": {"systems": sorted({r["system"] for r in e3}), "records": len(e3)},
        "e6_export": {
            "answerability_rows": len(answers),
            "citation_answers": len(cites),
            "citation_occurrences": sum(len(r["supports"]) for r in cites),
            "ids_and_occurrence_counts_matched": True,
            "unique_reviewer_ids": len({r["reviewer_id"] for r in answers + cites}),
        },
        "e7_local_protocol_only": local_ablation(),
    }


def local_ablation() -> dict:
    """Recount within-question transitions for the historical bundled M4 change."""
    e7 = MED / "e7"
    arms = ("ours_full", "ours_no_m4")
    paired = {}
    with (e7 / "e7_raw.jsonl").open() as source:
        for line in source:
            r = json.loads(line)
            if r["dataset"] == "medqa" and r["k"] == 5 and r["ablation"] in arms:
                key = (r["qid"], r["repeat"], r["ablation"])
                require(key not in paired, "duplicate E7 M4 pair")
                paired[key] = r
    ids = {k[0] for k in paired}
    require(
        len(ids) == 500 and set(paired) == {(q, i, a) for q in ids for i in range(3) for a in arms},
        "E7 M4 roster drift",
    )

    def category(r):
        return "abstain" if r["abstained"] else "correct" if r["acc"] == 1 else "incorrect"

    changes = Counter()
    for q in ids:
        for i in range(3):
            full, ablated = (paired[q, i, a] for a in arms)
            require(
                all(full[k] == ablated[k] for k in ("gold", "gold_text", "context_ids")),
                "unmatched E7 M4 comparison",
            )
            changes[f"{category(full)}_to_{category(ablated)}"] += 1
    cells = read(e7 / "e7_summary.json")["cells"]
    retry = read(e7 / "provider_filter_retry.json")
    return {
        "medqa_top5_full_to_no_m4": changes,
        "same_logged_context_and_gold": len(paired) // 2,
        "failed_attempts_by_cell": {
            k: v["n_failed_attempts"] for k, v in cells.items() if v["n_failed_attempts"]
        },
        "retry_quota_blocked": retry["quota_blocked"],
        "valid_retries": retry["valid"],
    }


def controlled() -> dict:
    e4 = rows(MED / "e4/generation/items.jsonl")
    e5 = rows(MED / "e5/generation/e5_raw.jsonl")
    target = [r for r in e4 if r["event_type"] == "retract" and r["k"] == 10 and r["ratio"] == 0.1]
    e4_counts = {}
    for system in sorted({r["system"] for r in e4}):
        cell = [r for r in target if r["system"] == system]
        ids = {r["qid"] for r in target}
        require(
            Counter((r["qid"], r["repeat"]) for r in cell) == Counter((q, i) for q in ids for i in range(3)),
            "incomplete retract cell",
        )
        e4_counts[system] = {
            k: sum(r[k] for r in cell) for k in ("abstained", "stale_context", "stale_answer")
        }
    ours = [r for r in e5 if r["k"] == 10 and r["system"] == "ours"]
    pos = [r for r in ours if r["is_conflict"]]
    neg = [r for r in ours if not r["is_conflict"]]
    for cell, n in [(pos, 20), (neg, 10)]:
        require(
            len({r["qid"] for r in cell}) == n
            and Counter((r["qid"], r["repeat"]) for r in cell)
            == Counter((q, i) for q in {r["qid"] for r in cell} for i in range(3)),
            "E5 roster drift",
        )
    tp = sum(r["conflict_signal"] for r in pos)
    fp = sum(r["conflict_signal"] for r in neg)
    return {
        "e4": {
            "attempts": len(e4),
            "distinct_qids_including_controls": len({r["qid"] for r in e4}),
            "retract_k10_ratio_10pct": {
                "distinct_events": len({r["qid"] for r in target}),
                "counts_by_system": e4_counts,
            },
        },
        "e5_ours_k10": {
            "positives": len(pos),
            "controls": len(neg),
            "tp": tp,
            "fp": fp,
            "fn": len(pos) - tp,
            "tn": len(neg) - fp,
            "f1": 2 * tp / (len(pos) + tp + fp),
            "both_targets_in_positive_context": sum(r["pair_in_context"] for r in pos),
            "positive_context_version_share": mean(r["version_score"] for r in pos),
            "positive_resolution_accuracy": mean(r["resolution_correct"] for r in pos),
        },
    }


def audit() -> dict:
    bundle = load_bundle(R2)
    status = validate_bundle(bundle, check_corpus=True)
    require(status["scaffold_valid"], str(status["errors"]))
    return {
        "scope": "archive_and_development_only",
        "clinical_signoff_inferred": False,
        "v1": bindings(),
        "scaffold": status["counts"],
        "r2_export": review_export(bundle),
        "condition_probe": activation(bundle),
        "external": external(),
        "controlled": controlled(),
    }


if __name__ == "__main__":
    print(json.dumps(audit(), ensure_ascii=False, indent=2, sort_keys=True))

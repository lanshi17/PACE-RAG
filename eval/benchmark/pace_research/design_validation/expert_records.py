"""Preserve all three original development readings without synthesizing clinical decisions."""

from __future__ import annotations

import argparse
from collections import Counter
from datetime import timezone
import json
from pathlib import Path
import re
from tempfile import TemporaryDirectory

from benchmark.pace_research.design_followup import reconcile, return_review
from benchmark.pace_research.design_review import pilot_materials
from benchmark.pace_research.design_review.analysis import VARIANTS
from benchmark.pace_research.design_review.audit import R2, digest, read, require
from benchmark.pace_research.design_review.recovery import FIELDS
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_validation import arbitration, custody
from benchmark.qa import label_studio_review as ls


def third_rows(initial):
    records = {}
    for r in initial["rows"]:
        q = r["draft_question_id"]
        require(q not in records, "duplicate third-review question")
        items = {}
        for i, line in enumerate(ls._split_list_field(r["obligations"]), 1):
            fields = [v.strip() for v in line.split("|")]
            require(
                len(fields) == 5 and all(fields) and fields[0] == str(i),
                "unexpected number, missing field or ambiguous delimiter in third opinions",
            )
            items[f"C/{i}"] = {
                "line_sha256": fingerprint(line),
                "use_verbatim": fields[1],
                "category_verbatim": fields[2],
                "reference_has_explicit_DOI": bool(re.search(r"10\.\d{4,9}/", fields[4])),
                "reference_has_explicit_page": bool(re.search(r"[pP页]\.?\s*\d|第\s*\d+\s*页", fields[4])),
            }
        require(items, "missing third-review obligation list")
        records[q] = items
    require(len(records) == 27, "unexpected third-review roster")
    return records


def _calendar_check(rows):
    # This diagnostic checks only explicit arithmetic, never interpretation of guidelines.
    cases = {
        v["draft_question_id"]: v for f in read(R2 / "dev_families.json")["records"]
        for v in f["variants"] if f["scenario_family_id"] == "R2-DEV-GA-02"
    }
    opinions = reconcile._opinions()
    checked = []
    for q, case in sorted(cases.items()):
        lo, hi = case["known_conditions"]["gestational_age_interval_days"]
        days = [f"{i // 7}+{i % 7}" for i in range(lo, hi + 1)]
        before = [f"{i // 7}+{i % 7}" for i in range(lo, hi + 1) if i < 18 * 7]
        third = rows[q]
        fields = ("scope_use", "uncertainty_reason")
        original_mentions = {}
        for side in "AB":
            entry = opinions[side][q]
            original = "\n".join(
                line for category, label in FIELDS.values() for line in entry[category][label]
            )
            original_mentions[side] = "17+6" in original
        checked.append({
            "variant": case["variant_type"], "inclusive_days": days, "before_boundary": before,
            "first_two_opinions_mention_intervening_day": original_mentions,
            "third_fields_exclusive_first_day_and_no_intervening_day": sum(
                "仅 17+5" in third[k] and "17+6" not in third[k] for k in fields
            ),
        })
    require(len(checked) == 3, "missing interval control")
    return checked


def describe(initial):
    rows = {r["draft_question_id"]: r for r in initial["rows"]}
    parsed = third_rows(initial)
    entries = [x for values in parsed.values() for x in values.values()]
    require(len(entries) == 110, "unexpected third-reader line count")
    families = pilot_materials.ledger()["families"]
    equality = {}
    for field in ("known_missing", "scope_use", "obligations", "uncertainty_reason"):
        triples = [
            [rows[f["cases"][v]["question_id"]][field] for v in VARIANTS]
            for f in families.values()
        ]
        equality[field] = {
            "base_equals_change_verbatim": sum(a == b for a, b, _ in triples),
            "base_equals_paraphrase_verbatim": sum(a == c for a, _, c in triples),
            "unique_strings": len({x for triple in triples for x in triple}),
        }
    audit = _calendar_check(rows)
    return {
        "scope": "development_only_structural_and_calendar_audit_no_automatic_gold",
        "families": len(families), "questions": len(rows),
        "third_obligation_rows": len(entries),
        "category_labels": dict(Counter(r["category_verbatim"] for r in entries)),
        "use_labels": dict(Counter(r["use_verbatim"] for r in entries)),
        "references_with_literal_DOI_pattern": sum(r["reference_has_explicit_DOI"] for r in entries),
        "references_with_literal_page_pattern": sum(r["reference_has_explicit_page"] for r in entries),
        "references_with_both_patterns": sum(
            r["reference_has_explicit_DOI"] and r["reference_has_explicit_page"] for r in entries
        ),
        "reference_patterns_verify_adequacy": False,
        "uncertainty_exact_none_allowing_terminal_full_stop": sum(
            r["uncertainty_reason"].strip() in {"无", "无。"} for r in rows.values()
        ),
        "literal_equality": equality,
        "calendar_control": audit,
        "questions_requiring_review_of_omitted_intervening_day": sum(
            bool(r["third_fields_exclusive_first_day_and_no_intervening_day"]) for r in audit
        ),
        "resolved_by_software": 0, "clinical_signoff": False, "approved_gold": 0,
    }


def ledger(initial, *, initial_sha256):
    base = pilot_materials.ledger()
    parsed = third_rows(initial)
    extra = {}
    for family, record in base["families"].items():
        extra[family] = {}
        for variant, case in record["cases"].items():
            q = case["question_id"]
            extra[family][variant] = {
                "question_id": q,
                "source_disposition": None,
                "condition_or_uncertainty_review": None,
                "positions": {
                    k: {"line_sha256": v["line_sha256"], "concepts": [], "reason": None}
                    for k, v in parsed[q].items()
                },
            }
    return {
        "scope": "private_reconciliation_all_three_readings",
        "initial_sha256": initial_sha256,
        "AB": base, "C": extra,
    }


def check_ledger(data, initial, *, initial_sha256):
    expected = ledger(initial, initial_sha256=initial_sha256)
    require(
        set(data) == set(expected) and data["scope"] == expected["scope"]
        and data["initial_sha256"] == initial_sha256 and data["C"].keys() == expected["C"].keys(),
        "third-read ledger or underlying lock changed",
    )
    report = pilot_materials.check_ledger(data["AB"])
    count = 0
    for fid, family in data["AB"]["families"].items():
        positions = data["C"][fid]
        require(positions.keys() == set(VARIANTS), "missing variant in third-read ledger")
        for variant, record in positions.items():
            target = expected["C"][fid][variant]
            require(
                set(record) == set(target) and record["question_id"] == target["question_id"]
                and record["positions"].keys() == target["positions"].keys(),
                "missing or extra third-reader position",
            )
            for k, entry in record["positions"].items():
                require(
                    set(entry) == set(target["positions"][k])
                    and entry["line_sha256"] == target["positions"][k]["line_sha256"],
                    "third-reader position or original text changed",
                )
                count += 1
                if family["disposition"] == "resolved":
                    require(
                        pilot_materials._concept_set(entry["concepts"], family["concepts"].keys())
                        or pilot_materials._filled(entry["reason"]),
                        "unmapped third-reader position lacks a reason",
                    )
            if family["disposition"] == "resolved":
                require(
                    pilot_materials._filled(record["condition_or_uncertainty_review"])
                    and pilot_materials._filled(record["source_disposition"]),
                    "resolved cases require source and uncertainty dispositions",
                )
    return {
        **report, "third_list_positions": count,
        "total_list_positions": count + report["original_list_positions"],
        "clinical_content_validated": False,
    }


def sql_export(sql, snapshot, *, expect_blank=False):
    """Reconstruct only fields required by the previously bound return reader from SQL rows."""
    pid = snapshot["project"]
    require(
        pid == 60 and sql["format"] == "pace-r2-sql-readonly-v1"
        and len(sql["project"]) == 1 and sql["draft_count"] == 0,
        "wrong project, format or outstanding drafts",
    )
    require(
        all(t["project_id"] == pid and not t["total_predictions"]
            and not t["cancelled_annotations"] and not t["comment_count"]
            and not t["unresolved_comment_count"] for t in sql["tasks"]),
        "arbitration SQL has unexpected additions",
    )
    db = sql["project"][0]
    require(
        db.keys() == {"id", "title", "label_config", "description", "show_skip_button",
                     "show_collab_predictions", "enable_empty_annotation", "maximum_annotations",
                     "show_annotation_history"},
        "unexpected project fields",
    )
    arbitration._check_config({**db, "total_predictions_number": 0, "total_annotations_number": len(sql["annotations"])},
                              pid, blank=expect_blank)
    tasks = custody._index(sql["tasks"])
    annotations = custody._index(sql["annotations"])
    require(len(tasks) == 9 and len(annotations) == (0 if expect_blank else 9), "incomplete arbitration")
    result = []
    for tid, task in sorted(tasks.items()):
        related = [v for v in annotations.values() if v["task_id"] == tid]
        require(
            len(related) == task["total_annotations"] == int(not expect_blank)
            and task["is_labeled"] == int(not expect_blank),
            "expected exactly one submission per group at collection, none at binding",
        )
        items = []
        for ann in related:
            require(ann["project_id"] == pid, "annotation references another project")
            items.append({
                "id": ann["id"], "task": tid, "project": pid, "result": json.loads(ann["result"]),
                "completed_by": ann["completed_by_id"],
                "created_at": custody._sql_timestamp(ann["created_at"]).astimezone(timezone.utc).isoformat(),
                "updated_at": custody._sql_timestamp(ann["updated_at"]).astimezone(timezone.utc).isoformat(),
                "was_cancelled": bool(ann["was_cancelled"]), "ground_truth": bool(ann["ground_truth"]),
                "bulk_created": bool(ann["bulk_created"]), "import_id": ann["import_id"],
                "parent_annotation": ann["parent_annotation_id"], "parent_prediction": ann["parent_prediction_id"],
                "lead_time": ann["lead_time"],
            })
        result.append({
            "project": pid, "id": tid, "data": json.loads(task["data"]),
            "meta": json.loads(task["meta"]) if task["meta"] else {},
            "total_annotations": task["total_annotations"], "annotations": items,
            "total_predictions": task["total_predictions"], "cancelled_annotations": task["cancelled_annotations"],
            "comment_count": task["comment_count"],
        })
    return result


def check_blank_sql(root, snapshot, sql):
    tasks = sql_export(sql, snapshot, expect_blank=True)
    expected = read(root / "second-blank.json")
    require(
        {t["id"]: t["data"] for t in tasks} == {t["id"]: t["data"] for t in expected},
        "blank SQL roster differs from API readback",
    )
    return len(tasks)


def collect_sql(root, snapshot, source):
    """Lock an exact SQL derivative together with the original database extract."""
    arbitration.verify_uploaded(root, snapshot)
    tasks = sql_export(read(source), snapshot)
    # Rehearse against the original bindings first. No partial output on a validation failure.
    with TemporaryDirectory() as d:
        derived = Path(d) / "normalized.json"
        normalized, _ = custody.normalize(tasks, arbitration.config())
        ls._private_write(derived, ls._pretty_bytes(normalized))
        return_review.collect(
            root / "second", root / "lock/initial.json", root / "lock/initial.lock-manifest.json",
            derived, root / "second-receipt.json", root / "second-blank.json", Path(d) / "checked.json",
        )
    record = root / "second-from-sql.json"
    ls._private_write(record, ls._pretty_bytes(tasks))
    result = arbitration.collect(root, snapshot, record)
    provenance = {
        "source_SQL_sha256": digest(source), "selected_fields_sha256": digest(record),
        "derivation_sha256": digest(root / "second-derivation.json"),
        "disposition_counts": dict(Counter(
            r["disposition"] for r in read(root / "second-lock.json")["records"].values()
        )),
        "groups": result["saved_groups"], "clinical_signoff": False, "approved_gold": 0,
    }
    ls._private_write(root / "second-SQL-lock.json", ls._pretty_bytes(provenance))
    return provenance


def verify_private(root, snapshot):
    require(arbitration.verify_uploaded(root, snapshot) == 60, "wrong project")
    lock = root / "lock/initial.json"
    initial = read(lock)
    empty = ledger(initial, initial_sha256=digest(lock))
    status = check_ledger(empty, initial, initial_sha256=digest(lock))
    require(status["total_list_positions"] == 559, "reader position count drift")
    return {
        "third_read": describe(initial),
        "empty_ledger": status,
        "verified_arbitration_blank_groups": check_blank_sql(
            root, snapshot, read(root / "project60-sql-at-verification.json")
        ),
        "original_opinions_changed": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("audit", "new-ledger", "check-ledger", "collect-sql"))
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--file", type=Path)
    args = parser.parse_args()
    root = args.directory
    snapshot = read(root / "arbitration-upload.json")
    result = verify_private(root, snapshot)
    lock = root / "lock/initial.json"
    if args.command == "new-ledger":
        require(args.file is not None, "fresh ledger path required")
        ls._private_write(args.file, ls._pretty_bytes(ledger(read(lock), initial_sha256=digest(lock))))
        result = result["empty_ledger"]
    elif args.command == "check-ledger":
        result = check_ledger(read(args.file), read(lock), initial_sha256=digest(lock))
    elif args.command == "collect-sql":
        result = collect_sql(root, snapshot, args.file)
    print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))

"""Bind a project 59 full export to a read-only SQL snapshot without altering either.

Only exact Choice values and aliases from the frozen form are interchangeable.
The v4 importer is rerun on a derivative export. Free text and provenance remain
untouched. This is a technical lock, never a signature or a clinical decision.
"""

from __future__ import annotations

import argparse
from collections import Counter
from copy import deepcopy
from datetime import datetime, timezone
import json
from pathlib import Path
from tempfile import TemporaryDirectory
from xml.etree import ElementTree

from benchmark.pace_research.design_followup import reconcile
from benchmark.pace_research.design_review.audit import digest, read, require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.qa import label_studio_review as ls


def _aliases(xml):
    mapping = {}
    for group in ElementTree.fromstring(xml).iter("Choices"):
        key = group.attrib["name"]
        require(key not in mapping, "duplicate choice group")
        allowed = {}
        for item in group.findall("Choice"):
            alias = item.attrib["alias"]
            for label in (item.attrib["value"], alias):
                require(label and label not in allowed, "ambiguous form choice")
                allowed[label] = alias
        mapping[key] = allowed
    return mapping


def normalize(raw, xml, *, stop_field=None):
    """Normalize only a single exact choice, on a copy. Check stops even on partial exports."""
    aliases = _aliases(xml)
    result = deepcopy(raw)
    converted = Counter()
    if stop_field:
        require(stop_field in aliases, "missing stop field")
        for task in result:
            for annotation in task.get("annotations", []):
                for item in annotation.get("result") or []:
                    values = item.get("value", {}).get("choices", [])
                    if item.get("from_name") == stop_field and any(
                        aliases[stop_field].get(v) == "cannot_confirm_stop" for v in values
                    ):
                        raise ValueError("Stop the entire batch. Preserve the original and investigate")
    for task in result:
        for annotation in task.get("annotations", []):
            for item in annotation.get("result") or []:
                if item.get("type") != "choices":
                    continue
                name = item["from_name"]
                values = item["value"]["choices"]
                require(
                    name in aliases and isinstance(values, list)
                    and len(values) == 1 and values[0] in aliases[name],
                    "unrecognized choice or wrong form",
                )
                new = aliases[name][values[0]]
                if values[0] != new:
                    converted[name] += 1
                    values[0] = new
    return result, dict(sorted(converted.items()))


def _sql_timestamp(value):
    # This local SQLite deployment stores UTC without an offset.
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _index(records):
    result = {ls._id(r["id"]): r for r in records}
    require(len(result) == len(records), "duplicate record in snapshot")
    return result


def cross_check(sql, raw, project, receipt):
    """Verify task content, annotation content and provenance at both data boundaries."""
    require(
        sql["format"] == "pace-r2-sql-readonly-v1"
        and len(sql["project"]) == 1 and sql["draft_count"] == 0,
        "unexpected project SQL snapshot",
    )
    settings = {
        "id": 59, "title": ls.THIRD_TITLE, "description": ls.THIRD_DESCRIPTION,
        "label_config": ls.build_r2_third_initial_config(), "maximum_annotations": 1,
        "show_skip_button": False, "show_collab_predictions": False,
        "enable_empty_annotation": False, "show_annotation_history": False,
    }
    require(
        all(project.get(k) == v == sql["project"][0].get(k) for k, v in settings.items())
        and project["task_number"] == project["total_annotations_number"] == 27
        and project["total_predictions_number"] == 0
        and not project.get("expert_instruction"),
        "project configuration, counters or SQL record changed",
    )
    require(
        receipt == ls._third_receipt(59, ls._third_roster(raw, 59)),
        "receipt differs from export or blinded form",
    )
    tasks, submitted = _index(sql["tasks"]), _index(sql["annotations"])
    require(len(tasks) == len(submitted) == len(raw) == 27, "incomplete or extra submission")
    for item in raw:
        task = tasks.pop(item["id"])
        require(
            task["project_id"] == item["project"] == 59
            and task["is_labeled"] == 1
            and json.loads(task["data"]) == item["data"]
            and (json.loads(task["meta"]) if task["meta"] else {}) == (item.get("meta") or {})
            and all(task[k] == item[k] == 0 for k in (
                "cancelled_annotations", "total_predictions", "comment_count", "unresolved_comment_count"
            ))
            and task["total_annotations"] == item["total_annotations"] == len(item["annotations"]) == 1,
            "task fields or annotation count disagree with SQL",
        )
        annotation = ls._choose_annotation(item)
        db = submitted.pop(annotation["id"])
        user = annotation["completed_by"]
        require(
            db["task_id"] == annotation["task"] == item["id"]
            and db["project_id"] == annotation["project"] == 59
            and db["completed_by_id"] == (user.get("id") if isinstance(user, dict) else user)
            and all(db[k] == annotation[k] for k in (
                "was_cancelled", "ground_truth", "lead_time", "import_id", "bulk_created"
            ))
            and all(db[k + "_id"] == annotation[k] for k in ("parent_annotation", "parent_prediction"))
            and all(_sql_timestamp(db[k]) == datetime.fromisoformat(annotation[k])
                    for k in ("created_at", "updated_at"))
            and json.loads(db["result"]) == annotation["result"],
            "annotation provenance, timestamp or contents disagree with SQL",
        )
    require(not tasks and not submitted, "unmatched SQL rows")


def _aggregate(raw, locked, manifest, conversions):
    annotations = [t["annotations"][0] for t in raw]
    created = [datetime.fromisoformat(r["created_at"]) for r in annotations]
    lags = [
        round((datetime.fromisoformat(a["updated_at"]) - at).total_seconds() * 1e6)
        for a, at in zip(annotations, created, strict=True)
    ]
    rows = locked["rows"]
    return {
        "scope": "development_only_technical_first_read_lock_no_clinical_gold",
        "project_id": 59,
        "matched_SQL_tasks": len(raw),
        "matched_SQL_annotations": len(annotations),
        "matching_task_and_annotation_provenance": True,
        "stop_records": 0,
        "self_declared_independent": len(rows),
        "independence_verified_by_software": False,
        "account_count": len(manifest["reviewer_accounts"]),
        "exact_choice_label_conversions": conversions,
        "source_check_self_report": dict(Counter(r["source_check"] for r in rows)),
        "intent_self_report": dict(Counter(r["intent"] for r in rows)),
        "obligation_nonempty_lines": sum(
            len(ls._split_list_field(r["obligations"])) for r in rows
        ),
        "submissions_without_origin": manifest["submissions_without_origin"],
        "submissions_without_lead_time": sum(a.get("lead_time") is None for a in annotations),
        "creation_window_seconds": round((max(created) - min(created)).total_seconds(), 6),
        "created_to_updated_microseconds_range": [min(lags), max(lags)],
        "timestamps_estimate_work_time": False,
        "unresolved_text_exact_none": sum(r["uncertainty_reason"].strip() == "无" for r in rows),
        "clinical_disputes_resolved_by_software": False,
        "approved_development_gold": 0,
    }


def derive(directory, output):
    paths = {name: directory / name for name in (
        "project59-sql.json", "full.json", "project59.json", "upload-receipt.json"
    )}
    require(
        digest(paths["upload-receipt.json"]) == digest(reconcile.RECEIPT) == reconcile.RECEIPT_SHA256,
        "upload receipt changed",
    )
    raw = read(paths["full.json"])
    normalized, conversions = normalize(
        raw, ls.build_r2_third_initial_config(), stop_field="independence_confirm"
    )
    cross_check(read(paths["project59-sql.json"]), raw, read(paths["project59.json"]),
                read(paths["upload-receipt.json"]))
    output.mkdir(mode=0o700, exist_ok=False)
    canonical = output / "canonical-export.json"
    ls._private_write(canonical, ls._pretty_bytes(normalized))
    initial = output / "initial.json"
    manifest = output / "initial.lock-manifest.json"
    ls.export_r2_third_initial(canonical, initial, manifest, receipt_path=reconcile.RECEIPT)
    locked, summary = reconcile._verify_initial(canonical, initial, manifest, reconcile.RECEIPT)
    aggregate = _aggregate(raw, locked, summary, conversions)
    record = {
        "scope": "private_audit_against_SQL_and_original_full_export",
        "original_sha256": {k: digest(p) for k, p in paths.items()},
        "derived_sha256": {p.name: digest(p) for p in (canonical, initial, manifest)},
        "choice_mapping": _aliases(ls.build_r2_third_initial_config()),
        "only_transformation": "exact XML choice label to alias on a separate copy",
        "summary": aggregate,
    }
    ls._private_write(output / "custody-lock.json", ls._pretty_bytes(record))
    return aggregate


def verify(directory, output, *, sealed_lock):
    require(digest(output / "custody-lock.json") == sealed_lock, "private lock drift")
    with TemporaryDirectory() as d:
        repeated = Path(d) / "derived"
        aggregate = derive(directory, repeated)
        require(
            all(digest(p) == digest(output / p.name) for p in repeated.iterdir()),
            "private original, derivative, or seal drift",
        )
        return aggregate


def public_record(directory, output, *, sealed_lock):
    summary = verify(directory, output, sealed_lock=sealed_lock)
    return {"summary": summary, "private_lock_sha256": sealed_lock, "summary_sha256": fingerprint(summary)}


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("derive", "verify"))
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--sealed-lock")
    args = parser.parse_args()
    if args.command == "derive":
        derive(args.directory, args.output)
        args.sealed_lock = digest(args.output / "custody-lock.json")
    data = public_record(args.directory, args.output, sealed_lock=args.sealed_lock)
    print(json.dumps(data, indent=2, ensure_ascii=False, sort_keys=True))

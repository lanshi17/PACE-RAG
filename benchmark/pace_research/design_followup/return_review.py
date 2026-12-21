"""Bind and collect a new, post-lock arbitration assignment without adjudicating its contents."""

from __future__ import annotations

import argparse
from datetime import datetime
from pathlib import Path
import json

from benchmark.pace_research.design_followup import reconcile
from benchmark.pace_research.design_review import pilot_materials as pm
from benchmark.pace_research.design_review.audit import digest, read, require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.qa import label_studio_review as ls


def _check_package(directory, initial, manifest):
    private = read(directory / "custodian-only.json")
    require(
        private["locked_sha256"] == digest(initial) == read(manifest)["locked_sha256"]
        and private["manifest_sha256"] == digest(manifest)
        and private["tasks_sha256"] == digest(directory / "tasks.json")
        and private["config_sha256"] == digest(directory / "form.xml")
        and private["ledger_template_fingerprint"] == fingerprint(pm.ledger())
        and (directory / "form.xml").read_bytes() == reconcile.config().encode(),
        "initial or arbitration assignment changed",
    )
    mapping = private["private_key"]
    groups = sorted(mapping)
    require(len(groups) == 9, "incomplete private key")
    order = [mapping[g]["family"] for g in groups]
    tasks, key = reconcile._render(
        read(initial), order, int(mapping[groups[0]]["first_side"] == "B")
    )
    require(
        key == mapping and tasks == read(directory / "tasks.json"),
        "arbitration map or display changed",
    )
    return {t["data"]["group"]: t["data"] for t in tasks}


def _binding(directory, initial, manifest, tasks):
    expected = _check_package(directory, initial, manifest)
    require(isinstance(tasks, list) and len(tasks) == 9, "need all nine groups")
    project = ls._id(tasks[0].get("project"))
    require(project not in {37, 39, 59}, "dedicated post-lock project required")
    ids = {}
    for t in tasks:
        data = t["data"]
        group = data["group"]
        require(
            ls._id(t.get("project")) == project
            and group not in ids
            and group in expected
            and data == expected[group]
            and ls._id(t.get("id")) not in ids.values(),
            "unexpected task, project or display",
        )
        require(
            not any(
                t.get(k)
                for k in (
                    "predictions",
                    "total_predictions",
                    "drafts",
                    "meta",
                    "cancelled_annotations",
                    "comment_count",
                )
            ),
            "review task contains unexpected additions",
        )
        ids[group] = t["id"]
    return {
        "scope": "post_lock_development_only",
        "project": project,
        "group_ids": ids,
        "custodian_sha256": digest(directory / "custodian-only.json"),
    }


def bind(directory, initial, manifest, raw, receipt):
    """Use a complete empty project export, before assignment."""
    tasks = read(raw)
    record = _binding(directory, initial, manifest, tasks)
    require(
        all(
            t.get("annotations") == [] and t.get("total_annotations") == 0
            for t in tasks
        ),
        "cannot bind once arbitration has started",
    )
    ls._private_write(receipt, ls._pretty_bytes(dict(record, blank_sha256=digest(raw))))
    return {
        "project": record["project"],
        "bound_groups": 9,
        "manual_config_check_required": True,
    }


def collect(directory, initial, manifest, raw, receipt, blank, output):
    tasks = read(raw)
    binding = _binding(directory, initial, manifest, tasks)
    blank_tasks = read(blank)
    require(
        binding == _binding(directory, initial, manifest, blank_tasks)
        and all(
            t.get("annotations") == [] and t.get("total_annotations") == 0
            for t in blank_tasks
        )
        and dict(binding, blank_sha256=digest(blank)) == read(receipt),
        "arbitration task IDs or receipt changed",
    )
    initial_times = [
        datetime.fromisoformat(row["updated_at"])
        for row in read(manifest)["annotation_provenance"]
    ]
    records, ids, accounts = {}, set(), set()
    for task in tasks:
        require(
            len(task.get("annotations", [])) == task.get("total_annotations") == 1,
            "one clean arbitration record per family required",
        )
        ann = ls._choose_annotation(task)
        require(
            ls._id(ann.get("task")) == task["id"]
            and ls._id(ann.get("project")) == task["project"]
            and ls._id(ann.get("id")) not in ids
            and not ann.get("ground_truth")
            and not ann.get("bulk_created")
            and all(
                ann.get(k) is None
                for k in ("import_id", "parent_prediction", "parent_annotation")
            ),
            "arbitration provenance mismatch",
        )
        ids.add(ann["id"])
        user = ann["completed_by"]
        accounts.add(ls._id(user.get("id") if isinstance(user, dict) else user))
        created, updated = (
            datetime.fromisoformat(ann[k]) for k in ("created_at", "updated_at")
        )
        require(
            created.tzinfo
            and updated.tzinfo
            and max(initial_times) < created <= updated,
            "arbitration must follow initial submissions",
        )
        for item in ann["result"]:
            require(
                item.get("type")
                == ("choices" if item.get("from_name") == "disposition" else "textarea")
                and item.get("to_name") == "group"
                and item.get("origin") in (None, "manual"),
                "arbitration field provenance mismatch",
            )
        fields = ls._annotation_result(ann)
        require(
            set(fields) == set(reconcile.FIELDS_TO_REVIEW) | {"disposition"}
            and fields["disposition"] in {"pending", "excluded", "resolved"}
            and all(fields[k].strip() for k in reconcile.FIELDS_TO_REVIEW),
            "missing arbitration fields",
        )
        records[task["data"]["group"]] = fields
    require(len(accounts) == 1, "mixed arbitration accounts require investigation")
    archive = {
        **binding,
        "raw_sha256": digest(raw),
        "receipt_sha256": digest(receipt),
        "records": records,
        "scope": "custodian_only_uninterpreted_arbitration_recommendations",
        "clinical_signoff": False,
        "gold_created": False,
    }
    ls._private_write(output, ls._pretty_bytes(archive))
    return {
        "saved_groups": len(records),
        "content_mapping_verified": False,
        "gold_created": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    sub = parser.add_subparsers(dest="command", required=True)
    for action in ("bind", "collect"):
        cmd = sub.add_parser(action)
        for name in ("directory", "initial", "manifest", "raw", "receipt"):
            cmd.add_argument("--" + name, type=Path, required=True)
        if action == "collect":
            cmd.add_argument("--blank", type=Path, required=True)
            cmd.add_argument("--output", type=Path, required=True)
    args = vars(parser.parse_args())
    run = {"bind": bind, "collect": collect}[args.pop("command")]
    print(json.dumps(run(**args)))

"""Bound, one-time internal handoffs. No inference of reviewer identity or signoff."""

from __future__ import annotations

from datetime import datetime
import re
from urllib import parse

from benchmark.pace_research.design_review.audit import digest, read, require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_validation import custody
from benchmark.qa import label_studio_review as ls

OTHER_PROJECTS = {37, 39, 59, 60}


def binding(root, seal, tasks, pid, *, blank, inspect):
    inspect(root, seal)
    require(
        ls._id(pid) not in OTHER_PROJECTS and len(tasks) == seal["tasks"],
        "dedicated complete project required",
    )
    rows = {t["data"]["worksheet_code"]: t["data"] for t in read(root / "tasks.json")}
    ids = {}
    for task in tasks:
        code = task["data"]["worksheet_code"]
        require(
            ls._id(task["project"]) == pid
            and ls._id(task["id"]) not in ids.values()
            and code in rows
            and code not in ids
            and task["data"] == rows[code]
            and not any(
                task.get(k)
                for k in (
                    "predictions",
                    "total_predictions",
                    "drafts",
                    "meta",
                    "cancelled_annotations",
                    "comment_count",
                    "unresolved_comment_count",
                )
            )
            and (
                not blank
                or (
                    not task.get("is_labeled")
                    and task.get("annotations") == []
                    and task.get("total_annotations") == 0
                )
            ),
            "wrong or contaminated review task",
        )
        ids[code] = task["id"]
    return {"project": pid, "ids": ids, "prepared_sha256": fingerprint(seal)}


def publish(root, seal, api, *, handover, inspect, settings):
    """Release only after the custodian has checked the shared-account handoff."""
    title = settings["title"]
    inspect(root, seal)
    require(
        handover.keys()
        == {
            "preceding_batch_closed",
            "signed_out_and_rotated",
            "assigned_independent_reviewer",
            "no_known_unblinding",
        }
        and all(v is True for v in handover.values()),
        "unresolved handover or independent reviewer",
    )
    require(
        not any((root / k).exists() for k in ("blank.json", "binding.json")),
        "already assigned",
    )
    listed = api(
        "GET", "/api/projects/?" + parse.urlencode({"title": title, "page_size": 100})
    )
    require(
        not listed.get("next") and listed["count"] == len(listed["results"]),
        "ambiguous project list",
    )
    matches = [p for p in listed["results"] if p["title"] == title]
    require(len(matches) <= 1, "duplicate project")
    project = matches[0] if matches else api("POST", "/api/projects/", settings)
    pid = ls._id(project["id"])
    require(pid not in OTHER_PROJECTS, "dedicated project required")

    def verify_project():
        detail = api("GET", f"/api/projects/{pid}/")
        require(
            all(detail.get(k) == v for k, v in {**settings, "id": pid}.items())
            and not detail.get("expert_instruction")
            and detail["total_annotations_number"]
            == detail["total_predictions_number"]
            == 0
            and detail["task_number"] in (0, seal["tasks"]),
            "wrong settings or project already in use",
        )
        return detail["task_number"]

    if not verify_project():
        api(
            "POST",
            f"/api/projects/{pid}/import?commit_to_project=true",
            read(root / "tasks.json"),
        )
    require(verify_project() == seal["tasks"], "incomplete upload")
    raw = api(
        "GET", f"/api/projects/{pid}/export?exportType=JSON&download_all_tasks=true"
    )
    result = binding(root, seal, raw, pid, blank=True, inspect=inspect)
    ls._private_write(root / "blank.json", ls._pretty_bytes(raw))
    receipt = dict(result, blank_sha256=digest(root / "blank.json"), handover=handover)
    ls._private_write(root / "binding.json", ls._pretty_bytes(receipt))
    return {
        "project": pid,
        "blank_tasks": seal["tasks"],
        "binding_sha256": digest(root / "binding.json"),
        "reader_path": f"/projects/{pid}/data?labeling=1",
        "private_key_uploaded": False,
    }


def submissions(root, seal, source, *, receipt_sha256, inspect, xml, fields):
    """Collect full exports and preserve uncertain decisions. No inference from missing reads."""
    original = read(source)
    tasks, converted = custody.normalize(
        original, xml, stop_field="independence_confirm"
    )
    require(digest(root / "binding.json") == receipt_sha256, "receipt drift")
    receipt = read(root / "binding.json")
    pid = receipt["project"]
    blank = binding(
        root, seal, read(root / "blank.json"), pid, blank=True, inspect=inspect
    )
    require(
        blank == binding(root, seal, tasks, pid, blank=False, inspect=inspect)
        and dict(
            blank,
            blank_sha256=digest(root / "blank.json"),
            handover=receipt["handover"],
        )
        == receipt,
        "assignment mismatch",
    )
    saved, ids, accounts = {}, set(), set()
    for task in tasks:
        require(
            task.get("total_annotations") == len(task["annotations"]) == 1,
            "one opinion required",
        )
        ann = ls._choose_annotation(task)
        user = ann["completed_by"]
        accounts.add(ls._id(user["id"] if isinstance(user, dict) else user))
        created, updated = (
            datetime.fromisoformat(ann[k]) for k in ("created_at", "updated_at")
        )
        require(
            ls._id(ann["id"]) not in ids
            and ls._id(ann["task"]) == task["id"]
            and ls._id(ann["project"]) == pid
            and not ann.get("ground_truth")
            and not ann.get("bulk_created")
            and all(
                ann.get(k) is None
                for k in ("import_id", "parent_prediction", "parent_annotation")
            )
            and created.tzinfo
            and updated.tzinfo
            and created <= updated,
            "invalid provenance",
        )
        ids.add(ann["id"])
        for item in ann["result"]:
            name = item["from_name"]
            require(
                name in fields
                and item.get("origin") in (None, "manual")
                and item.get("type")
                == ("choices" if name in fields[:2] else "textarea")
                and item.get("to_name")
                == ("worksheet_code" if name == fields[0] else "question"),
                "incorrect field provenance",
            )
        data = ls._annotation_result(ann)
        require(
            set(data) == set(fields)
            and data["independence_confirm"] == "confirmed"
            and all(data[k].strip() for k in fields[2:]),
            "incomplete independent review",
        )
        saved[task["data"]["worksheet_code"]] = data
        validate_minutes(data["minutes"])
    require(len(accounts) == 1, "mixed accounts require review")
    return saved, converted


def validate_minutes(value):
    mins = value.strip()
    require(
        mins == "未知"
        or (
            re.fullmatch(r"[0-9]+(?:\.[0-9]+)?", mins)
            and 0 < float(mins) < float("inf")
        ),
        "unrecognized duration",
    )

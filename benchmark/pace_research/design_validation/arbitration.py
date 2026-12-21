"""Publish only a verified post-lock development assignment to the original local platform.

The previous tasks, opinions, first-read copies and field names remain byte-for-byte
unchanged. Display-only headers ask for traceability to all three original readers.
Only the nine data objects and the form are eligible for import.
"""

from __future__ import annotations

import argparse
from hashlib import sha256
import json
from pathlib import Path
from urllib import parse

from benchmark.pace_research.design_followup import reconcile, return_review
from benchmark.pace_research.design_review.audit import digest, read, require
from benchmark.pace_research.design_validation import custody
from benchmark.qa import label_studio_review as ls

BASE = "http://127.0.0.1:8080"
TITLE = "PACE R2 开发题｜第三人整组仲裁（9 组）"
DESCRIPTION = (
    "仅限本轮指定的内部仲裁专家。初判已整批锁定。每组三题，按组一次提交。"
    "保留原文版本、物理页与位置，未决逐项说明。不填写姓名或账号。"
)
GUIDE = (
    "每题按初判原编号逐项处理，写作「第几题·初判几」。甲乙意见另按组内行号处理，包含“无”。",
    "合并、拆分、未采用或待核都要说明。逐项给出适用条件、用途、版本、DOI、PDF页和具体位置。",
    "区间请按天列全含端点日期，分清范围说明与当前依据。条件未满足时另判该项是否仍为必需。",
    "对照原题和等义题。逐题核实待补材料，区分题面缺失、原文缺失和未决分歧。无法确定时请选择未决。",
)


def config():
    base = reconcile.config()
    marker = '  <Text name="guide" value="$guide"/>'
    require(base.count(marker) == 1, "original form changed")
    extra = "\n".join(f'  <Header size="5" value="{line}"/>' for line in GUIDE)
    xml = base.replace(marker, marker + "\n" + extra)
    ls._validate_config(xml)
    require(custody._aliases(xml) == custody._aliases(base), "choice mapping changed")
    return xml


def _expected(root):
    return return_review._check_package(
        root / "second", root / "lock/initial.json", root / "lock/initial.lock-manifest.json"
    )


def _check_handover(root, sealed_lock):
    custody.verify(root, root / "lock", sealed_lock=sealed_lock)
    handover = read(root / "handover.json")
    require(
        handover["technical_lock_sha256"] == sealed_lock
        and handover["project"] == 59
        and handover["third_internal_expert_independent"] is True
        and handover["not_author_or_first_two_readers"] is True
        and handover["centralized_entry_confirmed"] is True
        and handover["signed_out_and_password_rotated"] is True
        and handover["known_unblinding_reported"] is False
        and handover["baseline_review_texts_checked"] == 557
        and not any(handover["screen_signals"].values()),
        "handover or review provenance unresolved",
    )
    require(
        len(_expected(root)) == 9
        and all(isinstance(t, dict) and set(t) == {"data"} for t in read(root / "second/tasks.json")),
        "unexpected arbitration payload",
    )


def _check_config(detail, pid, *, blank):
    require(type(pid) is int and pid > 0 and pid not in (37, 39, 59), "dedicated new project required")
    settings = {
        "id": pid, "title": TITLE, "description": DESCRIPTION, "label_config": config(),
        "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False,
        "show_collab_predictions": False, "show_annotation_history": False,
        "total_predictions_number": 0,
    }
    if blank:
        settings["total_annotations_number"] = 0
    require(
        all(detail.get(k) == v for k, v in settings.items()) and not detail.get("expert_instruction"),
        "different configuration or arbitration already started",
    )


def _readback(root, pid, api, *, blank):
    project = api("GET", f"/api/projects/{pid}/")
    _check_config(project, pid, blank=blank)
    result = api("GET", f"/api/tasks?project={pid}&page_size=100&fields=all")
    tasks = result["tasks"]
    require(
        project["task_number"] == result["total"] == len(tasks)
        and len(tasks) in (0, 9)
        and (not blank or not any(
            t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations")
            or t.get("comment_count") or t.get("predictions") for t in tasks
        )),
        "partial, changed, or already reviewed assignment",
    )
    if tasks:
        binding = return_review._binding(
            root / "second", root / "lock/initial.json", root / "lock/initial.lock-manifest.json", tasks
        )
        require(binding["project"] == pid, "readback from another project")
    return tasks


def publish(root, *, sealed_lock, api):
    _check_handover(root, sealed_lock)
    receipt = root / "second-receipt.json"
    blank = root / "second-blank.json"
    require(not receipt.exists() and not blank.exists(), "previous material exists, verify without reimport")
    query = parse.urlencode({"title": TITLE, "page_size": 100})
    listing = api("GET", "/api/projects/?" + query)
    require(not listing.get("next") and listing["count"] == len(listing["results"]), "ambiguous listing")
    exact = [p for p in listing["results"] if p["title"] == TITLE]
    require(len(exact) <= 1, "multiple existing arbitration projects")
    if exact:
        pid = ls._id(exact[0]["id"])
    else:
        result = api("POST", "/api/projects/", {
            "title": TITLE, "description": DESCRIPTION, "label_config": config(),
            "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False,
            "show_collab_predictions": False, "show_annotation_history": False,
        })
        pid = ls._id(result["id"])
    tasks = _readback(root, pid, api, blank=True)
    if not tasks:
        api("POST", f"/api/projects/{pid}/import?commit_to_project=true", read(root / "second/tasks.json"))
        tasks = _readback(root, pid, api, blank=True)
    require(len(tasks) == 9, "incomplete post-lock upload")
    full = api("GET", f"/api/projects/{pid}/export?exportType=JSON&download_all_tasks=true")
    binding = return_review._binding(
        root / "second", root / "lock/initial.json", root / "lock/initial.lock-manifest.json", full
    )
    require(
        binding["project"] == pid
        and {t["id"]: t["data"] for t in tasks} == {t["id"]: t["data"] for t in full}
        and all(t.get("annotations") == [] and t.get("total_annotations") == 0 for t in full),
        "initial export must match the complete empty roster",
    )
    ls._private_write(blank, ls._pretty_bytes(full))
    return_review.bind(root / "second", root / "lock/initial.json", root / "lock/initial.lock-manifest.json",
                       blank, receipt)
    snapshot = {
        "scope": "development_only_arbitration_at_upload_not_gold",
        "project": pid, "groups": 9, "questions": 27,
        "prior_list_positions": 449, "third_obligation_lines": 110,
        "initial_annotations": 0, "initial_predictions": 0,
        "private_key_uploaded": False, "clinical_signoff": False,
        "reader_path": f"/projects/{pid}/data?labeling=1",
        "private_binding_sha256": digest(receipt),
        "label_config_sha256": sha256(config().encode()).hexdigest(),
        "initial_technical_lock_sha256": sealed_lock,
        "tasks_sha256": digest(root / "second/tasks.json"),
    }
    ls._private_write(root / "arbitration-config.xml", config().encode())
    ls._private_write(root / "arbitration-upload.json", ls._pretty_bytes(snapshot))
    return snapshot


def verify_uploaded(root, snapshot):
    _check_handover(root, snapshot["initial_technical_lock_sha256"])
    require(
        digest(root / "arbitration-config.xml") == sha256(config().encode()).hexdigest()
        == snapshot["label_config_sha256"]
        and snapshot == read(root / "arbitration-upload.json")
        and digest(root / "second-receipt.json") == snapshot["private_binding_sha256"]
        and digest(root / "second/tasks.json") == snapshot["tasks_sha256"],
        "arbitration project, task or receipt drift",
    )
    full = read(root / "second-blank.json")
    binding = return_review._binding(
        root / "second", root / "lock/initial.json", root / "lock/initial.lock-manifest.json", full
    )
    require(
        binding["project"] == snapshot["project"]
        and dict(binding, blank_sha256=digest(root / "second-blank.json")) == read(root / "second-receipt.json")
        and all(t["annotations"] == [] and t["total_annotations"] == 0 for t in full),
        "arbitration blank roster drift",
    )
    return binding["project"]


def api_for(token):
    access = ls._api_token(BASE, token)

    def api(method, path, data=None):
        return ls.api_request(BASE, access, method, path, data, timeout=120)

    return api


def collect(root, snapshot, raw):
    """Map exact disposition labels to aliases and keep the complete original export."""
    verify_uploaded(root, snapshot)
    normalized, conversions = custody.normalize(read(raw), config())
    derived = root / "second-canonical.json"
    ls._private_write(derived, ls._pretty_bytes(normalized))
    sealed = root / "second-lock.json"
    result = return_review.collect(
        root / "second", root / "lock/initial.json", root / "lock/initial.lock-manifest.json",
        derived, root / "second-receipt.json", root / "second-blank.json", sealed
    )
    provenance = {
        "original_export_sha256": digest(raw), "canonical_export_sha256": digest(derived),
        "exact_choice_label_conversions": conversions, "arbitration_lock_sha256": digest(sealed),
        "scope": "arbitration_suggestions_pending_human_reconciliation",
    }
    ls._private_write(root / "second-derivation.json", ls._pretty_bytes(provenance))
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("publish", "verify", "collect"))
    parser.add_argument("--directory", required=True, type=Path)
    parser.add_argument("--sealed-lock")
    parser.add_argument("--raw", type=Path)
    args = parser.parse_args()
    if args.command == "publish":
        local = ls._configured_label_studio_token()
        require(bool(local), "configure the local platform token outside the command line")
        result = publish(args.directory, sealed_lock=args.sealed_lock, api=api_for(local))
    elif args.command == "verify":
        record = read(args.directory / "arbitration-upload.json")
        result = {"verified": verify_uploaded(args.directory, record)}
    else:
        require(args.raw is not None, "full original export required")
        result = collect(args.directory, read(args.directory / "arbitration-upload.json"), args.raw)
    print(json.dumps(result, ensure_ascii=False, indent=2))

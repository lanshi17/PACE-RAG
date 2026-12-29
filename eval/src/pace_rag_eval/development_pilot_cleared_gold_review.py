"""Corrected gold-rubric review for VC-04/VC-05 with non-null source locators."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmark.qa import label_studio_review as ls  # noqa: E402
from pace_rag_eval.development_pilot_supplementary_gold_review import build_config, INSTRUCTIONS  # noqa: E402

DRAFT = EVAL_ROOT / "reports/development-pilot-cleared-gold-draft-v1.json"
TASKS_OUT = EVAL_ROOT / "reports/development-pilot-cleared-gold-review-tasks.json"
CONFIG_OUT = EVAL_ROOT / "reports/development-pilot-cleared-gold-review.xml"
PACKAGE_OUT = EVAL_ROOT / "reports/development-pilot-cleared-gold-review-package.json"
TITLE = "PACE R2 开发试标｜VC-04/VC-05 gold 量表复核补正（6 题）"
DESCRIPTION = "仅限指定复核人。复核VC-04/VC-05共6题gold量表（已附正确来源locator）；不覆盖canonical v7，不授权隐藏执行。"
SCHEMA_VERSION = "pace-dev-pilot-cleared-gold-review-package-v1"
RECEIPT = REPO_ROOT / "tmp/pace-r2-supplementary-cleared-gold-review-project.json"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _pretty(v: Any) -> bytes:
    return (json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_tasks() -> list[dict[str, Any]]:
    draft = _read(DRAFT)
    locators = draft["source_locators"]
    tasks = []
    for q in draft["questions"]:
        fid = q["family_id"]
        gid = q["true_conflict_group_id"]
        loc = locators.get(gid) or locators.get(fid)
        if not loc or not loc.get("locator_a") or not loc.get("locator_b"):
            raise ValueError(f"missing conflict locators for {fid}")
        code = f"rw-goldrevfix-{fid.lower().replace('r2-dev-', '')}-{q['variant_type']}-01"
        rubric = {
            "required_obligations": q["required_obligations"],
            "forbidden_assertions": q["forbidden_assertions"],
            "conditional_change_obligations": q["conditional_change_obligations"],
            "invariant_obligations": q["invariant_obligations"],
            "clinical_notes": q.get("clinical_notes", ""),
        }
        source_locator_text = {
            "source_evidence_ids": q.get("source_evidence_ids", []),
            "true_conflict_group_id": gid,
            "source_locators": loc,
            "draft_question_id": q["draft_question_id"],
        }
        tasks.append({"data": {
            "worksheet_code": code,
            "family_id": fid,
            "variant_type": q["variant_type"],
            "question": q["question"],
            "conditions_text": json.dumps(q["known_conditions"], ensure_ascii=False, sort_keys=True),
            "rubric_text": json.dumps(rubric, ensure_ascii=False, indent=2, sort_keys=True),
            "source_locators_text": json.dumps(source_locator_text, ensure_ascii=False, indent=2, sort_keys=True),
            "instructions_text": INSTRUCTIONS,
        }})
    if len(tasks) != 6:
        raise ValueError("expected 6 VC-04/VC-05 gold review tasks")
    ls._validate_config(build_config())
    return tasks


def write_local_package() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    tasks = build_tasks()
    config = build_config()
    TASKS_OUT.write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    CONFIG_OUT.write_text(config, encoding="utf-8")
    pkg = {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_cleared_vc04_vc05_gold_review_package",
        "status": "local_package_ready_pending_upload_and_gold_review",
        "families": 2, "questions": 6,
        "files": {
            "tasks": str(TASKS_OUT.relative_to(REPO_ROOT)),
            "label_config": str(CONFIG_OUT.relative_to(REPO_ROOT)),
        },
        "hashes": {
            "tasks_sha256": hashlib.sha256(TASKS_OUT.read_bytes()).hexdigest(),
            "label_config_sha256": hashlib.sha256(CONFIG_OUT.read_bytes()).hexdigest(),
        },
        "platform_uploaded": False,
        "gold_inferred": True, "gold_frozen": False, "hidden_execution_allowed": False,
    }
    PACKAGE_OUT.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return tasks, pkg


def upload(api_base: str, token: str) -> dict[str, Any]:
    tasks, pkg = write_local_package()
    config = CONFIG_OUT.read_text(encoding="utf-8")
    query = ls.parse.urlencode({"title": TITLE, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + query)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("Narrow title before create")
    matches = [p for p in listing["results"] if p["title"] == TITLE]
    if len(matches) > 1:
        raise ValueError("ambiguous cleared gold review title")
    project = matches[0] if matches else ls.create_project(api_base, token, TITLE, DESCRIPTION, config, maximum_annotations=1, first_read=True)
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        meta = {
            "id": project_id, "title": TITLE, "description": DESCRIPTION, "label_config": config,
            "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False,
            "show_collab_predictions": False, "show_annotation_history": False,
            "total_annotations_number": 0, "total_predictions_number": 0,
        }
        if any(details.get(k) != v for k, v in meta.items()) or details.get("expert_instruction"):
            raise ValueError("cleared gold review config differs or review begun")
        res = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows = res["tasks"]
        if res["total"] != len(rows) or details["task_number"] != len(rows) or any(
            t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count")
            for t in rows
        ):
            raise ValueError("incomplete or previously reviewed cleared gold batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    if len(rows) != 6:
        raise ValueError("cleared gold review export must contain 6 tasks")
    expected = {t["data"]["worksheet_code"]: t["data"] for t in tasks}
    roster = {}
    for task in rows:
        d = task.get("data") or {}
        code = d.get("worksheet_code")
        if code not in expected or code in roster or ls._id(task.get("project")) != project_id or d != expected[code]:
            raise ValueError("cleared gold review project/task drift")
        roster[code] = ls._id(task.get("id"))
    receipt = {
        "schema_version": "pace-dev-pilot-cleared-gold-review-upload-v1",
        "project_id": project_id, "tasks": 6,
        "task_id_by_worksheet_code": dict(sorted(roster.items())),
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": "development_only_cleared_vc04_vc05_gold_review",
        "maximum_annotations": 1, "human_labels_uploaded": 0,
        "gold_inferred": True, "gold_frozen": False, "hidden_execution_allowed": False,
    }
    ls._private_write(RECEIPT, _pretty(receipt))
    pkg.update({"platform_uploaded": True, "status": "platform_uploaded_pending_gold_review", "project_id": project_id, "receipt": str(RECEIPT.relative_to(REPO_ROOT))})
    PACKAGE_OUT.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"project_id": project_id, "tasks": 6, "receipt": str(RECEIPT), "reviewer_path": f"/projects/{project_id}/data?labeling=1"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit("Set LABEL_STUDIO_TOKEN")
        out = upload(args.api_base, ls._api_token(args.api_base, token))
    else:
        _, pkg = write_local_package()
        out = {"status": pkg["status"], "questions": pkg["questions"]}
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

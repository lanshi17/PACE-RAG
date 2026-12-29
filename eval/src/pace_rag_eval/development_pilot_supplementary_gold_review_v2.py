"""Build/upload gold rubric review for the 13 passed supplementary families (39 questions)."""

from __future__ import annotations

import argparse, hashlib, json, sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
for p in (EVAL_ROOT / "src", EVAL_ROOT, REPO_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from benchmark.qa import label_studio_review as ls  # noqa: E402
from pace_rag_eval.development_pilot_supplementary_gold_review import build_config, INSTRUCTIONS  # noqa: E402

DRAFT = EVAL_ROOT / "reports/development-pilot-supplementary-gold-draft-v2.json"
TASKS_OUT = EVAL_ROOT / "reports/development-pilot-supplementary-gold-review-v2-tasks.json"
CONFIG_OUT = EVAL_ROOT / "reports/development-pilot-supplementary-gold-review-v2.xml"
PACKAGE_OUT = EVAL_ROOT / "reports/development-pilot-supplementary-gold-review-v2-package.json"
TITLE = "PACE R2 开发试标｜补充族13族 gold 量表复核（39 题）"
DESCRIPTION = "仅限指定复核人。复核13个补充开发族39题gold量表草稿；不覆盖canonical v7，不授权隐藏执行。"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-gold-review-v2-package"
RECEIPT = REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-v2-project.json"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _pretty(v: Any) -> bytes:
    return (json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_tasks() -> list[dict[str, Any]]:
    draft = _read(DRAFT)
    tasks = []
    for q in draft["questions"]:
        fid = q["family_id"]
        code = f"rw-goldrev2-{fid.lower().replace('r2-dev-', '')}-{q['variant_type']}-01"
        rubric = {
            "required_obligations": q["required_obligations"],
            "forbidden_assertions": q["forbidden_assertions"],
            "conditional_change_obligations": q["conditional_change_obligations"],
            "invariant_obligations": q["invariant_obligations"],
            "clinical_notes": q.get("clinical_notes", ""),
            "caveats": q.get("caveats", []),
        }
        tasks.append({"data": {
            "worksheet_code": code, "family_id": fid, "variant_type": q["variant_type"],
            "question": q["question"],
            "conditions_text": json.dumps(q["known_conditions"], ensure_ascii=False, sort_keys=True),
            "rubric_text": json.dumps(rubric, ensure_ascii=False, indent=2, sort_keys=True),
            "source_locators_text": json.dumps({
                "draft_question_id": q["draft_question_id"],
                "source_evidence_ids": q["source_evidence_ids"],
                "source_locators": q["source_locators"],
            }, ensure_ascii=False, indent=2, sort_keys=True),
            "instructions_text": INSTRUCTIONS,
        }})
    if len(tasks) != 39 or len({t["data"]["worksheet_code"] for t in tasks}) != 39:
        raise ValueError("expected 39 unique gold review tasks")
    ls._validate_config(build_config())
    return tasks


def write_local() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    tasks = build_tasks(); config = build_config()
    TASKS_OUT.write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    CONFIG_OUT.write_text(config, encoding="utf-8")
    pkg = {
        "schema_version": SCHEMA_VERSION, "scope": "development_only_supplementary_gold_review_v2_package",
        "status": "local_package_ready_pending_upload_and_gold_review",
        "families": 13, "questions": 39,
        "hashes": {"tasks_sha256": hashlib.sha256(TASKS_OUT.read_bytes()).hexdigest(), "label_config_sha256": hashlib.sha256(CONFIG_OUT.read_bytes()).hexdigest()},
        "platform_uploaded": False, "gold_inferred": True, "gold_frozen": False, "hidden_execution_allowed": False,
    }
    PACKAGE_OUT.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return tasks, pkg


def upload(api_base: str, token: str) -> dict[str, Any]:
    tasks, pkg = write_local(); config = CONFIG_OUT.read_text(encoding="utf-8")
    q = ls.parse.urlencode({"title": TITLE, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + q)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("narrow title before create")
    matches = [p for p in listing["results"] if p["title"] == TITLE]
    if len(matches) > 1:
        raise ValueError("ambiguous title")
    project = matches[0] if matches else ls.create_project(api_base, token, TITLE, DESCRIPTION, config, maximum_annotations=1, first_read=True)
    pid = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{pid}/")
        meta = {"id": pid, "title": TITLE, "description": DESCRIPTION, "label_config": config, "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False, "show_collab_predictions": False, "show_annotation_history": False, "total_annotations_number": 0, "total_predictions_number": 0}
        if any(details.get(k) != v for k, v in meta.items()) or details.get("expert_instruction"):
            raise ValueError("config differs or review begun")
        res = ls.api_request(api_base, token, "GET", f"/api/tasks?project={pid}&page_size=100&fields=all")
        rows = res["tasks"]
        if res["total"] != len(rows) or details["task_number"] != len(rows) or any(t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count") for t in rows):
            raise ValueError("incomplete or reviewed batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, pid, tasks[:20])
        ls.import_tasks(api_base, token, pid, tasks[20:])
        rows = read_back()
    if len(rows) != 39:
        raise ValueError("expected 39 tasks")
    expected = {t["data"]["worksheet_code"]: t["data"] for t in tasks}
    roster = {}
    for t in rows:
        d = t.get("data") or {}; code = d.get("worksheet_code")
        if code not in expected or code in roster or ls._id(t.get("project")) != pid or d != expected[code]:
            raise ValueError("project/task drift")
        roster[code] = ls._id(t.get("id"))
    receipt = {
        "schema_version": "pace-dev-pilot-supplementary-gold-review-v2-upload-v1",
        "project_id": pid, "tasks": 39, "task_id_by_worksheet_code": dict(sorted(roster.items())),
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": "development_only_supplementary_gold_review_v2", "maximum_annotations": 1,
        "human_labels_uploaded": 0, "gold_inferred": True, "gold_frozen": False, "hidden_execution_allowed": False,
    }
    ls._private_write(RECEIPT, _pretty(receipt))
    pkg.update({"platform_uploaded": True, "status": "platform_uploaded_pending_gold_review", "project_id": pid, "receipt": str(RECEIPT.relative_to(REPO_ROOT))})
    PACKAGE_OUT.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"project_id": pid, "tasks": 39, "receipt": str(RECEIPT), "reviewer_path": f"/projects/{pid}/data?labeling=1"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080"); parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit("Set LABEL_STUDIO_TOKEN")
        out = upload(args.api_base, ls._api_token(args.api_base, token))
    else:
        _, pkg = write_local(); out = {"status": pkg["status"], "questions": 39}
    print(json.dumps(out, ensure_ascii=False)); return 0


if __name__ == "__main__":
    raise SystemExit(main())

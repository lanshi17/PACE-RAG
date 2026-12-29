"""Single-question gold review for corrected VC-05 invariant_control rubric."""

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

DRAFT = EVAL_ROOT / "reports/development-pilot-cleared-gold-draft-v1.json"
TASKS_OUT = EVAL_ROOT / "reports/development-pilot-vc05-invariant-gold-review-tasks.json"
CONFIG_OUT = EVAL_ROOT / "reports/development-pilot-vc05-invariant-gold-review.xml"
PACKAGE_OUT = EVAL_ROOT / "reports/development-pilot-vc05-invariant-gold-review-package.json"
TITLE = "PACE R2 开发试标｜VC-05 invariant gold 复核补正（1 题）"
DESCRIPTION = "仅限指定复核人。复核VC-05 invariant_control修订gold量表；不覆盖canonical v7。"
SCHEMA_VERSION = "pace-dev-pilot-vc05-invariant-gold-review-package-v1"
RECEIPT = REPO_ROOT / "tmp/pace-r2-supplementary-vc05-invariant-gold-review-project.json"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _pretty(v: Any) -> bytes:
    return (json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_tasks() -> list[dict[str, Any]]:
    draft = _read(DRAFT)
    q = next(x for x in draft["questions"] if x["family_id"] == "R2-DEV-VC-05" and x["variant_type"] == "invariant_control")
    loc = draft["source_locators"].get(q["true_conflict_group_id"])
    if not loc or not loc.get("locator_a") or not loc.get("locator_b"):
        raise ValueError("missing VC-05 conflict locators")
    rubric = {
        "required_obligations": q["required_obligations"],
        "forbidden_assertions": q["forbidden_assertions"],
        "conditional_change_obligations": q["conditional_change_obligations"],
        "invariant_obligations": q["invariant_obligations"],
        "clinical_notes": q["clinical_notes"],
    }
    code = "rw-goldrevfix-vc-05-invariant_control-02"
    tasks = [{"data": {
        "worksheet_code": code, "family_id": "R2-DEV-VC-05", "variant_type": "invariant_control",
        "question": q["question"],
        "conditions_text": json.dumps(q["known_conditions"], ensure_ascii=False, sort_keys=True),
        "rubric_text": json.dumps(rubric, ensure_ascii=False, indent=2, sort_keys=True),
        "source_locators_text": json.dumps({
            "source_evidence_ids": q["source_evidence_ids"],
            "true_conflict_group_id": q["true_conflict_group_id"],
            "source_locators": loc,
            "draft_question_id": q["draft_question_id"],
        }, ensure_ascii=False, indent=2, sort_keys=True),
        "instructions_text": INSTRUCTIONS,
    }}]
    ls._validate_config(build_config())
    return tasks


def write_local() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    tasks = build_tasks(); config = build_config()
    TASKS_OUT.write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    CONFIG_OUT.write_text(config, encoding="utf-8")
    pkg = {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_vc05_invariant_gold_review_package",
        "status": "local_package_ready_pending_upload_and_gold_review",
        "families": 1, "questions": 1,
        "hashes": {
            "tasks_sha256": hashlib.sha256(TASKS_OUT.read_bytes()).hexdigest(),
            "label_config_sha256": hashlib.sha256(CONFIG_OUT.read_bytes()).hexdigest(),
        },
        "platform_uploaded": False, "gold_inferred": True, "gold_frozen": False, "hidden_execution_allowed": False,
    }
    PACKAGE_OUT.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return tasks, pkg


def upload(api_base: str, token: str) -> dict[str, Any]:
    tasks, pkg = write_local(); config = CONFIG_OUT.read_text(encoding="utf-8")
    q = ls.parse.urlencode({"title": TITLE, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + q)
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
        ls.import_tasks(api_base, token, pid, tasks); rows = read_back()
    if len(rows) != 1:
        raise ValueError("expected 1 task")
    expected = tasks[0]["data"]
    d = rows[0].get("data") or {}
    if d != expected or ls._id(rows[0].get("project")) != pid:
        raise ValueError("project/task drift")
    receipt = {
        "schema_version": "pace-dev-pilot-vc05-invariant-gold-review-upload-v1",
        "project_id": pid, "tasks": 1,
        "task_id_by_worksheet_code": {d["worksheet_code"]: ls._id(rows[0].get("id"))},
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": "development_only_vc05_invariant_gold_review", "maximum_annotations": 1,
        "human_labels_uploaded": 0, "gold_inferred": True, "gold_frozen": False, "hidden_execution_allowed": False,
    }
    ls._private_write(RECEIPT, _pretty(receipt))
    pkg.update({"platform_uploaded": True, "status": "platform_uploaded_pending_gold_review", "project_id": pid, "receipt": str(RECEIPT.relative_to(REPO_ROOT))})
    PACKAGE_OUT.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"project_id": pid, "tasks": 1, "receipt": str(RECEIPT), "reviewer_path": f"/projects/{pid}/data?labeling=1"}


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
        _, pkg = write_local(); out = {"status": pkg["status"], "questions": 1}
    print(json.dumps(out, ensure_ascii=False)); return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Build and upload the gold-rubric review task for 5 passed/cleared families."""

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

RESOURCED_DRAFT = EVAL_ROOT / "reports/development-pilot-supplementary-gold-draft-v1.json"
CLEARED_DRAFT = EVAL_ROOT / "reports/development-pilot-cleared-gold-draft-v1.json"
TASKS_OUT = EVAL_ROOT / "reports/development-pilot-supplementary-gold-review-tasks.json"
CONFIG_OUT = EVAL_ROOT / "reports/development-pilot-supplementary-gold-review.xml"
PACKAGE_OUT = EVAL_ROOT / "reports/development-pilot-supplementary-gold-review-package.json"
TITLE = "PACE R2 开发试标｜补充族5族 gold 量表复核（15 题）"
DESCRIPTION = "仅限本轮指定复核人。复核5个补充开发族15题的gold量表草稿；不覆盖canonical v7，不授权隐藏执行。"
SCHEMA_VERSION = "pace-dev-pilot-supplementary-gold-review-package-v1"
RECEIPT = REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-project.json"
INSTRUCTIONS = "\n".join([
    "本任务复核5个补充开发族共15题的 gold 量表草稿：GA-05、UN-05、VC-03、VC-04、VC-05。",
    "每题给出题面、条件、草稿rubric（required_obligations、forbidden_assertions、conditional_change/invariant obligations）及冻结来源locator。",
    "请逐题核对：1) 必需义务是否完整且均由冻结来源支持；2) 禁止断言是否恰当且不超出引文；3) condition_change/invariant obligations是否与条件变化一致；4) 是否存在需要补证或删改的表述；5) 是否可进入最终 gold signoff。",
    "必填：rubric_decision（通过/需修改/拒绝）、required_obligations_review、forbidden_assertions_review、conditional_invariant_alignment、source_support_assessment、decision_basis、uncertainty_reason；minutes可选。",
    "不填写姓名或账号；整题一次提交，不回改。",
])


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _pretty(v: Any) -> bytes:
    return (json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 补充开发族 gold 量表复核"/>
  <Text name="instructions" value="$instructions_text"/>
  <Text name="worksheet_code" value="$worksheet_code"/>
  <Text name="family_id" value="$family_id"/>
  <Text name="variant_type" value="$variant_type"/>
  <Text name="question" value="$question"/>
  <Text name="conditions_text" value="$conditions_text"/>
  <Text name="rubric_text" value="$rubric_text"/>
  <Text name="source_locators_text" value="$source_locators_text"/>
  <TextArea name="rubric_decision" toName="worksheet_code" rows="2" editable="true" required="true"/>
  <TextArea name="required_obligations_review" toName="worksheet_code" rows="5" editable="true" required="true"/>
  <TextArea name="forbidden_assertions_review" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="conditional_invariant_alignment" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="source_support_assessment" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="decision_basis" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="uncertainty_reason" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="worksheet_code" rows="1" editable="true" required="false"/>
</View>"""


def build_tasks() -> list[dict[str, Any]]:
    tasks = []
    for draft_path in (RESOURCED_DRAFT, CLEARED_DRAFT):
        draft = _read(draft_path)
        locators = draft.get("source_locators", {})
        for q in draft["questions"]:
            fid = q["family_id"]
            code = f"rw-goldrev-{fid.lower().replace('r2-dev-', '')}-{q['variant_type']}-01"
            rubric = {
                "required_obligations": q["required_obligations"],
                "forbidden_assertions": q["forbidden_assertions"],
                "conditional_change_obligations": q["conditional_change_obligations"],
                "invariant_obligations": q["invariant_obligations"],
                "clinical_notes": q.get("clinical_notes", ""),
            }
            loc = locators.get(fid)
            if loc is None:
                group_id = q.get("true_conflict_group_id")
                if group_id:
                    loc = locators.get(group_id)
            if loc is None:
                raise ValueError(f"missing source locators for {fid} / {q['draft_question_id']}")
            tasks.append({"data": {
                "worksheet_code": code,
                "family_id": fid,
                "variant_type": q["variant_type"],
                "question": q["question"],
                "conditions_text": json.dumps(q["known_conditions"], ensure_ascii=False, sort_keys=True),
                "rubric_text": json.dumps(rubric, ensure_ascii=False, indent=2, sort_keys=True),
                "source_locators_text": json.dumps({"source_evidence_ids": q.get("source_evidence_ids", []), "source_locators": loc, "draft_question_id": q["draft_question_id"]}, ensure_ascii=False, indent=2, sort_keys=True),
                "instructions_text": INSTRUCTIONS,
            }})
    if len(tasks) != 15:
        raise ValueError(f"expected 15 gold review tasks, got {len(tasks)}")
    if len({t["data"]["worksheet_code"] for t in tasks}) != 15:
        raise ValueError("duplicate gold review worksheet code")
    ls._validate_config(build_config())
    return tasks


def write_local_package() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    tasks = build_tasks()
    config = build_config()
    TASKS_OUT.write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    CONFIG_OUT.write_text(config, encoding="utf-8")
    pkg = {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_supplementary_gold_review_package",
        "status": "local_package_ready_pending_upload_and_gold_review",
        "families": 5,
        "questions": 15,
        "files": {
            "tasks": str(TASKS_OUT.relative_to(REPO_ROOT)),
            "label_config": str(CONFIG_OUT.relative_to(REPO_ROOT)),
        },
        "hashes": {
            "tasks_sha256": hashlib.sha256(TASKS_OUT.read_bytes()).hexdigest(),
            "label_config_sha256": hashlib.sha256(CONFIG_OUT.read_bytes()).hexdigest(),
        },
        "platform_uploaded": False,
        "gold_inferred": True,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
    }
    PACKAGE_OUT.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return tasks, pkg


def upload(api_base: str, token: str) -> dict[str, Any]:
    tasks, pkg = write_local_package()
    config = CONFIG_OUT.read_text(encoding="utf-8")
    query = ls.parse.urlencode({"title": TITLE, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + query)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("Narrow gold review title before create")
    matches = [p for p in listing["results"] if p["title"] == TITLE]
    if len(matches) > 1:
        raise ValueError("ambiguous gold review title")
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
            raise ValueError("gold review config differs or review begun")
        res = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows = res["tasks"]
        if res["total"] != len(rows) or details["task_number"] != len(rows) or any(
            t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count")
            for t in rows
        ):
            raise ValueError("incomplete or previously reviewed gold review batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks[:8])
        ls.import_tasks(api_base, token, project_id, tasks[8:])
        rows = read_back()
    if len(rows) != 15:
        raise ValueError("gold review export must contain 15 tasks")
    expected = {t["data"]["worksheet_code"]: t["data"] for t in tasks}
    roster = {}
    for task in rows:
        d = task.get("data") or {}
        code = d.get("worksheet_code")
        if code not in expected or code in roster or ls._id(task.get("project")) != project_id or d != expected[code]:
            raise ValueError("gold review project/task drift")
        roster[code] = ls._id(task.get("id"))
    receipt = {
        "schema_version": "pace-dev-pilot-supplementary-gold-review-upload-v1",
        "project_id": project_id, "tasks": 15,
        "task_id_by_worksheet_code": dict(sorted(roster.items())),
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": "development_only_supplementary_gold_review",
        "maximum_annotations": 1, "human_labels_uploaded": 0,
        "gold_inferred": True, "gold_frozen": False, "hidden_execution_allowed": False,
    }
    ls._private_write(RECEIPT, _pretty(receipt))
    pkg["platform_uploaded"] = True
    pkg["status"] = "platform_uploaded_pending_gold_review"
    pkg["project_id"] = project_id
    pkg["receipt"] = str(RECEIPT.relative_to(REPO_ROOT))
    PACKAGE_OUT.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"project_id": project_id, "tasks": 15, "receipt": str(RECEIPT), "reviewer_path": f"/projects/{project_id}/data?labeling=1"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    out = {}
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit("Set LABEL_STUDIO_TOKEN")
        access = ls._api_token(args.api_base, token)
        out = upload(args.api_base, access)
    else:
        _, pkg = write_local_package()
        out = {"status": pkg["status"], "questions": pkg["questions"]}
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

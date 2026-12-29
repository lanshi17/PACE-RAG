"""Upload the canonical freeze decision task for the approved CE-02 rewrite."""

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

TITLE = "PACE R2 开发试标｜CE-02 改写 canonical 冻结策略决定（1 项）"
DESCRIPTION = (
    "仅限本轮指定负责人。CE-02 改写三变体已获项目 126 签核通过并生成 canonical 冻结提案；"
    "请决定采用新协议版本纳入 CE-02（可能变成 8 族/24 题），或保持 v7 的 7 族冻结面板、"
    "将 CE-02 改写留待后续面板。本任务不自动写 canonical gold，不调用模型或网络，不授权隐藏执行。"
)
SCOPE = "development_only_ce02_canonical_freeze_decision"
SCHEMA_VERSION = "pace-dev-pilot-ce02-canonical-decision-upload-v1"
PROPOSAL_PATH = EVAL_ROOT / "reports/development-pilot-rewrite-ce02-canonical-proposal.json"
INSTRUCTIONS = "\n".join(
    [
        "材料：CE-02 改写提案（proposal_text）、draft gold 摘要、签核与来源限制。",
        "请选择 canonical_decision：",
        "A) new_protocol_v8_8_families：启动新协议/gold 版本，把 CE-02 改写纳入试标池（8 族/24 题，需更新 expected checks）；",
        "B) keep_v7_7_families_defer_ce02：保持当前 v7 冻结 7 族面板不变，把 CE-02 改写留待后续面板；",
        "C) blocked：暂不决定/存在未解决前置条件（请写 uncertainty_reason）。",
        "请填写 selected_protocol_version、rationale、required_updates 与 uncertainty_reason；无更新或待补材料则写“无”。",
        "注意：A/B 复核为同一账号模型辅助标注且已记录来源限制；如要求独立人类双审，请在 required_updates/uncertainty_reason 写明。",
        "不填写姓名或账号；提交后不回改；不授权隐藏执行。",
    ]
)


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 开发试标 · CE-02 canonical 冻结策略决定"/>
  <Text name="instructions" value="$instructions_text"/>
  <Text name="worksheet_code" value="$worksheet_code"/>
  <Header value="冻结提案材料"/>
  <Text name="proposal_text" value="$proposal_text"/>
  <Text name="signoff_text" value="$signoff_text"/>
  <Header value="决定（全部必填）"/>
  <Choices name="canonical_decision" toName="worksheet_code" choice="single" required="true">
    <Choice value="new_protocol_v8_8_families"/>
    <Choice value="keep_v7_7_families_defer_ce02"/>
    <Choice value="blocked"/>
  </Choices>
  <TextArea name="selected_protocol_version" toName="worksheet_code" rows="2" editable="true" required="true"/>
  <TextArea name="rationale" toName="worksheet_code" rows="5" editable="true" required="true"/>
  <TextArea name="required_updates" toName="worksheet_code" rows="5" editable="true" required="true"/>
  <TextArea name="uncertainty_reason" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="worksheet_code" rows="1" editable="true" required="false"/>
</View>"""


def build_tasks() -> list[dict[str, Any]]:
    proposal = json.loads(PROPOSAL_PATH.read_text(encoding="utf-8"))
    if proposal.get("status") != "ready_for_canonical_freeze_decision":
        raise ValueError("CE-02 canonical proposal is not ready")
    proposal_text = json.dumps(proposal, ensure_ascii=False, indent=2, sort_keys=True)
    signoff_text = json.dumps(
        {
            "approved_draft_question_ids": proposal.get("approved_draft_question_ids"),
            "clinical_signoff_attested": proposal.get("clinical_signoff_attested"),
            "source_limitation": proposal.get("source_limitation"),
            "required_decisions_before_apply": proposal.get("required_decisions_before_apply"),
        },
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )
    tasks = [
        {
            "data": {
                "worksheet_code": "ce02-canonical-decision-01",
                "instructions_text": INSTRUCTIONS,
                "proposal_text": proposal_text,
                "signoff_text": signoff_text,
            }
        }
    ]
    ls._validate_config(build_config())
    return tasks


def upload_decision(api_base: str, token: str, *, tasks_out: Path | None = None, config_out: Path | None = None, receipt_out: Path | None = None) -> dict[str, Any]:
    tasks = build_tasks()
    config = build_config()
    if tasks_out is not None:
        tasks_out.parent.mkdir(parents=True, exist_ok=True)
        tasks_out.write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if config_out is not None:
        config_out.parent.mkdir(parents=True, exist_ok=True)
        config_out.write_text(config, encoding="utf-8")
    query = ls.parse.urlencode({"title": TITLE, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + query)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("Narrow project title before creating decision batch")
    matches = [p for p in listing["results"] if p["title"] == TITLE]
    if len(matches) > 1:
        raise ValueError("ambiguous canonical decision project title")
    project = matches[0] if matches else ls.create_project(api_base, token, TITLE, DESCRIPTION, config, maximum_annotations=1, first_read=True)
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        meta = {"id": project_id, "title": TITLE, "description": DESCRIPTION, "label_config": config, "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False, "show_collab_predictions": False, "show_annotation_history": False, "total_annotations_number": 0, "total_predictions_number": 0}
        if any(details.get(k) != v for k, v in meta.items()) or details.get("expert_instruction"):
            raise ValueError("canonical decision config differs or review has begun. Do not reimport")
        result = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows = result["tasks"]
        if result["total"] != len(rows) or details["task_number"] != len(rows) or any(t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count") for t in rows):
            raise ValueError("incomplete or previously reviewed canonical decision batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    expected = tasks[0]["data"]
    if len(rows) != 1 or rows[0].get("data") != expected or int(rows[0].get("project") or 0) != project_id:
        raise ValueError("canonical decision project or task content drift")
    receipt = {
        "schema_version": SCHEMA_VERSION,
        "project_id": project_id,
        "tasks": 1,
        "task_id_by_worksheet_code": {expected["worksheet_code"]: ls._id(rows[0].get("id"))},
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": SCOPE,
        "maximum_annotations": 1,
        "human_labels_uploaded": 0,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
    }
    if receipt_out is not None:
        ls._private_write(receipt_out, _pretty(receipt))
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080")
    parser.add_argument("--tasks-out", type=Path)
    parser.add_argument("--config-out", type=Path)
    parser.add_argument("--receipt-out", type=Path)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    tasks = build_tasks()
    config = build_config()
    if args.tasks_out:
        args.tasks_out.parent.mkdir(parents=True, exist_ok=True)
        args.tasks_out.write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if args.config_out:
        args.config_out.parent.mkdir(parents=True, exist_ok=True)
        args.config_out.write_text(config, encoding="utf-8")
    summary = {"title": TITLE, "tasks": len(tasks), "config_valid": True, "uploaded": False}
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit("Set LABEL_STUDIO_TOKEN in the environment or ignored eval/src/benchmark/.env")
        access = ls._api_token(args.api_base, token)
        dest = args.receipt_out or REPO_ROOT / "tmp/pace-r2-ce02-canonical-decision-project.json"
        receipt = upload_decision(args.api_base, access, tasks_out=args.tasks_out, config_out=args.config_out, receipt_out=dest)
        summary.update({"uploaded": True, "project_id": receipt["project_id"], "verified_tasks": receipt["tasks"], "receipt": str(dest), "reviewer_path": f"/projects/{receipt['project_id']}/data?labeling=1"})
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

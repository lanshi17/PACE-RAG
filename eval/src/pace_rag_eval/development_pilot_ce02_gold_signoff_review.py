"""Upload final arbitration/sign-off review for the compiled CE-02 rewrite gold draft."""

from __future__ import annotations

import argparse
import hashlib
import html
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
from pace_rag_eval.development_pilot_signoff import EVIDENCE_CANDIDATES  # noqa: E402

TITLE = "PACE R2 开发试标｜CE-02 改写 gold 最终仲裁签核（1 族 3 变体）"
DESCRIPTION = (
    "仅限本轮指定签核人。CE-02 改写稿 A/B 量表复核一致（差异 0），"
    "请审阅编译后的 3 变体 draft gold、证据与 A/B 比较，给出签核决定；"
    "本任务不自动写 canonical gold，不调用模型或网络，不授权隐藏执行。"
)
SCOPE = "development_only_ce02_rewrite_gold_final_arbitration_signoff"
SCHEMA_VERSION = "pace-dev-pilot-ce02-gold-signoff-upload-v1"
DRAFT_PATH = EVAL_ROOT / "reports/development-pilot-rewrite-ce02-gold-draft.json"
COMPARISON_PATH = EVAL_ROOT / "reports/development-pilot-rewrite-ce02-gold-review-comparison.json"
INSTRUCTIONS = "\n".join(
    [
        "请复核 CE-02 改写三变体的 draft gold（base/condition_change/invariant_control）。",
        "A/B 量表复核差异为 0；仍须由签核人检查证据绑定、义务分母和禁止断言。",
        "请填写 signoff_decision：approve_as_development_rewrite_gold / needs_revision / blocked。",
        "若 approve：approved_draft_question_ids 逐行写齐 3 个 draft_question_id；若 blocked/needs_revision：可写“无”。",
        "required_changes：写需修改项，无则写“无”；attestation_basis 写签核依据与证据核对。",
        "注意：平台记录中 A/B 标注可能来自同一账号，若非独立复核者请注明这一来源限制，不要声称独立人类双审。",
        "不填写姓名或账号；提交后不回改；如无法确认写 uncertainty_reason 与待补材料。",
    ]
)


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _evidence_html(evidence_ids: list[str]) -> str:
    records = {row["evidence_id"]: row for row in json.loads(EVIDENCE_CANDIDATES.read_text(encoding="utf-8"))["records"]}
    blocks = []
    for eid in evidence_ids:
        item = records[eid]
        meta = f"evidence_id: {eid} / source_id: {item.get('source_id')} / version: {item.get('document_version')} / page: {item.get('page_start')}-{item.get('page_end')} / anchor_id: {item.get('evidence_store_anchor_id')}"
        blocks.append(f"<div><b>{html.escape(meta)}</b></div><pre style='white-space:pre-wrap'>{html.escape(str(item.get('excerpt') or ''))}</pre>")
    return "".join(blocks)


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 开发试标 · CE-02 改写 gold 最终签核"/>
  <Text name="instructions" value="$instructions_text"/>
  <Text name="worksheet_code" value="$worksheet_code"/>
  <Header value="A/B 复核比较与 draft gold"/>
  <Text name="comparison_text" value="$comparison_text"/>
  <Text name="draft_gold_text" value="$draft_gold_text"/>
  <Header value="冻结证据原文"/>
  <HyperText name="evidence" value="$evidence_html"/>
  <Header value="签核决定（全部必填）"/>
  <Choices name="signoff_decision" toName="worksheet_code" choice="single" required="true">
    <Choice value="approve_as_development_rewrite_gold"/>
    <Choice value="needs_revision"/>
    <Choice value="blocked"/>
  </Choices>
  <TextArea name="approved_draft_question_ids" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="required_changes" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="attestation_basis" toName="worksheet_code" rows="5" editable="true" required="true"/>
  <TextArea name="uncertainty_reason" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="worksheet_code" rows="1" editable="true" required="false"/>
</View>"""


def build_tasks() -> list[dict[str, Any]]:
    draft = json.loads(DRAFT_PATH.read_text(encoding="utf-8"))
    comparison = json.loads(COMPARISON_PATH.read_text(encoding="utf-8"))
    if draft.get("family_id") != "R2-DEV-CE-02" or len(draft.get("questions", [])) != 3:
        raise ValueError("unexpected CE-02 draft gold")
    if comparison.get("status") != "a_b_agree_pending_arbitration_and_signoff":
        raise ValueError("CE-02 A/B comparison is not agreement-ready")
    evidence_ids = sorted({eid for q in draft["questions"] for eid in q.get("candidate_evidence_ids", [])})
    draft_lines = []
    for q in draft["questions"]:
        draft_lines += [
            f"### {q['draft_question_id']} ({q['variant_type']})",
            f"question: {q['question']}",
            f"conditions: {json.dumps(q['known_conditions'], ensure_ascii=False, sort_keys=True)}",
            f"applicability: {json.dumps(q['applicability'], ensure_ascii=False, sort_keys=True)}",
            f"required: {json.dumps(q['required_obligations'], ensure_ascii=False)}",
            f"forbidden: {json.dumps(q['forbidden_assertions'], ensure_ascii=False)}",
            f"conditional_change: {json.dumps(q['conditional_change_obligations'], ensure_ascii=False)}",
            f"invariant: {json.dumps(q['invariant_obligations'], ensure_ascii=False)}",
        ]
    comparison_text = json.dumps(
        {
            "status": comparison.get("status"),
            "difference_field_count": comparison.get("difference_field_count"),
            "provenance": comparison.get("provenance"),
            "note": "A/B 平台标注账号记录见 provenance；若为同一账号，请按来源限制记录而非独立人类双审。",
        },
        ensure_ascii=False,
        indent=2,
        sort_keys=True,
    )
    tasks = [
        {
            "data": {
                "worksheet_code": "ce02-gold-signoff-01",
                "instructions_text": INSTRUCTIONS,
                "comparison_text": comparison_text,
                "draft_gold_text": "\n".join(draft_lines),
                "evidence_html": _evidence_html(evidence_ids),
            }
        }
    ]
    ls._validate_config(build_config())
    return tasks


def upload_signoff(api_base: str, token: str, *, tasks_out: Path | None = None, config_out: Path | None = None, receipt_out: Path | None = None) -> dict[str, Any]:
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
        raise ValueError("Narrow the project title before trying to create a batch")
    matches = [project for project in listing["results"] if project["title"] == TITLE]
    if len(matches) > 1:
        raise ValueError("Ambiguous CE-02 signoff project title")
    project = matches[0] if matches else ls.create_project(api_base, token, TITLE, DESCRIPTION, config, maximum_annotations=1, first_read=True)
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        meta = {"id": project_id, "title": TITLE, "description": DESCRIPTION, "label_config": config, "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False, "show_collab_predictions": False, "show_annotation_history": False, "total_annotations_number": 0, "total_predictions_number": 0}
        if any(details.get(k) != v for k, v in meta.items()) or details.get("expert_instruction"):
            raise ValueError("CE-02 signoff project config differs or review has begun. Do not reimport")
        result = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows = result["tasks"]
        if result["total"] != len(rows) or details["task_number"] != len(rows) or any(t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count") for t in rows):
            raise ValueError("Incomplete or previously reviewed CE-02 signoff batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    expected = tasks[0]["data"]
    if len(rows) != 1 or rows[0].get("data") != expected or int(rows[0].get("project") or 0) != project_id:
        raise ValueError("CE-02 signoff project or task content drift")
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
        dest = args.receipt_out or REPO_ROOT / "tmp/pace-r2-ce02-gold-signoff-project.json"
        receipt = upload_signoff(args.api_base, access, tasks_out=args.tasks_out, config_out=args.config_out, receipt_out=dest)
        summary.update({"uploaded": True, "project_id": receipt["project_id"], "verified_tasks": receipt["tasks"], "receipt": str(dest), "reviewer_path": f"/projects/{receipt['project_id']}/data?labeling=1"})
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

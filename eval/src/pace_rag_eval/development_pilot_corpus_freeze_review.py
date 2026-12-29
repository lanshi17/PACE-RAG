"""Upload formal freeze-review task for the staged 74-document corpus/time view."""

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

TITLE = "PACE R2 开发试标｜新版语料与时间视图正式冻结复核（74 篇）"
DESCRIPTION = (
    "仅限本轮指定协议/语料负责人。新的 74 篇可用文档 corpus/time view staging 已通过容量与 14 篇未知年份解析；"
    "请决定是否批准新协议版本的语料/TimeView 正式冻结。本任务不自动改 canonical v7，不授权 hidden execution。"
)
SCOPE = "development_only_corpus_time_view_formal_freeze_approval"
SCHEMA_VERSION = "pace-dev-pilot-corpus-freeze-review-upload-v1"
FREEZE_JSON = EVAL_ROOT / "reports/development-pilot-corpus-expansion-freeze-candidate.json"
YEAR_JSON = EVAL_ROOT / "reports/development-pilot-corpus-expansion-year-resolution.json"
SELECTION_JSON = EVAL_ROOT / "reports/development-pilot-corpus-expansion-automatedpubmed-selection.json"
INSTRUCTIONS = "\n".join(
    [
        "请复核新版 corpus/time view staging：74 份可用唯一 PDF、7 份 duplicate、0 error、0 partial。",
        "14 篇未知年份已确认（13 篇使用 MinerU page-1 解析；1 篇因 flash-extract 10MB 限制使用 pdftotext fallback），time_view_unknown_year_count=0。",
        "请核对 corpus manifest SHA256、time_view SHA256、AutomatedPubMed 48 篇选择和年份 resolution 报告。",
        "请填写 freeze_decision：approve_new_protocol_corpus_time_view_freeze / needs_revision / blocked。",
        "若 approve：selected_protocol_version 填新协议版本，approved_corpus_manifest_sha256 与 approved_time_view_sha256 填冻结候选中的两个 SHA256；",
        "required_changes 写还需核对/修改项（无则写“无”）；attestation_basis 写审查依据；uncertainty_reason 如实记录来源限制。",
        "注意：本任务只决定新版本 corpus/time view 冻结；不授权隐藏执行，不自动修改 canonical v7，不代替临床/统计签核与 confirmed_N 决策。",
        "不填写姓名或账号；提交后不回改。",
    ]
)


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 开发试标 · 新版语料/TimeView 正式冻结复核"/>
  <Text name="instructions" value="$instructions_text"/>
  <Text name="worksheet_code" value="$worksheet_code"/>
  <Header value="冻结候选与年份解析材料"/>
  <Text name="freeze_text" value="$freeze_text"/>
  <Text name="year_resolution_text" value="$year_resolution_text"/>
  <Text name="selection_summary_text" value="$selection_summary_text"/>
  <Header value="决定（全部必填）"/>
  <Choices name="freeze_decision" toName="worksheet_code" choice="single" required="true">
    <Choice value="approve_new_protocol_corpus_time_view_freeze"/>
    <Choice value="needs_revision"/>
    <Choice value="blocked"/>
  </Choices>
  <TextArea name="selected_protocol_version" toName="worksheet_code" rows="2" editable="true" required="true"/>
  <TextArea name="approved_corpus_manifest_sha256" toName="worksheet_code" rows="2" editable="true" required="true"/>
  <TextArea name="approved_time_view_sha256" toName="worksheet_code" rows="2" editable="true" required="true"/>
  <TextArea name="required_changes" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="attestation_basis" toName="worksheet_code" rows="5" editable="true" required="true"/>
  <TextArea name="uncertainty_reason" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="worksheet_code" rows="1" editable="true" required="false"/>
</View>"""


def build_tasks() -> list[dict[str, Any]]:
    freeze = json.loads(FREEZE_JSON.read_text(encoding="utf-8"))
    years = json.loads(YEAR_JSON.read_text(encoding="utf-8"))
    selection = json.loads(SELECTION_JSON.read_text(encoding="utf-8"))
    if freeze.get("status") != "staged_corpus_and_time_view_resolved_ready_for_formal_freeze_review":
        raise ValueError("freeze candidate not ready for formal review")
    if freeze.get("time_view_unknown_year_count") != 0 or years.get("resolved_count") != 14 or years.get("unresolved_count") != 0:
        raise ValueError("unknown-year resolution incomplete")
    task = {
        "data": {
            "worksheet_code": "corpus-freeze-review-01",
            "instructions_text": INSTRUCTIONS,
            "freeze_text": json.dumps(freeze, ensure_ascii=False, indent=2, sort_keys=True),
            "year_resolution_text": json.dumps(years, ensure_ascii=False, indent=2, sort_keys=True),
            "selection_summary_text": json.dumps(
                {
                    "automatedpubmed_selected_count": selection.get("selected_count"),
                    "total_available_candidates_after_filter": selection.get("total_available_candidates_after_filter"),
                    "selection_rule": selection.get("selection_rule"),
                    "records": [
                        {k: r.get(k) for k in ("index", "pmid", "doi", "title", "journal", "year", "score")}
                        for r in selection.get("records", [])
                    ],
                },
                ensure_ascii=False,
                indent=2,
                sort_keys=True,
            ),
        }
    }
    ls._validate_config(build_config())
    return [task]


def upload_review(api_base: str, token: str, *, tasks_out: Path | None = None, config_out: Path | None = None, receipt_out: Path | None = None) -> dict[str, Any]:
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
        raise ValueError("Narrow title before creating freeze review batch")
    matches = [p for p in listing["results"] if p["title"] == TITLE]
    if len(matches) > 1:
        raise ValueError("ambiguous corpus freeze review title")
    project = matches[0] if matches else ls.create_project(api_base, token, TITLE, DESCRIPTION, config, maximum_annotations=1, first_read=True)
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        meta = {"id": project_id, "title": TITLE, "description": DESCRIPTION, "label_config": config, "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False, "show_collab_predictions": False, "show_annotation_history": False, "total_annotations_number": 0, "total_predictions_number": 0}
        if any(details.get(k) != v for k, v in meta.items()) or details.get("expert_instruction"):
            raise ValueError("corpus freeze review config differs or review has begun. Do not reimport")
        result = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows = result["tasks"]
        if result["total"] != len(rows) or details["task_number"] != len(rows) or any(t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count") for t in rows):
            raise ValueError("incomplete or previously reviewed corpus freeze batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    expected = tasks[0]["data"]
    if len(rows) != 1 or rows[0].get("data") != expected or int(rows[0].get("project") or 0) != project_id:
        raise ValueError("corpus freeze project or task content drift")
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
        dest = args.receipt_out or REPO_ROOT / "tmp/pace-r2-corpus-freeze-review-project.json"
        receipt = upload_review(args.api_base, access, tasks_out=args.tasks_out, config_out=args.config_out, receipt_out=dest)
        summary.update({"uploaded": True, "project_id": receipt["project_id"], "verified_tasks": receipt["tasks"], "receipt": str(dest), "reviewer_path": f"/projects/{receipt['project_id']}/data?labeling=1"})
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

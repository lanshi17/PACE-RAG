"""Upload task for identifying/adjudicating 4 bilateral true-conflict groups from frozen corpus."""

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

TITLE = "PACE R2 开发试标｜同范围真冲突双侧来源识别与临床裁决（需 4 组）"
DESCRIPTION = (
    "仅限本轮指定临床复核人。基于已冻结的 74 篇 corpus/time view（v8 staging），"
    "识别并裁决至少 4 组同人群/孕周/目的/有效范围的独立真冲突；每组须给出两份可定位原文、"
    "冲突建议与临床确认。本任务不创建隐藏题/gold，不授权隐藏执行。"
)
SCOPE = "development_only_true_conflict_source_identification_and_adjudication"
SCHEMA_VERSION = "pace-dev-pilot-true-conflict-review-upload-v1"
CORPUS_MANIFEST = EVAL_ROOT / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
SELECTION = EVAL_ROOT / "reports/development-pilot-corpus-expansion-automatedpubmed-selection.json"
FREEZE = EVAL_ROOT / "src/benchmark/data/corpus_expansion_v1/freeze_v8.json"
INSTRUCTIONS = "\n".join(
    [
        "目标：补齐 4 组独立同范围真冲突（每组两种可定位来源；临床确认其范围相同且建议不相容）。",
        "仅可使用已冻结 v8 staging corpus 的 74 篇文档作候选来源；不要把同源转载/版本升级/表面范围差异当真实冲突。",
        "请用以下行格式填写 conflict_groups（至少 4 行；无法找到则写 blocked 说明，不要虚构来源）：",
        "GROUP_ID | source_A | locator_A(page/anchor/quote) | source_B | locator_B(page/anchor/quote) | shared_scope(population/gestation/purpose) | incompatible_recommendations | clinical_adjudication | status",
        "不得把同一对来源重复计数；不得把仅阈值/作用不同或无直接原文的猜测标为确认冲突。",
        "请填写 source_review_notes、uncertainty_reason、minutes；如某组只有单侧来源请标记单侧缺失。",
        "不填写姓名或账号；提交后不回改。"
    ]
)


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 开发试标 · 同范围真冲突双侧来源识别与临床裁决"/>
  <Text name="instructions" value="$instructions_text"/>
  <Text name="worksheet_code" value="$worksheet_code"/>
  <Text name="freeze_text" value="$freeze_text"/>
  <Text name="corpus_inventory_text" value="$corpus_inventory_text"/>
  <TextArea name="conflict_groups" toName="worksheet_code" rows="12" editable="true" required="true"/>
  <TextArea name="source_review_notes" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="uncertainty_reason" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="worksheet_code" rows="1" editable="true" required="false"/>
</View>"""


def build_tasks() -> list[dict[str, Any]]:
    manifest = json.loads(CORPUS_MANIFEST.read_text(encoding="utf-8"))
    selection = json.loads(SELECTION.read_text(encoding="utf-8"))
    freeze = json.loads(FREEZE.read_text(encoding="utf-8"))
    new_by_file = {r["file"]: r for r in selection.get("records", [])}
    lines = []
    for d in manifest["documents"]:
        if d["status"] not in {"ok", "partial"}:
            continue
        info = new_by_file.get(d["pdf_file"])
        if info:
            lines.append(
                f"{d['source_id']} | {info.get('year')} | {info.get('journal')} | {info.get('doi')} | {info.get('title')}"
            )
        else:
            lines.append(
                f"{d['source_id']} | pdf={d['pdf_file']} | doi={d.get('page1_doi')}"
            )
    task = {
        "data": {
            "worksheet_code": "true-conflict-review-01",
            "instructions_text": INSTRUCTIONS,
            "freeze_text": json.dumps(freeze, ensure_ascii=False, indent=2, sort_keys=True),
            "corpus_inventory_text": "\n".join(lines),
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
        raise ValueError("Narrow title before creating conflict review batch")
    matches = [p for p in listing["results"] if p["title"] == TITLE]
    if len(matches) > 1:
        raise ValueError("ambiguous true conflict project title")
    project = matches[0] if matches else ls.create_project(api_base, token, TITLE, DESCRIPTION, config, maximum_annotations=1, first_read=True)
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        meta = {"id": project_id, "title": TITLE, "description": DESCRIPTION, "label_config": config, "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False, "show_collab_predictions": False, "show_annotation_history": False, "total_annotations_number": 0, "total_predictions_number": 0}
        if any(details.get(k) != v for k, v in meta.items()) or details.get("expert_instruction"):
            raise ValueError("true conflict review config differs or review has begun. Do not reimport")
        result = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows = result["tasks"]
        if result["total"] != len(rows) or details["task_number"] != len(rows) or any(t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count") for t in rows):
            raise ValueError("incomplete or previously reviewed true conflict batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    expected = tasks[0]["data"]
    if len(rows) != 1 or rows[0].get("data") != expected or int(rows[0].get("project") or 0) != project_id:
        raise ValueError("true conflict project or task content drift")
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
        dest = args.receipt_out or REPO_ROOT / "tmp/pace-r2-true-conflict-review-project.json"
        receipt = upload_review(args.api_base, access, tasks_out=args.tasks_out, config_out=args.config_out, receipt_out=dest)
        summary.update({"uploaded": True, "project_id": receipt["project_id"], "verified_tasks": receipt["tasks"], "receipt": str(dest), "reviewer_path": f"/projects/{receipt['project_id']}/data?labeling=1"})
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

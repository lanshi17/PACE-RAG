"""Upload a revision task for GA-01 after condition-discriminability audit failure."""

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
from pace_rag_eval.development_pilot_signoff import (  # noqa: E402
    DEV_FAMILIES,
    EVIDENCE_CANDIDATES,
)

TITLE = "PACE R2 开发试标｜GA-01 改写条件判别力修订"
DESCRIPTION = (
    "仅限本轮指定出题/复核人。审计发现上一版 GA-01 改写的 condition_change 只改 dating_source，"
    "但 E-AMNIO 摘录仅约束 15+0 completed weeks（Grade A），两种定年来源下答案不变；"
    "请整族修订 GA-01，三变体必须在同一冻结证据下成立且 condition_change 实际改变可判义务/答案。"
)
SCOPE = "development_only_ga01_rewrite_condition_discriminability_revision"
SCHEMA_VERSION = "pace-dev-pilot-ga01-rewrite-revision-upload-v1"
DEFAULT_PARSED = REPO_ROOT / "tmp/pace-r2-family-rewrite-v2-parsed.json"
INSTRUCTIONS = "\n".join(
    [
        "上一版 GA-01 改写被审计判定为需要修订：base 与 condition_change 的 gestational_age_days 都是 122（>15+0），",
        "仅改变 dating_source（reliable_lmp ↔ first_trimester_crl_ultrasound）。",
        "但冻结证据 E-AMNIO 原文仅为：Amniocentesis should be performed at or beyond 15 + 0 completed weeks of gestation (GRADE OF RECOMMENDATION: A)。",
        "该摘录不含定年来源依赖；因此 base 与 condition_change 的正确回答相同，条件变化无判别力。",
        "请修订 GA-01 全族：base/invariant_condition 等义且条件一致；condition_change 必须仅改一个可核事实并实际改变可判义务或答案。",
        "若无法在当前冻结证据 E-AMNIO 下做出有判别力且不重蹈旧族/历史复用题的重写，请在 uncertainty_reason 明确说明并给出所需新证据；不得虚构证据。",
        "不得复用历史复用题 PU-L4-004 的核心情境、措辞、must-have 义务或派生关系；若使用当前证据不足以支持新变体，明确标记 blocked。",
        "不填写姓名或账号；提交后不回改。",
    ]
)
HISTORY_META = [
    {
        "question_id": "PU-L4-004",
        "question": "A 39-year-old woman at 16 weeks' gestation declines amniocentesis because she has read that it causes miscarriage in more than 5% of cases. She asks whether her fear is justified. How should she be counseled?",
        "clinical_scenario": "Perceived risk of invasive prenatal diagnosis",
        "must_have": [
            "The procedure-related fetal loss risk of amniocentesis is far below the commonly feared 5% figure",
            "The decision should follow genetic counseling with a documented indication",
            "Both amniocentesis and chorionic villus sampling are diagnostic options in experienced hands",
        ],
    }
]


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _evidence_html(candidate_ids: list[str]) -> str:
    records = {
        row["evidence_id"]: row
        for row in json.loads(EVIDENCE_CANDIDATES.read_text(encoding="utf-8"))["records"]
    }
    blocks = []
    for eid in candidate_ids:
        item = records[eid]
        meta = f"evidence_id: {eid} / source_id: {item.get('source_id')} / page: {item.get('page_start')}-{item.get('page_end')} / anchor_id: {item.get('evidence_store_anchor_id')}"
        excerpt = html.escape(str(item.get("excerpt") or ""))
        blocks.append(f'<div><b>{html.escape(meta)}</b></div><pre style="white-space:pre-wrap">{excerpt}</pre>')
    return "".join(blocks)


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 开发试标 · GA-01 改写条件判别力修订"/>
  <Text name="instructions" value="$instructions_text"/>
  <Text name="worksheet_code" value="$worksheet_code"/>
  <Header value="旧族与历史复用题（禁止复用）"/>
  <Text name="original_questions" value="$original_questions"/>
  <Text name="history_question" value="$history_question"/>
  <Header value="上一版改写（已判定需修订）"/>
  <Text name="previous_rewrite" value="$previous_rewrite"/>
  <Header value="冻结证据原文"/>
  <HyperText name="evidence" value="$evidence_html"/>
  <Header value="修订稿（全部必填；若不可行在 fields 写 blocked 说明）"/>
  <TextArea name="new_base_question" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="new_base_conditions" toName="worksheet_code" rows="2" editable="true" required="true"/>
  <TextArea name="new_condition_question" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="new_condition_conditions" toName="worksheet_code" rows="2" editable="true" required="true"/>
  <TextArea name="change_axis" toName="worksheet_code" rows="1" editable="true" required="true"/>
  <TextArea name="new_invariant_question" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="new_invariant_conditions" toName="worksheet_code" rows="2" editable="true" required="true"/>
  <TextArea name="discriminability_basis" toName="worksheet_code" rows="5" editable="true" required="true"/>
  <TextArea name="uncertainty_reason" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="worksheet_code" rows="1" editable="true" required="false"/>
</View>"""


def build_tasks() -> list[dict[str, Any]]:
    parsed = json.loads(DEFAULT_PARSED.read_text(encoding="utf-8"))
    previous = parsed["R2-DEV-GA-01"]
    dev = json.loads(DEV_FAMILIES.read_text(encoding="utf-8"))
    original = next(row for row in dev["records"] if row["scenario_family_id"] == "R2-DEV-GA-01")
    original_lines = "\n".join(f"{v['variant_type']}: {v['question']} | {v['known_conditions']}" for v in original["variants"])
    task_data = {
        "worksheet_code": "rw-ga-01-revision-01",
        "instructions_text": INSTRUCTIONS,
        "original_questions": original_lines,
        "history_question": json.dumps(HISTORY_META, ensure_ascii=False, indent=2),
        "previous_rewrite": json.dumps(
            {
                key: previous[key]
                for key in (
                    "new_base_question",
                    "new_base_conditions",
                    "new_condition_question",
                    "new_condition_conditions",
                    "change_axis",
                    "new_invariant_question",
                    "new_invariant_conditions",
                    "rewrite_basis",
                )
            },
            ensure_ascii=False,
            indent=2,
        ),
        "evidence_html": _evidence_html(previous["candidate_evidence_ids"]),
    }
    tasks = [{"data": task_data}]
    ls._validate_config(build_config())
    return tasks


def _roster(tasks: list[dict[str, Any]], project_id: int) -> dict[str, int]:
    expected = build_tasks()
    if len(tasks) != 1 or len(expected) != 1:
        raise ValueError("GA-01 revision roster must contain one task")
    task = tasks[0]
    data = task.get("data") or {}
    if ls._id(task.get("project")) != project_id or data != expected[0]["data"]:
        raise ValueError("GA-01 revision project or task content drift")
    if task.get("predictions") or task.get("total_predictions") or task.get("meta"):
        raise ValueError("unexpected prediction or metadata in GA-01 revision task")
    if data.get("worksheet_code") != "rw-ga-01-revision-01":
        raise ValueError("unexpected GA-01 worksheet code")
    return {"rw-ga-01-revision-01": ls._id(task.get("id"))}


def upload_revision(api_base: str, token: str, *, tasks_out: Path | None = None, config_out: Path | None = None, receipt_out: Path | None = None) -> dict[str, Any]:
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
        raise ValueError("Ambiguous GA-01 revision project title")
    project = matches[0] if matches else ls.create_project(
        api_base, token, TITLE, DESCRIPTION, config, maximum_annotations=1, first_read=True
    )
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        meta = {"id": project_id, "title": TITLE, "description": DESCRIPTION, "label_config": config, "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False, "show_collab_predictions": False, "show_annotation_history": False, "total_annotations_number": 0, "total_predictions_number": 0}
        if any(details.get(k) != v for k, v in meta.items()) or details.get("expert_instruction"):
            raise ValueError("GA-01 revision config differs or review has begun. Do not reimport")
        result = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows = result["tasks"]
        if result["total"] != len(rows) or details["task_number"] != len(rows) or any(t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count") for t in rows):
            raise ValueError("Incomplete or previously reviewed GA-01 revision batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    roster = _roster(rows, project_id)
    receipt = {
        "schema_version": SCHEMA_VERSION,
        "project_id": project_id,
        "tasks": len(roster),
        "task_id_by_worksheet_code": roster,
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
        dest = args.receipt_out or REPO_ROOT / "tmp/pace-r2-ga01-rewrite-revision-project.json"
        receipt = upload_revision(args.api_base, access, tasks_out=args.tasks_out, config_out=args.config_out, receipt_out=dest)
        summary.update({"uploaded": True, "project_id": receipt["project_id"], "verified_tasks": receipt["tasks"], "receipt": str(dest), "reviewer_path": f"/projects/{receipt['project_id']}/data?labeling=1"})
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

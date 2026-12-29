"""Upload the gold-rubric review task for the two rewritten excluded families.

Reads the validated project-120 rewrite proposal and asks a clinical reviewer to
confirm the rubric fields (applicability, required/conditional/invariant
obligations, forbidden assertions) for the six new question variants.
"""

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

TITLE = "PACE R2 开发试标｜CE-02 改写 gold 量表复核（3 题）"
DESCRIPTION = (
    "仅限本轮指定复核人。基于项目 120 的 CE-02 整族改写稿和冻结证据，"
    "逐题给出 applicability、required_obligations、forbidden_assertions、"
    "conditional_change_obligations、invariant_obligations 与依据。"
    "本任务不创建最终 gold，不调用模型或网络，不授权隐藏执行。"
)
SCOPE = "development_only_rewritten_ce02_gold_rubric_review"
SCHEMA_VERSION = "pace-dev-pilot-rewrite-ce02-gold-review-upload-v1"
DEFAULT_PARSED = REPO_ROOT / "tmp/pace-r2-family-rewrite-v2-parsed.json"
INSTRUCTIONS = "\n".join(
    [
        "本任务复核项目 120 的 CE-02 整族改写稿（base/condition_change/invariant_control 共 3 题）；GA-01 已因条件变化无判别力另行修订，不纳入本任务。",
        "请依据冻结证据原文，填写：applicability（如 E-AMNIO=Applicable）、",
        "required_obligations（每行一条必需义务）、forbidden_assertions（每行一条禁止断言，无则写“无”）、",
        "conditional_change_obligations（条件变化题专有；其他题型写“无”）、",
        "invariant_obligations（等义题专有；其他题型写“无”）、decision_basis 与 uncertainty_reason。",
        "注意 base 与 invariant_control 的 required_obligations 必须逐项等数对齐（等义题保留 base 义务分母）；",
        "condition_change 只改变已知条件中的一个 fact；不得改写题面或证据。",
        "不填写姓名或账号；整题一次提交，不回改；如无法确定写 uncertainty_reason 与待补材料。",
    ]
)


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _lines(value: Any) -> list[str]:
    return [line.strip() for line in str(value).splitlines() if line.strip()]


def _evidence_html(candidate_ids: list[str]) -> str:
    records = {
        row["evidence_id"]: row
        for row in json.loads(EVIDENCE_CANDIDATES.read_text(encoding="utf-8"))["records"]
    }
    blocks = []
    for eid in candidate_ids:
        item = records.get(eid)
        if item is None:
            raise ValueError(f"unknown evidence id: {eid}")
        meta = " / ".join(
            [
                f"evidence_id: {item['evidence_id']}",
                f"source_id: {item.get('source_id')}",
                f"document_version: {item.get('document_version')}",
                f"page: {item.get('page_start')}-{item.get('page_end')}",
                f"anchor_id: {item.get('evidence_store_anchor_id')}",
            ]
        )
        excerpt = html.escape(str(item.get("excerpt") or ""))
        blocks.append(
            f'<div class="evidence"><div><b>{html.escape(meta)}</b></div>'
            f'<pre style="white-space:pre-wrap">{excerpt}</pre></div>'
        )
    return "".join(blocks)


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 开发试标 · 改写两族 gold 量表复核"/>
  <Text name="instructions" value="$instructions_text"/>
  <Header value="题目信息"/>
  <Text name="worksheet_code" value="$worksheet_code"/>
  <Text name="family_id" value="$family_id"/>
  <Text name="variant_type" value="$variant_type"/>
  <Text name="question" value="$question"/>
  <Text name="conditions_text" value="$conditions_text"/>
  <Text name="rewrite_basis" value="$rewrite_basis"/>
  <Header value="冻结证据原文"/>
  <HyperText name="evidence" value="$evidence_html"/>
  <Header value="量表字段（全部必填）"/>
  <TextArea name="applicability" toName="worksheet_code" rows="2" editable="true" required="true"/>
  <TextArea name="required_obligations" toName="worksheet_code" rows="7" editable="true" required="true"/>
  <TextArea name="forbidden_assertions" toName="worksheet_code" rows="5" editable="true" required="true"/>
  <TextArea name="conditional_change_obligations" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="invariant_obligations" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="decision_basis" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="uncertainty_reason" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="worksheet_code" rows="1" editable="true" required="false"/>
</View>"""


def build_tasks() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    parsed = json.loads(DEFAULT_PARSED.read_text(encoding="utf-8"))
    if "R2-DEV-CE-02" not in parsed:
        raise ValueError("missing parsed CE-02 rewrite")
    tasks = []
    mapping: dict[str, dict[str, Any]] = {}
    for family in ["R2-DEV-CE-02"]:
        item = parsed[family]
        variants = [
            ("base", item["new_base_question"], item["new_base_conditions"]),
            ("condition_change", item["new_condition_question"], item["new_condition_conditions"]),
            ("invariant_control", item["new_invariant_question"], item["new_invariant_conditions"]),
        ]
        for variant, question, conditions in variants:
            code = f"rw-{family.lower().replace('r2-dev-', '')}-{variant}-01"
            if code in mapping:
                raise ValueError("duplicate worksheet code")
            tasks.append(
                {
                    "data": {
                        "worksheet_code": code,
                        "family_id": family,
                        "variant_type": variant,
                        "question": question,
                        "conditions_text": json.dumps(
                            conditions, ensure_ascii=False, sort_keys=True
                        ),
                        "rewrite_basis": item["rewrite_basis"],
                        "evidence_html": _evidence_html(item["candidate_evidence_ids"]),
                        "instructions_text": INSTRUCTIONS,
                    }
                }
            )
            mapping[code] = {
                "family_id": family,
                "variant_type": variant,
                "question": question,
                "conditions": conditions,
            }
    if len(tasks) != 3:
        raise ValueError("expected 3 rewritten CE-02 rubric tasks")
    ls._validate_config(build_config())
    return tasks, mapping


def _roster(tasks: list[dict[str, Any]], project_id: int, expected: dict[str, dict[str, Any]]) -> dict[str, int]:
    expected_data = {task["data"]["worksheet_code"]: task["data"] for task in build_tasks()[0]}
    if len(tasks) != len(expected):
        raise ValueError("rewrite gold export must contain 3 tasks")
    mapping = {}
    for task in tasks:
        data = task.get("data") or {}
        code = data.get("worksheet_code")
        if code not in expected_data or code in mapping or ls._id(task.get("id")) in mapping.values():
            raise ValueError("unknown or duplicate worksheet code or task ID")
        if ls._id(task.get("project")) != project_id or data != expected_data[code]:
            raise ValueError("rewrite gold project or task content drift")
        if task.get("predictions") or task.get("total_predictions") or task.get("meta"):
            raise ValueError("unexpected prediction or metadata in rewrite gold task")
        mapping[code] = ls._id(task.get("id"))
    return dict(sorted(mapping.items()))


def upload_gold(api_base: str, token: str, *, tasks_out: Path | None = None, config_out: Path | None = None, receipt_out: Path | None = None) -> dict[str, Any]:
    tasks, _mapping = build_tasks()
    expected = mapping = {task["data"]["worksheet_code"]: task["data"] for task in tasks}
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
        raise ValueError("Ambiguous rewrite gold project title")
    project = matches[0] if matches else ls.create_project(
        api_base, token, TITLE, DESCRIPTION, config, maximum_annotations=1, first_read=True
    )
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        expected_meta = {
            "id": project_id,
            "title": TITLE,
            "description": DESCRIPTION,
            "label_config": config,
            "maximum_annotations": 1,
            "show_skip_button": False,
            "enable_empty_annotation": False,
            "show_collab_predictions": False,
            "show_annotation_history": False,
            "total_annotations_number": 0,
            "total_predictions_number": 0,
        }
        if any(details.get(k) != v for k, v in expected_meta.items()) or details.get("expert_instruction"):
            raise ValueError("Rewrite gold project config differs or review has begun. Do not reimport")
        result = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows = result["tasks"]
        if result["total"] != len(rows) or details["task_number"] != len(rows) or any(
            t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count")
            for t in rows
        ):
            raise ValueError("Incomplete or previously reviewed rewrite gold batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    roster = _roster(rows, project_id, expected)
    receipt = {
        "schema_version": SCHEMA_VERSION,
        "project_id": project_id,
        "tasks": len(roster),
        "task_id_by_worksheet_code": roster,
        "worksheet_by_family_variant": {key: f"{value['family_id']}::{value['variant_type']}" for key, value in mapping.items()},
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
    tasks, _ = build_tasks()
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
        dest = args.receipt_out or REPO_ROOT / "tmp/pace-r2-ce02-gold-review-project.json"
        receipt = upload_gold(
            args.api_base, access, tasks_out=args.tasks_out, config_out=args.config_out, receipt_out=dest
        )
        summary.update(
            {
                "uploaded": True,
                "project_id": receipt["project_id"],
                "verified_tasks": receipt["tasks"],
                "receipt": str(dest),
                "reviewer_path": f"/projects/{receipt['project_id']}/data?labeling=1",
            }
        )
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

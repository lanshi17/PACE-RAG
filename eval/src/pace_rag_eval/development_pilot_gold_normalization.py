"""Prepare/uploads a review task to align invariant_control obligation denominators.

The approved gold has base/invariant_control required-obligation count mismatches
in six of seven eligible families, blocking formal pilot.describe() validation
(`roster_index` requires equal base/invariant denominators).  This task shows
each affected family's base and invariant question/evidence with the frozen
obligations and asks the reviewer to rewrite invariant obligations one-for-one
against the base obligation count.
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
from pace_rag_eval.development_pilot_signoff import (  # noqa: E402
    DEFAULT_GOLD_PATH,
    EVIDENCE_CANDIDATES,
)

TITLE = "PACE R2 开发试标｜gold v2 等义题义务分母对齐复核（6 族）"
DESCRIPTION = (
    "仅限本轮指定复核人。展示 6 个分母不一致家族的题面、证据、冻结义务；"
    "请按 base 义务数量逐项给出等义题 invariant_control 的对应义务文本。"
    "本任务不创建 gold，不调用模型或网络，不授权隐藏执行。"
)
SCOPE = "development_only_gold_v2_invariant_denominator_review"
SCHEMA_VERSION = "pace-dev-pilot-gold-normalization-upload-v1"
INSTRUCTIONS = "\n".join(
    [
        "本任务用于修复 approved gold v1 中 invariant_control 与 base 的 required_obligations 数量不一致。",
        "每题列出 base 的冻结必需义务 B1..Bn，以及当前等的 invariant_control 题和当前义务。",
        "请逐项输出恰好 n 行：",
        "B编号 | 等义题应使用的义务文本（改写以贴合等义题题面，但不得合并、拆分或遗漏 base 的任何一项） | 对应说明与依据。",
        "必须保持与 base 相同的义务数量与顺序；可引用证据原文说明措辞调整。",
        "不得修改 base 义务、禁止断言、题面、条件或证据 ID；不填写姓名或账号。",
        "如有无法逐项对应的义务，在 uncertainty_reason 写明原因与待补材料，不要静默删并。",
    ]
)
USES_SLOT = "obs"


def _pretty_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _evidence_html(candidate_ids: list[str]) -> str:
    records = {
        row["evidence_id"]: row
        for row in json.loads(EVIDENCE_CANDIDATES.read_text(encoding="utf-8"))["records"]
    }
    blocks = []
    for evidence_id in candidate_ids:
        item = records.get(evidence_id)
        if item is None:
            raise ValueError(f"unknown evidence id: {evidence_id}")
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
  <Header value="PACE R2 开发试标 · gold v2 等义题义务分母对齐复核"/>
  <Text name="instructions" value="$instructions_text"/>
  <Header value="家族"/>
  <Text name="family_id" value="$family_id"/>
  <Header value="原题（base）"/>
  <Text name="base_meta" value="$base_meta"/>
  <Text name="base_question" value="$base_question"/>
  <Header value="等义题（invariant_control）"/>
  <Text name="invariant_meta" value="$invariant_meta"/>
  <Text name="invariant_question" value="$invariant_question"/>
  <Header value="候选证据原文"/>
  <HyperText name="evidence" value="$evidence_html"/>
  <Header value="冻结 base 必需义务"/>
  <Text name="base_required" value="$base_required_text"/>
  <Header value="冻结 base 禁止断言"/>
  <Text name="base_forbidden" value="$base_forbidden_text"/>
  <Header value="当前 invariant_control 必需义务（待对齐）"/>
  <Text name="invariant_required" value="$invariant_required_text"/>
  <Header value="当前 invariant_control 禁止断言"/>
  <Text name="invariant_forbidden" value="$invariant_forbidden_text"/>
  <Header value="对齐结果（全部必填）"/>
  <TextArea name="invariant_required_aligned" toName="family_id" rows="10" editable="true" required="true"/>
  <TextArea name="basis" toName="family_id" rows="5" editable="true" required="true"/>
  <TextArea name="uncertainty_reason" toName="family_id" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="family_id" rows="1" editable="true" required="false"/>
</View>"""


def _families_by_name() -> dict[str, dict[str, dict[str, Any]]]:
    payload = json.loads(DEFAULT_GOLD_PATH.read_text(encoding="utf-8"))
    grouped: dict[str, dict[str, dict[str, Any]]] = {}
    for row in payload["questions"]:
        grouped.setdefault(row["family_id"], {})[row["variant_type"]] = row
    return grouped


def mismatched_families() -> list[str]:
    result = []
    for family, variants in sorted(_families_by_name().items()):
        if len(variants["base"]["required_obligations"]) != len(
            variants["invariant_control"]["required_obligations"]
        ):
            result.append(family)
    if len(result) != 6:
        raise ValueError(f"expected 6 denominator-mismatch families, got {result}")
    return result


def build_tasks() -> list[dict[str, Any]]:
    grouped = _families_by_name()
    tasks = []
    for family in mismatched_families():
        base = grouped[family]["base"]
        inv = grouped[family]["invariant_control"]
        candidate_ids = list(base["candidate_evidence_ids"])
        if candidate_ids != list(inv["candidate_evidence_ids"]):
            raise ValueError(f"{family}: base/invariant evidence IDs differ")
        base_lines = "\n".join(
            f"B{i}. {text}" for i, text in enumerate(base["required_obligations"], 1)
        )
        base_forbidden = "\n".join(
            f"BF{i}. {text}" for i, text in enumerate(base["forbidden_assertions"], 1)
        )
        inv_lines = "\n".join(
            f"I{i}. {text}" for i, text in enumerate(inv["required_obligations"], 1)
        )
        inv_forbidden = "\n".join(
            f"IF{i}. {text}" for i, text in enumerate(inv["forbidden_assertions"], 1)
        )
        tasks.append(
            {
                "data": {
                    "family_id": family,
                    "instructions_text": INSTRUCTIONS,
                    "base_meta": json.dumps(
                        {
                            "draft_question_id": base["draft_question_id"],
                            "variant_type": "base",
                            "known_conditions": base["known_conditions"],
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    "base_question": base["question"],
                    "invariant_meta": json.dumps(
                        {
                            "draft_question_id": inv["draft_question_id"],
                            "variant_type": "invariant_control",
                            "known_conditions": inv["known_conditions"],
                        },
                        ensure_ascii=False,
                        sort_keys=True,
                    ),
                    "invariant_question": inv["question"],
                    "evidence_html": _evidence_html(candidate_ids),
                    "base_required_text": base_lines,
                    "base_forbidden_text": base_forbidden,
                    "invariant_required_text": inv_lines,
                    "invariant_forbidden_text": inv_forbidden,
                }
            }
        )
    if len(tasks) != 6:
        raise ValueError("gold normalization roster must contain 6 tasks")
    ls._validate_config(build_config())
    return tasks


def _roster(tasks: list[dict[str, Any]], project_id: int) -> dict[str, int]:
    expected = {task["data"]["family_id"]: task["data"] for task in build_tasks()}
    if not isinstance(tasks, list) or len(tasks) != len(expected):
        raise ValueError("normalization export must contain all 6 tasks")
    mapping: dict[str, int] = {}
    for task in tasks:
        data = task.get("data") or {}
        family = data.get("family_id")
        if family not in expected or family in mapping or ls._id(task.get("id")) in mapping.values():
            raise ValueError("unknown or duplicate family/task ID")
        if ls._id(task.get("project")) != project_id or data != expected[family]:
            raise ValueError("normalization project or task content drift")
        if task.get("predictions") or task.get("total_predictions") or task.get("meta"):
            raise ValueError("unexpected prediction or metadata in normalization task")
        mapping[family] = ls._id(task.get("id"))
    return dict(sorted(mapping.items()))


def upload_normalization(api_base: str, token: str, *, tasks_out: Path | None = None, config_out: Path | None = None, receipt_out: Path | None = None) -> dict[str, Any]:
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
        raise ValueError("Ambiguous normalization project title")
    project = matches[0] if matches else ls.create_project(
        api_base, token, TITLE, DESCRIPTION, config, maximum_annotations=1, first_read=True
    )
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        expected = {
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
        if any(details.get(key) != value for key, value in expected.items()) or details.get("expert_instruction"):
            raise ValueError("Normalization project config differs or review has begun. Do not reimport")
        result = ls.api_request(
            api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all"
        )
        rows = result["tasks"]
        if result["total"] != len(rows) or details["task_number"] != len(rows) or any(
            task.get("annotations")
            or task.get("drafts")
            or task.get("is_labeled")
            or task.get("cancelled_annotations")
            or task.get("comment_count")
            for task in rows
        ):
            raise ValueError("Incomplete or previously reviewed normalization batch")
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
        "task_id_by_family": roster,
        "tasks_sha256": hashlib.sha256(_pretty_bytes(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": SCOPE,
        "maximum_annotations": 1,
        "human_labels_uploaded": 0,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
        "gold_sha256": _sha256_file(DEFAULT_GOLD_PATH),
    }
    if receipt_out is not None:
        ls._private_write(receipt_out, _pretty_bytes(receipt))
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
    summary: dict[str, Any] = {"title": TITLE, "tasks": len(tasks), "config_valid": True, "uploaded": False}
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit("Set LABEL_STUDIO_TOKEN in the environment or ignored eval/src/benchmark/.env")
        access = ls._api_token(args.api_base, token)
        dest = args.receipt_out or REPO_ROOT / "tmp/pace-r2-gold-normalization-project.json"
        receipt = upload_normalization(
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

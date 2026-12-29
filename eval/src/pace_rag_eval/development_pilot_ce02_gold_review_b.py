"""Upload independent second gold-rubric review B for the CE-02 rewrite."""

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
from pace_rag_eval.development_pilot_rewrite_gold_review import (  # noqa: E402
    build_config,
    build_tasks as build_a_tasks,
)

TITLE = "PACE R2 开发试标｜CE-02 gold 量表独立复核 B（3 题）"
DESCRIPTION = (
    "仅限本轮指定独立复核人 B。请在不参考复核 A 结果的前提下，"
    "基于项目 120 的 CE-02 改写稿与冻结证据独立填写 applicability、"
    "required_obligations、forbidden_assertions、conditional_change_obligations、"
    "invariant_obligations 与依据。本任务不创建 gold，不调用模型或网络，不授权隐藏执行。"
)
SCOPE = "development_only_rewritten_ce02_gold_rubric_review_b"
SCHEMA_VERSION = "pace-dev-pilot-rewrite-ce02-gold-review-b-upload-v1"
INSTRUCTIONS_B = "\n".join(
    [
        "这是 CE-02 改写 gold 量表的独立复核 B；请独立作答，不参考复核 A。",
        "题目、条件和冻结证据与复核任务一致；请给出 applicability、required_obligations、forbidden_assertions、",
        "conditional_change_obligations、invariant_obligations、decision_basis 与 uncertainty_reason。",
        "base 与 invariant_control 的 required_obligations 必须逐项等数对齐；condition_change 仅改变一个可核事实。",
        "不填写姓名或账号；整题一次提交，不回改；无法确定时写明 uncertainty_reason 与待补材料。",
    ]
)


def build_b_tasks() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    tasks_a, mapping_a = build_a_tasks()
    tasks = []
    mapping = {}
    for task in tasks_a:
        data = dict(task["data"])
        code_a = data["worksheet_code"]
        code_b = code_a.replace("rw-ce-02-", "rw-ce-02-b-")
        if code_b == code_a:
            raise ValueError("failed to derive B worksheet code")
        data["worksheet_code"] = code_b
        data["instructions_text"] = INSTRUCTIONS_B
        tasks.append({"data": data})
        mapping[code_b] = mapping_a[code_a]
    if len(tasks) != 3:
        raise ValueError("expected 3 CE-02 B tasks")
    ls._validate_config(build_config())
    return tasks, mapping


def upload_b(api_base: str, token: str, *, tasks_out: Path | None = None, config_out: Path | None = None, receipt_out: Path | None = None) -> dict[str, Any]:
    tasks, _ = build_b_tasks()
    expected = {task["data"]["worksheet_code"]: task["data"] for task in tasks}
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
        raise ValueError("Ambiguous B review project title")
    project = matches[0] if matches else ls.create_project(
        api_base, token, TITLE, DESCRIPTION, config, maximum_annotations=1, first_read=True
    )
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        meta = {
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
        if any(details.get(k) != v for k, v in meta.items()) or details.get("expert_instruction"):
            raise ValueError("B review project config differs or review has begun. Do not reimport")
        result = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows = result["tasks"]
        if result["total"] != len(rows) or details["task_number"] != len(rows) or any(
            t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count")
            for t in rows
        ):
            raise ValueError("Incomplete or previously reviewed B batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    if len(rows) != 3:
        raise ValueError("B export must contain 3 tasks")
    roster = {}
    for task in rows:
        data = task.get("data") or {}
        code = data.get("worksheet_code")
        if code not in expected or code in roster or ls._id(task.get("project")) != project_id or data != expected[code]:
            raise ValueError("B project or task content drift")
        if task.get("predictions") or task.get("total_predictions") or task.get("meta"):
            raise ValueError("unexpected prediction or metadata in B task")
        roster[code] = ls._id(task.get("id"))
    receipt = {
        "schema_version": SCHEMA_VERSION,
        "project_id": project_id,
        "tasks": len(roster),
        "task_id_by_worksheet_code": dict(sorted(roster.items())),
        "tasks_sha256": hashlib.sha256((json.dumps(tasks, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode()).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": SCOPE,
        "maximum_annotations": 1,
        "human_labels_uploaded": 0,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
    }
    if receipt_out is not None:
        ls._private_write(receipt_out, (json.dumps(receipt, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode())
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080")
    parser.add_argument("--tasks-out", type=Path)
    parser.add_argument("--config-out", type=Path)
    parser.add_argument("--receipt-out", type=Path)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    tasks, _ = build_b_tasks()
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
        dest = args.receipt_out or REPO_ROOT / "tmp/pace-r2-ce02-gold-review-b-project.json"
        receipt = upload_b(args.api_base, access, tasks_out=args.tasks_out, config_out=args.config_out, receipt_out=dest)
        summary.update({"uploaded": True, "project_id": receipt["project_id"], "verified_tasks": receipt["tasks"], "receipt": str(dest), "reviewer_path": f"/projects/{receipt['project_id']}/data?labeling=1"})
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

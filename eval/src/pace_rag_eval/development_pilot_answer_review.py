"""Prepare and upload the stage-1 blind answer-review task for the v7 pilot.

The project contains one task per scheduled slot that actually produced an
answer body (42 of the 126 slots).  Slots with no answer body stay in the
execution ledger and are not sent as empty review tasks.  Stage 1 shows only
the question, known conditions, answer and a random blind code; it never shows
arm, repeat, wave, family, system name, opponent output, machine decisions or a
code-to-slot mapping.

Commands (from ``eval/``)::

    ../.venv/bin/python src/pace_rag_eval/development_pilot_answer_review.py \\
      --tasks-out ../tmp/pace-r2-answer-review-stage1-tasks.json \\
      --config-out ../tmp/pace-r2-answer-review-stage1.xml

    ../.venv/bin/python src/pace_rag_eval/development_pilot_answer_review.py \\
      --execute --receipt-out ../tmp/pace-r2-answer-review-stage1-project.json
"""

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

TITLE = "PACE R2 开发试标｜答案盲评·阶段一（42 槽）"
DESCRIPTION = (
    "仅限本轮指定的独立答案初评人。阶段一只展示题面、已知条件、待评答案和随机盲码；"
    "不显示臂别、重复号、波次、家族、系统名、对手稿、机器判定或盲码对应表。"
    "本任务不创建 gold，不授权隐藏执行。"
)
SCOPE = "development_only_pilot_answer_blind_review_stage1_not_gold"
SCHEMA_VERSION = "pace-dev-pilot-answer-review-upload-v1"
DEFAULT_RUN_DIR = (
    EVAL_ROOT
    / "src/benchmark/results/pace_research/development_pilot/20261225-v7-21q-pilot-v1"
)
BLIND_SALT = "pace-dev-pilot-answer-blind-v1:20261225"

INSTRUCTIONS = "\n".join(
    [
        "本批为 PACE R2 开发试标答案盲评（阶段一：仅见题面、已知条件和答案，先锁原子断言）。",
        "任务不显示臂别、重复号、波次、家族、系统名、对手稿、机器判定或评分。",
        "请逐处核对答案原文后填写：",
        "1. claims：每行一条原子断言，格式：断言ID | 答案原文中的精确片段 | 用途（当前/范围/历史/比较/澄清/其他） | 备注（重复/限定/否定/遗漏疑点）。",
        "   片段必须逐字出现在答案中；不得把同一事实的等义重复计成多个独立断言，但在备注中标注重复与限定。",
        "2. limitations：逐条列出答案中的矛盾、遗漏、无法判定或题面缺失信息；无则写“无”。",
        "3. uncertainty_reason：有不确定处写明原因与待补材料；无则写“无”。",
        "4. 只依据所给题面、条件和答案作答；不要猜测臂别或系统。",
        "整题一次提交，不回改，不填写姓名或账号。",
    ]
)

FIELDS = (
    "claims",
    "limitations",
    "uncertainty_reason",
    "minutes",
)


def _pretty_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _blind_code(slot_id: str) -> str:
    return hashlib.sha256((BLIND_SALT + "|" + slot_id).encode("utf-8")).hexdigest()[:12]


def _load_body_slots(run_dir: Path) -> list[dict[str, Any]]:
    manifest_path = run_dir / "manifest.json"
    slots_path = run_dir / "slots.jsonl"
    if not manifest_path.is_file() or not slots_path.is_file():
        raise FileNotFoundError(f"pilot run artifacts not found under {run_dir}")
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    if manifest.get("status") != "completed_generation_only_review_pending":
        raise ValueError(f"pilot run is not complete: {manifest.get('status')}")
    if manifest.get("slots_sha256") != hashlib.sha256(slots_path.read_bytes()).hexdigest():
        raise ValueError("pilot slots.jsonl differs from manifest seal")
    rows = [
        json.loads(line)
        for line in slots_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if len(rows) != 126:
        raise ValueError(f"pilot slots ledger must contain 126 rows, got {len(rows)}")
    body = [row for row in rows if isinstance(row.get("answer"), str) and row["answer"].strip()]
    if len(body) != 42:
        raise ValueError(f"expected 42 answer-body slots, got {len(body)}")
    if any(row.get("decision") not in {"checked_answer", "review_required"} for row in body):
        raise ValueError("answer-body slot has an unexpected decision state")
    return body


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 开发试标 · 答案盲评（阶段一：先锁断言）"/>
  <Text name="instructions" value="$instructions_text"/>
  <Header value="盲码"/>
  <Text name="review_code" value="$review_code"/>
  <Header value="题面"/>
  <Text name="question" value="$question"/>
  <Header value="已知条件"/>
  <Text name="conditions" value="$conditions_text"/>
  <Header value="待评审答案"/>
  <Text name="answer" value="$answer"/>
  <Header value="阶段一：原子断言与疑点（全部必填）"/>
  <TextArea name="claims" toName="review_code" rows="10" editable="true" required="true"/>
  <TextArea name="limitations" toName="review_code" rows="4" editable="true" required="true"/>
  <TextArea name="uncertainty_reason" toName="review_code" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="review_code" rows="1" editable="true" required="false"/>
</View>"""


def _mapping(body_slots: list[dict[str, Any]]) -> dict[str, dict[str, Any]]:
    mapping: dict[str, dict[str, Any]] = {}
    for index, row in enumerate(body_slots, 1):
        code = _blind_code(row["slot_id"])
        if code in mapping:
            raise ValueError("duplicate blind code")
        mapping[code] = {
            "slot_id": row["slot_id"],
            "slot_index": row["slot_index"],
            "pair_id": row["pair_id"],
            "pair_index": row["pair_index"],
            "position_in_pair": row["position_in_pair"],
            "wave": row["wave"],
            "family": row["family"],
            "question_id": row["question_id"],
            "variant": row["variant"],
            "repeat": row["repeat"],
            "arm": row["arm"],
            "task_index": index,
        }
    if len(mapping) != 42:
        raise ValueError("expected 42 blind codes")
    ordered = sorted(mapping)
    return {code: mapping[code] for code in ordered}


def build_tasks(run_dir: Path = DEFAULT_RUN_DIR) -> list[dict[str, Any]]:
    body = _load_body_slots(Path(run_dir))
    mapping = _mapping(body)
    by_slot = {row["slot_id"]: row for row in body}
    tasks = []
    for code, info in mapping.items():
        row = by_slot[info["slot_id"]]
        tasks.append(
            {
                "data": {
                    "review_code": code,
                    "question": row["question"],
                    "conditions_text": json.dumps(
                        row["known_conditions"], ensure_ascii=False, sort_keys=True
                    ),
                    "answer": row["answer"],
                    "instructions_text": INSTRUCTIONS,
                }
            }
        )
    if len(tasks) != 42:
        raise ValueError("answer review roster must contain 42 tasks")
    ls._validate_config(build_config())
    return tasks


def _roster(tasks: list[dict[str, Any]], project_id: int, run_dir: Path) -> dict[str, int]:
    expected = {task["data"]["review_code"]: task["data"] for task in build_tasks(run_dir)}
    if not isinstance(tasks, list) or len(tasks) != len(expected):
        # When called from an upload readback use the direct effective run.
        raise ValueError("answer review export must contain all 42 tasks")
    mapping: dict[str, int] = {}
    for task in tasks:
        data = task.get("data") or {}
        code = data.get("review_code")
        if code not in expected or code in mapping or ls._id(task.get("id")) in mapping.values():
            raise ValueError("unknown or duplicate review code or task ID")
        if ls._id(task.get("project")) != project_id or data != expected[code]:
            raise ValueError("answer review project or task content drift")
        if task.get("predictions") or task.get("total_predictions") or task.get("meta"):
            raise ValueError("unexpected prediction or metadata in answer review task")
        mapping[code] = ls._id(task.get("id"))
    return dict(sorted(mapping.items()))


def _receipt(project_id: int, roster: dict[str, int], run_dir: Path) -> dict[str, Any]:
    body = _load_body_slots(run_dir)
    mapping = _mapping(body)
    tasks = build_tasks(run_dir)
    return {
        "schema_version": SCHEMA_VERSION,
        "project_id": ls._id(project_id),
        "tasks": len(roster),
        "body_slots": len(body),
        "no_body_slots": 126 - len(body),
        "tasks_sha256": hashlib.sha256(_pretty_bytes(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(build_config().encode("utf-8")).hexdigest(),
        "task_id_by_review_code": roster,
        "review_code_by_slot_id": {info["slot_id"]: code for code, info in mapping.items()},
        "blind_code_rule": "deterministic_salted_sha256_prefix_private_salt",
        "scope": SCOPE,
        "maximum_annotations": 2,
        "human_labels_uploaded": 0,
        "gold_inferred": False,
        "clinical_signoff": False,
        "hidden_execution_allowed": False,
        "run_manifest_sha256": hashlib.sha256((Path(run_dir) / "manifest.json").read_bytes()).hexdigest(),
        "slots_sha256": hashlib.sha256((Path(run_dir) / "slots.jsonl").read_bytes()).hexdigest(),
    }


def upload_answer_review(
    api_base: str, token: str, title: str, description: str, run_dir: Path
) -> dict[str, Any]:
    """Create once or verify an identical untouched full body-answer batch."""
    if not title.strip():
        raise ValueError("Expected a dedicated answer-review title")
    query = ls.parse.urlencode({"title": title, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + query)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("Narrow the project title before trying to create a batch")
    matches = [project for project in listing["results"] if project["title"] == title]
    if len(matches) > 1:
        raise ValueError("Ambiguous answer review project title")
    config = build_config()
    tasks = build_tasks(run_dir)
    project = matches[0] if matches else ls.create_project(
        api_base, token, title, description, config, maximum_annotations=2, first_read=True
    )
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        expected = {
            "id": project_id,
            "title": title,
            "description": description,
            "label_config": config,
            "maximum_annotations": 2,
            "show_skip_button": False,
            "enable_empty_annotation": False,
            "show_collab_predictions": False,
            "show_annotation_history": False,
            "total_annotations_number": 0,
            "total_predictions_number": 0,
        }
        if any(details.get(key) != value for key, value in expected.items()) or details.get("expert_instruction"):
            raise ValueError("Answer review project config differs or review has begun. Do not reimport")
        result = ls.api_request(
            api_base,
            token,
            "GET",
            f"/api/tasks?project={project_id}&page_size=100&fields=all",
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
            raise ValueError("Incomplete or previously reviewed answer review batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    return _receipt(project_id, _roster(rows, project_id, run_dir), run_dir)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080")
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--tasks-out", type=Path)
    parser.add_argument("--config-out", type=Path)
    parser.add_argument("--receipt-out", type=Path)
    parser.add_argument("--title", default=TITLE)
    parser.add_argument("--description", default=DESCRIPTION)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)

    config = build_config()
    tasks = build_tasks(args.run_dir)
    ls._validate_config(config)
    if args.config_out:
        args.config_out.parent.mkdir(parents=True, exist_ok=True)
        args.config_out.write_text(config, encoding="utf-8")
    if args.tasks_out:
        args.tasks_out.parent.mkdir(parents=True, exist_ok=True)
        args.tasks_out.write_text(
            json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    summary: dict[str, Any] = {
        "title": args.title,
        "tasks": len(tasks),
        "config_valid": True,
        "uploaded": False,
    }
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit(
                "Set LABEL_STUDIO_TOKEN in the environment or ignored eval/src/benchmark/.env"
            )
        access = ls._api_token(args.api_base, token)
        receipt = upload_answer_review(
            args.api_base, access, args.title, args.description, args.run_dir
        )
        dest = args.receipt_out or REPO_ROOT / "tmp" / f"pace-r2-answer-review-project-{receipt['project_id']}.json"
        if not dest.exists() or dest.read_bytes() != _pretty_bytes(receipt):
            ls._private_write(dest, _pretty_bytes(receipt))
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

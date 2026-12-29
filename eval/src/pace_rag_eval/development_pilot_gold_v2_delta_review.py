"""Delta answer-review task for the one invariant question affected by gold v2.

Gold v2 aligned invariant_control obligations to the base denominator.  For
R2-DEV-PM-02-03 the denominator increased from 2 merged obligations to 3
obligations; the six answer-body slots need only the new O1..O3 results
re-judged, while their locked claims/source judgments stay unchanged.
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
from pace_rag_eval.development_pilot_answer_review import DEFAULT_RUN_DIR  # noqa: E402
from pace_rag_eval.development_pilot_signoff import (  # noqa: E402
    DEFAULT_GOLD_PATH,
    EVIDENCE_CANDIDATES,
)

TITLE = "PACE R2 开发试标｜答案盲评·gold v2 增量义务复核（PM-02-03，6 槽）"
DESCRIPTION = (
    "仅限本轮指定复核人。gold v2 将 R2-DEV-PM-02-03 的 required_obligations 由 2 项拆为 3 项；"
    "本任务只请对 6 个有正文槽位的答案重新填写 O1..O3 结果，已锁定断言与其他裁定保持不变。"
)
SCOPE = "development_only_gold_v2_pm0203_delta_answer_review"
SCHEMA_VERSION = "pace-dev-pilot-gold-v2-delta-review-upload-v1"
DEFAULT_FINAL_LOCK = REPO_ROOT / "tmp/pace-r2-answer-review-final-locked.json"
QID = "R2-DEV-PM-02-03"
BLIND_SALT = "pace-dev-pilot-answer-blind-gold-v2-delta:20261226"
INSTRUCTIONS = "\n".join(
    [
        "gold v2 将本题 invariant_control 的必需义务按 base 拆为 O1..O3：",
        "O1 = 指南：经阴道途径是完成高质量针对性神经超声的首选方法；",
        "O2 = 当经阴道途径技术不可行（如臀位、双胎妊娠）时，改为经腹部检查（GOOD PRACTICE POINT）；",
        "O3 = 本例已确认经阴道途径技术可行，故按指南应表述为首选经阴道途径。",
        "本任务只重新判断 O1..O3 的结果；已锁定断言（C1..）与来源判断、禁止断言和其他裁定不变。",
        "请每项义务一行：O编号 | grounded/correct/incorrect_or_absent | 支撑它的已锁定断言ID（逗号分隔，无则写无） | 依据。",
        "依据中引用证据原文、页码与断言编号；不得改写答案或断言；如有未决写原因与待补材料，无则写“无”。",
        "不填写姓名或账号；整题一次提交，不回改。",
    ]
)


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _code(slot_id: str) -> str:
    return hashlib.sha256((BLIND_SALT + "|" + slot_id).encode()).hexdigest()[:12]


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
  <Header value="PACE R2 开发试标 · 答案盲评 gold v2 增量义务复核"/>
  <Text name="instructions" value="$instructions_text"/>
  <Header value="盲码"/>
  <Text name="review_code" value="$review_code"/>
  <Header value="题面"/>
  <Text name="question" value="$question"/>
  <Header value="已知条件"/>
  <Text name="conditions" value="$conditions_text"/>
  <Header value="待评审答案"/>
  <Text name="answer" value="$answer"/>
  <Header value="已锁定最终断言（只读）"/>
  <Text name="claims_text" value="$claims_text"/>
  <Header value="冻结证据原文"/>
  <HyperText name="evidence" value="$evidence_html"/>
  <Header value="gold v2 必需义务"/>
  <Text name="required_text" value="$required_text"/>
  <Header value="gold v2 O1..O3 结果（全部必填）"/>
  <TextArea name="required_results_v2" toName="review_code" rows="8" editable="true" required="true"/>
  <TextArea name="rationale" toName="review_code" rows="4" editable="true" required="true"/>
  <TextArea name="unresolved" toName="review_code" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="review_code" rows="1" editable="true" required="false"/>
</View>"""


def build_tasks() -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    final_lock = json.loads(DEFAULT_FINAL_LOCK.read_text(encoding="utf-8"))
    gold = json.loads(DEFAULT_GOLD_PATH.read_text(encoding="utf-8"))
    gold_row = next(row for row in gold["questions"] if row["draft_question_id"] == QID)
    slot_rows = [
        json.loads(line)
        for line in (DEFAULT_RUN_DIR / "slots.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    slot_by_id = {row["slot_id"]: row for row in slot_rows}
    tasks = []
    mapping: dict[str, dict[str, Any]] = {}
    for slot_id in sorted(final_lock["slots"]):
        if not slot_id.startswith(QID + ":"):
            continue
        slot = final_lock["slots"][slot_id]
        run_slot = slot_by_id[slot_id]
        if not (run_slot.get("answer") or "").strip():
            continue
        code = _code(slot_id)
        if code in mapping:
            raise ValueError("duplicate delta blind code")
        claims = slot["review"]["claims"]
        claims_text = "\n".join(
            f"{cid} | {item['span']} | {item['use']}" for cid, item in sorted(claims.items())
        )
        required_text = "\n".join(
            f"O{i}. {text}" for i, text in enumerate(gold_row["required_obligations"], 1)
        )
        tasks.append(
            {
                "data": {
                    "review_code": code,
                    "question": run_slot["question"],
                    "conditions_text": json.dumps(
                        run_slot["known_conditions"], ensure_ascii=False, sort_keys=True
                    ),
                    "answer": run_slot["answer"],
                    "claims_text": claims_text,
                    "evidence_html": _evidence_html(gold_row["candidate_evidence_ids"]),
                    "required_text": required_text,
                    "instructions_text": INSTRUCTIONS,
                }
            }
        )
        mapping[code] = {
            "slot_id": slot_id,
            "question_id": QID,
            "arm": run_slot["arm"],
            "repeat": run_slot["repeat"],
        }
    if len(tasks) != 6 or len(mapping) != 6:
        raise ValueError(f"expected 6 PM-02-03 delta slots, got {len(tasks)}")
    ls._validate_config(build_config())
    return tasks, mapping


def _roster(tasks: list[dict[str, Any]], project_id: int, expected: dict[str, dict[str, Any]]) -> dict[str, int]:
    if len(tasks) != len(expected):
        raise ValueError("delta export must contain all 6 tasks")
    mapping = {}
    for task in tasks:
        data = task.get("data") or {}
        code = data.get("review_code")
        if code not in expected or code in mapping or ls._id(task.get("id")) in mapping.values():
            raise ValueError("unknown or duplicate delta review code or task ID")
        if ls._id(task.get("project")) != project_id or data != expected[code]:
            raise ValueError("delta project or task content drift")
        if task.get("predictions") or task.get("total_predictions") or task.get("meta"):
            raise ValueError("unexpected prediction or metadata in delta task")
        mapping[code] = ls._id(task.get("id"))
    return dict(sorted(mapping.items()))


def upload_delta(api_base: str, token: str, *, tasks_out: Path | None = None, config_out: Path | None = None, receipt_out: Path | None = None) -> dict[str, Any]:
    tasks, slot_mapping = build_tasks()
    expected = {task["data"]["review_code"]: task["data"] for task in tasks}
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
        raise ValueError("Ambiguous delta review project title")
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
            raise ValueError("Delta project config differs or review has begun. Do not reimport")
        result = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows = result["tasks"]
        if result["total"] != len(rows) or details["task_number"] != len(rows) or any(
            t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count")
            for t in rows
        ):
            raise ValueError("Incomplete or previously reviewed delta batch")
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
        "task_id_by_review_code": roster,
        "review_code_by_slot_id": {info["slot_id"]: code for code, info in slot_mapping.items()},
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode()).hexdigest(),
        "scope": SCOPE,
        "maximum_annotations": 1,
        "human_labels_uploaded": 0,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
        "gold_v2_sha256": _sha256_file(DEFAULT_GOLD_PATH),
        "final_lock_sha256": _sha256_file(DEFAULT_FINAL_LOCK),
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
        dest = args.receipt_out or REPO_ROOT / "tmp/pace-r2-gold-v2-delta-review-project.json"
        receipt = upload_delta(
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

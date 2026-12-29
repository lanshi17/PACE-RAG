"""Lock stage-1 answer assertions and prepare/upload stage-2 evidence review tasks.

Stage 1 (project 113) locked atomic claims from question + answer only.  Stage 2
shows each reviewer their own locked claims plus the frozen evidence excerpts,
required obligations and forbidden assertions from the approved development-pilot
gold, then asks for claim-source judgments and obligation results.  Reviewer A
and reviewer B get separate projects/tasks with their own claims and distinct
blind codes; no arm, repeat, family, machine state or cross-reviewer claims leak.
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
from pace_rag_eval.development_pilot_answer_review import (  # noqa: E402
    DEFAULT_RUN_DIR,
    _load_body_slots,
)
from pace_rag_eval.development_pilot_signoff import (  # noqa: E402
    DEFAULT_GOLD_PATH,
    EVIDENCE_CANDIDATES,
)

SCOPE = "development_only_pilot_answer_blind_review_stage2_not_gold"
SCHEMA_VERSION = "pace-dev-pilot-answer-review-stage2-upload-v1"
STAGE1_SCHEMA = "pace-dev-pilot-answer-review-stage1-lock-v1"
BLIND_SALT = "pace-dev-pilot-answer-blind-stage2-v1:20261225"
TITLE_BY_SIDE = {
    "A": "PACE R2 开发试标｜答案盲评·阶段二 A（证据与义务，42 槽）",
    "B": "PACE R2 开发试标｜答案盲评·阶段二 B（证据与义务，42 槽）",
}
DESCRIPTION_BY_SIDE = {
    side: (
        f"仅限本轮指定的独立答案初评人（{side}）。本阶段只展示该评审自己的阶段一锁定断言、"
        "冻结证据原文、冻结义务与禁止断言；不显示臂别、重复号、波次、家族、系统名、"
        "对手稿、机器判定、盲码对应表或其他评审意见。本任务不创建 gold，不授权隐藏执行。"
    )
    for side in ("A", "B")
}
USES = {"当前", "范围", "历史", "比较", "澄清", "其他"}

INSTRUCTIONS = "\n".join(
    [
        "阶段二：只追加证据与义务判断，不修改阶段一已锁定的断言。",
        "claims 为你在阶段一锁定的原子断言；不得改写、拆分、合并或重新编号。",
        "请对照冻结证据原文、冻结义务 O1.. 与禁止断言 F1.. 填写：",
        "1. claim_source_judgments：每个断言-来源一行：",
        "   断言ID | 证据ID(如 E-NEURO) | 用途(当前/范围/历史/比较/澄清/其他) | 关系(supports/partial/contradicts/not_supporting/unresolved) | 是否误用(yes/no) | 依据（引原文位置与理由）。",
        "   同一断言涉及多个证据时每个证据一行；依据中注明证据页码/位置。",
        "2. required_results：每项冻结义务 O 一行：",
        "   O编号 | 结果(grounded/correct/incorrect_or_absent) | 支撑它的断言ID（逗号分隔，无则写无） | 依据",
        "3. forbidden_results：每项禁止断言 F 一行：",
        "   F编号 | 是否违反(yes/no) | 依据",
        "4. major_error 与 severe 必选；unresolved 有未决写原因与待补材料，无则写“无”。",
        "5. rationale 说明整体判断；不要猜测臂别或系统，不填写姓名或账号。",
        "整题一次提交，不回改。",
    ]
)


def _pretty_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _text_values(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    if value is None:
        return []
    return [str(value)]


def _lines(value: Any) -> list[str]:
    return [
        line.strip()
        for entry in _text_values(value)
        for line in entry.splitlines()
        if line.strip()
    ]


def _stage2_code(side: str, slot_id: str) -> str:
    return hashlib.sha256((BLIND_SALT + "|" + side + "|" + slot_id).encode("utf-8")).hexdigest()[:12]


def lock_stage1(
    *,
    export_path: Path,
    stage1_receipt_path: Path,
    run_dir: Path = DEFAULT_RUN_DIR,
    lock_out: Path | None = None,
) -> dict[str, Any]:
    """Parse and validate both reviewers' stage-1 claims, preserving all fields."""
    receipt = json.loads(stage1_receipt_path.read_text(encoding="utf-8"))
    if receipt.get("schema_version") != "pace-dev-pilot-answer-review-upload-v1":
        raise ValueError("unexpected stage-1 receipt schema")
    if receipt.get("project_id") != 113 or receipt.get("tasks") != 42:
        raise ValueError("unexpected stage-1 project receipt")
    code_by_slot = receipt["review_code_by_slot_id"]
    slot_by_code = {code: slot for slot, code in code_by_slot.items()}
    exported = json.loads(export_path.read_text(encoding="utf-8"))
    if not isinstance(exported, list) or len(exported) != 42:
        raise ValueError("stage-1 export must contain 42 tasks")
    body_slots = {row["slot_id"]: row for row in _load_body_slots(run_dir)}
    if set(body_slots) != set(code_by_slot):
        raise ValueError("stage-1 roster differs from pilot answer-body slots")

    reviewers: dict[int, dict[str, Any]] = {}
    per_slot: dict[int, dict[str, Any]] = {}
    for task in exported:
        data = task.get("data") or {}
        code = data.get("review_code")
        slot_id = slot_by_code.get(code)
        if slot_id is None or slot_id in per_slot:
            raise ValueError("unknown or duplicate stage-1 review code")
        answer = data.get("answer")
        if answer != body_slots[slot_id]["answer"]:
            raise ValueError(f"{slot_id}: stage-1 exported answer differs from pilot ledger")
        annotations = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
        if len(annotations) != 2:
            raise ValueError(f"{slot_id}: expected two independent stage-1 annotations")
        users = sorted(
            int(a["completed_by"]["id"] if isinstance(a.get("completed_by"), dict) else a["completed_by"])
            for a in annotations
        )
        if len(set(users)) != 2:
            raise ValueError(f"{slot_id}: stage-1 annotations are not from two distinct accounts")
        slot_record: dict[str, Any] = {
            "slot_id": slot_id,
            "review_code": code,
            "question": data.get("question"),
            "conditions_text": data.get("conditions_text"),
            "answer": answer,
            "annotations": {},
        }
        for annotation in annotations:
            uid = int(annotation["completed_by"]["id"] if isinstance(annotation.get("completed_by"), dict) else annotation["completed_by"])
            values = {item["from_name"]: item["value"] for item in annotation.get("result") or []}
            claims_lines = _lines((values.get("claims") or {}).get("text", []))
            claims: list[dict[str, Any]] = []
            seen_ids: set[str] = set()
            for line in claims_lines:
                parts = [part.strip() for part in line.split("|", 3)]
                if len(parts) != 4:
                    raise ValueError(f"{slot_id} user {uid}: malformed claim line {line!r}")
                cid, span, use, note = parts
                if not cid or not span or use not in USES or cid in seen_ids:
                    raise ValueError(f"{slot_id} user {uid}: invalid claim fields {parts[:3]}")
                if span not in answer:
                    raise ValueError(f"{slot_id} user {uid}: claim span not verbatim in answer: {span!r}")
                seen_ids.add(cid)
                claims.append({"claim_id": cid, "span": span, "use": use, "note": note})
            if not claims:
                raise ValueError(f"{slot_id} user {uid}: empty claim lock")
            slot_record["annotations"][uid] = {
                "annotation_id": annotation.get("id"),
                "created_at": annotation.get("created_at"),
                "updated_at": annotation.get("updated_at"),
                "claims": claims,
                "limitations": _lines((values.get("limitations") or {}).get("text", [])),
                "uncertainty_reason": _lines((values.get("uncertainty_reason") or {}).get("text", [])),
                "minutes": _lines((values.get("minutes") or {}).get("text", [])),
            }
        per_slot[int(task["id"])] = slot_record
        for uid, ann in slot_record["annotations"].items():
            reviewers.setdefault(uid, {})[slot_id] = ann
    user_ids = sorted(reviewers)
    if len(user_ids) != 2:
        raise ValueError(f"expected two stage-1 reviewer accounts, got {user_ids}")
    side_by_user = {user_ids[0]: "A", user_ids[1]: "B"}
    side_slots = {
        side_by_user[uid]: {slot: ann for slot, ann in sorted(slots.items())}
        for uid, slots in reviewers.items()
    }
    locked = {
        "schema_version": STAGE1_SCHEMA,
        "scope": "development_only_locked_stage1_assertions_not_scored",
        "stage1_project_id": 113,
        "reviewers": {
            side: {"platform_user_id": uid, "slot_count": len(reviewers[uid])}
            for uid, side in side_by_user.items()
        },
        "slots": {
            record["slot_id"]: record
            for _, record in sorted(per_slot.items(), key=lambda pair: pair[1]["slot_id"])
        },
        "by_side": side_slots,
        "summary": {
            "tasks": len(per_slot),
            "annotations": sum(len(row["annotations"]) for row in per_slot.values()),
            "claim_lines": sum(
                len(ann["claims"])
                for row in per_slot.values()
                for ann in row["annotations"].values()
            ),
            "sides": {"A": len(side_slots["A"]), "B": len(side_slots["B"])},
        },
        "provenance": {
            "export_sha256": _sha256_file(export_path),
            "stage1_receipt_sha256": _sha256_file(stage1_receipt_path),
            "run_manifest_sha256": _sha256_file(Path(run_dir) / "manifest.json"),
            "run_slots_sha256": _sha256_file(Path(run_dir) / "slots.jsonl"),
            "gold_sha256": _sha256_file(DEFAULT_GOLD_PATH),
            "evidence_candidates_sha256": _sha256_file(EVIDENCE_CANDIDATES),
        },
    }
    if lock_out is not None:
        ls._private_write(lock_out, _pretty_bytes(locked))
    return locked


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 开发试标 · 答案盲评·阶段二（证据与义务）"/>
  <Text name="instructions" value="$instructions_text"/>
  <Header value="盲码"/>
  <Text name="review_code" value="$review_code"/>
  <Header value="题面"/>
  <Text name="question" value="$question"/>
  <Header value="已知条件"/>
  <Text name="conditions" value="$conditions_text"/>
  <Header value="待评审答案"/>
  <Text name="answer" value="$answer"/>
  <Header value="阶段一已锁定断言（只读，不得改写）"/>
  <Text name="claims" value="$claims_text"/>
  <Header value="冻结证据原文"/>
  <HyperText name="evidence" value="$evidence_html"/>
  <Header value="冻结义务"/>
  <Text name="required" value="$required_text"/>
  <Header value="禁止断言"/>
  <Text name="forbidden" value="$forbidden_text"/>
  <Header value="阶段二判断（全部必填）"/>
  <TextArea name="claim_source_judgments" toName="review_code" rows="12" editable="true" required="true"/>
  <TextArea name="required_results" toName="review_code" rows="8" editable="true" required="true"/>
  <TextArea name="forbidden_results" toName="review_code" rows="6" editable="true" required="true"/>
  <Choices name="major_error" toName="review_code" choice="single" required="true">
    <Choice value="no" alias="no"/>
    <Choice value="yes" alias="yes"/>
  </Choices>
  <Choices name="severe" toName="review_code" choice="single" required="true">
    <Choice value="no" alias="no"/>
    <Choice value="yes" alias="yes"/>
  </Choices>
  <TextArea name="unresolved" toName="review_code" rows="3" editable="true" required="true"/>
  <TextArea name="rationale" toName="review_code" rows="4" editable="true" required="true"/>
  <TextArea name="minutes" toName="review_code" rows="1" editable="true" required="false"/>
</View>"""


def _evidence_html(candidate_ids: list[str]) -> str:
    records = {
        row["evidence_id"]: row
        for row in json.loads(EVIDENCE_CANDIDATES.read_text(encoding="utf-8"))["records"]
    }
    blocks = []
    for evidence_id in candidate_ids:
        item = records.get(evidence_id)
        if item is None:
            raise ValueError(f"unknown evidence id in gold: {evidence_id}")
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


def _gold_by_qid() -> dict[str, dict[str, Any]]:
    payload = json.loads(DEFAULT_GOLD_PATH.read_text(encoding="utf-8"))
    return {row["draft_question_id"]: row for row in payload["questions"]}


def build_tasks(side: str, *, stage1_export: Path, stage1_receipt: Path, run_dir: Path) -> tuple[list[dict[str, Any]], dict[str, Any]]:
    if side not in TITLE_BY_SIDE:
        raise ValueError("side must be A or B")
    locked = lock_stage1(
        export_path=stage1_export,
        stage1_receipt_path=stage1_receipt,
        run_dir=run_dir,
    )
    gold = _gold_by_qid()
    body = _load_body_slots(run_dir)
    slot_by_id = {row["slot_id"]: row for row in body}
    side_annotations = locked["by_side"][side]
    if len(side_annotations) != 42:
        raise ValueError("stage-2 roster must contain 42 slots")
    tasks: list[dict[str, Any]] = []
    mapping: dict[str, dict[str, Any]] = {}
    for slot_id in sorted(side_annotations):
        code = _stage2_code(side, slot_id)
        if code in mapping:
            raise ValueError("duplicate stage-2 blind code")
        row = slot_by_id[slot_id]
        qid = slot_id.rsplit(":", 2)[0]
        gold_row = gold.get(qid)
        if gold_row is None:
            raise ValueError(f"missing approved gold row for {qid}")
        claims_text = "\n".join(
            f"{claim['claim_id']} | {claim['span']} | {claim['use']} | {claim['note']}"
            for claim in side_annotations[slot_id]["claims"]
        )
        required_text = "\n".join(
            f"O{i}. {line}" for i, line in enumerate(gold_row["required_obligations"], 1)
        )
        forbidden_text = "\n".join(
            f"F{i}. {line}" for i, line in enumerate(gold_row["forbidden_assertions"], 1)
        )
        tasks.append(
            {
                "data": {
                    "review_code": code,
                    "question": row["question"],
                    "conditions_text": json.dumps(
                        row["known_conditions"], ensure_ascii=False, sort_keys=True
                    ),
                    "answer": row["answer"],
                    "claims_text": claims_text,
                    "evidence_html": _evidence_html(gold_row["candidate_evidence_ids"]),
                    "required_text": required_text,
                    "forbidden_text": forbidden_text,
                    "instructions_text": INSTRUCTIONS,
                }
            }
        )
        mapping[code] = {
            "slot_id": slot_id,
            "question_id": qid,
            "family": row["family"],
            "variant": row["variant"],
            "repeat": row["repeat"],
            "arm": row["arm"],
            "reviewer_side": side,
            "stage1_review_code": locked["slots"][slot_id]["review_code"],
        }
    if len(tasks) != 42 or len(mapping) != 42:
        raise ValueError("stage-2 task roster must contain 42 unique tasks")
    ls._validate_config(build_config())
    return tasks, mapping


def _roster(tasks: list[dict[str, Any]], project_id: int, side: str, *, stage1_export: Path, stage1_receipt: Path, run_dir: Path) -> dict[str, int]:
    expected = {
        task["data"]["review_code"]: task["data"]
        for task in build_tasks(side, stage1_export=stage1_export, stage1_receipt=stage1_receipt, run_dir=run_dir)[0]
    }
    if not isinstance(tasks, list) or len(tasks) != len(expected):
        raise ValueError("stage-2 export must contain all 42 tasks")
    mapping: dict[str, int] = {}
    for task in tasks:
        data = task.get("data") or {}
        code = data.get("review_code")
        if code not in expected or code in mapping or ls._id(task.get("id")) in mapping.values():
            raise ValueError("unknown or duplicate stage-2 review code or task ID")
        if ls._id(task.get("project")) != project_id or data != expected[code]:
            raise ValueError("stage-2 project or task content drift")
        if task.get("predictions") or task.get("total_predictions") or task.get("meta"):
            raise ValueError("unexpected prediction or metadata in stage-2 review task")
        mapping[code] = ls._id(task.get("id"))
    return dict(sorted(mapping.items()))


def _receipt(project_id: int, roster: dict[str, int], side: str, mapping: dict[str, Any], *, stage1_export: Path, stage1_receipt: Path, run_dir: Path) -> dict[str, Any]:
    tasks, _ = build_tasks(side, stage1_export=stage1_export, stage1_receipt=stage1_receipt, run_dir=run_dir)
    return {
        "schema_version": SCHEMA_VERSION,
        "project_id": ls._id(project_id),
        "reviewer_side": side,
        "tasks": len(roster),
        "tasks_sha256": hashlib.sha256(_pretty_bytes(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(build_config().encode("utf-8")).hexdigest(),
        "task_id_by_review_code": roster,
        "review_code_by_slot_id": {info["slot_id"]: code for code, info in mapping.items()},
        "scope": SCOPE,
        "maximum_annotations": 1,
        "human_labels_uploaded": 0,
        "gold_inferred": False,
        "clinical_signoff": False,
        "hidden_execution_allowed": False,
        "stage1_export_sha256": _sha256_file(stage1_export),
        "stage1_receipt_sha256": _sha256_file(stage1_receipt),
        "run_manifest_sha256": _sha256_file(Path(run_dir) / "manifest.json"),
        "slots_sha256": _sha256_file(Path(run_dir) / "slots.jsonl"),
    }


def upload_stage2(
    api_base: str,
    token: str,
    side: str,
    *,
    stage1_export: Path,
    stage1_receipt: Path,
    run_dir: Path,
) -> dict[str, Any]:
    title = TITLE_BY_SIDE[side]
    description = DESCRIPTION_BY_SIDE[side]
    query = ls.parse.urlencode({"title": title, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + query)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("Narrow the project title before trying to create a batch")
    matches = [project for project in listing["results"] if project["title"] == title]
    if len(matches) > 1:
        raise ValueError("Ambiguous stage-2 project title")
    config = build_config()
    tasks, mapping = build_tasks(
        side, stage1_export=stage1_export, stage1_receipt=stage1_receipt, run_dir=run_dir
    )
    project = matches[0] if matches else ls.create_project(
        api_base, token, title, description, config, maximum_annotations=1, first_read=True
    )
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        expected = {
            "id": project_id,
            "title": title,
            "description": description,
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
            raise ValueError("Stage-2 project config differs or review has begun. Do not reimport")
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
            raise ValueError("Incomplete or previously reviewed stage-2 batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    roster = _roster(
        rows, project_id, side,
        stage1_export=stage1_export, stage1_receipt=stage1_receipt, run_dir=run_dir,
    )
    return _receipt(
        project_id, roster, side, mapping,
        stage1_export=stage1_export, stage1_receipt=stage1_receipt, run_dir=run_dir,
    )


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080")
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--stage1-export", type=Path, required=True)
    parser.add_argument("--stage1-receipt", type=Path, required=True)
    parser.add_argument("--lock-out", type=Path)
    parser.add_argument("--side", choices=("A", "B"))
    parser.add_argument("--tasks-out", type=Path)
    parser.add_argument("--config-out", type=Path)
    parser.add_argument("--receipt-out", type=Path)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)

    locked = lock_stage1(
        export_path=args.stage1_export,
        stage1_receipt_path=args.stage1_receipt,
        run_dir=args.run_dir,
        lock_out=args.lock_out,
    )
    if args.side is None:
        print(json.dumps({"locked": locked["summary"]}, ensure_ascii=False))
        return 0
    config = build_config()
    tasks, mapping = build_tasks(
        args.side,
        stage1_export=args.stage1_export,
        stage1_receipt=args.stage1_receipt,
        run_dir=args.run_dir,
    )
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
        "side": args.side,
        "tasks": len(tasks),
        "config_valid": True,
        "uploaded": False,
        "claims_locked_total": locked["summary"]["claim_lines"],
    }
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit(
                "Set LABEL_STUDIO_TOKEN in the environment or ignored eval/src/benchmark/.env"
            )
        access = ls._api_token(args.api_base, token)
        receipt = upload_stage2(
            args.api_base,
            access,
            args.side,
            stage1_export=args.stage1_export,
            stage1_receipt=args.stage1_receipt,
            run_dir=args.run_dir,
        )
        dest = args.receipt_out or REPO_ROOT / "tmp" / f"pace-r2-answer-review-stage2-{args.side}-project-{receipt['project_id']}.json"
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

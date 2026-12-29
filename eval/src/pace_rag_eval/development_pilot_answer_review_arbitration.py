"""Lock stage-2 A/B judgments and prepare/upload the third-reader arbitration task.

All 42 answer-body slots have at least one recorded difference between the two
independent stage-2 reviews (claim segmentation/source judgments, obligation
results, forbidden assertions or flags).  The arbitration project presents both
complete de-identified initial reviews plus the frozen question/answer/evidence/
rubric and asks a third reviewer for a complete final decision.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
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
from pace_rag_eval.development_pilot_answer_review_stage2 import (  # noqa: E402
    USES,
    _evidence_html,
    _gold_by_qid,
    _lines,
    build_config as build_stage2_config,
)
from pace_rag_eval.development_pilot_signoff import DEFAULT_GOLD_PATH  # noqa: E402

TITLE = "PACE R2 开发试标｜答案盲评·仲裁丙（甲乙分歧，42 槽）"
DESCRIPTION = (
    "仅限本轮指定的独立仲裁评审人（丙）。展示两套去身份初评（甲/乙）的完整阶段二判断、"
    "题面、答案、冻结证据与冻结义务/禁止断言；请给出完整最终裁定。不显示臂别、重复号、"
    "波次、家族、系统名、对手稿、机器判定或盲码对应表。本任务不创建 gold，不授权隐藏执行。"
)
SCOPE = "development_only_pilot_answer_review_arbitration_not_gold"
SCHEMA_VERSION = "pace-dev-pilot-answer-review-arbitration-upload-v1"
STAGE2_LOCK_SCHEMA = "pace-dev-pilot-answer-review-stage2-lock-v1"
BLIND_SALT = "pace-dev-pilot-answer-blind-arbitration-v1:20261225"
RELATIONS = {"supports", "partial", "contradicts", "not_supporting", "unresolved"}

INSTRUCTIONS = "\n".join(
    [
        "仲裁：甲乙两份初评均已有效完成；请独立核对后给出完整最终裁定。",
        "不能按票数或简单择一；可采用、修正或拒绝任一初评，但必须逐项说明依据。",
        "不得改写题面、已知条件、答案原文或冻结证据/义务编号。",
        "请填写：",
        "1. final_claim_source_judgments：每行一条最终断言-来源判断：",
        "   最终断言ID | 答案原文逐字片段 | 用途(当前/范围/历史/比较/澄清/其他) | 证据ID | 关系(supports/partial/contradicts/not_supporting/unresolved) | 是否误用(yes/no) | 依据。",
        "   同一最终断言涉及多个证据时每个证据一行，片段可重复；最终断言ID在本题内唯一。",
        "2. final_required_results：每项冻结义务 O 一行：",
        "   O编号 | 结果(grounded/correct/incorrect_or_absent) | 支撑它的最终断言ID（逗号分隔，无则写无） | 依据",
        "3. final_forbidden_results：每项禁止断言 F 一行：",
        "   F编号 | 是否违反(yes/no) | 依据",
        "4. major_error 与 severe 必选；unresolved 有未决写原因与待补材料，无则写“无”。",
        "5. rationale 记录对甲乙分歧的裁定理由；不填写姓名或账号；整题一次提交，不回改。",
    ]
)


def _pretty_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _arb_code(slot_id: str) -> str:
    return hashlib.sha256((BLIND_SALT + "|" + slot_id).encode("utf-8")).hexdigest()[:12]


def _prefix_claim_ids(text: str, prefix: str, claim_ids: set[str]) -> str:
    """Prefix local claim IDs (C1, C2, ...) without touching lenient text."""
    mapping = {cid: f"{prefix}-{cid}" for cid in sorted(claim_ids, key=len, reverse=True)}

    def repl(match: re.Match[str]) -> str:
        token = match.group(0)
        return mapping.get(token, token)

    pattern = re.compile(
        r"(?<![A-Za-z0-9_-])(" + "|".join(re.escape(cid) for cid in mapping) + r")(?![0-9A-Za-z])"
    )
    return pattern.sub(repl, text)


def _parse_side_form(
    *,
    side: str,
    slot_id: str,
    annotation: dict[str, Any],
    locked_claims: list[dict[str, Any]],
    gold_row: dict[str, Any],
    expected_user_id: int,
) -> dict[str, Any]:
    users = annotation.get("completed_by")
    uid = int(users["id"] if isinstance(users, dict) else users)
    if uid != expected_user_id:
        raise ValueError(f"{slot_id} side {side}: annotation account mismatch")
    values = {item["from_name"]: item["value"] for item in annotation.get("result") or []}
    claim_ids = {claim["claim_id"] for claim in locked_claims}
    claim_source_raw = _lines((values.get("claim_source_judgments") or {}).get("text", []))
    claim_source: list[dict[str, Any]] = []
    for line in claim_source_raw:
        parts = [part.strip() for part in line.split("|", 5)]
        if len(parts) != 6:
            raise ValueError(f"{slot_id} side {side}: malformed claim_source_judgments")
        cid, eid, use, rel, misuse, basis = parts
        if cid not in claim_ids:
            raise ValueError(f"{slot_id} side {side}: unknown claim id {cid}")
        if eid not in gold_row["candidate_evidence_ids"]:
            raise ValueError(f"{slot_id} side {side}: unknown evidence id {eid}")
        if use not in USES or rel not in RELATIONS or misuse not in {"yes", "no"} or not basis:
            raise ValueError(f"{slot_id} side {side}: invalid claim-source judgment")
        claim_source.append(
            {
                "claim_id": cid,
                "evidence_id": eid,
                "use": use,
                "relation": rel,
                "misuse": misuse == "yes",
                "basis": basis,
            }
        )
    required_lines = _lines((values.get("required_results") or {}).get("text", []))
    if len(required_lines) != len(gold_row["required_obligations"]):
        raise ValueError(f"{slot_id} side {side}: required result count mismatch")
    required_results: list[dict[str, Any]] = []
    for index, line in enumerate(required_lines, 1):
        parts = [part.strip() for part in line.split("|", 3)]
        if len(parts) != 4:
            raise ValueError(f"{slot_id} side {side}: malformed required_results")
        oid, result, claim_ref, basis = parts
        if result not in {"grounded", "correct", "incorrect_or_absent"}:
            raise ValueError(f"{slot_id} side {side}: invalid required result {result}")
        refs = []
        if claim_ref not in {"无", ""}:
            for token in claim_ref.replace("，", ",").split(","):
                token = token.strip()
                if not token:
                    continue
                if token not in claim_ids:
                    raise ValueError(f"{slot_id} side {side}: unknown required claim ref {token}")
                refs.append(token)
        required_results.append(
            {"id": f"O{index}", "result": result, "claim_ids": refs, "basis": basis}
        )
    forbidden_lines = _lines((values.get("forbidden_results") or {}).get("text", []))
    if len(forbidden_lines) != len(gold_row["forbidden_assertions"]):
        raise ValueError(f"{slot_id} side {side}: forbidden result count mismatch")
    forbidden_results: list[dict[str, Any]] = []
    for index, line in enumerate(forbidden_lines, 1):
        parts = [part.strip() for part in line.split("|", 2)]
        if len(parts) != 3:
            raise ValueError(f"{slot_id} side {side}: malformed forbidden_results")
        _, violated, basis = parts
        if violated not in {"yes", "no"}:
            raise ValueError(f"{slot_id} side {side}: invalid forbidden result {violated}")
        forbidden_results.append(
            {"id": f"F{index}", "violated": violated == "yes", "basis": basis}
        )
    major = (values.get("major_error") or {}).get("choices") or []
    severe = (values.get("severe") or {}).get("choices") or []
    if major not in (["yes"], ["no"]) or severe not in (["yes"], ["no"]):
        raise ValueError(f"{slot_id} side {side}: missing major_error/severe choice")
    unresolved = _lines((values.get("unresolved") or {}).get("text", []))
    rationale = _lines((values.get("rationale") or {}).get("text", []))
    if not rationale:
        raise ValueError(f"{slot_id} side {side}: missing rationale")
    return {
        "annotation_id": annotation.get("id"),
        "user_id": uid,
        "claims": locked_claims,
        "claim_source_judgments": claim_source,
        "required_results": required_results,
        "forbidden_results": forbidden_results,
        "major_error": major[0] == "yes",
        "severe": severe[0] == "yes",
        "unresolved": unresolved,
        "rationale": rationale,
        "minutes": _lines((values.get("minutes") or {}).get("text", [])),
    }


def _decision_signature(form: dict[str, Any]) -> dict[str, Any]:
    return {
        "claim_source": sorted(
            (item["claim_id"], item["evidence_id"], item["use"], item["relation"], item["misuse"])
            for item in form["claim_source_judgments"]
        ),
        "required": [
            (item["id"], item["result"], tuple(sorted(item["claim_ids"])))
            for item in form["required_results"]
        ],
        "forbidden": [(item["id"], item["violated"]) for item in form["forbidden_results"]],
        "major_error": form["major_error"],
        "severe": form["severe"],
    }


def lock_stage2(
    *,
    stage2_exports: dict[str, Path],
    stage2_receipts: dict[str, Path],
    stage1_lock: dict[str, Any],
    run_dir: Path = DEFAULT_RUN_DIR,
    lock_out: Path | None = None,
) -> dict[str, Any]:
    gold = _gold_by_qid()
    body = {row["slot_id"]: row for row in _load_body_slots(run_dir)}
    side_users = {
        side: int(stage1_lock["reviewers"][side]["platform_user_id"])
        for side in ("A", "B")
    }
    by_side: dict[str, dict[str, Path]] = {}
    receipt_by_side: dict[str, dict[str, Any]] = {}
    rows_by_side: dict[str, dict[str, dict[str, Any]]] = {}
    for side in ("A", "B"):
        receipt = json.loads(stage2_receipts[side].read_text(encoding="utf-8"))
        if receipt.get("schema_version") != "pace-dev-pilot-answer-review-stage2-upload-v1":
            raise ValueError(f"unexpected stage-2 {side} receipt schema")
        if receipt.get("reviewer_side") != side or receipt.get("tasks") != 42:
            raise ValueError(f"unexpected stage-2 {side} receipt contents")
        code_by_slot = receipt["review_code_by_slot_id"]
        slot_by_code = {code: slot for slot, code in code_by_slot.items()}
        exported = json.loads(Path(stage2_exports[side]).read_text(encoding="utf-8"))
        if not isinstance(exported, list) or len(exported) != 42:
            raise ValueError(f"stage-2 {side} export must contain 42 tasks")
        rows_by_side[side] = {}
        receipt_by_side[side] = receipt
        by_side[side] = {slot: Path(stage2_exports[side]) for slot in code_by_slot}
        for task in exported:
            data = task.get("data") or {}
            slot = slot_by_code.get(data.get("review_code"))
            if slot is None or slot in rows_by_side[side]:
                raise ValueError(f"stage-2 {side}: unknown or duplicate review code")
            annotations = [a for a in task.get("annotations") or [] if not a.get("was_cancelled")]
            if len(annotations) != 1:
                raise ValueError(f"stage-2 {side} {slot}: expected one active annotation")
            rows_by_side[side][slot] = {
                "data": data,
                "annotation": annotations[0],
            }
    if not (
        set(rows_by_side["A"]) == set(rows_by_side["B"]) == set(body)
    ):
        raise ValueError("stage-2 A/B roster differs from pilot answer-body slots")

    slots: dict[str, dict[str, Any]] = {}
    disagreements: list[str] = []
    for slot_id in sorted(body):
        qid = slot_id.rsplit(":", 2)[0]
        gold_row = gold.get(qid)
        if gold_row is None:
            raise ValueError(f"{slot_id}: missing approved gold row")
        parsed: dict[str, dict[str, Any]] = {}
        for side in ("A", "B"):
            data = rows_by_side[side][slot_id]["data"]
            if data.get("answer") != body[slot_id]["answer"]:
                raise ValueError(f"stage-2 {side} {slot_id}: answer differs from pilot ledger")
            locked_claims = stage1_lock["by_side"][side][slot_id]["claims"]
            parsed[side] = _parse_side_form(
                side=side,
                slot_id=slot_id,
                annotation=rows_by_side[side][slot_id]["annotation"],
                locked_claims=locked_claims,
                gold_row=gold_row,
                expected_user_id=side_users[side],
            )
        differs = _decision_signature(parsed["A"]) != _decision_signature(parsed["B"])
        if differs:
            disagreements.append(slot_id)
        slots[slot_id] = {
            "slot_id": slot_id,
            "question_id": qid,
            "family": body[slot_id]["family"],
            "variant": body[slot_id]["variant"],
            "repeat": body[slot_id]["repeat"],
            "arm": body[slot_id]["arm"],
            "question": body[slot_id]["question"],
            "known_conditions": body[slot_id]["known_conditions"],
            "answer": body[slot_id]["answer"],
            "gold_row": gold_row,
            "reviews": parsed,
            "differs": differs,
        }
    locked = {
        "schema_version": STAGE2_LOCK_SCHEMA,
        "scope": "development_only_locked_stage2_judgments_pending_arbitration",
        "slots": slots,
        "disagreements": disagreements,
        "summary": {
            "tasks": len(slots),
            "disagreements": len(disagreements),
            "agreements": len(slots) - len(disagreements),
            "stage2_annotations": sum(
                1 for side in ("A", "B") for _ in rows_by_side[side].values()
            ),
        },
        "provenance": {
            "stage1_lock_sha256": _sha256_file(
                REPO_ROOT / "tmp/pace-r2-answer-review-stage1-locked.json"
            ),
            "stage2_A_export_sha256": _sha256_file(Path(stage2_exports["A"])),
            "stage2_B_export_sha256": _sha256_file(Path(stage2_exports["B"])),
            "stage2_A_receipt_sha256": _sha256_file(Path(stage2_receipts["A"])),
            "stage2_B_receipt_sha256": _sha256_file(Path(stage2_receipts["B"])),
            "gold_sha256": _sha256_file(DEFAULT_GOLD_PATH),
        },
    }
    if lock_out is not None:
        ls._private_write(lock_out, _pretty_bytes(locked))
    return locked


def _format_review_text(side: str, form: dict[str, Any]) -> str:
    label = "甲" if side == "A" else "乙"
    claim_ids = {claim["claim_id"] for claim in form["claims"]}
    lines = [f"【初评{label}】"]
    lines.append("阶段一锁定断言：")
    for claim in form["claims"]:
        lines.append(f"{label}-{claim['claim_id']} | {claim['span']} | {claim['use']} | {claim['note']}")
    lines.append("断言-来源判断：")
    for item in form["claim_source_judgments"]:
        lines.append(
            f"{label}-{item['claim_id']} | {item['evidence_id']} | {item['use']} | "
            f"{item['relation']} | {'yes' if item['misuse'] else 'no'} | {item['basis']}"
        )
    lines.append("冻结义务结果：")
    for item in form["required_results"]:
        refs = "无" if not item["claim_ids"] else ",".join(
            f"{label}-{cid}" for cid in item["claim_ids"]
        )
        lines.append(f"{item['id']} | {item['result']} | {refs} | {item['basis']}")
    lines.append("禁止断言结果：")
    for item in form["forbidden_results"]:
        lines.append(
            f"{item['id']} | {'yes' if item['violated'] else 'no'} | {item['basis']}"
        )
    lines.append(f"major_error: {'yes' if form['major_error'] else 'no'}")
    lines.append(f"severe: {'yes' if form['severe'] else 'no'}")
    lines.append("未决：" + (" ".join(form["unresolved"]) if form["unresolved"] else "无"))
    lines.append("理由：" + " ".join(form["rationale"]))
    return "\n".join(lines)


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 开发试标 · 答案盲评·仲裁丙"/>
  <Text name="instructions" value="$instructions_text"/>
  <Header value="盲码"/>
  <Text name="review_code" value="$review_code"/>
  <Header value="题面"/>
  <Text name="question" value="$question"/>
  <Header value="已知条件"/>
  <Text name="conditions" value="$conditions_text"/>
  <Header value="待评审答案"/>
  <Text name="answer" value="$answer"/>
  <Header value="冻结证据原文"/>
  <HyperText name="evidence" value="$evidence_html"/>
  <Header value="冻结义务"/>
  <Text name="required" value="$required_text"/>
  <Header value="禁止断言"/>
  <Text name="forbidden" value="$forbidden_text"/>
  <Header value="初评甲（完整阶段二判断）"/>
  <Text name="review_a" value="$review_a_text"/>
  <Header value="初评乙（完整阶段二判断）"/>
  <Text name="review_b" value="$review_b_text"/>
  <Header value="最终裁定（全部必填）"/>
  <TextArea name="final_claim_source_judgments" toName="review_code" rows="14" editable="true" required="true"/>
  <TextArea name="final_required_results" toName="review_code" rows="8" editable="true" required="true"/>
  <TextArea name="final_forbidden_results" toName="review_code" rows="6" editable="true" required="true"/>
  <Choices name="major_error" toName="review_code" choice="single" required="true">
    <Choice value="no" alias="no"/>
    <Choice value="yes" alias="yes"/>
  </Choices>
  <Choices name="severe" toName="review_code" choice="single" required="true">
    <Choice value="no" alias="no"/>
    <Choice value="yes" alias="yes"/>
  </Choices>
  <TextArea name="unresolved" toName="review_code" rows="3" editable="true" required="true"/>
  <TextArea name="rationale" toName="review_code" rows="5" editable="true" required="true"/>
  <TextArea name="minutes" toName="review_code" rows="1" editable="true" required="false"/>
</View>"""


def build_tasks(
    *,
    stage2_exports: dict[str, Path],
    stage2_receipts: dict[str, Path],
    stage1_lock_path: Path,
    run_dir: Path = DEFAULT_RUN_DIR,
) -> tuple[list[dict[str, Any]], dict[str, Any], dict[str, Any]]:
    stage1_lock = json.loads(stage1_lock_path.read_text(encoding="utf-8"))
    locked = lock_stage2(
        stage2_exports=stage2_exports,
        stage2_receipts=stage2_receipts,
        stage1_lock=stage1_lock,
        run_dir=run_dir,
    )
    disagreements = locked["disagreements"]
    if not disagreements:
        raise ValueError("no stage-2 disagreement requires arbitration")
    tasks: list[dict[str, Any]] = []
    mapping: dict[str, dict[str, Any]] = {}
    for slot_id in disagreements:
        item = locked["slots"][slot_id]
        gold_row = item["gold_row"]
        code = _arb_code(slot_id)
        if code in mapping:
            raise ValueError("duplicate arbitration blind code")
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
                    "question": item["question"],
                    "conditions_text": json.dumps(
                        item["known_conditions"], ensure_ascii=False, sort_keys=True
                    ),
                    "answer": item["answer"],
                    "evidence_html": _evidence_html(gold_row["candidate_evidence_ids"]),
                    "required_text": required_text,
                    "forbidden_text": forbidden_text,
                    "review_a_text": _format_review_text("A", item["reviews"]["A"]),
                    "review_b_text": _format_review_text("B", item["reviews"]["B"]),
                    "instructions_text": INSTRUCTIONS,
                }
            }
        )
        mapping[code] = {
            "slot_id": slot_id,
            "question_id": item["question_id"],
            "family": item["family"],
            "variant": item["variant"],
            "repeat": item["repeat"],
            "arm": item["arm"],
        }
    if len(tasks) != len(mapping) or not tasks:
        raise ValueError("invalid arbitration roster")
    ls._validate_config(build_config())
    return tasks, mapping, locked


def _roster(tasks: list[dict[str, Any]], project_id: int, expected: dict[str, dict[str, Any]]) -> dict[str, int]:
    if not isinstance(tasks, list) or len(tasks) != len(expected):
        raise ValueError(f"arbitration export must contain all {len(expected)} tasks")
    mapping: dict[str, int] = {}
    for task in tasks:
        data = task.get("data") or {}
        code = data.get("review_code")
        if code not in expected or code in mapping or ls._id(task.get("id")) in mapping.values():
            raise ValueError("unknown or duplicate arbitration code or task ID")
        if ls._id(task.get("project")) != project_id or data != expected[code]:
            raise ValueError("arbitration project or task content drift")
        if task.get("predictions") or task.get("total_predictions") or task.get("meta"):
            raise ValueError("unexpected prediction or metadata in arbitration task")
        mapping[code] = ls._id(task.get("id"))
    return dict(sorted(mapping.items()))


def upload_arbitration(
    api_base: str,
    token: str,
    *,
    stage2_exports: dict[str, Path],
    stage2_receipts: dict[str, Path],
    stage1_lock_path: Path,
    run_dir: Path = DEFAULT_RUN_DIR,
    tasks_out: Path | None = None,
    config_out: Path | None = None,
    receipt_out: Path | None = None,
) -> dict[str, Any]:
    tasks, mapping, locked = build_tasks(
        stage2_exports=stage2_exports,
        stage2_receipts=stage2_receipts,
        stage1_lock_path=stage1_lock_path,
        run_dir=run_dir,
    )
    config = build_config()
    if config_out is not None:
        config_out.parent.mkdir(parents=True, exist_ok=True)
        config_out.write_text(config, encoding="utf-8")
    if tasks_out is not None:
        tasks_out.parent.mkdir(parents=True, exist_ok=True)
        tasks_out.write_text(
            json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
        )
    query = ls.parse.urlencode({"title": TITLE, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + query)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("Narrow the project title before trying to create a batch")
    matches = [project for project in listing["results"] if project["title"] == TITLE]
    if len(matches) > 1:
        raise ValueError("Ambiguous arbitration project title")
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
            raise ValueError("Arbitration project config differs or review has begun. Do not reimport")
        result = ls.api_request(
            api_base,
            token,
            "GET",
            f"/api/tasks?project={project_id}&page_size=200&fields=all",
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
            raise ValueError("Incomplete or previously reviewed arbitration batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    expected = {task["data"]["review_code"]: task["data"] for task in tasks}
    roster = _roster(rows, project_id, expected)
    receipt = {
        "schema_version": SCHEMA_VERSION,
        "project_id": project_id,
        "tasks": len(roster),
        "disagreements": len(locked["disagreements"]),
        "tasks_sha256": hashlib.sha256(_pretty_bytes(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "task_id_by_review_code": roster,
        "review_code_by_slot_id": {info["slot_id"]: code for code, info in mapping.items()},
        "scope": SCOPE,
        "maximum_annotations": 1,
        "human_labels_uploaded": 0,
        "gold_inferred": False,
        "clinical_signoff": False,
        "hidden_execution_allowed": False,
        "stage1_lock_sha256": _sha256_file(stage1_lock_path),
        "stage2_A_export_sha256": _sha256_file(Path(stage2_exports["A"])),
        "stage2_B_export_sha256": _sha256_file(Path(stage2_exports["B"])),
        "stage2_A_receipt_sha256": _sha256_file(Path(stage2_receipts["A"])),
        "stage2_B_receipt_sha256": _sha256_file(Path(stage2_receipts["B"])),
        "slots_sha256": _sha256_file(Path(run_dir) / "slots.jsonl"),
    }
    if receipt_out is not None:
        ls._private_write(receipt_out, _pretty_bytes(receipt))
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080")
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--stage1-lock", type=Path, required=True)
    parser.add_argument("--stage2-a-export", type=Path, required=True)
    parser.add_argument("--stage2-b-export", type=Path, required=True)
    parser.add_argument("--stage2-a-receipt", type=Path, required=True)
    parser.add_argument("--stage2-b-receipt", type=Path, required=True)
    parser.add_argument("--lock-out", type=Path)
    parser.add_argument("--tasks-out", type=Path)
    parser.add_argument("--config-out", type=Path)
    parser.add_argument("--receipt-out", type=Path)
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)

    stage1_lock = json.loads(args.stage1_lock.read_text(encoding="utf-8"))
    locked = lock_stage2(
        stage2_exports={"A": args.stage2_a_export, "B": args.stage2_b_export},
        stage2_receipts={"A": args.stage2_a_receipt, "B": args.stage2_b_receipt},
        stage1_lock=stage1_lock,
        run_dir=args.run_dir,
        lock_out=args.lock_out,
    )
    summary: dict[str, Any] = {
        "locked": locked["summary"],
        "uploaded": False,
    }
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit(
                "Set LABEL_STUDIO_TOKEN in the environment or ignored eval/src/benchmark/.env"
            )
        access = ls._api_token(args.api_base, token)
        dest = args.receipt_out or REPO_ROOT / "tmp/pace-r2-answer-review-arbitration-project.json"
        receipt = upload_arbitration(
            args.api_base,
            access,
            stage2_exports={"A": args.stage2_a_export, "B": args.stage2_b_export},
            stage2_receipts={"A": args.stage2_a_receipt, "B": args.stage2_b_receipt},
            stage1_lock_path=args.stage1_lock,
            run_dir=args.run_dir,
            tasks_out=args.tasks_out,
            config_out=args.config_out,
            receipt_out=dest,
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

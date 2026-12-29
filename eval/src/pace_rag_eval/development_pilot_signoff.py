"""Post-signoff gate reader and seven-family checklist for the v7 development pilot.

The 2026-12-23 precheck is a frozen snapshot that records *no* clinical sign-off
and *no* approved gold.  This module adds the post-signoff contract without
editing that snapshot:

- validate a signed gold/rubric file covering exactly the seven eligible
  development families (21 questions) left after the 2026-12-23 reuse
  adjudication;
- validate a clinical sign-off attestation bound to the same frozen question
  set and approved-question roster;
- fail closed on missing, malformed, incomplete, or stale artifacts;
- render a fillable seven-family sign-off checklist and blank JSON templates.

No model, network, or clinical inference is performed here.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from datetime import date, datetime
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

R2_DIR = EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1"
DEV_FAMILIES = R2_DIR / "dev_families.json"
EVIDENCE_CANDIDATES = R2_DIR / "evidence_candidates.json"
ADJUDICATION = REPO_ROOT / "docs/2026-12-23/isolation-adjudication.json"
DEFAULT_GOLD_PATH = R2_DIR / "dev_pilot_gold_v2.json"
DEFAULT_SIGNOFF_PATH = R2_DIR / "dev_pilot_signoff_v2.json"

GOLD_SCHEMA_VERSION = "pace-dev-pilot-gold-v1"
SIGNOFF_SCHEMA_VERSION = "pace-dev-pilot-signoff-v1"
GATE_SCHEMA_VERSION = "pace-dev-pilot-signoff-gate-v1"

APPLICABILITY_VALUES = ("Applicable", "Inapplicable", "Unknown")
PLACEHOLDER_VALUES = {
    "",
    "无",
    "无。",
    "N/A",
    "NA",
    "none",
    "None",
    "待定",
    "TBD",
}

QUESTION_BINDING_FIELDS = (
    "draft_question_id",
    "family_id",
    "task_id",
    "variant_type",
    "question",
    "known_conditions",
    "candidate_evidence_ids",
)


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _canonical_json(payload: Any) -> bytes:
    return json.dumps(
        payload,
        ensure_ascii=False,
        sort_keys=True,
        separators=(",", ":"),
    ).encode("utf-8")


def _question_set_digest(payload: dict[str, Any]) -> str:
    return _sha256_bytes(_canonical_json(payload))


def _non_placeholder_text(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    return bool(text) and text not in PLACEHOLDER_VALUES


def _valid_timestamp(value: Any) -> bool:
    if not isinstance(value, str):
        return False
    text = value.strip()
    if not text:
        return False
    try:
        if len(text) == 10:
            date.fromisoformat(text)
        else:
            datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return False
    return True


def load_expected() -> dict[str, Any]:
    """Load the frozen eligible pool and its source excerpts."""
    dev = _read_json(DEV_FAMILIES)
    adjudication = _read_json(ADJUDICATION)
    evidence_records = _read_json(EVIDENCE_CANDIDATES)["records"]

    excluded_ids = sorted(
        row["scenario_family_id"]
        for row in adjudication["adjudication"]["excluded_families"]
    )
    excluded_families = sorted(
        adjudication["adjudication"]["excluded_families"],
        key=lambda row: row["scenario_family_id"],
    )
    excluded_set = set(excluded_ids)
    records = dev["records"]
    eligible_records = [
        row
        for row in records
        if row.get("variants") and row["scenario_family_id"] not in excluded_set
    ]
    blocked_placeholders = [
        {
            "family_id": row["scenario_family_id"],
            "status": row["status"],
            "variants": len(row.get("variants") or []),
        }
        for row in records
        if not row.get("variants")
    ]
    if len(eligible_records) != 7:
        raise ValueError(f"expected 7 eligible development families, got {len(eligible_records)}")
    if excluded_ids != ["R2-DEV-CE-02", "R2-DEV-GA-01"]:
        raise ValueError(f"unexpected excluded families: {excluded_ids}")
    if [row["family_id"] for row in blocked_placeholders] != ["R2-DEV-VC-02"]:
        raise ValueError("unexpected blocked placeholder family")

    evidence_by_id = {row["evidence_id"]: row for row in evidence_records}
    questions: list[dict[str, Any]] = []
    families: list[dict[str, Any]] = []
    for record in eligible_records:
        family_id = record["scenario_family_id"]
        candidate_evidence_ids = list(record["candidate_evidence_ids"])
        missing_evidence = [
            evidence_id
            for evidence_id in candidate_evidence_ids
            if evidence_id not in evidence_by_id
        ]
        if missing_evidence:
            raise ValueError(
                f"family {family_id} references unknown evidence: {missing_evidence}"
            )
        evidence = [
            {
                key: evidence_by_id[evidence_id].get(key)
                for key in (
                    "evidence_id",
                    "source_id",
                    "source_family_id",
                    "version_chain_id",
                    "document_version",
                    "page_start",
                    "page_end",
                    "evidence_store_anchor_id",
                    "excerpt",
                    "excerpt_sha256",
                    "locator_status",
                    "clinical_review_status",
                    "pdf_sha256",
                    "input_text_sha256",
                )
            }
            for evidence_id in candidate_evidence_ids
        ]
        families.append(
            {
                "family_id": family_id,
                "task_id": record["task_id"],
                "title": record.get("title"),
                "change_axis": record.get("change_axis"),
                "clinical_template_id": record.get("clinical_template_id"),
                "proposed_relation": record.get("proposed_relation"),
                "clinical_review_focus": record.get("clinical_review_focus"),
                "template_overlap_review": record.get("template_overlap_review"),
                "exposure": record.get("exposure"),
                "candidate_evidence_ids": candidate_evidence_ids,
                "evidence": evidence,
            }
        )
        for variant in record["variants"]:
            questions.append(
                {
                    "draft_question_id": variant["draft_question_id"],
                    "family_id": family_id,
                    "task_id": record["task_id"],
                    "variant_type": variant["variant_type"],
                    "question": variant["question"],
                    "known_conditions": variant["known_conditions"],
                    "candidate_evidence_ids": candidate_evidence_ids,
                }
            )

    if len(questions) != 21:
        raise ValueError(f"expected 21 eligible questions, got {len(questions)}")

    binding_payload = {
        "families": [
            {
                "family_id": family["family_id"],
                "task_id": family["task_id"],
                "candidate_evidence_ids": family["candidate_evidence_ids"],
                "evidence": [
                    {
                        "evidence_id": item["evidence_id"],
                        "source_id": item["source_id"],
                        "document_version": item["document_version"],
                        "version_chain_id": item["version_chain_id"],
                        "excerpt_sha256": item["excerpt_sha256"],
                        "evidence_store_anchor_id": item["evidence_store_anchor_id"],
                    }
                    for item in family["evidence"]
                ],
            }
            for family in families
        ],
        "questions": [
            {key: question[key] for key in QUESTION_BINDING_FIELDS}
            for question in questions
        ],
    }
    return {
        "families": families,
        "questions": questions,
        "excluded_families": excluded_families,
        "blocked_placeholders": blocked_placeholders,
        "eligible_family_ids": [family["family_id"] for family in families],
        "eligible_question_ids": [question["draft_question_id"] for question in questions],
        "excluded_family_ids": excluded_ids,
        "blocked_placeholder_family_ids": [
            row["family_id"] for row in blocked_placeholders
        ],
        "question_set_sha256": _question_set_digest(binding_payload),
    }


def _validate_text_list(
    value: Any,
    *,
    field: str,
    prefix: str,
    min_items: int,
    allow_placeholder: bool,
) -> list[str]:
    errors: list[str] = []
    if not isinstance(value, list):
        return [f"{prefix}: {field} must be a list"]
    if len(value) < min_items:
        errors.append(f"{prefix}: {field} needs at least {min_items} item(s)")
    for index, item in enumerate(value):
        if not isinstance(item, str) or not item.strip():
            errors.append(f"{prefix}: {field}[{index}] must be a non-empty string")
        elif not allow_placeholder and item.strip() in PLACEHOLDER_VALUES:
            errors.append(f"{prefix}: {field}[{index}] cannot be a placeholder")
    return errors


def _validate_gold_row(
    row: Any,
    expected_question: dict[str, Any],
    *,
    prefix: str,
) -> list[str]:
    errors: list[str] = []
    if not isinstance(row, dict):
        return [f"{prefix}: question record must be an object"]
    for key in QUESTION_BINDING_FIELDS:
        if key not in row:
            errors.append(f"{prefix}: missing field {key!r}")
        elif row[key] != expected_question[key]:
            errors.append(f"{prefix}: field {key!r} does not match frozen data")

    applicability = row.get("applicability")
    expected_evidence_ids = list(expected_question["candidate_evidence_ids"])
    if not isinstance(applicability, dict):
        errors.append(f"{prefix}: applicability must be an object")
    else:
        if set(applicability) != set(expected_evidence_ids):
            errors.append(
                f"{prefix}: applicability keys must equal {expected_evidence_ids}"
            )
        for evidence_id in expected_evidence_ids:
            if evidence_id not in applicability:
                continue
            value = applicability.get(evidence_id)
            if value not in APPLICABILITY_VALUES:
                errors.append(
                    f"{prefix}: applicability[{evidence_id}] must be one of "
                    f"{APPLICABILITY_VALUES}"
                )

    errors.extend(
        _validate_text_list(
            row.get("required_obligations"),
            field="required_obligations",
            prefix=prefix,
            min_items=1,
            allow_placeholder=False,
        )
    )
    errors.extend(
        _validate_text_list(
            row.get("forbidden_assertions"),
            field="forbidden_assertions",
            prefix=prefix,
            min_items=1,
            allow_placeholder=False,
        )
    )
    variant_type = expected_question["variant_type"]
    errors.extend(
        _validate_text_list(
            row.get("conditional_change_obligations"),
            field="conditional_change_obligations",
            prefix=prefix,
            min_items=1 if variant_type == "condition_change" else 0,
            allow_placeholder=variant_type != "condition_change",
        )
    )
    errors.extend(
        _validate_text_list(
            row.get("invariant_obligations"),
            field="invariant_obligations",
            prefix=prefix,
            min_items=1 if variant_type == "invariant_control" else 0,
            allow_placeholder=variant_type != "invariant_control",
        )
    )
    return errors


def _validate_gold(
    gold: Any,
    expected: dict[str, Any],
    *,
    label: str,
) -> tuple[list[str], int]:
    errors: list[str] = []
    approved_count = 0
    if not isinstance(gold, dict):
        return [f"{label}: gold file must contain a JSON object"], 0
    if gold.get("schema_version") != GOLD_SCHEMA_VERSION:
        errors.append(f"{label}: schema_version must be {GOLD_SCHEMA_VERSION!r}")
    if gold.get("status") != "approved":
        errors.append(f"{label}: status must be 'approved'")
    if gold.get("gold_frozen") is not True:
        errors.append(f"{label}: gold_frozen must be true")
    if gold.get("bound_question_set_sha256") != expected["question_set_sha256"]:
        errors.append(f"{label}: bound_question_set_sha256 does not match frozen question set")

    rows = gold.get("questions")
    if not isinstance(rows, list):
        errors.append(f"{label}: questions must be a list")
        return errors, 0

    expected_by_id = {
        question["draft_question_id"]: question for question in expected["questions"]
    }
    seen: list[str] = []
    valid_rows = 0
    for index, row in enumerate(rows):
        qid = row.get("draft_question_id") if isinstance(row, dict) else None
        prefix = f"{label}: questions[{index}]" + (f" ({qid})" if qid else "")
        if not isinstance(row, dict) or not isinstance(qid, str):
            errors.append(f"{prefix}: missing draft_question_id")
            continue
        if qid in seen:
            errors.append(f"{prefix}: duplicate draft_question_id")
            continue
        seen.append(qid)
        expected_question = expected_by_id.get(qid)
        if expected_question is None:
            errors.append(f"{prefix}: question is not in the frozen eligible pilot pool")
            continue
        row_errors = _validate_gold_row(row, expected_question, prefix=prefix)
        errors.extend(row_errors)
        if not row_errors:
            valid_rows += 1

    missing = [qid for qid in expected["eligible_question_ids"] if qid not in seen]
    if missing:
        errors.append(f"{label}: missing approved gold for {missing}")
    if not errors:
        approved_count = valid_rows
    return errors, approved_count


def _validate_signoff(
    signoff: Any,
    expected: dict[str, Any],
    *,
    label: str,
) -> tuple[list[str], bool]:
    errors: list[str] = []
    if not isinstance(signoff, dict):
        return [f"{label}: sign-off file must contain a JSON object"], False
    if signoff.get("schema_version") != SIGNOFF_SCHEMA_VERSION:
        errors.append(f"{label}: schema_version must be {SIGNOFF_SCHEMA_VERSION!r}")
    clinical_signoff = signoff.get("clinical_signoff") is True
    if not clinical_signoff:
        errors.append(f"{label}: clinical_signoff must be true")
    if not _valid_timestamp(signoff.get("signed_at")):
        errors.append(f"{label}: signed_at must be an ISO date or datetime")
    if not _non_placeholder_text(signoff.get("clinical_lead_role")):
        errors.append(f"{label}: clinical_lead_role must be a non-empty role label")
    if not _non_placeholder_text(signoff.get("rubric_version")):
        errors.append(f"{label}: rubric_version must be a non-empty version label")
    if signoff.get("bound_question_set_sha256") != expected["question_set_sha256"]:
        errors.append(f"{label}: bound_question_set_sha256 does not match frozen question set")

    approved_ids = signoff.get("approved_question_ids")
    if not isinstance(approved_ids, list) or not all(
        isinstance(item, str) for item in approved_ids
    ):
        errors.append(f"{label}: approved_question_ids must be a list of question IDs")
    else:
        if len(approved_ids) != len(set(approved_ids)):
            errors.append(f"{label}: approved_question_ids contains duplicates")
        expected_ids = set(expected["eligible_question_ids"])
        if set(approved_ids) != expected_ids:
            missing = sorted(expected_ids - set(approved_ids))
            extra = sorted(set(approved_ids) - expected_ids)
            errors.append(
                f"{label}: approved_question_ids must cover all 21 eligible questions; "
                f"missing={missing}, extra={extra}"
            )

    for field, expected_ids in (
        ("excluded_family_ids", expected["excluded_family_ids"]),
        (
            "blocked_placeholder_family_ids",
            expected["blocked_placeholder_family_ids"],
        ),
    ):
        value = signoff.get(field)
        if not isinstance(value, list) or not all(
            isinstance(item, str) for item in value
        ):
            errors.append(f"{label}: {field} must be a list of family IDs")
        elif len(value) != len(set(value)):
            errors.append(f"{label}: {field} contains duplicates")
        elif sorted(value) != sorted(expected_ids):
            errors.append(f"{label}: {field} must equal {expected_ids}")
    return errors, clinical_signoff


def read_signoff_gate(
    gold_path: Path | str = DEFAULT_GOLD_PATH,
    signoff_path: Path | str = DEFAULT_SIGNOFF_PATH,
) -> dict[str, Any]:
    """Read and validate post-signoff artifacts; always fail closed by default."""
    gold_path = Path(gold_path)
    signoff_path = Path(signoff_path)
    expected = load_expected()
    errors: list[str] = []
    gold_present = gold_path.is_file()
    signoff_present = signoff_path.is_file()
    gold_hash: str | None = None
    signoff_hash: str | None = None
    clinical_signoff = False
    approved_count = 0

    if not gold_present:
        errors.append(f"gold file missing: {gold_path}")
    else:
        gold_hash = _sha256_file(gold_path)
        try:
            gold = _read_json(gold_path)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"gold file unreadable: {exc}")
        else:
            gold_errors, approved_count = _validate_gold(
                gold, expected, label="gold"
            )
            errors.extend(gold_errors)

    if not signoff_present:
        errors.append(f"sign-off file missing: {signoff_path}")
    else:
        signoff_hash = _sha256_file(signoff_path)
        try:
            signoff = _read_json(signoff_path)
        except (OSError, json.JSONDecodeError) as exc:
            errors.append(f"sign-off file unreadable: {exc}")
        else:
            signoff_errors, clinical_signoff = _validate_signoff(
                signoff, expected, label="sign-off"
            )
            errors.extend(signoff_errors)

    def _display_path(path: Path) -> str:
        try:
            return str(path.resolve().relative_to(REPO_ROOT))
        except ValueError:
            return str(path)

    return {
        "schema_version": GATE_SCHEMA_VERSION,
        "gold_path": _display_path(gold_path),
        "signoff_path": _display_path(signoff_path),
        "gold_present": gold_present,
        "signoff_present": signoff_present,
        "present": bool(gold_present or signoff_present),
        "ready": not errors,
        "clinical_signoff": clinical_signoff,
        "approved_gold_questions": approved_count,
        "approved_gold_questions_required": len(expected["questions"]),
        "bound_question_set_sha256": expected["question_set_sha256"],
        "gold_file_sha256": gold_hash,
        "signoff_file_sha256": signoff_hash,
        "errors": errors,
    }


def render_gold_template() -> dict[str, Any]:
    expected = load_expected()
    return {
        "schema_version": GOLD_SCHEMA_VERSION,
        "status": "unsigned_template",
        "gold_frozen": False,
        "frozen_design": "pace-dev-pilot-v7",
        "bound_question_set_sha256": expected["question_set_sha256"],
        "instructions": {
            "approval": "set status='approved' and gold_frozen=true only after clinical lead approval",
            "binding": "do not edit question fields, candidate_evidence_ids, or bound_question_set_sha256",
            "applicability": "fill Applicable / Inapplicable / Unknown for every evidence id",
            "required_obligations": "at least one non-placeholder statement",
            "forbidden_assertions": "at least one non-placeholder assertion",
            "conditional_change_obligations": "required for condition_change variants",
            "invariant_obligations": "required for invariant_control variants",
        },
        "questions": [
            {
                "draft_question_id": question["draft_question_id"],
                "family_id": question["family_id"],
                "task_id": question["task_id"],
                "variant_type": question["variant_type"],
                "question": question["question"],
                "known_conditions": question["known_conditions"],
                "candidate_evidence_ids": question["candidate_evidence_ids"],
                "applicability": {
                    evidence_id: ""
                    for evidence_id in question["candidate_evidence_ids"]
                },
                "required_obligations": [],
                "forbidden_assertions": [],
                "conditional_change_obligations": [],
                "invariant_obligations": [],
                "clinical_notes": "",
            }
            for question in expected["questions"]
        ],
    }


def render_signoff_template() -> dict[str, Any]:
    expected = load_expected()
    return {
        "schema_version": SIGNOFF_SCHEMA_VERSION,
        "clinical_signoff": False,
        "signed_at": "",
        "clinical_lead_role": "",
        "rubric_version": "",
        "bound_question_set_sha256": expected["question_set_sha256"],
        "approved_question_ids": [],
        "excluded_family_ids": expected["excluded_family_ids"],
        "blocked_placeholder_family_ids": expected[
            "blocked_placeholder_family_ids"
        ],
        "gold_file": "dev_pilot_gold_v2.json",
        "notes": "",
    }


def render_checklist_markdown() -> str:
    expected = load_expected()
    digest = expected["question_set_sha256"]
    lines = [
        "# PACE-RAG v7 开发族试标签核清单（7 族 / 21 题）",
        "",
        f"- 绑定题集 SHA-256：`{digest}`",
        "- 冻结方案：`docs/2026-12-22/pace-confirmatory-protocol-v7.md`",
        "- 冻结预检：`docs/2026-12-23/dev-pilot-precheck.md`",
        "- 隔离裁决：`docs/2026-12-23/isolation-adjudication.md`",
        "- 范围：7 个合格开发族 / 21 题 / 63 对 P/S / 126 排定槽；仅用于开发试标，"
        "不打开确认性隐藏框，不推断 gold。",
        "",
        "## 需要临床负责人完成的签核",
        "",
        "- [ ] 逐题填写 `development-pilot-gold-template.json` 中的适用性、必需义务、"
        "禁止断言、应变项和应保持项；不得改写题面、已知条件、证据 ID 或绑定摘要。",
        "- [ ] 将填写的 gold 文件保存为 `dev_pilot_gold_v2.json`（或放入受控目录），"
        "并将 `status` 设为 `approved`、`gold_frozen` 设为 `true`。",
        "- [ ] 填写 `development-pilot-signoff-template.json`：`clinical_signoff=true`、"
        "`signed_at`、`clinical_lead_role`、`rubric_version` 及全部 21 个 "
        "`approved_question_ids`，保存为 `dev_pilot_signoff_v2.json`。",
        "- [ ] 确认 `R2-DEV-GA-01`、`R2-DEV-CE-02` 保持整族排除；`R2-DEV-VC-02` "
        "保持缺双侧来源的阻塞占位。",
        "- [ ] 确认本签核不授权确认性隐藏执行：真冲突 0/4、可用 PDF 26 份，"
        "确认性容量停止结论不变。",
        "",
        "## 签核后读取",
        "",
        "```bash",
        "cd eval",
        "../.venv/bin/python src/pace_rag_eval/development_pilot_signoff.py --check",
        "../.venv/bin/python src/pace_rag_eval/development_pilot.py \\",
        "  --out reports/development-pilot-plan.json",
        "```",
        "",
        "只有两个文件均存在且校验通过时，`execution_gate.ready` 才会变为 `true`。"
        "任一缺失、未签核、题数不符、摘要漂移或字段留空均 fail-closed。",
        "",
        "## 排除项与阻塞占位",
        "",
    ]
    for item in expected["excluded_families"]:
        lines.append(
            f"- 排除 `{item['scenario_family_id']}`：`{item['status']}`"
            f"（复用 `{item['reuse_history_question_id']}`）"
        )
    for item in expected["blocked_placeholders"]:
        lines.append(
            f"- 占位 `{item['family_id']}`：`{item['status']}`（{item['variants']} 变体）"
        )
    lines.extend(["", "## 逐族清单", ""])
    for family in expected["families"]:
        lines.extend(
            [
                f"### {family['family_id']} · {family['task_id']} · {family['title']}",
                "",
                f"- change_axis: `{family['change_axis']}`",
                f"- clinical_template_id: `{family['clinical_template_id']}`",
                f"- candidate_evidence_ids: `{', '.join(family['candidate_evidence_ids'])}`",
                f"- proposed_relation: {family['proposed_relation']}",
                f"- clinical_review_focus: {family['clinical_review_focus']}",
                f"- template_overlap_review: `{family['template_overlap_review']}`",
                f"- exposure: `{family['exposure']}`",
                "",
                "**原文证据**",
                "",
            ]
        )
        for item in family["evidence"]:
            lines.extend(
                [
                    f"- `{item['evidence_id']}` | `{item['source_id']}` | "
                    f"version `{item['document_version']}` | "
                    f"chain `{item['version_chain_id']}` | "
                    f"page `{item['page_start']}–{item['page_end']}` | "
                    f"anchor `{item['evidence_store_anchor_id']}` | "
                    f"excerpt_sha256 `{item['excerpt_sha256']}`",
                    f"  > {item['excerpt'].replace(chr(10), ' ')}",
                ]
            )
        lines.extend(["", "**逐题待签核字段**", ""])
        family_questions = [
            question
            for question in expected["questions"]
            if question["family_id"] == family["family_id"]
        ]
        for question in family_questions:
            lines.extend(
                [
                    f"- [ ] `{question['draft_question_id']}` "
                    f"({question['variant_type']})",
                    f"  - 题面：{question['question']}",
                    "  - 已知条件：`"
                    + json.dumps(
                        question["known_conditions"],
                        ensure_ascii=False,
                        sort_keys=True,
                    )
                    + "`",
                    "  - 适用性（逐证据 ID，Applicable / Inapplicable / Unknown）："
                    + ", ".join(
                        f"`{evidence_id}`=___"
                        for evidence_id in question["candidate_evidence_ids"]
                    ),
                    "  - 必需义务（required_obligations）：___",
                    "  - 禁止断言（forbidden_assertions）：___",
                    "  - 应变项（conditional_change_obligations）：___",
                    "  - 应保持项（invariant_obligations）：___",
                    "",
                ]
            )
    lines.extend(
        [
            "## 签核声明",
            "",
            "- [ ] 我已核对上述 7 族 21 题的题面、已知条件、原文摘录和量表字段，"
            "确认 gold 与适用性判断可逐条核验。",
            "- [ ] 我理解该签核只允许 v7 开发试标，不构成确认性隐藏执行、"
            "临床可用性或 H2 结论。",
            "",
        ]
    )
    return "\n".join(lines)


def write_checklist(out_dir: Path | str) -> list[Path]:
    out_dir = Path(out_dir)
    out_dir.mkdir(parents=True, exist_ok=True)
    outputs = {
        out_dir / "development-pilot-signoff-checklist.md": render_checklist_markdown(),
        out_dir / "development-pilot-gold-template.json": json.dumps(
            render_gold_template(), ensure_ascii=False, indent=2, sort_keys=True
        )
        + "\n",
        out_dir / "development-pilot-signoff-template.json": json.dumps(
            render_signoff_template(), ensure_ascii=False, indent=2, sort_keys=True
        )
        + "\n",
    }
    paths: list[Path] = []
    for path, text in outputs.items():
        path.write_text(text, encoding="utf-8")
        paths.append(path)
    return paths


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out-dir",
        type=Path,
        help="Write the seven-family checklist and blank JSON templates to this directory",
    )
    parser.add_argument("--gold", type=Path, default=DEFAULT_GOLD_PATH)
    parser.add_argument("--signoff", type=Path, default=DEFAULT_SIGNOFF_PATH)
    parser.add_argument(
        "--check",
        action="store_true",
        help="Validate the post-signoff gate and print its JSON result",
    )
    args = parser.parse_args(argv)
    if args.out_dir:
        write_checklist(args.out_dir)
    if args.check:
        gate = read_signoff_gate(args.gold, args.signoff)
        print(json.dumps(gate, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if gate["ready"] else 1
    if not args.out_dir:
        parser.error("provide --out-dir or --check")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

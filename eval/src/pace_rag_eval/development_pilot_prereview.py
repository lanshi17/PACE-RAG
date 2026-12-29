"""Build and validate the pre-signoff review package for the v7 development pilot.

This package assembles frozen question/evidence bindings and the prior A/B
development-review inputs for the seven eligible families (21 questions).  It
is **not** approved gold, does not infer gold, never signs anything, and never
opens the execution gate.

Commands (from ``eval/``)::

    ../.venv/bin/python src/pace_rag_eval/development_pilot_prereview.py \\
      --out-dir reports/development-pilot-prereview

    ../.venv/bin/python src/pace_rag_eval/development_pilot_prereview.py \\
      --draft-gold reports/development-pilot-prereview/gold-review-template.json \\
      --draft-signoff reports/development-pilot-prereview/signoff-review-template.json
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

from pace_rag_eval.development_pilot_signoff import (  # noqa: E402
    ADJUDICATION,
    APPLICABILITY_VALUES,
    DEFAULT_GOLD_PATH,
    DEFAULT_SIGNOFF_PATH,
    DEV_FAMILIES,
    EVIDENCE_CANDIDATES,
    GOLD_SCHEMA_VERSION,
    PLACEHOLDER_VALUES,
    R2_DIR,
    SIGNOFF_SCHEMA_VERSION,
    _non_placeholder_text,
    _validate_gold_row,
    _valid_timestamp,
    load_expected,
    read_signoff_gate,
    render_gold_template,
    render_signoff_template,
)

PACKAGE_SCHEMA_VERSION = "pace-dev-pilot-prereview-package-v1"
VIEWS_SCHEMA_VERSION = "pace-dev-pilot-prereview-views-v1"
DEFAULT_OUT_DIR = EVAL_ROOT / "reports/development-pilot-prereview"

REVIEW_A = R2_DIR / "expert_review_v2/review_package_A_annotated.json"
REVIEW_B = R2_DIR / "expert_review_v2/review_package_B_annotated.json"
ADJUDICATION_INDEX = R2_DIR / "expert_review_v2/adjudication_index.json"
DISAGREEMENT_LOG = R2_DIR / "expert_review_v2/disagreement_log.json"
REVIEW_VALIDATION = R2_DIR / "expert_review_v2/validation_report.json"
FREEZE_MANIFEST = REPO_ROOT / "docs/2026-12-22/v7/freeze.json"
V7_PROTOCOL = REPO_ROOT / "docs/2026-12-22/pace-confirmatory-protocol-v7.md"
PRECHECK_JSON = REPO_ROOT / "docs/2026-12-23/dev-pilot-precheck.json"
PRECHECK_MD = REPO_ROOT / "docs/2026-12-23/dev-pilot-precheck.md"
ISOLATION_JSON = REPO_ROOT / "docs/2026-12-23/isolation-adjudication.json"
ISOLATION_MD = REPO_ROOT / "docs/2026-12-23/isolation-adjudication.md"

PACKAGE_FILE_NAMES = (
    "README.md",
    "reviewer-workbook.md",
    "prior-review-views.json",
    "gold-review-template.json",
    "signoff-review-template.json",
)


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _input_files() -> dict[str, Path]:
    return {
        "dev_families": DEV_FAMILIES,
        "evidence_candidates": EVIDENCE_CANDIDATES,
        "isolation_adjudication_json": ADJUDICATION,
        "isolation_adjudication_md": ISOLATION_MD,
        "dev_pilot_precheck_json": PRECHECK_JSON,
        "dev_pilot_precheck_md": PRECHECK_MD,
        "v7_protocol": V7_PROTOCOL,
        "v7_freeze": FREEZE_MANIFEST,
        "review_package_A_annotated": REVIEW_A,
        "review_package_B_annotated": REVIEW_B,
        "adjudication_index": ADJUDICATION_INDEX,
        "disagreement_log": DISAGREEMENT_LOG,
        "expert_review_validation": REVIEW_VALIDATION,
    }


def _load_reviewer_rows(path: Path) -> dict[str, dict[str, Any]]:
    payload = _read_json(path)
    rows = payload.get("rows")
    if not isinstance(rows, list):
        raise ValueError(f"{path}: rows must be a list")
    by_id: dict[str, dict[str, Any]] = {}
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get("draft_question_id"), str):
            raise ValueError(f"{path}: malformed review row")
        qid = row["draft_question_id"]
        if qid in by_id:
            raise ValueError(f"{path}: duplicate review row {qid}")
        by_id[qid] = row
    return by_id


def load_prior_review_views(expected: dict[str, Any] | None = None) -> dict[str, Any]:
    """Collect frozen A/B prior opinions for the seven eligible families."""
    if expected is None:
        expected = load_expected()
    rows_a = _load_reviewer_rows(REVIEW_A)
    rows_b = _load_reviewer_rows(REVIEW_B)
    disagreement_payload = _read_json(DISAGREEMENT_LOG)
    disagreement_items = {
        item["draft_question_id"]: item
        for item in disagreement_payload.get("items", [])
        if isinstance(item, dict) and isinstance(item.get("draft_question_id"), str)
    }
    index_payload = _read_json(ADJUDICATION_INDEX)
    index_families = index_payload.get("families", {})

    questions: list[dict[str, Any]] = []
    for question in expected["questions"]:
        qid = question["draft_question_id"]
        family_id = question["family_id"]
        row_a = rows_a.get(qid)
        row_b = rows_b.get(qid)
        if row_a is None or row_b is None:
            raise ValueError(f"missing prior review row for {qid}")
        for label, row in (("A", row_a), ("B", row_b)):
            for key in ("family_id", "variant_type", "question", "known_conditions"):
                if row.get(key) != question[key]:
                    raise ValueError(
                        f"reviewer {label} row {qid}: field {key!r} drifted from frozen binding"
                    )
            excerpt_ids = [
                item.get("evidence_id")
                for item in row.get("evidence_excerpts", [])
                if isinstance(item, dict)
            ]
            if set(excerpt_ids) != set(question["candidate_evidence_ids"]):
                raise ValueError(
                    f"reviewer {label} row {qid}: evidence excerpts drifted from frozen binding"
                )
        disagreement = disagreement_items.get(qid)
        if disagreement is None:
            raise ValueError(f"missing disagreement log item for {qid}")
        arbitration = disagreement.get("arbitration")
        if not isinstance(arbitration, dict):
            raise ValueError(f"missing arbitration placeholder for {qid}")
        arbitration_recorded = any(
            isinstance(value, str) and value.strip() for value in arbitration.values()
        )
        family_index = index_families.get(family_id, {})
        case = next(
            (
                item
                for item in family_index.get("cases", [])
                if isinstance(item, dict) and item.get("qid") == qid
            ),
            None,
        )
        questions.append(
            {
                "draft_question_id": qid,
                "family_id": family_id,
                "variant_type": question["variant_type"],
                "question": question["question"],
                "known_conditions": question["known_conditions"],
                "candidate_evidence_ids": question["candidate_evidence_ids"],
                "prior_A": {
                    "clinical_fields": row_a.get("clinical_fields", {}),
                    "conditional_fields": row_a.get("conditional_fields", {}),
                    "derived_relationship": row_a.get("derived_relationship", {}),
                },
                "prior_B": {
                    "clinical_fields": row_b.get("clinical_fields", {}),
                    "conditional_fields": row_b.get("conditional_fields", {}),
                    "derived_relationship": row_b.get("derived_relationship", {}),
                },
                "disagreement": {
                    "priority": disagreement.get("priority"),
                    "counts_A_B": case.get("counts_A_B") if isinstance(case, dict) else None,
                    "different_lengths": (
                        case.get("different_lengths") if isinstance(case, dict) else None
                    ),
                    "literal_differences": (
                        case.get("literal_differences") if isinstance(case, dict) else None
                    ),
                    "arbitration_recorded": arbitration_recorded,
                    "arbitration_record": arbitration,
                },
            }
        )
    return {
        "schema_version": VIEWS_SCHEMA_VERSION,
        "scope": "prior_A_B_development_review_only_not_gold_not_arbitrated",
        "bound_question_set_sha256": expected["question_set_sha256"],
        "eligible_family_ids": expected["eligible_family_ids"],
        "eligible_question_ids": expected["eligible_question_ids"],
        "excluded_family_ids": expected["excluded_family_ids"],
        "blocked_placeholder_family_ids": expected["blocked_placeholder_family_ids"],
        "source_file_sha256": {
            _rel(path): _sha256_file(path)
            for path in (REVIEW_A, REVIEW_B, DISAGREEMENT_LOG, ADJUDICATION_INDEX, REVIEW_VALIDATION)
        },
        "summary": {
            "families": len(expected["eligible_family_ids"]),
            "questions": len(questions),
            "prior_A_rows": sum(1 for q in questions if q["prior_A"]),
            "prior_B_rows": sum(1 for q in questions if q["prior_B"]),
            "arbitration_recorded_questions": sum(
                1 for q in questions if q["disagreement"]["arbitration_recorded"]
            ),
            "gold_inferred": False,
            "approved_gold_questions": 0,
            "clinical_signoff": False,
        },
        "questions": questions,
    }


def _render_value(value: Any) -> str:
    if isinstance(value, list):
        if not value:
            return "（空）"
        return "；".join(f"{index}. {item}" for index, item in enumerate(value, start=1))
    if isinstance(value, dict):
        return json.dumps(value, ensure_ascii=False, sort_keys=True)
    if value is None:
        return "（未填）"
    text = str(value).strip()
    return text if text else "（空）"


def _family_section(expected: dict[str, Any], family_id: str) -> dict[str, Any]:
    return next(f for f in expected["families"] if f["family_id"] == family_id)


def render_readme(expected: dict[str, Any], inputs: dict[str, str]) -> str:
    lines = [
        "# PACE-RAG v7 开发族试标签核前审阅包（7 族 / 21 题）",
        "",
        "> **状态：签核前审阅包，不是 gold，不授权执行。** 已批准 gold 为 0/21，"
        "临床签核为 false，确认性隐藏执行许可为 false；本包不推断任何 gold、"
        "不调用模型或网络、不修改冻结预检与隔离裁决。",
        "",
        f"- 绑定题集 SHA-256：`{expected['question_set_sha256']}`",
        "- 冻结方案：`docs/2026-12-22/pace-confirmatory-protocol-v7.md` 与 `docs/2026-12-22/v7/freeze.json`",
        "- 冻结预检：`docs/2026-12-23/dev-pilot-precheck.md`",
        "- 隔离裁决：`docs/2026-12-23/isolation-adjudication.md`",
        "- 范围：7 个合格开发族 / 21 题 / 63 对 P/S / 126 排定槽；只用于开发试标，"
        "不打开确认性隐藏框，不构成临床可用性或 H2 结论。",
        "",
        "## 包内文件",
        "",
        "| 文件 | 用途 |",
        "|---|---|",
        "| `README.md` | 审阅流程、字段定义、绑定摘要与限制 |",
        "| `reviewer-workbook.md` | 逐族逐题审阅工作单：原文证据、题面、已知条件、待填字段、A/B 初评原文与差异摘要 |",
        "| `prior-review-views.json` | 七族 21 题历史 A/B 初评与差异的结构化副本（仅参考，非 gold） |",
        "| `gold-review-template.json` | 可填写的 gold 审阅工作副本（保持冻结题面、条件、证据 ID 和绑定摘要不变） |",
        "| `signoff-review-template.json` | 可填写的临床签核声明模板 |",
        "| `provenance.json` | 冻结输入、本包文件哈希与题集绑定摘要 |",
        "",
        "## 冻结输入 SHA-256",
        "",
        "| 输入 | SHA-256 |",
        "|---|---|",
    ]
    for rel, digest in sorted(inputs.items()):
        lines.append(f"| `{rel}` | `{digest}` |")
    lines.extend(
        [
            "",
            "## 临床负责人审阅步骤",
            "",
            "1. 打开 `reviewer-workbook.md`，逐族核对原文摘录、来源版本、页码/锚点和"
            " `proposed_relation` / `clinical_review_focus`。",
            "2. 逐题核对题面、已知条件和变体类型（base / condition_change / invariant_control）；"
            "不得改写这些绑定字段。",
            "3. 对照每题的历史 A/B 初评与差异摘要。A/B 记录是开发草案的原始意见，"
            "未完成仲裁、不是 gold，不能直接当作批准答案。",
            "4. 在 `gold-review-template.json` 逐题填写："
            "`applicability`（每个 candidate_evidence_id 填 Applicable / Inapplicable / Unknown）、"
            "`required_obligations`、`forbidden_assertions`、"
            "`conditional_change_obligations`（condition_change 变体必填）、"
            "`invariant_obligations`（invariant_control 变体必填）与可选 `clinical_notes`。",
            "5. 用本包的只读预检命令检查工作副本；它只报告字段与绑定问题，不签核、不打开 gate。",
            "6. 临床负责人确认 gold 后，再填写 `signoff-review-template.json`："
            "`clinical_signoff=true`、`signed_at`、`clinical_lead_role`、`rubric_version` 与全部 21 个 "
            "`approved_question_ids`，并将 gold 的 `status` 设为 `approved`、"
            "`gold_frozen` 设为 `true`，保存为固定路径：",
            "   - `eval/src/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_gold_v1.json`",
            "   - `eval/src/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_signoff_v1.json`",
            "7. 只有官方签核 gate 校验通过后 `execution_gate.ready` 才会变为 `true`；"
            "本包不预填签核、不授权执行。",
            "",
            "## 字段定义与验收要求",
            "",
            "| 字段 | 要求 |",
            "|---|---|",
            f"| `applicability` | 对每个 candidate_evidence_id 必须为 "
            f"{' / '.join(APPLICABILITY_VALUES)} 之一；Unknown 不得当作 Applicable 使用 |",
            "| `required_obligations` | 至少 1 条非空、非占位、可逐条核验的必需义务 |",
            "| `forbidden_assertions` | 至少 1 条非空、非占位禁止断言 |",
            "| `conditional_change_obligations` | condition_change 变体至少 1 条；写明条件变化后保持、替换、新增和失效的义务 |",
            "| `invariant_obligations` | invariant_control 变体至少 1 条；等义改写应保持原题概念与义务 |",
            "| `clinical_notes` | 可选；记录来源疑点、用途或风险 |",
            "",
            "占位值（不得作为有效条目）：`"
            + "`、`".join(sorted(PLACEHOLDER_VALUES))
            + "`。",
            "",
            "## 审阅命令",
            "",
            "从 `eval/` 目录运行：",
            "",
            "```bash",
            "../.venv/bin/python src/pace_rag_eval/development_pilot_prereview.py \\",
            "  --draft-gold reports/development-pilot-prereview/gold-review-template.json \\",
            "  --draft-signoff reports/development-pilot-prereview/signoff-review-template.json",
            "",
            "# 临床负责人填写并保存到固定路径后，运行官方签核 gate：",
            "../.venv/bin/python src/pace_rag_eval/development_pilot_signoff.py --check",
            "../.venv/bin/python src/pace_rag_eval/development_pilot.py \\",
            "  --out reports/development-pilot-plan.json",
            "```",
            "",
            "预检命令返回 0 只表示所有 gold 审阅字段与绑定检查在内部门禁下通过、"
            "可以进入临床签核；它不表示临床签核已完成，也不表示执行门已打开。",
            "",
            "## 排除项与阻塞占位",
            "",
        ]
    )
    for item in expected["excluded_families"]:
        lines.append(
            f"- 排除 `{item['scenario_family_id']}`：`{item['status']}`"
            f"（复用 `{item['reuse_history_question_id']}`）"
        )
    for item in expected["blocked_placeholders"]:
        lines.append(
            f"- 占位 `{item['family_id']}`：`{item['status']}`（{item['variants']} 变体）"
        )
    lines.extend(
        [
            "",
            "## 边界",
            "",
            "- 7 个合格开发族：`R2-DEV-GA-02`、`R2-DEV-PM-01`、`R2-DEV-PM-02`、"
            "`R2-DEV-UN-01`、`R2-DEV-UN-02`、`R2-DEV-VC-01`、`R2-DEV-CE-01`。",
            "- 被排除的 `R2-DEV-GA-01`、`R2-DEV-CE-02` 不得进入本包 gold；"
            "`R2-DEV-VC-02` 维持缺双侧来源的阻塞占位。",
            "- 本包不替代临床负责人判断、不改变冻结预检和隔离裁决；"
            "真冲突 0/4 与可用 PDF 26 份的确认性容量停止结论不变。",
            "",
        ]
    )
    return "\n".join(lines)


def render_workbook(expected: dict[str, Any], views: dict[str, Any]) -> str:
    views_by_id = {row["draft_question_id"]: row for row in views["questions"]}
    lines = [
        "# PACE-RAG v7 开发族试标签核前审阅工作单（7 族 / 21 题）",
        "",
        f"- 绑定题集 SHA-256：`{expected['question_set_sha256']}`",
        "- **本工作单不是 gold，也不是签核记录。** A/B 初评为历史原始记录，"
        "未完成仲裁，仅作审阅参考。",
        "- 标记为“待临床填写”的字段请写入 `gold-review-template.json` 对应题行；"
        "不得改写题面、已知条件、证据 ID 或绑定摘要。",
        "",
    ]
    for family in expected["families"]:
        family_id = family["family_id"]
        lines.extend(
            [
                f"## {family_id} · {family['task_id']} · {family['title']}",
                "",
                f"- change_axis: `{family['change_axis']}`",
                f"- clinical_template_id: `{family['clinical_template_id']}`",
                f"- candidate_evidence_ids: `{', '.join(family['candidate_evidence_ids'])}`",
                f"- proposed_relation（作者草案，需核）: {family['proposed_relation']}",
                f"- clinical_review_focus（作者草案，需核）: {family['clinical_review_focus']}",
                f"- template_overlap_review: `{family['template_overlap_review']}`",
                f"- exposure: `{family['exposure']}`",
                "",
                "### 原文证据",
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
                    f"excerpt_sha256 `{item['excerpt_sha256']}` | "
                    f"locator `{item['locator_status']}` | "
                    f"clinical_review `{item['clinical_review_status']}`",
                    f"  > {item['excerpt'].replace(chr(10), ' ')}",
                ]
            )
        lines.extend(
            [
                "",
                f"### {family_id} 逐题审阅",
                "",
            ]
        )
        family_questions = [
            row
            for row in expected["questions"]
            if row["family_id"] == family_id
        ]
        for question in family_questions:
            qid = question["draft_question_id"]
            view = views_by_id[qid]
            lines.extend(
                [
                    f"#### {qid} · {question['variant_type']}",
                    "",
                    f"- 题面：{question['question']}",
                    "- 已知条件：`"
                    + json.dumps(
                        question["known_conditions"],
                        ensure_ascii=False,
                        sort_keys=True,
                    )
                    + "`",
                    "- 候选证据："
                    + ", ".join(f"`{eid}`" for eid in question["candidate_evidence_ids"]),
                    "",
                    "**待临床填写**（gold-review-template.json）：",
                    "",
                    "- 适用性（逐证据 ID）："
                    + ", ".join(
                        f"`{eid}`={{{' / '.join(APPLICABILITY_VALUES)}}}"
                        for eid in question["candidate_evidence_ids"]
                    ),
                    "- `required_obligations`：___",
                    "- `forbidden_assertions`：___",
                    "- `conditional_change_obligations`：___"
                    + (
                        "（condition_change 必填 ≥1）"
                        if question["variant_type"] == "condition_change"
                        else "（非 condition_change 可留空）"
                    ),
                    "- `invariant_obligations`：___"
                    + (
                        "（invariant_control 必填 ≥1）"
                        if question["variant_type"] == "invariant_control"
                        else "（非 invariant_control 可留空）"
                    ),
                    "- `clinical_notes`：___",
                    "",
                    "**历史 A/B 初评（原始记录，仅参考，不是 gold，未仲裁）**",
                    "",
                ]
            )
            for label in ("A", "B"):
                prior = view[f"prior_{label}"]
                clinical = prior.get("clinical_fields", {})
                conditional = prior.get("conditional_fields", {})
                lines.append(f"- 审阅者 {label}：")
                for field_name in (
                    "适用性判定",
                    "必需陈述",
                    "禁止断言",
                    "应变项",
                    "应保持项",
                ):
                    value = clinical.get(field_name, conditional.get(field_name))
                    lines.append(f"  - {field_name}：{_render_value(value)}")
                derived = prior.get("derived_relationship") or {}
                if derived:
                    lines.append(
                        f"  - 派生关系：{_render_value(derived.get('判断'))}"
                        f"（{_render_value(derived.get('理由'))}）"
                    )
            disagreement = view["disagreement"]
            arbitration = disagreement.get("arbitration_record") or {}
            lines.extend(
                [
                    "- 差异摘要：",
                    f"  - 优先级：{_render_value(disagreement.get('priority'))}",
                    f"  - 字段条目数 A/B：{_render_value(disagreement.get('counts_A_B'))}",
                    f"  - 条目数不同字段：{_render_value(disagreement.get('different_lengths'))}",
                    f"  - 字面不同字段：{_render_value(disagreement.get('literal_differences'))}",
                    f"  - 仲裁记录：decision={_render_value(arbitration.get('decision'))}；"
                    f"basis={_render_value(arbitration.get('basis'))}；"
                    f"arbitrator={_render_value(arbitration.get('arbitrator'))}；"
                    f"时间={_render_value(arbitration.get('时间'))}",
                    "",
                ]
            )
    lines.extend(
        [
            "## 签核前声明",
            "",
            "- [ ] 我已逐族核对原文证据、来源版本/页码/锚点、作者草案与 A/B 初评差异。",
            "- [ ] 我已在 `gold-review-template.json` 填写 21 题的适用性、必需义务、"
            "禁止断言、应变项、应保持项和备注（如适用），未改写冻结题面、条件、"
            "证据 ID 或绑定摘要。",
            "- [ ] 我理解本包只用于 v7 开发试标，不是确认性隐藏执行、临床可用性"
            "或 H2 结论；最终签核以官方 gate 校验为准。",
            "",
        ]
    )
    return "\n".join(lines)


def _package_documents(expected: dict[str, Any], views: dict[str, Any]) -> dict[str, str]:
    input_hashes = {
        _rel(path): _sha256_file(path) for path in _input_files().values()
    }
    docs = {
        "README.md": render_readme(expected, input_hashes),
        "reviewer-workbook.md": render_workbook(expected, views),
        "prior-review-views.json": _canonical_json(views),
        "gold-review-template.json": _canonical_json(render_gold_template()),
        "signoff-review-template.json": _canonical_json(render_signoff_template()),
    }
    package_hashes = {
        name: {
            "sha256": _sha256_bytes(text.encode("utf-8")),
            "bytes": len(text.encode("utf-8")),
        }
        for name, text in sorted(docs.items())
    }
    provenance = {
        "schema_version": PACKAGE_SCHEMA_VERSION,
        "status": "pre_signoff_review_package_only_not_gold_not_approved",
        "scope": "development_pilot_prereview_no_model_or_network_calls_no_gold_inference",
        "bound_question_set_sha256": expected["question_set_sha256"],
        "eligible_family_ids": expected["eligible_family_ids"],
        "eligible_question_ids": expected["eligible_question_ids"],
        "excluded_family_ids": expected["excluded_family_ids"],
        "blocked_placeholder_family_ids": expected["blocked_placeholder_family_ids"],
        "counts": {
            "families": len(expected["families"]),
            "questions": len(expected["questions"]),
            "pairs": len(expected["questions"]) * 3,
            "scheduled_slots": len(expected["questions"]) * 6,
        },
        "approval_state": {
            "approved_gold_questions": 0,
            "clinical_signoff": False,
            "hidden_execution_allowed": False,
            "execution_gate_ready": False,
            "gold_inferred": False,
            "external_requests": 0,
        },
        "prior_review": {
            "source": "frozen expert_review_v2 original A/B opinions",
            "not_gold": True,
            "arbitration_recorded_questions": views["summary"][
                "arbitration_recorded_questions"
            ],
            "gold_inferred": False,
        },
        "inputs": {
            rel: {
                "sha256": _sha256_file(path),
                "bytes": path.stat().st_size,
            }
            for rel, path in sorted(
                ((_rel(path), path) for path in _input_files().values()),
                key=lambda item: item[0],
            )
        },
        "package_files": package_hashes,
    }
    docs["provenance.json"] = _canonical_json(provenance)
    return docs


def build_package(out_dir: Path | str = DEFAULT_OUT_DIR) -> dict[str, str]:
    """Render the six package files (does not touch canonical signoff paths)."""
    expected = load_expected()
    views = load_prior_review_views(expected)
    docs = _package_documents(expected, views)
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    for name, text in docs.items():
        (out_path / name).write_text(text, encoding="utf-8")
    return docs


def _gold_draft_errors(
    gold_path: Path, expected: dict[str, Any]
) -> dict[str, Any]:
    errors: list[str] = []
    if not gold_path.is_file():
        return {
            "path": _rel(gold_path),
            "present": False,
            "errors": [f"gold draft missing: {_rel(gold_path)}"],
            "metadata_errors": [f"gold draft missing: {_rel(gold_path)}"],
            "rows_present": 0,
            "rows_complete": 0,
            "missing_question_ids": expected["eligible_question_ids"],
            "extra_question_ids": [],
        }
    try:
        gold = _read_json(gold_path)
    except (OSError, json.JSONDecodeError) as exc:
        return {
            "path": _rel(gold_path),
            "present": True,
            "errors": [f"gold draft unreadable: {exc}"],
            "metadata_errors": [f"gold draft unreadable: {exc}"],
            "rows_present": 0,
            "rows_complete": 0,
            "missing_question_ids": expected["eligible_question_ids"],
            "extra_question_ids": [],
        }
    metadata_errors: list[str] = []
    if not isinstance(gold, dict):
        return {
            "path": _rel(gold_path),
            "present": True,
            "errors": ["gold draft must contain a JSON object"],
            "metadata_errors": ["gold draft must contain a JSON object"],
            "rows_present": 0,
            "rows_complete": 0,
            "missing_question_ids": expected["eligible_question_ids"],
            "extra_question_ids": [],
            "status": None,
            "gold_frozen": None,
        }
    if gold.get("schema_version") != GOLD_SCHEMA_VERSION:
        metadata_errors.append(
            f"gold draft: schema_version must be {GOLD_SCHEMA_VERSION!r}"
        )
    if gold.get("bound_question_set_sha256") != expected["question_set_sha256"]:
        metadata_errors.append(
            "gold draft: bound_question_set_sha256 does not match frozen question set"
        )
    if not isinstance(gold.get("gold_frozen"), bool):
        metadata_errors.append("gold draft: gold_frozen must be boolean")
    if not isinstance(gold.get("status"), str) or not gold.get("status"):
        metadata_errors.append("gold draft: status must be a non-empty string")

    rows = gold.get("questions")
    errors.extend(metadata_errors)
    if not isinstance(rows, list):
        errors.append("gold draft: questions must be a list")
        rows = []
    expected_by_id = {
        q["draft_question_id"]: q for q in expected["questions"]
    }
    seen: list[str] = []
    complete_rows = 0
    for index, row in enumerate(rows):
        qid = row.get("draft_question_id") if isinstance(row, dict) else None
        prefix = f"gold draft: questions[{index}]" + (f" ({qid})" if qid else "")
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
            complete_rows += 1
    missing = [
        qid for qid in expected["eligible_question_ids"] if qid not in seen
    ]
    extra = [qid for qid in seen if qid not in expected_by_id]
    if missing:
        errors.append(f"gold draft: missing approved gold for {missing}")
    if extra:
        errors.append(f"gold draft: unexpected question IDs {extra}")
    return {
        "path": _rel(gold_path),
        "present": True,
        "errors": errors,
        "metadata_errors": metadata_errors,
        "rows_present": len(seen),
        "rows_complete": complete_rows,
        "missing_question_ids": missing,
        "extra_question_ids": extra,
        "status": gold.get("status"),
        "gold_frozen": gold.get("gold_frozen"),
    }


def _signoff_draft_check(
    signoff_path: Path, expected: dict[str, Any]
) -> dict[str, Any]:
    result: dict[str, Any] = {
        "path": _rel(signoff_path),
        "present": signoff_path.is_file(),
        "structure_errors": [],
        "signature_errors": [],
        "signature_pending_fields": [],
        "ready_to_sign": False,
        "ready_for_gate": False,
    }
    if not signoff_path.is_file():
        result["structure_errors"].append(
            f"sign-off draft missing: {_rel(signoff_path)}"
        )
        return result
    try:
        signoff = _read_json(signoff_path)
    except (OSError, json.JSONDecodeError) as exc:
        result["structure_errors"].append(f"sign-off draft unreadable: {exc}")
        return result
    if not isinstance(signoff, dict):
        result["structure_errors"].append(
            "sign-off draft must contain a JSON object"
        )
        return result
    structure_errors = result["structure_errors"]
    signature_errors = result["signature_errors"]
    if signoff.get("schema_version") != SIGNOFF_SCHEMA_VERSION:
        structure_errors.append(
            f"sign-off draft: schema_version must be {SIGNOFF_SCHEMA_VERSION!r}"
        )
    if signoff.get("bound_question_set_sha256") != expected["question_set_sha256"]:
        structure_errors.append(
            "sign-off draft: bound_question_set_sha256 does not match frozen question set"
        )
    approved_ids = signoff.get("approved_question_ids")
    if not isinstance(approved_ids, list) or not all(
        isinstance(item, str) for item in approved_ids
    ):
        structure_errors.append(
            "sign-off draft: approved_question_ids must be a list of question IDs"
        )
    else:
        if len(approved_ids) != len(set(approved_ids)):
            structure_errors.append(
                "sign-off draft: approved_question_ids contains duplicates"
            )
        expected_ids = set(expected["eligible_question_ids"])
        if set(approved_ids) != expected_ids:
            missing = sorted(expected_ids - set(approved_ids))
            extra = sorted(set(approved_ids) - expected_ids)
            structure_errors.append(
                "sign-off draft: approved_question_ids must cover all 21 eligible questions; "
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
            structure_errors.append(
                f"sign-off draft: {field} must be a list of family IDs"
            )
        elif len(value) != len(set(value)):
            structure_errors.append(f"sign-off draft: {field} contains duplicates")
        elif sorted(value) != sorted(expected_ids):
            structure_errors.append(
                f"sign-off draft: {field} must equal {expected_ids}"
            )

    if signoff.get("clinical_signoff") is not True:
        signature_errors.append("sign-off draft: clinical_signoff must be true")
        result["signature_pending_fields"].append("clinical_signoff")
    if not _valid_timestamp(signoff.get("signed_at")):
        signature_errors.append(
            "sign-off draft: signed_at must be an ISO date or datetime"
        )
        result["signature_pending_fields"].append("signed_at")
    if not _non_placeholder_text(signoff.get("clinical_lead_role")):
        signature_errors.append(
            "sign-off draft: clinical_lead_role must be a non-empty role label"
        )
        result["signature_pending_fields"].append("clinical_lead_role")
    if not _non_placeholder_text(signoff.get("rubric_version")):
        signature_errors.append(
            "sign-off draft: rubric_version must be a non-empty version label"
        )
        result["signature_pending_fields"].append("rubric_version")
    result["ready_to_sign"] = not structure_errors
    result["ready_for_gate"] = not structure_errors and not signature_errors
    return result


def validate_prereview_draft(
    gold_path: Path | str,
    signoff_path: Path | str | None = None,
) -> dict[str, Any]:
    """Validate a pre-signoff working copy without approving or signing it."""
    expected = load_expected()
    gold_path = Path(gold_path)
    gold_check = _gold_draft_errors(gold_path, expected)
    signoff_check = (
        _signoff_draft_check(Path(signoff_path), expected)
        if signoff_path is not None
        else None
    )
    gold_ready = (
        gold_check["rows_present"] == len(expected["eligible_question_ids"])
        and gold_check["rows_complete"] == len(expected["eligible_question_ids"])
        and not gold_check["missing_question_ids"]
        and not gold_check["extra_question_ids"]
        and not gold_check["errors"]
    )
    ready_for_clinical_signoff = gold_ready and (
        signoff_check is None or signoff_check["ready_to_sign"]
    )
    default_gate = read_signoff_gate(DEFAULT_GOLD_PATH, DEFAULT_SIGNOFF_PATH)
    return {
        "schema_version": "pace-dev-pilot-prereview-check-v1",
        "scope": "pre_signoff_review_only_no_approval_no_signoff_no_execution",
        "bound_question_set_sha256": expected["question_set_sha256"],
        "total_questions": len(expected["eligible_question_ids"]),
        "gold": gold_check,
        "signoff": signoff_check,
        "ready_for_clinical_signoff": ready_for_clinical_signoff,
        "hidden_execution_allowed": False,
        "default_gate": {
            "ready": default_gate["ready"],
            "clinical_signoff": default_gate["clinical_signoff"],
            "approved_gold_questions": default_gate["approved_gold_questions"],
            "gold_present": default_gate["gold_present"],
            "signoff_present": default_gate["signoff_present"],
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="Write the pre-signoff review package to this directory",
    )
    parser.add_argument(
        "--draft-gold",
        type=Path,
        help="Validate a gold working copy before clinical sign-off",
    )
    parser.add_argument(
        "--draft-signoff",
        type=Path,
        help="Optional sign-off working copy to validate alongside --draft-gold",
    )
    args = parser.parse_args(argv)
    if args.draft_gold:
        result = validate_prereview_draft(args.draft_gold, args.draft_signoff)
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if result["ready_for_clinical_signoff"] else 1
    build_package(args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

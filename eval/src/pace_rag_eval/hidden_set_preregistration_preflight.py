"""Read-only preflight for the hidden-set freeze and statistical planning prerequisites.

This check reads frozen v7 design materials, the development-pilot precheck, the
hidden allocation and the v7 sizing controls.  It does not author hidden
questions, infer gold, call models or the network, or open any execution gate.

Commands (from ``eval/``)::

    ../.venv/bin/python src/pace_rag_eval/hidden_set_preregistration_preflight.py \\
      --out-dir reports/hidden-set-preregistration-preflight

    ../.venv/bin/python src/pace_rag_eval/hidden_set_preregistration_preflight.py --check
"""

from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
R2_DIR = EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1"
DEFAULT_OUT_DIR = EVAL_ROOT / "reports/hidden-set-preregistration-preflight"

FREEZE_PATH = REPO_ROOT / "docs/2026-12-22/v7/freeze.json"
PROTOCOL_PATH = REPO_ROOT / "docs/2026-12-22/pace-confirmatory-protocol-v7.md"
REVIEW_PATH = REPO_ROOT / "docs/2026-12-22/pace-experiment-design-review-v7.md"
CONTROLS_PATH = REPO_ROOT / "docs/2026-12-22/v7/controls.json"
SIZING_PATH = REPO_ROOT / "docs/2026-12-22/v7/sizing-control.json"
ANNOTATION_PATH = REPO_ROOT / "docs/2026-12-22/v7/annotation-check.json"
PRECHECK_PATH = REPO_ROOT / "docs/2026-12-23/dev-pilot-precheck.json"
PRECHECK_MD_PATH = REPO_ROOT / "docs/2026-12-23/dev-pilot-precheck.md"
ISOLATION_PATH = REPO_ROOT / "docs/2026-12-23/isolation-adjudication.json"
ISOLATION_MD_PATH = REPO_ROOT / "docs/2026-12-23/isolation-adjudication.md"
HIDDEN_ALLOCATION_PATH = R2_DIR / "hidden_allocation.json"
DEV_FAMILIES_PATH = R2_DIR / "dev_families.json"
EVIDENCE_CANDIDATES_PATH = R2_DIR / "evidence_candidates.json"
DEV_PLAN_PATH = EVAL_ROOT / "reports/development-pilot-plan.json"
DEV_PLAN_MD_PATH = EVAL_ROOT / "reports/development-pilot-plan.md"
PREREVIEW_PROVENANCE_PATH = (
    EVAL_ROOT / "reports/development-pilot-prereview/provenance.json"
)
PREREVIEW_README_PATH = EVAL_ROOT / "reports/development-pilot-prereview/README.md"
DEFAULT_GOLD_PATH = R2_DIR / "dev_pilot_gold_v2.json"
DEFAULT_SIGNOFF_PATH = R2_DIR / "dev_pilot_signoff_v2.json"

PREFLIGHT_SCHEMA_VERSION = "pace-hidden-set-preregistration-preflight-v1"
PACKAGE_FILE_NAMES = ("README.md", "preflight.json", "provenance.json")


def _read_json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _sha256_file(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _rel(path: Path) -> str:
    try:
        return str(path.resolve().relative_to(REPO_ROOT))
    except ValueError:
        return str(path)


def _canonical_json(payload: Any) -> str:
    return json.dumps(payload, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _input_files() -> dict[str, Path]:
    return {
        "v7_freeze": FREEZE_PATH,
        "v7_protocol": PROTOCOL_PATH,
        "v7_review": REVIEW_PATH,
        "v7_controls": CONTROLS_PATH,
        "v7_sizing_control": SIZING_PATH,
        "v7_annotation_check": ANNOTATION_PATH,
        "dev_pilot_precheck_json": PRECHECK_PATH,
        "dev_pilot_precheck_md": PRECHECK_MD_PATH,
        "isolation_adjudication_json": ISOLATION_PATH,
        "isolation_adjudication_md": ISOLATION_MD_PATH,
        "hidden_allocation": HIDDEN_ALLOCATION_PATH,
        "dev_families": DEV_FAMILIES_PATH,
        "evidence_candidates": EVIDENCE_CANDIDATES_PATH,
        "development_pilot_plan_json": DEV_PLAN_PATH,
        "development_pilot_plan_md": DEV_PLAN_MD_PATH,
        "development_pilot_prereview_provenance": PREREVIEW_PROVENANCE_PATH,
        "development_pilot_prereview_readme": PREREVIEW_README_PATH,
    }


def verify_freeze_bindings(freeze_path: Path = FREEZE_PATH) -> dict[str, Any]:
    """Recompute every sha256 entry bound by the v7 freeze manifest."""
    freeze = _read_json(freeze_path)
    errors: list[str] = []
    bound = freeze.get("sha256")
    if not isinstance(bound, dict):
        return {"ok": False, "bound_files": 0, "errors": ["freeze sha256 map missing"]}
    for relative, expected in sorted(bound.items()):
        path = REPO_ROOT / relative
        if not path.is_file():
            errors.append(f"missing bound file: {relative}")
            continue
        digest = _sha256_file(path)
        if digest != expected:
            errors.append(f"bound file drift: {relative}")
    return {"ok": not errors, "bound_files": len(bound), "errors": errors}


def compute_preflight() -> dict[str, Any]:
    """Compute the fail-closed hidden-set/preregistration readiness snapshot."""
    errors: list[str] = []

    freeze = _read_json(FREEZE_PATH)
    freeze_bindings = verify_freeze_bindings()
    if not freeze_bindings["ok"]:
        errors.extend(freeze_bindings["errors"])
    freeze_status_ok = (
        freeze.get("status") == "design_frozen_unsigned_pending_signoff"
        and freeze.get("confirmed_N") is None
        and isinstance(freeze.get("closed_gates"), dict)
        and all(value is False for value in freeze["closed_gates"].values())
    )
    if not freeze_status_ok:
        errors.append("v7 freeze status/closed_gates/confirmed_N changed")

    allocation = _read_json(HIDDEN_ALLOCATION_PATH)
    slots = allocation["slots"]
    planned_family_slots = allocation["planned_family_slots"]
    base_family_quota = len(slots)
    strata = Counter(slot["coverage_dimension"] for slot in slots)
    missing_source_slots = strata["missing_source_behavior"]
    conflict_slots = [
        slot
        for slot in slots
        if slot["coverage_dimension"] == "confirmed_same_scope_conflict"
    ]
    assigned_slots = [
        slot
        for slot in slots
        if slot.get("status") != "unassigned"
        or slot.get("scenario_family_id") is not None
        or slot.get("question_ids")
    ]
    assigned_conflict_slots = [
        slot
        for slot in conflict_slots
        if slot.get("status") != "unassigned"
        or slot.get("scenario_family_id") is not None
        or slot.get("question_ids")
    ]

    evidence = _read_json(EVIDENCE_CANDIDATES_PATH)
    manifest_path = EVAL_ROOT / "src" / evidence["manifest_path"]
    manifest_digest = _sha256_file(manifest_path) if manifest_path.is_file() else None
    manifest_ok = manifest_digest == evidence["manifest_sha256"]
    if not manifest_ok:
        errors.append("corpus manifest missing or sha256 drift from evidence candidates")
    manifest = _read_json(manifest_path)
    documents = manifest["documents"]
    statuses = Counter(document["status"] for document in documents)
    available_pdfs = len(
        {
            document["pdf_sha256"]
            for document in documents
            if document["status"] == "ok"
        }
    )
    development_pdfs = len({record["pdf_sha256"] for record in evidence["records"]})
    minimum_files_exempt_missing_source = base_family_quota - missing_source_slots
    minimum_files_with_bilateral_conflicts = (
        minimum_files_exempt_missing_source + len(conflict_slots)
    )
    deficit_exempt = max(0, minimum_files_exempt_missing_source - available_pdfs)
    deficit_bilateral = max(
        0, minimum_files_with_bilateral_conflicts - available_pdfs
    )
    max_families_upper_bound = available_pdfs + missing_source_slots
    base_frame_feasible = available_pdfs >= minimum_files_exempt_missing_source
    bilateral_frame_feasible = available_pdfs >= minimum_files_with_bilateral_conflicts

    precheck = _read_json(PRECHECK_PATH)
    corpus = precheck["corpus_capacity"]
    precheck_expected = {
        "catalog_documents": len(documents),
        "catalog_statuses": dict(sorted(statuses.items())),
        "distinct_available_pdfs": available_pdfs,
        "pdfs_in_development_locators": development_pdfs,
        "quota_strata": len(strata),
        "base_family_quota": base_family_quota,
        "hidden_families_assigned": allocation["actual_assigned_families"],
        "hidden_questions_authored": allocation["actual_authored_questions"],
        "minimum_distinct_files_if_missing_source_exempt": minimum_files_exempt_missing_source,
        "minimum_distinct_files_with_two_side_conflicts": minimum_files_with_bilateral_conflicts,
        "deficit_if_missing_source_exempt": deficit_exempt,
        "deficit_with_bilateral_conflict_files": deficit_bilateral,
        "max_families_upper_bound_with_exempt_missing_source": max_families_upper_bound,
        "source_disjoint_base_frame_feasible": base_frame_feasible,
        "source_disjoint_bilateral_frame_feasible": bilateral_frame_feasible,
    }
    precheck_mismatches = {
        key: {"expected": expected, "actual": corpus.get(key)}
        for key, expected in precheck_expected.items()
        if corpus.get(key) != expected
    }
    if precheck_mismatches:
        errors.append("frozen dev-pilot precheck corpus capacity drifted from recomputation")
    if (
        precheck["frozen_design"]["hidden_allocation_sha256"]
        != _sha256_file(HIDDEN_ALLOCATION_PATH)
    ):
        errors.append("hidden allocation sha256 drifted from frozen precheck")
    if (
        precheck["frozen_design"]["corpus_manifest_sha256"]
        != manifest_digest
    ):
        errors.append("corpus manifest sha256 drifted from frozen precheck")

    true_conflicts = precheck["true_conflicts"]
    required_conflicts = len(conflict_slots)
    if required_conflicts != true_conflicts["required_independent_same_scope_groups"]:
        errors.append("true-conflict required group count drifted")
    confirmed_conflicts = true_conflicts["confirmed_groups"]
    bilateral_verified = true_conflicts["bilateral_source_pairs_verified"]
    allocated_conflicts = len(assigned_conflict_slots)
    if allocated_conflicts != true_conflicts["allocated_groups"]:
        errors.append("allocated true-conflict group count drifted")

    plan = _read_json(DEV_PLAN_PATH)
    plan_gates = plan["execution_gate"]["gates"]
    planning = _read_json(SIZING_PATH)
    annotation = _read_json(ANNOTATION_PATH)
    controls = _read_json(CONTROLS_PATH)
    prereview = _read_json(PREREVIEW_PROVENANCE_PATH)

    allocation_empty = (
        allocation["status"] == "allocation_only_not_hidden_dataset"
        and allocation["actual_assigned_families"] == 0
        and allocation["actual_authored_questions"] == 0
        and allocation["gold_frozen"] is False
        and planned_family_slots == base_family_quota
        and not assigned_slots
        and not assigned_conflict_slots
    )
    if not allocation_empty:
        errors.append("hidden allocation is no longer the frozen empty placeholder")

    dev_gold_signed = (
        plan_gates["approved_gold_questions"] == plan_gates["approved_gold_questions_required"]
        and plan_gates["approved_gold_questions"] > 0
        and plan_gates["clinical_signoff"] is True
        and plan_gates["signoff_gate_ready"] is True
    )
    paired_pilot_data = (
        annotation.get("answer_pilot_in_records") is True
        and annotation.get("approved_gold_in_records", 0) > 0
    )
    confirmed_n_ready = (
        planning["confirmed_N"] is not None
        and planning["interpretation_required"]["proposed_N_only"] is not None
        and planning["interpretation_required"]["hidden_execution_allowed"] is True
    )

    closed_gates = freeze["closed_gates"]
    checks = {
        "design_freeze_integrity": freeze_bindings["ok"] and freeze_status_ok,
        "source_disjoint_frame_capacity": base_frame_feasible
        and max_families_upper_bound >= base_family_quota,
        "bilateral_conflict_frame_capacity": bilateral_frame_feasible,
        "true_conflict_groups_and_bilateral_sources": confirmed_conflicts
        >= required_conflicts
        and bilateral_verified >= required_conflicts
        and true_conflicts["clinical_adjudication_present"] is True,
        "hidden_allocation_and_question_authorship": allocation_empty
        and allocation["actual_assigned_families"] >= planned_family_slots
        and allocation["actual_authored_questions"] > 0,
        "hidden_gold_frozen": allocation["gold_frozen"] is True,
        "development_pilot_gold_and_signoff": dev_gold_signed,
        "paired_pilot_data_for_sizing": paired_pilot_data,
        "confirmed_N_and_statistical_preregistration": confirmed_n_ready,
        "clinical_statistical_registration_signoffs": closed_gates.get(
            "registered"
        )
        is True
        and closed_gates.get("clinical_signoff") is True
        and closed_gates.get("statistical_signoff") is True,
        "hidden_execution_gate_open": closed_gates.get("hidden_execution_allowed")
        is True,
    }
    ready = all(checks.values()) and not errors
    if errors:
        status = "blocked_input_drift"
    elif ready:
        status = "ready_to_freeze_hidden_set_preregistration"
    else:
        status = "blocked_pre_hidden_set"

    blockers = []
    if not checks["source_disjoint_frame_capacity"]:
        blockers.append(
            f"source-disjoint frame infeasible: {available_pdfs} available PDFs vs "
            f"{minimum_files_exempt_missing_source} required (missing-source exempt) and "
            f"{minimum_files_with_bilateral_conflicts} with bilateral conflicts; "
            f"upper bound {max_families_upper_bound} families < base quota {base_family_quota}"
        )
    if not checks["true_conflict_groups_and_bilateral_sources"]:
        blockers.append(
            f"true conflicts unavailable: {confirmed_conflicts}/{required_conflicts} confirmed "
            f"groups, {bilateral_verified} bilateral source pairs verified, clinical "
            "adjudication absent"
        )
    if not checks["hidden_allocation_and_question_authorship"]:
        blockers.append(
            f"hidden pool empty: {allocation['actual_assigned_families']}/{planned_family_slots} "
            f"families assigned, {allocation['actual_authored_questions']} questions authored"
        )
    if not checks["hidden_gold_frozen"]:
        blockers.append("hidden gold is not frozen")
    if not checks["development_pilot_gold_and_signoff"]:
        blockers.append(
            f"development-pilot gate is {plan['status']}: approved gold "
            f"{plan_gates['approved_gold_questions']}/{plan_gates['approved_gold_questions_required']}, "
            "clinical sign-off false"
        )
    if not checks["paired_pilot_data_for_sizing"]:
        blockers.append(
            "no paired development-pilot P/S answer data in records; confirmed N cannot be planned"
        )
    if not checks["confirmed_N_and_statistical_preregistration"]:
        blockers.append(
            "confirmed N is null and the v7 interpretation rule has no proposed N; "
            "the numerical-only N=60 control is synthetic and not a real proposal"
        )
    if not checks["clinical_statistical_registration_signoffs"]:
        blockers.append(
            "registration, clinical sign-off and statistical sign-off gates are all false"
        )
    if not checks["hidden_execution_gate_open"]:
        blockers.append("hidden execution is not allowed")
    if errors:
        blockers.append("frozen input drift: " + "; ".join(errors))

    next_actions = list(precheck["decision"]["next_required_actions"])
    next_actions.extend(
        [
            "after development-pilot data exists, compute and freeze confirmed N with the v7 interpretation rule under predeclared limits",
            "before any hidden output, freeze the hidden roster/gold, preregistration record, clinical and statistical sign-offs in a new protocol version",
        ]
    )
    return {
        "schema_version": PREFLIGHT_SCHEMA_VERSION,
        "scope": "read_only_preflight_no_model_or_network_calls_no_hidden_questions_no_gold_inference",
        "status": status,
        "source_drift_errors": errors,
        "readiness": {
            "checks": checks,
            "ready_to_freeze_hidden_set_preregistration": ready,
            "blockers": blockers,
        },
        "design_freeze": {
            "status": freeze["status"],
            "frozen_at_utc": freeze.get("frozen_at_utc"),
            "protocol": freeze.get("protocol"),
            "bound_files": freeze_bindings["bound_files"],
            "bound_files_verified": freeze_bindings["ok"],
            "closed_gates": closed_gates,
            "confirmed_N": freeze["confirmed_N"],
        },
        "hidden_allocation": {
            "status": allocation["status"],
            "planned_family_slots": planned_family_slots,
            "planned_variants_per_family": allocation["planned_variants_per_family"],
            "actual_assigned_families": allocation["actual_assigned_families"],
            "actual_authored_questions": allocation["actual_authored_questions"],
            "gold_frozen": allocation["gold_frozen"],
            "assigned_slot_count": len(assigned_slots),
            "quota_strata": len(strata),
            "strata_counts": dict(sorted(strata.items())),
        },
        "capacity": {
            "computed": precheck_expected,
            "frozen_precheck_mismatches": precheck_mismatches,
            "frozen_precheck_decision": precheck["decision"],
        },
        "true_conflicts": {
            "required_independent_same_scope_groups": required_conflicts,
            "allocated_groups": allocated_conflicts,
            "confirmed_groups": confirmed_conflicts,
            "bilateral_source_pairs_verified": bilateral_verified,
            "clinical_adjudication_present": true_conflicts[
                "clinical_adjudication_present"
            ],
            "missing_source_placeholder_family": true_conflicts[
                "missing_source_placeholder_family"
            ],
            "missing_source_placeholder_status": true_conflicts[
                "missing_source_placeholder_status"
            ],
            "program_decides_conflicts": true_conflicts["program_decides_conflicts"],
        },
        "development_pilot_gate": {
            "plan_status": plan["status"],
            "executable": plan["executable"],
            "external_requests": plan["external_requests"],
            "hidden_execution_allowed": plan["hidden_execution_allowed"],
            "approved_gold_questions": plan_gates["approved_gold_questions"],
            "approved_gold_questions_required": plan_gates[
                "approved_gold_questions_required"
            ],
            "clinical_signoff": plan_gates["clinical_signoff"],
            "signoff_gate_ready": plan_gates["signoff_gate_ready"],
            "prereview_package_approval_state": prereview["approval_state"],
            "canonical_gold_present": DEFAULT_GOLD_PATH.is_file(),
            "canonical_signoff_present": DEFAULT_SIGNOFF_PATH.is_file(),
        },
        "statistical_planning": {
            "confirmed_N": planning["confirmed_N"],
            "interpretation_rule": planning["interpretation_required"]["rule"],
            "interpretation_required_proposed_N_only": planning[
                "interpretation_required"
            ]["proposed_N_only"],
            "interpretation_required_hidden_execution_allowed": planning[
                "interpretation_required"
            ]["hidden_execution_allowed"],
            "numerical_only_control_proposed_N_only": planning[
                "numerical_only_control"
            ]["proposed_N_only"],
            "numerical_only_control_is_real_proposal": False,
            "worlds_per_cell": planning["interpretation_required"]["worlds_per_cell"],
            "test_limits": planning["test_limits"],
            "scope": planning["scope"],
            "paired_pilot_data_in_records": paired_pilot_data,
            "annotation_check": {
                "answer_pilot_in_records": annotation["answer_pilot_in_records"],
                "approved_gold_in_records": annotation["approved_gold_in_records"],
                "new_submissions_since_seals": annotation[
                    "new_submissions_since_seals"
                ],
                "distinct_questions_across_stages": annotation[
                    "distinct_questions_across_stages"
                ],
            },
            "constructed_counterexample": {
                "scope": controls["scope"],
                "hidden_execution_allowed": controls["hidden_execution_allowed"],
                "confirmed_N": controls["confirmed_N"],
                "H2_supported": controls["H2_supported"],
            },
        },
        "decision": {
            "capacity_passed": base_frame_feasible and bilateral_frame_feasible,
            "true_conflict_passed": checks[
                "true_conflict_groups_and_bilateral_sources"
            ],
            "confirmatory_five_task_frame_feasible": False,
            "status": status,
            "hidden_execution_allowed": False,
            "confirmed_N": None,
            "external_requests": 0,
            "hidden_questions_authored": 0,
            "next_required_actions": next_actions,
        },
    }


def render_readme(result: dict[str, Any], inputs: dict[str, str]) -> str:
    checks = result["readiness"]["checks"]
    capacity = result["capacity"]["computed"]
    conflicts = result["true_conflicts"]
    gate = result["development_pilot_gate"]
    planning = result["statistical_planning"]
    lines = [
        "# PACE-RAG v7 隐藏集预检与统计计划前置检查",
        "",
        "> **状态：`" + result["status"] + "`。** 本报告只做冻结输入与门禁的只读前置检查；"
        "不创建隐藏题、不推断 gold、不调用模型或网络、不授权隐藏执行。",
        "",
        "- 绑定题集/设计：`docs/2026-12-22/pace-confirmatory-protocol-v7.md`、"
        "`docs/2026-12-22/v7/freeze.json`",
        "- 冻结预检：`docs/2026-12-23/dev-pilot-precheck.md` / `.json`",
        "- 隔离裁决：`docs/2026-12-23/isolation-adjudication.md`",
        "- 准备就绪：`ready_to_freeze_hidden_set_preregistration=false`；"
        "`hidden_execution_allowed=false`；`external_requests=0`；`hidden_questions_authored=0`",
        "",
        "## 就绪矩阵",
        "",
        "| 前置条件 | 状态 | 依据 |",
        "|---|---|---|",
    ]
    descriptions = {
        "design_freeze_integrity": (
            f"v7 冻结清单 {result['design_freeze']['bound_files']} 个绑定文件哈希一致；"
            f"state={result['design_freeze']['status']}"
        ),
        "source_disjoint_frame_capacity": (
            f"可用 PDF {capacity['distinct_available_pdfs']} 份，"
            f"缺源豁免下需 {capacity['minimum_distinct_files_if_missing_source_exempt']} 份；"
            f"可用上界 {capacity['max_families_upper_bound_with_exempt_missing_source']} 族"
            f" < 基础配额 {capacity['base_family_quota']} 族"
        ),
        "bilateral_conflict_frame_capacity": (
            f"含双侧真冲突需 {capacity['minimum_distinct_files_with_two_side_conflicts']} 份 PDF；"
            f"当前 {capacity['distinct_available_pdfs']} 份"
        ),
        "true_conflict_groups_and_bilateral_sources": (
            f"已确认 {conflicts['confirmed_groups']}/"
            f"{conflicts['required_independent_same_scope_groups']} 组；"
            f"双侧来源对 {conflicts['bilateral_source_pairs_verified']}；"
            f"clinical_adjudication={conflicts['clinical_adjudication_present']}"
        ),
        "hidden_allocation_and_question_authorship": (
            f"已分配家族 {result['hidden_allocation']['actual_assigned_families']}/"
            f"{result['hidden_allocation']['planned_family_slots']}；"
            f"已出题 {result['hidden_allocation']['actual_authored_questions']}"
        ),
        "hidden_gold_frozen": (
            f"hidden_allocation.gold_frozen={result['hidden_allocation']['gold_frozen']}"
        ),
        "development_pilot_gold_and_signoff": (
            f"开发试标 `{gate['plan_status']}`；已批准 gold "
            f"{gate['approved_gold_questions']}/{gate['approved_gold_questions_required']}；"
            f"clinical_signoff={gate['clinical_signoff']}"
        ),
        "paired_pilot_data_for_sizing": (
            f"annotation answer_pilot_in_records={planning['annotation_check']['answer_pilot_in_records']}；"
            f"approved_gold_in_records={planning['annotation_check']['approved_gold_in_records']}"
        ),
        "confirmed_N_and_statistical_preregistration": (
            f"confirmed_N={planning['confirmed_N']}；"
            f"interpretation_required.proposed_N_only="
            f"{planning['interpretation_required_proposed_N_only']}；"
            f"numerical_only_control.proposed_N_only="
            f"{planning['numerical_only_control_proposed_N_only']}（合成停止规则对照，"
            "不是真实样本量提案）"
        ),
        "clinical_statistical_registration_signoffs": (
            f"registered={result['design_freeze']['closed_gates']['registered']}；"
            f"clinical_signoff={result['design_freeze']['closed_gates']['clinical_signoff']}；"
            f"statistical_signoff={result['design_freeze']['closed_gates']['statistical_signoff']}"
        ),
        "hidden_execution_gate_open": (
            f"hidden_execution_allowed="
            f"{result['design_freeze']['closed_gates']['hidden_execution_allowed']}"
        ),
    }
    for key, value in checks.items():
        state = "通过" if value else "未通过"
        lines.append(f"| `{key}` | **{state}** | {descriptions.get(key, '')} |")
    lines.extend(
        [
            "",
            "## 冻结输入哈希",
            "",
            "| 输入 | SHA-256 |",
            "|---|---|",
        ]
    )
    for rel, digest in sorted(inputs.items()):
        lines.append(f"| `{rel}` | `{digest}` |")
    lines.extend(
        [
            "",
            "## 阻塞项",
            "",
        ]
    )
    for blocker in result["readiness"]["blockers"]:
        lines.append(f"- {blocker}")
    lines.extend(
        [
            "",
            "## 统计计划前置检查",
            "",
            f"- 冻结方案规则：`{planning['interpretation_rule']}`；"
            f"`confirmed_N={planning['confirmed_N']}`。",
            f"- 解释性判定规则下 `proposed_N_only={planning['interpretation_required_proposed_N_only']}`，"
            f"`hidden_execution_allowed="
            f"{planning['interpretation_required_hidden_execution_allowed']}`；"
            f"每格 `worlds={planning['worlds_per_cell']}`，"
            f"测试上限 `{json.dumps(planning['test_limits'], ensure_ascii=False, sort_keys=True)}`。",
            f"- 纯数值规则对照 `proposed_N_only="
            f"{planning['numerical_only_control_proposed_N_only']}` 是"
            f" `{planning['scope']}` 的合成停止规则对照，不能作为真实样本量提案。",
            f"- 无配对 P/S 试标数据："
            f"`answer_pilot_in_records={planning['annotation_check']['answer_pilot_in_records']}`，"
            f"`approved_gold_in_records={planning['annotation_check']['approved_gold_in_records']}`，"
            f"`new_submissions_since_seals={planning['annotation_check']['new_submissions_since_seals']}`。",
            f"- 构造反例范围：`{planning['constructed_counterexample']['scope']}`；"
            f"不声明 H2 或隐藏执行。",
            "",
            "## 下一步必要动作",
            "",
        ]
    )
    for index, action in enumerate(result["decision"]["next_required_actions"], start=1):
        lines.append(f"{index}. {action}")
    lines.extend(
        [
            "",
            "## 复现与边界",
            "",
            "从 `eval/` 目录运行：",
            "",
            "```bash",
            "../.venv/bin/python src/pace_rag_eval/hidden_set_preregistration_preflight.py \\",
            "  --out-dir reports/hidden-set-preregistration-preflight",
            "",
            "../.venv/bin/python src/pace_rag_eval/hidden_set_preregistration_preflight.py --check",
            "```",
            "",
            "本检查不替代临床或统计签署，不修改冻结方案或预检快照，"
            "不在没有 4 组独立同范围真冲突双侧来源、足够来源容量和配对试标数据时"
            "生成确认性 N 或冻结隐藏集。",
            "",
        ]
    )
    return "\n".join(lines)


def build_preflight(out_dir: Path | str = DEFAULT_OUT_DIR) -> dict[str, Any]:
    result = compute_preflight()
    inputs = {
        _rel(path): _sha256_file(path) for path in _input_files().values()
    }
    readme = render_readme(result, inputs)
    preflight_text = _canonical_json(result)
    package_hashes = {
        "README.md": {
            "sha256": hashlib.sha256(readme.encode("utf-8")).hexdigest(),
            "bytes": len(readme.encode("utf-8")),
        },
        "preflight.json": {
            "sha256": hashlib.sha256(preflight_text.encode("utf-8")).hexdigest(),
            "bytes": len(preflight_text.encode("utf-8")),
        },
    }
    provenance = {
        "schema_version": PREFLIGHT_SCHEMA_VERSION,
        "scope": result["scope"],
        "status": result["status"],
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
        "approval_state": {
            "ready_to_freeze_hidden_set_preregistration": result["readiness"][
                "ready_to_freeze_hidden_set_preregistration"
            ],
            "hidden_execution_allowed": False,
            "confirmed_N": None,
            "external_requests": 0,
            "hidden_questions_authored": 0,
            "gold_inferred": False,
        },
    }
    out_path = Path(out_dir)
    out_path.mkdir(parents=True, exist_ok=True)
    docs = {
        "README.md": readme,
        "preflight.json": preflight_text,
        "provenance.json": _canonical_json(provenance),
    }
    for name, text in docs.items():
        (out_path / name).write_text(text, encoding="utf-8")
    return {"status": result["status"], "result": result, "docs": docs}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--out-dir",
        type=Path,
        default=DEFAULT_OUT_DIR,
        help="Write the hidden-set preregistration preflight package",
    )
    parser.add_argument(
        "--check",
        action="store_true",
        help="Print the preflight JSON and exit 0 only when all readiness checks pass",
    )
    args = parser.parse_args(argv)
    if args.check:
        result = compute_preflight()
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
        return 0 if result["readiness"]["ready_to_freeze_hidden_set_preregistration"] else 1
    build_preflight(args.out_dir)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

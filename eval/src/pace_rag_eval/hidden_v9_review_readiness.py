"""Prepare v9 review-readiness packets for the remaining human/statistical blockers.

Produces:
- automated clinical/license pre-review for the 8 new N1-N4 source documents
- consolidated human review packet (N1-N4, freeze, sources, 180 questions/gold)
- statistical planning / confirmed_N packet showing unresolved signoff inputs

None of these records an independent human signature or fabricates confirmed_N.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
DATASET = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1"
CANDIDATES = R / "development-pilot-true-conflict-v2-candidates.json"
CANDIDATE_RESULT = R / "development-pilot-true-conflict-v2-candidates-clinical-review-result.json"
V9_MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v2/corpus_manifest.json"
V9_FREEZE = EVAL_DIR / "src/benchmark/data/corpus_expansion_v2/freeze_v9.json"
V9_TIME_VIEW = EVAL_DIR / "src/benchmark/data/corpus_expansion_v2/time_view_v9.json"
GOLD_FROZEN = DATASET / "hidden_v9_gold_frozen.json"
TECH_REVIEW = DATASET / "hidden_v9_technical_review.json"
AUTHORING = DATASET / "hidden_v9_authoring_submission.json"
ALLOCATION = DATASET / "hidden_v9_allocation.json"
SIZING = REPO_ROOT / "docs/2026-12-22/v7/sizing-control.json"

OUT_SOURCE = R / "hidden-v9-new-source-clinical-license-pre-review.json"
OUT_SOURCE_MD = R / "hidden-v9-new-source-clinical-license-pre-review.md"
OUT_HUMAN = R / "hidden-v9-human-review-packet.json"
OUT_HUMAN_MD = R / "hidden-v9-human-review-packet.md"
OUT_STATS = R / "hidden-v9-statistical-planning-packet.json"
OUT_STATS_MD = R / "hidden-v9-statistical-planning-packet.md"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def build() -> dict[str, Any]:
    candidates = _read(CANDIDATES)
    result = _read(CANDIDATE_RESULT)
    manifest = _read(V9_MANIFEST)
    freeze = _read(V9_FREEZE)
    time_view = _read(V9_TIME_VIEW)
    gold = _read(GOLD_FROZEN)
    tech = _read(TECH_REVIEW)
    authoring = _read(AUTHORING)
    allocation = _read(ALLOCATION)
    sizing = _read(SIZING)
    docs = {d["source_id"]: d for d in manifest["documents"]}

    source_rows = []
    for cand in candidates["candidates"]:
        cid = cand["candidate_group_id"]
        for side, role in (("a", "source_a"), ("b", "source_b")):
            meta = cand[f"source_{side}"]
            sid = meta["source_id"]
            doc = docs[sid]
            origin = meta.get("source_origin")
            if origin == "pmc_open_access":
                license_status = "PMC_OA_source_recorded_license_terms_require_human_verification"
                license_evidence = f"PMC Open Access bucket source; PMCID {meta.get('pmc_id')}; PMC OA URL recorded in candidate manifest"
            else:
                license_status = "AutomatedPubMed_local_pdf_license_requires_human_verification"
                license_evidence = "Local AutomatedPubMed PDF library; PDF SHA256 and citation recorded; no independent license clearance recorded"
            source_rows.append({
                "candidate_group_id": cid,
                "role": role,
                "source_id": sid,
                "title": meta.get("title"),
                "journal": meta.get("journal"),
                "year": meta.get("year"),
                "pmid": meta.get("pmid"),
                "doi": meta.get("doi"),
                "source_origin": origin,
                "pmc_id": meta.get("pmc_id"),
                "pdf_file": meta.get("pdf_file"),
                "pdf_sha256": meta.get("pdf_sha256"),
                "input_file": doc.get("input_file"),
                "input_sha256": doc.get("input_sha256"),
                "corpus_membership": doc.get("corpus_membership"),
                "clinical_relevance_pre_review": {
                    "group_shared_scope": cand.get("shared_scope"),
                    "group_disposition": result["dispositions"].get(cid),
                    "source_quote_page": cand[f"locator_{side}"]["page"],
                    "source_quote": cand[f"locator_{side}"]["quote"],
                    "technical_note": "Source is one side of the confirmed same-scope conflict group; clinical relevance is technically linked to the exact conflict locator.",
                },
                "license_pre_review": {
                    "status": license_status,
                    "evidence": license_evidence,
                    "license_terms_verified": False,
                    "human_signoff_recorded": False,
                },
                "automated_pre_review_status": "complete_pending_independent_human_clinical_license_review",
            })
    if len(source_rows) != 8 or len({r["source_id"] for r in source_rows}) != 8:
        raise ValueError("expected 8 unique N1-N4 source pre-review rows")
    source_pre_review = {
        "schema_version": "pace-hidden-v9-new-source-clinical-license-pre-review-v1",
        "scope": "automated_pre_review_only_no_independent_human_clinical_license_signoff",
        "status": "automated_source_pre_review_complete_8_sources_pending_independent_human_clinical_license_signoff",
        "source_count": 8,
        "independent_human_clinical_license_signoff": False,
        "license_terms_verified": False,
        "records": source_rows,
        "provenance": {
            "candidates_sha256": _sha(CANDIDATES),
            "candidate_result_sha256": _sha(CANDIDATE_RESULT),
            "v9_manifest_sha256": _sha(V9_MANIFEST),
        },
    }

    conflict_items = []
    for cand in candidates["candidates"]:
        cid = cand["candidate_group_id"]
        conflict_items.append({
            "candidate_group_id": cid,
            "sources": [cand["source_a"]["source_id"], cand["source_b"]["source_id"]],
            "shared_scope": cand.get("shared_scope"),
            "model_assisted_disposition": result["dispositions"].get(cid),
            "source_a_locator": cand["locator_a"],
            "source_b_locator": cand["locator_b"],
            "incompatible_recommendations": cand.get("incompatible_recommendations"),
            "required_human_decision": "confirm_or_reject_same_scope_true_conflict",
            "human_decision_recorded": False,
        })
    human_packet = {
        "schema_version": "pace-hidden-v9-human-review-packet-v1",
        "scope": "review_packet_only_pending_independent_human_signatures_no_hidden_execution",
        "status": "human_review_packet_ready_pending_independent_human_signatures",
        "independent_human_signoffs_recorded": False,
        "items": [
            {
                "item_id": "n1_n4_conflict_confirmation",
                "required_signoff": "independent_human_clinical_confirmation_of_4_conflict_groups",
                "status": "ready_pending_signature",
                "evidence": conflict_items,
            },
            {
                "item_id": "v9_corpus_time_view_freeze_approval",
                "required_signoff": "independent_human_freeze_approval",
                "status": "ready_pending_signature",
                "evidence": {
                    "corpus_manifest_sha256": _sha(V9_MANIFEST),
                    "time_view_sha256": _sha(V9_TIME_VIEW),
                    "freeze_sha256": _sha(V9_FREEZE),
                    "distinct_ok_documents": freeze.get("distinct_ok_documents"),
                    "time_view_unknown_year_count": freeze.get("time_view_unknown_year_count"),
                    "freeze_status": freeze.get("status"),
                },
            },
            {
                "item_id": "new_source_clinical_license_review",
                "required_signoff": "independent_human_clinical_license_review_of_8_sources",
                "status": "ready_pending_signature",
                "evidence": {
                    "pre_review_report": str(OUT_SOURCE.relative_to(REPO_ROOT)),
                    "pre_review_sha256": _sha(OUT_SOURCE) if OUT_SOURCE.is_file() else None,
                    "source_count": 8,
                },
            },
            {
                "item_id": "v9_questions_gold_review",
                "required_signoff": "independent_human_question_and_gold_quality_review",
                "status": "ready_pending_signature",
                "evidence": {
                    "authoring_submission_sha256": _sha(AUTHORING),
                    "authoring_validation_status": authoring.get("status"),
                    "frozen_gold_sha256": _sha(GOLD_FROZEN),
                    "technical_review_sha256": _sha(TECH_REVIEW),
                    "technical_review_status": tech.get("status"),
                    "family_count": 60,
                    "question_count": 180,
                },
            },
            {
                "item_id": "v9_statistical_and_confirmed_N_signoff",
                "required_signoff": "independent_human_clinical_statistical_signoff_and_confirmed_N_decision",
                "status": "ready_pending_signed_resource_limits_and_scenario_grid",
                "evidence": {
                    "statistical_planning_packet": str(OUT_STATS.relative_to(REPO_ROOT)),
                    "confirmed_N": None,
                    "signed_resource_limits": None,
                    "scenario_grid_approved": False,
                },
            },
        ],
        "signoff_template": {
            "reviewer_role": None,
            "reviewer_identity_recorded": False,
            "reviewed_at_utc": None,
            "decision": None,
            "notes": None,
        },
        "provenance": {
            "candidates_sha256": _sha(CANDIDATES),
            "v9_manifest_sha256": _sha(V9_MANIFEST),
            "v9_freeze_sha256": _sha(V9_FREEZE),
            "gold_frozen_sha256": _sha(GOLD_FROZEN),
            "technical_review_sha256": _sha(TECH_REVIEW),
        },
    }
    stats_packet = {
        "schema_version": "pace-hidden-v9-statistical-planning-packet-v1",
        "scope": "statistical_planning_readiness_only_no_signed_confirmed_N",
        "status": "statistical_planning_packet_ready_pending_signed_resource_limits_and_scenario_grid",
        "confirmed_N": None,
        "clinical_signoff": False,
        "statistical_signoff": False,
        "signed_resource_limits": None,
        "scenario_grid_approved": False,
        "current_sizing_control": {
            "scope": sizing.get("scope"),
            "confirmed_N": sizing.get("confirmed_N"),
            "interpretation_required_proposed_N_only": sizing.get("interpretation_required", {}).get("proposed_N_only"),
            "interpretation_required_worst_MC_lower_by_N": sizing.get("interpretation_required", {}).get("worst_MC_lower_by_N"),
            "numerical_only_control_proposed_N_only": sizing.get("numerical_only_control", {}).get("proposed_N_only"),
            "numerical_only_control_is_real_proposal": False,
            "test_limits": sizing.get("test_limits"),
        },
        "remaining_required_inputs": [
            "signed_resource_limits",
            "scenario_grid_approved with preregistered necessary alternatives",
            "clinical_signoff",
            "statistical_signoff",
            "confirmed_N decision under the v7/v9 interpretation rule",
        ],
        "hidden_execution_allowed": False,
        "provenance": {
            "sizing_control_sha256": _sha(SIZING),
            "v9_allocation_sha256": _sha(ALLOCATION),
            "gold_frozen_sha256": _sha(GOLD_FROZEN),
        },
    }
    return {"source_pre_review": source_pre_review, "human_packet": human_packet, "stats_packet": stats_packet}


def write_md(p: Path, title: str, obj: dict[str, Any], extra: list[str]) -> None:
    lines = [
        f"# {title}",
        "",
        f"**状态：** `{obj['status']}`",
        "",
    ] + extra
    p.write_text("\n".join(lines) + "\n", encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    for path, obj in ((OUT_SOURCE, r["source_pre_review"]), (OUT_HUMAN, r["human_packet"]), (OUT_STATS, r["stats_packet"])):
        path.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    write_md(
        OUT_SOURCE_MD, "v9 新来源（N1–N4）自动临床/许可预审", r["source_pre_review"],
        [
            f"- 来源数：{r['source_pre_review']['source_count']}；自动预审完成；独立人类临床/许可签核=false",
            "- 记录来源元数据、PDF/输入哈希、精确冲突引文/页码及许可待人工核验状态。",
            f"- 详见 `{OUT_SOURCE.name}`。",
        ],
    )
    write_md(
        OUT_HUMAN_MD, "v9 独立人类复核包", r["human_packet"],
        [
            "- 包含 N1–N4 冲突复核、v9 冻结批准、8 篇新来源临床/许可复核、180 题与技术 gold 复核、统计/confirmed_N 签核项。",
            "- 当前所有人类签名字段为空；本包不构成签核。",
            f"- 详见 `{OUT_HUMAN.name}`。",
        ],
    )
    write_md(
        OUT_STATS_MD, "v9 统计规划与 confirmed_N 复核包", r["stats_packet"],
        [
            f"- 当前 confirmed_N=null；signed_resource_limits=null；scenario_grid_approved=false。",
            "- 须先签署资源上限与必要备择情景网格，再按 v7/v9 解释规则作 confirmed_N 决策。",
            f"- 详见 `{OUT_STATS.name}`。",
        ],
    )
    print(json.dumps({
        "source_pre_review": r["source_pre_review"]["status"],
        "human_packet": r["human_packet"]["status"],
        "stats_packet": r["stats_packet"]["status"],
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

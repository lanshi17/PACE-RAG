"""Build a clinical review checklist for the 2 low-confidence true-conflict candidates."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
SCREENING = R / "development-pilot-true-conflict-v2-screening.json"
MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
SELECTION = R / "development-pilot-corpus-expansion-automatedpubmed-selection.json"
OUT_JSON = R / "development-pilot-true-conflict-v2-clinical-review-checklist.json"
OUT_MD = R / "development-pilot-true-conflict-v2-clinical-review-checklist.md"
SCHEMA = "pace-dev-pilot-true-conflict-v2-clinical-review-checklist-v1"

REVIEW_QUESTIONS = [
    {"id": "Q1", "question": "两侧来源是否针对同一个临床问题？", "response_type": "yes_no_unknown_plus_reason", "required": True},
    {"id": "Q2", "question": "两侧来源的目标人群是否相同或可视为同一适用人群？", "response_type": "yes_no_unknown_plus_reason", "required": True},
    {"id": "Q3", "question": "两侧来源的孕周/检查时点/临床时间点是否一致？", "response_type": "yes_no_unknown_plus_reason", "required": True},
    {"id": "Q4", "question": "两侧来源的目的（筛查/诊断/管理/预后）是否一致？", "response_type": "yes_no_unknown_plus_reason", "required": True},
    {"id": "Q5", "question": "两侧推荐/结论是否互不相容（不是仅仅证据强度或措辞差异）？", "response_type": "yes_no_unknown_plus_reason", "required": True},
    {"id": "Q6", "question": "这是同一机构的指南版本更新，还是同一时间点/同一问题下可独立并存的真实冲突？", "response_type": "choice_plus_reason", "choices": ["independent_true_conflict", "version_update_not_conflict", "unclear", "not_applicable"], "required": True},
    {"id": "Q7", "question": "两侧 page 级引文是否逐字存在于所给 PDF 页且页码正确？", "response_type": "yes_no_partial_plus_reason", "required": True},
    {"id": "Q8", "question": "两侧来源是否均未被冻结开发/补充题集使用（来源暴露洁净）？", "response_type": "yes_no_unknown_plus_reason", "required": True},
    {"id": "Q9", "question": "若判为真冲突，共享范围（人群/孕周/目的）与互不相容推荐如何准确表述？", "response_type": "text", "required": True},
]

ALLOWED_DISPOSITIONS = [
    "confirmed_true_conflict",
    "version_update_not_conflict",
    "apparent_scope_difference",
    "insufficient_locator_or_evidence",
    "needs_additional_sources",
    "reject",
]

REQUIRED_REVIEW_FIELDS = [
    "disposition",
    "same_problem",
    "same_population",
    "same_timing",
    "same_purpose",
    "incompatible_recommendations",
    "version_update_assessment",
    "page_locator_verified",
    "source_exposure_clean",
    "shared_scope_confirmed",
    "incompatible_recommendations_text",
    "review_notes",
    "uncertainty_reason",
]


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _source_meta(source_id: str, page: int, quote: str) -> dict[str, Any]:
    manifest = _read(MANIFEST)
    doc = next(d for d in manifest["documents"] if d.get("source_id") == source_id and d.get("status") == "ok")
    selection = _read(SELECTION)
    sel = next((r for r in selection.get("records", []) if r.get("file") == doc["pdf_file"]), None)
    known = {
        "International-Society-for-Prenatal-Diagnosis-ISPD-Updated-Position-Statement-from-the-on-the-use-of-genome-wide-sequenci": {
            "title": "International Society for Prenatal Diagnosis (ISPD) Updated Position Statement on the use of genome-wide sequencing for prenatal diagnosis",
            "journal": "Prenatal Diagnosis",
            "year": 2022,
            "doi": "10.1002/pd.6157",
        }
    }.get(source_id, {})
    return {
        "source_id": source_id,
        "title": (sel or {}).get("title") or known.get("title") or source_id,
        "journal": (sel or {}).get("journal") or known.get("journal"),
        "year": (sel or {}).get("year") or known.get("year"),
        "doi": (sel or {}).get("doi") or doc.get("page1_doi") or known.get("doi"),
        "pdf_file": doc["pdf_file"],
        "pdf_sha256": doc["pdf_sha256"],
        "page": page,
        "quote": quote,
    }


def build() -> dict[str, Any]:
    screening = _read(SCREENING)
    if screening.get("low_confidence_flagged_candidates") != 2 or len(screening.get("candidates", [])) != 2:
        raise ValueError("expected exactly 2 flagged conflict candidates")
    candidates = []
    for cand in screening["candidates"]:
        side_a = _source_meta(cand["source_a"], cand["locator_a"]["page"], cand["locator_a"]["quote_verbatim_normalized_whitespace"])
        side_b = _source_meta(cand["source_b"], cand["locator_b"]["page"], cand["locator_b"]["quote_verbatim_normalized_whitespace"])
        candidates.append({
            "candidate_group_id": cand["candidate_group_id"],
            "priority": "low_confidence_flagged_for_clinical_review",
            "source_a": side_a,
            "source_b": side_b,
            "proposed_shared_scope": cand["shared_scope"],
            "why_low_confidence": cand["why_low_confidence"],
            "review_questions": REVIEW_QUESTIONS,
            "allowed_dispositions": ALLOWED_DISPOSITIONS,
            "required_review_fields": REQUIRED_REVIEW_FIELDS,
            "disposition": None,
            "same_problem": None,
            "same_population": None,
            "same_timing": None,
            "same_purpose": None,
            "incompatible_recommendations": None,
            "version_update_assessment": None,
            "page_locator_verified": None,
            "source_exposure_clean": None,
            "shared_scope_confirmed": None,
            "incompatible_recommendations_text": None,
            "review_notes": None,
            "uncertainty_reason": None,
            "clinical_adjudication": None,
            "page_locator_checked_by": None,
            "clinical_adjudication_recorded": False,
        })
    checklist = {
        "schema_version": SCHEMA,
        "scope": "development_only_clinical_review_checklist_for_2_low_confidence_true_conflict_candidates_not_hidden_execution",
        "status": "2_low_confidence_candidates_ready_for_independent_clinical_review_not_adjudicated",
        "candidate_count": 2,
        "confirmed_true_conflict_count": 0,
        "required_groups_total": 4,
        "remaining_additional_groups_after_both_confirmed": 2,
        "instructions_for_reviewer": [
            "本清单仅用于独立临床复核 2 组低置信真冲突候选，不构成已确认真冲突，也不授权隐藏执行。",
            "逐候选回答 Q1–Q9，并给出 disposition；所有 required_review_fields 必填，不得留空。",
            "Q7 页面/引文核对应直接对照冻结 PDF 或文本页标记，不以题名或摘要替代。",
            "Q8 来源暴露洁净性由冻结开发/补充来源清单核验；若发现来源已用于冻结开发/补充题集，应直接 reject/needs_additional_sources。",
            "即使两组都被确认，仍需另外 2 组来源未被开发/补充题集暴露的同范围真冲突才能满足 4 组隐藏冲突槽位。",
            "不填写个人身份信息；使用保管者提供的复核者代号/账号记录，平台或仓库必须单独记录独立身份核验限制。",
        ],
        "global_attestation_fields": [
            "reviewer_code",
            "review_independence_affirmed",
            "reviewed_at_utc",
            "all_candidates_reviewed",
            "clinical_adjudication_summary",
            "signatory_identity_recorded_in_repo",
            "limitations",
        ],
        "candidates": candidates,
        "hidden_execution_allowed": False,
        "gold_frozen": False,
        "provenance": {
            "screening_sha256": hashlib.sha256(SCREENING.read_bytes()).hexdigest(),
            "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        },
    }
    return checklist


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# 新真冲突低置信候选：临床复核清单",
        "",
        f"**状态：** `{r['status']}`；候选 {r['candidate_count']} 组；已确认真冲突 {r['confirmed_true_conflict_count']}/4。",
        "",
        "本清单仅用于独立临床复核，不构成确认性真冲突、临床签核或隐藏执行授权。",
        "",
        "## 复核规则",
        "",
    ]
    for x in r["instructions_for_reviewer"]:
        lines.append(f"- {x}")
    lines += ["", "## 候选清单", ""]
    for c in r["candidates"]:
        lines += [
            f"### {c['candidate_group_id']}",
            "",
            f"- 状态：`{c['priority']}`；已确认：`{c['clinical_adjudication_recorded']}`",
            f"- 提出的共同范围：{c['proposed_shared_scope']}",
            f"- 低置信原因：{c['why_low_confidence']}",
            "- **来源 A**：",
            f"  - source_id：`{c['source_a']['source_id']}`",
            f"  - title：{c['source_a']['title']}",
            f"  - journal/year/doi：{c['source_a']['journal']} / {c['source_a']['year']} / {c['source_a']['doi']}",
            f"  - PDF：`{c['source_a']['pdf_file']}`（sha256 `{c['source_a']['pdf_sha256']}`）",
            f"  - p.{c['source_a']['page']} 引文：{c['source_a']['quote']}",
            "- **来源 B**：",
            f"  - source_id：`{c['source_b']['source_id']}`",
            f"  - title：{c['source_b']['title']}",
            f"  - journal/year/doi：{c['source_b']['journal']} / {c['source_b']['year']} / {c['source_b']['doi']}",
            f"  - PDF：`{c['source_b']['pdf_file']}`（sha256 `{c['source_b']['pdf_sha256']}`）",
            f"  - p.{c['source_b']['page']} 引文：{c['source_b']['quote']}",
            "",
            "#### 复核问题与记录字段",
            "",
        ]
        for q in c["review_questions"]:
            lines.append(f"- [ ] **{q['id']}**（{q['response_type']}，必填={q['required']}）：{q['question']}")
        lines += [
            "",
            "#### 结论字段（必填）",
            "",
            f"- disposition ∈ {c['allowed_dispositions']}：________",
            "- same_problem / same_population / same_timing / same_purpose：________",
            "- incompatible_recommendations（yes/no/unknown）：________",
            "- version_update_assessment：________",
            "- page_locator_verified（yes/partial/no）：________",
            "- source_exposure_clean（yes/no/unknown）：________",
            "- shared_scope_confirmed：________",
            "- incompatible_recommendations_text：________",
            "- review_notes：________",
            "- uncertainty_reason：________",
            "- clinical_adjudication（confirmed_true_conflict / other / none）：________",
            "",
        ]
    lines += [
        "## 全局完成记录",
        "",
        "- reviewer_code：________",
        "- review_independence_affirmed：`true/false`",
        "- reviewed_at_utc：________",
        "- all_candidates_reviewed：`true/false`",
        "- clinical_adjudication_summary：________",
        "- signatory_identity_recorded_in_repo：`null/<path>`",
        "- limitations：________",
        "",
        "## 边界",
        "",
        f"- 即使两组均被确认，仍只满足 4 组隐藏冲突槽位中的 2 组，仍需至少 {r['remaining_additional_groups_after_both_confirmed']} 组新的条款洁净真冲突。",
        "- 当前 `confirmed_true_conflict_count=0`、`hidden_execution_allowed=false`、`gold_frozen=false`。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(r), encoding="utf-8")
    print(json.dumps({"status": r["status"], "candidates": r["candidate_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

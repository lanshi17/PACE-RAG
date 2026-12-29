"""Build the clinical review checklist for the 4 new source-exposure-clean candidates."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from pace_rag_eval.development_pilot_true_conflict_v2_clinical_review_checklist import (
    ALLOWED_DISPOSITIONS,
    REQUIRED_REVIEW_FIELDS,
    REVIEW_QUESTIONS,
)

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
CANDIDATES = R / "development-pilot-true-conflict-v2-candidates.json"
OUT_JSON = R / "development-pilot-true-conflict-v2-candidates-clinical-review-checklist.json"
OUT_MD = R / "development-pilot-true-conflict-v2-candidates-clinical-review-checklist.md"
SCHEMA = "pace-dev-pilot-true-conflict-v2-candidates-clinical-review-checklist-v1"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def build() -> dict[str, Any]:
    source = _read(CANDIDATES)
    if source.get("candidate_count") != 4 or len(source.get("candidates", [])) != 4:
        raise ValueError("expected 4 new conflict candidates")
    candidates = []
    for cand in source["candidates"]:
        candidates.append({
            "candidate_group_id": cand["candidate_group_id"],
            "priority": "new_exposure_clean_candidate_pending_independent_review",
            "source_a": {**cand["source_a"], "page": cand["locator_a"]["page"], "quote": cand["locator_a"]["quote"]},
            "source_b": {**cand["source_b"], "page": cand["locator_b"]["page"], "quote": cand["locator_b"]["quote"]},
            "proposed_shared_scope": cand["shared_scope"],
            "candidate_conflict_rationale": cand["why_true_conflict"],
            "possible_counterargument": cand["possible_counterargument"],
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
    return {
        "schema_version": SCHEMA,
        "scope": "development_only_clinical_review_checklist_for_4_new_exposure_clean_true_conflict_candidates",
        "status": "4_new_candidates_ready_for_independent_clinical_review_not_adjudicated",
        "candidate_count": 4,
        "confirmed_true_conflict_count": 0,
        "required_groups_total": 4,
        "remaining_additional_groups_after_all_confirmed": 0,
        "instructions_for_reviewer": [
            "本清单用于独立复核 4 组新的来源暴露洁净真冲突候选；不构成已确认真冲突，不授权隐藏执行。",
            "逐候选回答 Q1–Q9，并给出 disposition；所有 required_review_fields 必填，不得留空。",
            "Q7 页面/引文核对应直接对照冻结 PDF 或文本页标记。",
            "Q8 来源暴露洁净性由冻结开发/补充来源清单核验；本轮 8 篇来源均未用于冻结开发/补充题集。",
            "这 8 篇来源目前不在冻结 v8 语料中；即使全部判定为真冲突，仍须新语料/时间视图冻结与隐藏预注册后才能用于隐藏槽位。",
            "不填写个人身份信息；独立人类确认与模型辅助复核的限制须单独记录。",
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
        "provenance": {"candidates_sha256": hashlib.sha256(CANDIDATES.read_bytes()).hexdigest()},
    }


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# 4 组新真冲突候选：临床复核清单",
        "",
        f"**状态：** `{r['status']}`；候选 {r['candidate_count']}；确认 {r['confirmed_true_conflict_count']}/4。",
        "",
        "本清单仅用于独立复核，不构成确认真冲突、临床签核或隐藏执行授权。",
        "",
        "## 复核规则",
        "",
    ]
    lines += [f"- {x}" for x in r["instructions_for_reviewer"]]
    for c in r["candidates"]:
        lines += [
            "",
            f"### {c['candidate_group_id']}",
            "",
            f"- 提出的共同范围：{c['proposed_shared_scope']}",
            f"- 冲突理由：{c['candidate_conflict_rationale']}",
            f"- 潜在反驳：{c['possible_counterargument']}",
            f"- **来源 A** `{c['source_a']['source_id']}`（{c['source_a'].get('journal')} {c['source_a'].get('year')}，p.{c['source_a']['page']}）：{c['source_a']['quote']}",
            f"  - PDF：`{c['source_a'].get('staged_pdf_path')}`；sha256 `{c['source_a']['pdf_sha256']}`",
            f"- **来源 B** `{c['source_b']['source_id']}`（{c['source_b'].get('journal')} {c['source_b'].get('year')}，p.{c['source_b']['page']}）：{c['source_b']['quote']}",
            f"  - PDF：`{c['source_b'].get('staged_pdf_path')}`；sha256 `{c['source_b']['pdf_sha256']}`",
            "",
            "#### 问题",
        ]
        for q in c["review_questions"]:
            lines.append(f"- [ ] **{q['id']}**（{q['response_type']}）：{q['question']}")
        lines += ["", f"#### 结论字段（必填；disposition ∈ `{c['allowed_dispositions']}`）", ""]
        lines += [f"- {f}：________" for f in c["required_review_fields"]]
    lines += ["", "## 全局完成记录", ""]
    lines += [f"- {f}：________" for f in r["global_attestation_fields"]]
    lines += ["", f"- `hidden_execution_allowed={str(r['hidden_execution_allowed']).lower()}`；`gold_frozen=false`。", ""]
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

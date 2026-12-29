"""Screen exposure-clean corpus documents for new true-conflict candidates.

Reads the frozen v8 corpus, computes the development/supplementary source
exposure set, inventories exposure-clean documents, and records the two
low-confidence candidate pairs flagged for clinical review.  It does not
confirm any group as clinical adjudication and does not authorize hidden use.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
R2 = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1"
MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
INPUT_DIR = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/input"
SUPP_GOLD = R2 / "dev_pilot_supplementary_gold_v1.json"
CLEARED_GOLD = R / "development-pilot-cleared-gold-draft-v1.json"
RESOURCED_GOLD = R / "development-pilot-supplementary-gold-draft-v1.json"
MISSING_DRAFTS = R / "development-pilot-supplementary-missing-source-drafts-v1.json"
DEV_FAMILIES = R2 / "dev_families.json"
EVIDENCE = R2 / "evidence_candidates.json"
OUT_JSON = R / "development-pilot-true-conflict-v2-screening.json"
OUT_MD = R / "development-pilot-true-conflict-v2-screening.md"
SCHEMA = "pace-dev-pilot-true-conflict-v2-screening-v1"

FLAGGED = [
    {
        "candidate_group_id": "C1",
        "source_a": "International-Society-for-Prenatal-Diagnosis-ISPD-Updated-Position-Statement-from-the-on-the-use-of-genome-wide-sequenci",
        "source_b": "2026_actaobstetgynecolscand_yao_42389965",
        "shared_scope": "prenatal exome sequencing indications for fetal central-nervous-system anomalies",
        "quote_a": "To date, the available data is insufficient to recommend which categories of abnormalities warrant sequencing.",
        "quote_b": "In cases where three or more CNS abnormalities are present, or where CNS malformations coexist with abnormalities in other systems, ES should be considered the preferred option.",
        "why_low_confidence": "The ISPD statement speaks to evidence sufficiency across categories while the 2026 cohort recommends a specific threshold; this may be evidence evolution or a scope/certainty difference rather than a directly incompatible action.",
    },
    {
        "candidate_group_id": "C2",
        "source_a": "International-Society-for-Prenatal-Diagnosis-ISPD-Updated-Position-Statement-from-the-on-the-use-of-genome-wide-sequenci",
        "source_b": "2023_genesbasel_tse_37372383",
        "shared_scope": "prenatal exome sequencing in fetuses with suspected skeletal dysplasia and prior karyotype/CMA status",
        "quote_a": "CMA should be run before or in parallel with pES in this scenario.",
        "quote_b": "Prenatal exome sequencing should be considered for cases with suspected fetal skeletal dysplasias with or without a negative karyotype or CMA results.",
        "why_low_confidence": "Tse allows ES with or without prior CMA, while ISPD requires CMA before or in parallel; these can be reconciled if CMA is run in parallel, so the pair is not a clear mutually exclusive conflict.",
    },
]


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _norm_quote(text: str) -> str:
    return re.sub(r"\s+", " ", text).strip()


def exposure_sources() -> set[str]:
    source_to_families: dict[str, set[str]] = {}
    supp = _read(SUPP_GOLD)
    for q in supp.get("questions", []):
        for s in q.get("source_evidence_ids", []):
            source_to_families.setdefault(s, set()).add(q["family_id"])
    for p in (CLEARED_GOLD, RESOURCED_GOLD):
        if p.is_file():
            d = _read(p)
            fams = d.get("families")
            if isinstance(fams, list):
                for f in fams:
                    for s in f.get("source_evidence_ids", []):
                        source_to_families.setdefault(s, set()).add(f["family_id"])
    if MISSING_DRAFTS.is_file():
        for f in _read(MISSING_DRAFTS).get("family_drafts", []):
            if f.get("available_source_id"):
                source_to_families.setdefault(f["available_source_id"], set()).add(f["family_id"])
    ev = {r["evidence_id"]: r for r in _read(EVIDENCE)["records"]}
    for f in _read(DEV_FAMILIES)["records"]:
        if not f.get("variants"):
            continue
        for eid in f.get("candidate_evidence_ids", []):
            s = ev.get(eid, {}).get("source_id")
            if s:
                source_to_families.setdefault(s, set()).add("DEV:" + f["scenario_family_id"])
    # remove exposed docs whose source id is not in the v8 ok manifest
    manifest = _read(MANIFEST)
    ok_ids = {d["source_id"] for d in manifest["documents"] if d.get("status") == "ok"}
    return {s for s in source_to_families if s in ok_ids}


def _locate(source_id: str, quote: str) -> dict[str, Any]:
    manifest = _read(MANIFEST)
    doc = next(d for d in manifest["documents"] if d.get("source_id") == source_id and d.get("status") == "ok")
    text_path = INPUT_DIR / Path(doc["input_file"]).name
    text = _norm_quote(text_path.read_text(encoding="utf-8", errors="ignore"))
    # Normalize ligature-free copy for common PDF ligatures before matching.
    def flex(s: str) -> str:
        return re.sub(r"\s+", " ", s).replace("ﬁ", "fi").replace("ﬂ", "fl")
    ntext = flex(text)
    nquote = flex(_norm_quote(quote))
    start = ntext.lower().find(nquote.lower())
    if start < 0:
        raise ValueError(f"quote not found in {source_id}: {quote[:80]}")
    raw = text_path.read_text(encoding="utf-8", errors="ignore")
    norm_raw = re.sub(r"\s+", " ", raw)
    raw_start = norm_raw.lower().find(nquote.lower())
    pages = re.findall(r"## Page (\d+)", raw[:raw_start]) if raw_start >= 0 else []
    return {
        "source_id": source_id,
        "page": int(pages[-1]) if pages else None,
        "quote_verbatim_normalized_whitespace": nquote,
        "pdf_file": doc["pdf_file"],
        "pdf_sha256": doc["pdf_sha256"],
    }


def build() -> dict[str, Any]:
    manifest = _read(MANIFEST)
    ok_docs = [d for d in manifest["documents"] if d.get("status") == "ok"]
    exposed = exposure_sources()
    clean_docs = sorted(d["source_id"] for d in ok_docs if d["source_id"] not in exposed)
    candidates = []
    for cand in FLAGGED:
        if cand["source_a"] not in clean_docs or cand["source_b"] not in clean_docs:
            raise ValueError("flagged candidate uses an exposed or missing source")
        loc_a = _locate(cand["source_a"], cand["quote_a"])
        loc_b = _locate(cand["source_b"], cand["quote_b"])
        candidates.append({
            **cand,
            "locator_a": loc_a,
            "locator_b": loc_b,
            "status": "low_confidence_flagged_for_independent_clinical_review_not_confirmed",
            "clinical_adjudication_recorded": False,
        })
    result = {
        "schema_version": SCHEMA,
        "scope": "development_only_exposure_clean_true_conflict_candidate_screening_no_hidden_execution",
        "status": "screened_clean_corpus_0_high_confidence_confirmed_2_low_confidence_flagged_pending_clinical_review",
        "corpus_ok_documents": len(ok_docs),
        "exposure_clean_documents": len(clean_docs),
        "exposure_clean_source_ids": clean_docs,
        "high_confidence_confirmed_groups": 0,
        "low_confidence_flagged_candidates": len(candidates),
        "required_groups": 4,
        "remaining_groups_needed_after_flagged_review": 4,
        "candidates": candidates,
        "method": "Exposure-set computation over frozen dev/supplementary sources, deterministic recommendation-sentence extraction from all exposure-clean corpus texts, and manual/model-assisted reading; no candidate is counted as clinically adjudicated.",
        "decision": "current frozen v8 corpus does not yield 4 exposure-clean, same-scope, clinically adjudicable true-conflict groups automatically; acquire/author new independent bilateral conflict sources and record independent clinical adjudication",
        "hidden_execution_allowed": False,
        "provenance": {"manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest()},
    }
    return result


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# 新真冲突组暴露洁净候选筛查",
        "",
        f"**状态：** `{r['status']}`；高置信确认 {r['high_confidence_confirmed_groups']}/4，低置信待临床复核 {r['low_confidence_flagged_candidates']} 组。",
        "",
        f"- v8 可用文档 {r['corpus_ok_documents']}；未被开发/补充来源暴露的文档 {r['exposure_clean_documents']}。",
        "- 当前冻结语料没有自动产出 4 组可临床裁决的同范围高置信冲突；仍需新增独立双侧来源并完成独立临床裁决。",
        "",
        "## 待临床复核候选（低置信，不计入 4 组）",
        "",
    ]
    for c in r["candidates"]:
        lines += [
            f"### {c['candidate_group_id']}：`{c['source_a']}` vs `{c['source_b']}`",
            "",
            f"- 共同范围：{c['shared_scope']}",
            f"- A（p.{c['locator_a']['page']}）：{c['locator_a']['quote_verbatim_normalized_whitespace']}",
            f"- B（p.{c['locator_b']['page']}）：{c['locator_b']['quote_verbatim_normalized_whitespace']}",
            f"- 低置信原因：{c['why_low_confidence']}",
            f"- 状态：`{c['status']}`",
            "",
        ]
    lines += [
        "## 结论",
        "",
        f"- {r['decision']}。",
        "- 临床复核清单：`eval/reports/development-pilot-true-conflict-v2-clinical-review-checklist.md`。",
        "- 复核结果：`eval/reports/development-pilot-true-conflict-v2-clinical-review-result.md`（C1/C2 均 reject、0 确认；模型辅助证据复核，非独立人类签核）。",
        "- 4 组新来源暴露洁净候选与复核：`eval/reports/development-pilot-true-conflict-v2-candidates-clinical-review-result.md`（N1–N4 独立模型辅助复核确认 4/4；8 篇来源均在冻结 v8 语料外，需新语料/时间视图冻结与独立人类临床确认）。",
        "- `hidden_execution_allowed=false`。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(r), encoding="utf-8")
    print(json.dumps({"status": r["status"], "clean_docs": r["exposure_clean_documents"], "flagged": r["low_confidence_flagged_candidates"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

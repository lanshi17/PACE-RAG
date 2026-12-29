"""Deterministic per-PDF metadata, license-signal and relevance pre-review for v8.

This is an automated documentary pre-review for the 48 newly added PDFs.  It
verifies file/text bindings and extracts license/relevance signals, but it does
not represent an independent clinical or legal/license signoff.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from collections import Counter
from pathlib import Path
from typing import Any

from pace_rag_eval.hidden_candidate_frame_exposure_lock_v8 import build_exposure

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
SELECTION = R / "development-pilot-corpus-expansion-automatedpubmed-selection.json"
MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
INPUT_DIR = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/input"
OUT_JSON = R / "development-pilot-corpus-expansion-v8-pdf-review.json"
OUT_MD = R / "development-pilot-corpus-expansion-v8-pdf-review.md"
SCHEMA = "pace-dev-pilot-corpus-expansion-v8-pdf-review-v1"

CREATIVE_COMMONS = re.compile(r"(?i)(creativecommons\.org|creative\s+commons|cc[\s-]?by(?:[\s-]?(?:nc|nd|sa))*)")
OPEN_ACCESS = re.compile(r"(?i)(open\s+access|open-access)")
COPYRIGHT = re.compile(r"(?i)(©|\(c\)\s*\d{4}|copyright\s*©?|all\s+rights\s+reserved|published\s+by|licensee|licen[cs]e[ds]?\s+by)")
CLINICAL_TOPIC = re.compile(r"(?i)(prenatal|antenatal|fetal|foetal|obstetric|pregnan|first[\s-]?trimester|second[\s-]?trimester|third[\s-]?trimester)")
ULTRASOUND_TOPIC = re.compile(r"(?i)(ultrasound|ultrasonograph|sonograph|doppler|nuchal\s+translucency|nuchal|biometry|screening|magnetic\s+resonance|\bmri\b|anomal)")
GUIDELINE_HINT = re.compile(r"(?i)(guideline|practice\s+guidelines|recommendation|position\s+statement|consensus|consult\s+series|society\s+for)")


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _page_for_offset(text: str, offset: int) -> int | None:
    pages = list(re.finditer(r"## Page (\d+)", text[: offset + 1]))
    return int(pages[-1].group(1)) if pages else None


def _snippet(text: str, start: int, end: int, width: int = 220) -> str:
    return re.sub(r"\s+", " ", text[max(0, start - 60) : min(len(text), end + width)].strip())


def _license_signal(text: str) -> dict[str, Any]:
    m_cc = CREATIVE_COMMONS.search(text)
    if m_cc:
        snippet = _snippet(text, m_cc.start(), m_cc.end(), 260)
        subtype = "cc_by" if re.search(r"(?i)creative commons attribution|cc[\s-]?by", snippet) else "creative_commons"
        if re.search(r"(?i)noncommercial|nc|no-?deriv|nd|share-?alike|sa", snippet):
            subtype = "creative_commons_variant"
        return {"category": "creative_commons", "subtype": subtype, "page": _page_for_offset(text, m_cc.start()), "evidence": snippet}
    m_oa = OPEN_ACCESS.search(text)
    if m_oa:
        return {"category": "open_access", "subtype": "open_access_unspecified", "page": _page_for_offset(text, m_oa.start()), "evidence": _snippet(text, m_oa.start(), m_oa.end(), 240)}
    m_cp = COPYRIGHT.search(text)
    if m_cp:
        return {"category": "publisher_copyright", "subtype": "copyright_reserved_or_publisher_notice", "page": _page_for_offset(text, m_cp.start()), "evidence": _snippet(text, m_cp.start(), m_cp.end(), 240)}
    return {"category": "no_explicit_signal", "subtype": "unknown", "page": None, "evidence": ""}


def _relevance_signal(title: str, text: str) -> dict[str, Any]:
    head = title + "\n" + text[:8000]
    clinical = bool(CLINICAL_TOPIC.search(head))
    ultrasound = bool(ULTRASOUND_TOPIC.search(head))
    guideline = bool(GUIDELINE_HINT.search(head))
    return {
        "prenatal_obstetric_terms": clinical,
        "ultrasound_imaging_terms": ultrasound,
        "guideline_or_recommendation_terms": guideline,
        "screen_status": "prenatal_ultrasound_signal_present" if clinical and ultrasound else "needs_human_clinical_check",
    }


def build() -> dict[str, Any]:
    selection = _read(SELECTION)
    manifest = _read(MANIFEST)
    manifest_by_file = {d["pdf_file"]: d for d in manifest["documents"]}
    input_by_name = {p.name: p for p in INPUT_DIR.glob("*.txt")}
    exposure = build_exposure()
    exposed_sources = set(exposure["exposed_source_ids"])
    records = []
    license_counts: Counter[str] = Counter()
    relevance_counts: Counter[str] = Counter()
    checksum_ok = 0
    text_present = 0
    for rec in selection.get("records", []):
        pdf_file = rec["file"]
        doc = manifest_by_file.get(pdf_file)
        if doc is None:
            raise ValueError(f"selection file not in revalidated v8 manifest: {pdf_file}")
        source_id = doc["source_id"]
        text_path = input_by_name.get(Path(doc.get("input_file", "")).name) if doc.get("input_file") else None
        text = text_path.read_text(encoding="utf-8", errors="ignore") if text_path and text_path.is_file() else ""
        has_header = f"SOURCE_ID: {source_id}" in text and f"PDF_SHA256: {doc['pdf_sha256']}" in text
        same_sha = rec.get("sha256") == doc.get("pdf_sha256")
        if same_sha:
            checksum_ok += 1
        if text and has_header:
            text_present += 1
        title = str(rec.get("title") or "")
        lic = _license_signal(text)
        rel = _relevance_signal(title, text)
        license_counts[lic["category"]] += 1
        relevance_counts[rel["screen_status"]] += 1
        records.append({
            "source_id": source_id,
            "pmid": rec.get("pmid"),
            "doi": rec.get("doi"),
            "title": title,
            "journal": rec.get("journal"),
            "year": rec.get("year"),
            "pdf_file": pdf_file,
            "pdf_sha256": doc.get("pdf_sha256"),
            "selection_sha256_matches_manifest": same_sha,
            "text_file_bound": has_header,
            "text_characters": len(text),
            "license_signal": lic,
            "clinical_relevance_signal": rel,
            "exposure_status": "used_by_development_or_supplementary_family" if source_id in exposed_sources else "not_used_by_development_or_supplementary_family",
            "automated_review_status": "automated_review_complete_pending_independent_clinical_license_signoff",
        })
    total = len(records)
    if total != 48:
        raise ValueError(f"expected 48 newly added PDFs, got {total}")
    checks = {
        "selection_count_48": total == 48,
        "all_selection_sha256_match_manifest": checksum_ok == total,
        "all_text_files_bound_to_source_and_sha": text_present == total,
        "all_records_have_license_or_explicit_no_signal": all(r["license_signal"]["category"] for r in records),
        "all_records_have_clinical_relevance_screen": all(r["clinical_relevance_signal"]["screen_status"] for r in records),
    }
    report = {
        "schema_version": SCHEMA,
        "scope": "automated_documentary_pre_review_of_48_new_v8_pdfs_not_independent_signoff",
        "status": "48_new_pdfs_automated_review_complete_pending_independent_clinical_license_signoff" if all(checks.values()) else "automated_pdf_review_incomplete",
        "checks": checks,
        "record_count": total,
        "license_signal_counts": dict(sorted(license_counts.items())),
        "clinical_relevance_screen_counts": dict(sorted(relevance_counts.items())),
        "sources_used_by_development_or_supplementary": sorted(r["source_id"] for r in records if r["exposure_status"].startswith("used")),
        "records": records,
        "independent_clinical_license_signoff": False,
        "independent_clinical_license_signoff_required": True,
        "hidden_execution_allowed": False,
        "limitations": [
            "License signals are deterministic text extraction from staged PDF text, not legal review; publisher/open-access statements require human confirmation.",
            "Clinical relevance screening is keyword-based metadata triage, not independent clinical judgment.",
            "This pre-review does not satisfy v8 clinical/license signoff and adds no hidden questions or gold.",
        ],
        "provenance": {
            "selection_sha256": hashlib.sha256(SELECTION.read_bytes()).hexdigest(),
            "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        },
    }
    return report


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# v8 新增 48 篇 PDF 自动文档预审：许可信号与临床相关性筛查",
        "",
        f"**状态：** `{r['status']}`；`independent_clinical_license_signoff=false`。",
        "",
        "## 自动检查",
        "",
    ]
    for k, v in r["checks"].items():
        lines.append(f"- `{k}`: `{v}`")
    lines += [
        "",
        "## 计数",
        "",
        f"- 许可信号：`{r['license_signal_counts']}`",
        f"- 临床相关性筛查：`{r['clinical_relevance_screen_counts']}`",
        f"- 已被开发/补充题集使用的新增来源：{len(r['sources_used_by_development_or_supplementary'])}",
        "",
        "## 逐篇记录（前 10 条示例，完整见 JSON）",
        "",
        "| source_id | year | license_signal | relevance_screen | exposure |",
        "|---|---:|---|---|---|",
    ]
    for rec in r["records"][:10]:
        lines.append(
            f"| `{rec['source_id']}` | {rec['year']} | {rec['license_signal']['category']} | "
            f"{rec['clinical_relevance_signal']['screen_status']} | {rec['exposure_status']} |"
        )
    lines += ["", "## 限制", ""]
    lines += [f"- {x}" for x in r["limitations"]]
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    report = build()
    OUT_JSON.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "records": report["record_count"], "license": report["license_signal_counts"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

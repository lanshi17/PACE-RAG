"""Stage and data-freeze the v9 corpus/time view for the 4 new conflict groups (N1-N4).

Builds a new append-only corpus (82 ok documents: v8 frozen 74 + 8 new
source-exposure-clean conflict sources), resolves publication years in a v9
time view, verifies all PDF/text hashes, and records a data-level freeze.
This does not record human freeze approval, clinical/statistical signoff,
gold freeze, or hidden execution authorization.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
V8_DIR = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1"
V8_MANIFEST = V8_DIR / "corpus_manifest.json"
V8_TIME_VIEW = V8_DIR / "time_view_v1.json"
V8_FREEZE = V8_DIR / "freeze_v8.json"
V9_DIR = EVAL_DIR / "src/benchmark/data/corpus_expansion_v2"
V9_INPUT = V9_DIR / "input"
V9_PDF = V9_DIR / "pdf"
V9_MANIFEST = V9_DIR / "corpus_manifest.json"
V9_TIME_VIEW = V9_DIR / "time_view_v9.json"
V9_FREEZE = V9_DIR / "freeze_v9.json"
CANDIDATES = R / "development-pilot-true-conflict-v2-candidates.json"
CANDIDATE_RESULT = R / "development-pilot-true-conflict-v2-candidates-clinical-review-result.json"
OUT_MD = R / "development-pilot-corpus-expansion-v9-time-view-freeze.md"
SCHEMA_MANIFEST = "pace-corpus-expansion-manifest-v9"
SCHEMA_TIME_VIEW = "pace-corpus-expansion-time-view-v9"
SCHEMA_FREEZE = "pace-corpus-time-view-freeze-v9"

# Publication year follows first-issue year (consistent with v5/v8); online/specific dates are recorded separately.
NEW_TIME_META = {
    "2021_journalofkoreanmedicalscience_lee_33496086": {
        "publication_year": 2021,
        "specific_date": "J Korean Med Sci 2021;36(4):e27",
        "online_date": None,
        "origin": "PubMed_and_PMC_OA",
    },
    "2025_pregnancyhoboken_society_42597105": {
        "publication_year": 2025,
        "specific_date": "Pregnancy (Hoboken) 2025;1(6):e70139; published online 2025-11-18",
        "online_date": "2025-11-18",
        "origin": "PubMed_and_PMC_OA",
    },
    "2020_genetmed_monaghan_31911674": {
        "publication_year": 2020,
        "specific_date": "Genet Med 2020;22(4):675-680",
        "online_date": None,
        "origin": "AutomatedPubMed_index_Year",
    },
    "2022_journalofmedicalgenetics_lazier_34544840": {
        "publication_year": 2022,
        "specific_date": "J Med Genet 2022;59:931-937; published online 2021-09-20",
        "online_date": "2021-09-20",
        "origin": "AutomatedPubMed_index_Year",
    },
    "2016_obstetgynecol_committee_27875474": {
        "publication_year": 2016,
        "specific_date": "Obstet Gynecol 2016;128(6):e262-e268",
        "online_date": None,
        "origin": "AutomatedPubMed_index_Year",
    },
    "2026_prenatdiagn_vogel_40122702": {
        "publication_year": 2026,
        "specific_date": "Prenat Diagn 2026;46:669-686",
        "online_date": None,
        "origin": "AutomatedPubMed_index_Year",
    },
    "2024_geburtshilfefrauenheilkd_von_39359543": {
        "publication_year": 2024,
        "specific_date": "Geburtshilfe Frauenheilkd 2024;84:943-960",
        "online_date": None,
        "origin": "AutomatedPubMed_index_Year",
    },
    "2026_prenatdiagn_eshg_42744616": {
        "publication_year": 2026,
        "specific_date": "Prenat Diagn 2026;46:1683; published online 2026-09-15",
        "online_date": "2026-09-15",
        "origin": "PubMed_and_PMC_OA",
    },
}


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _pretty(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n"


def _page_count(text: str) -> int:
    pages = [int(x) for x in re.findall(r"## Page (\d+)", text)]
    return max(pages) if pages else 1


def _text_characters(text: str) -> int:
    parts = text.split("\n\n", 1)
    body = parts[1] if len(parts) == 2 else text
    return len(body.rstrip("\n"))


def build() -> dict[str, Any]:
    v8m = _read(V8_MANIFEST)
    v8t = _read(V8_TIME_VIEW)
    v8f = _read(V8_FREEZE)
    candidates = _read(CANDIDATES)
    review = _read(CANDIDATE_RESULT)
    if review.get("confirmed_true_conflict_count") != 4 or set(review.get("dispositions", {}).values()) != {"confirmed_true_conflict"}:
        raise ValueError("N1-N4 candidate review is not 4 confirmed (model-assisted)")
    if len(candidates.get("candidates", [])) != 4 or candidates.get("distinct_source_count") != 8 or not candidates.get("all_sources_exposure_clean"):
        raise ValueError("expected 4 exposure-clean candidates with 8 distinct sources")

    V9_INPUT.mkdir(parents=True, exist_ok=True)
    V9_PDF.mkdir(parents=True, exist_ok=True)

    v8_ok = [d for d in v8m["documents"] if d.get("status") == "ok"]
    if len(v8_ok) != 74:
        raise ValueError(f"expected 74 ok v8 docs, got {len(v8_ok)}")
    v8_input_dir = V8_DIR / "input"
    v8_pdf_dir = Path(v8m["raw_dir"])

    docs: list[dict[str, Any]] = []
    used_source_ids: set[str] = set()
    used_pdf_shas: set[str] = set()
    for d in sorted(v8_ok, key=lambda x: x["source_id"]):
        sid = d["source_id"]
        src_input = v8_input_dir / Path(d["input_file"]).name
        if not src_input.is_file():
            raise FileNotFoundError(f"v8 input missing: {src_input}")
        src_pdf = v8_pdf_dir / d["pdf_file"]
        if not src_pdf.is_file():
            raise FileNotFoundError(f"v8 pdf missing: {src_pdf}")
        if _sha(src_pdf) != d["pdf_sha256"]:
            raise ValueError(f"v8 pdf hash drift: {sid}")
        dst_input = V9_INPUT / src_input.name
        shutil.copy2(src_input, dst_input)
        if _sha(dst_input) != _sha(src_input):
            raise ValueError(f"copied input hash mismatch: {sid}")
        link = V9_PDF / d["pdf_file"]
        if link.is_symlink() or link.exists():
            if link.is_symlink() and link.resolve() == src_pdf.resolve():
                pass
            else:
                raise ValueError(f"v9 pdf staging collision: {link}")
        if not link.exists():
            link.symlink_to(src_pdf.resolve())
        text = dst_input.read_text(encoding="utf-8", errors="ignore")
        docs.append({
            "source_id": sid,
            "pdf_file": d["pdf_file"],
            "pdf_sha256": d["pdf_sha256"],
            "input_file": f"input/{dst_input.name}",
            "input_sha256": _sha(dst_input),
            "page_count": _page_count(text),
            "text_characters": _text_characters(text),
            "status": "ok",
            "page1_doi": d.get("page1_doi"),
            "warnings": d.get("warnings", []),
            "corpus_membership": "v8_frozen_baseline",
        })
        used_source_ids.add(sid)
        used_pdf_shas.add(d["pdf_sha256"])

    new_by_source: dict[str, dict[str, Any]] = {}
    for cand in candidates["candidates"]:
        cid = cand["candidate_group_id"]
        if cid not in {"N1", "N2", "N3", "N4"}:
            raise ValueError(f"unexpected candidate id: {cid}")
        if review["dispositions"].get(cid) != "confirmed_true_conflict":
            raise ValueError(f"candidate {cid} not confirmed in review")
        for side in ("source_a", "source_b"):
            meta = cand[side]
            sid = meta["source_id"]
            if sid in used_source_ids:
                raise ValueError(f"duplicate source in v9 corpus: {sid}")
            src_input = REPO_ROOT / meta["staged_text_path"]
            src_pdf = REPO_ROOT / meta["staged_pdf_path"]
            if not src_input.is_file() or not src_pdf.is_file():
                raise FileNotFoundError(f"new source missing staged files: {sid}")
            if _sha(src_pdf) != meta["pdf_sha256"]:
                raise ValueError(f"new source pdf hash mismatch: {sid}")
            text = src_input.read_text(encoding="utf-8", errors="ignore")
            dst_input = V9_INPUT / src_input.name
            shutil.copy2(src_input, dst_input)
            if _sha(dst_input) != _sha(src_input):
                raise ValueError(f"new copied input hash mismatch: {sid}")
            link = V9_PDF / meta["pdf_file"]
            if link.is_symlink() or link.exists():
                if link.is_symlink() and link.resolve() == src_pdf.resolve():
                    pass
                else:
                    raise ValueError(f"new v9 pdf staging collision: {link}")
            if not link.exists():
                link.symlink_to(src_pdf.resolve())
            if meta["pdf_sha256"] in used_pdf_shas:
                raise ValueError(f"duplicate pdf sha in v9 corpus: {sid}")
            tm = NEW_TIME_META.get(sid)
            if tm is None or tm["publication_year"] is None:
                raise ValueError(f"missing resolved year for new source: {sid}")
            docs.append({
                "source_id": sid,
                "pdf_file": meta["pdf_file"],
                "pdf_sha256": meta["pdf_sha256"],
                "input_file": f"input/{dst_input.name}",
                "input_sha256": _sha(dst_input),
                "page_count": _page_count(text),
                "text_characters": _text_characters(text),
                "status": "ok",
                "page1_doi": meta.get("doi"),
                "warnings": [],
                "corpus_membership": "v9_new_conflict_source",
                "candidate_group_id": cid,
                "source_origin": meta.get("source_origin"),
                "pmid": meta.get("pmid"),
                "pmc_id": meta.get("pmc_id"),
                "title": meta.get("title"),
                "journal": meta.get("journal"),
            })
            used_source_ids.add(sid)
            used_pdf_shas.add(meta["pdf_sha256"])
            new_by_source[sid] = {
                "publication_year": int(tm["publication_year"]),
                "specific_date": tm["specific_date"],
                "online_date": tm.get("online_date"),
                "origin": tm["origin"],
                "pdf_file": meta["pdf_file"],
                "page1_doi": meta.get("doi"),
            }

    if len(docs) != 82 or len(used_source_ids) != 82 or len(used_pdf_shas) != 82:
        raise ValueError(f"expected 82 unique v9 docs, got {len(docs)}")
    docs.sort(key=lambda x: x["source_id"])

    manifest = {
        "schema_version": SCHEMA_MANIFEST,
        "created_at": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "raw_dir": str(V9_PDF),
        "corpus_dir": str(V9_DIR),
        "pdf_count": len(docs),
        "indexed_document_count": len(docs),
        "duplicate_count": 0,
        "error_count": 0,
        "partial_count": 0,
        "pruned_text_count": 0,
        "v8_baseline_documents": 74,
        "new_conflict_source_documents": 8,
        "new_conflict_source_ids": sorted(new_by_source),
        "documents": docs,
        "canonical_modified": False,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "v8_manifest_sha256": _sha(V8_MANIFEST),
            "v8_time_view_sha256": _sha(V8_TIME_VIEW),
            "v8_freeze_sha256": _sha(V8_FREEZE),
            "candidates_sha256": _sha(CANDIDATES),
            "candidate_result_sha256": _sha(CANDIDATE_RESULT),
        },
    }
    V9_MANIFEST.write_text(_pretty(manifest), encoding="utf-8")

    by_source: dict[str, dict[str, Any]] = {}
    for d in v8_ok:
        sid = d["source_id"]
        entry = v8t["by_source"].get(sid)
        if entry is None or entry.get("publication_year") is None:
            raise ValueError(f"missing v8 time-view year for {sid}")
        by_source[sid] = dict(entry)
    by_source.update(new_by_source)
    if len(by_source) != 82 or any(not isinstance(v.get("publication_year"), int) for v in by_source.values()):
        raise ValueError("v9 time view incomplete or unresolved year")
    time_view = {
        "schema_version": SCHEMA_TIME_VIEW,
        "scope": "new_protocol_v9_time_view_data_frozen_pending_human_freeze_approval_and_clinical_statistical_signoffs",
        "publication_year_rule": "first-issue year consistent with v5/v8; explicit online/specific dates recorded separately; year availability does not authorize hidden execution",
        "baseline_v8_documents": 74,
        "new_conflict_source_documents": 8,
        "time_view_documents": 82,
        "unknown_year_count": 0,
        "unknown_year_sources": [],
        "new_conflict_source_ids": sorted(new_by_source),
        "by_source": dict(sorted(by_source.items())),
        "canonical_modified": False,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
    }
    V9_TIME_VIEW.write_text(_pretty(time_view), encoding="utf-8")

    manifest_sha = _sha(V9_MANIFEST)
    time_view_sha = _sha(V9_TIME_VIEW)
    freeze = {
        "schema_version": SCHEMA_FREEZE,
        "scope": "new_protocol_v9_corpus_time_view_data_freeze_only_not_hidden_execution",
        "version": "v9-corpus-time-view-expansion",
        "status": "corpus_time_view_data_frozen_pending_human_freeze_approval_and_clinical_statistical_signoffs",
        "frozen_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "corpus_manifest_sha256": manifest_sha,
        "time_view_sha256": time_view_sha,
        "distinct_ok_documents": 82,
        "time_view_documents": 82,
        "duplicate_documents": 0,
        "error_documents": 0,
        "partial_documents": 0,
        "time_view_unknown_year_count": 0,
        "baseline_v8_documents": 74,
        "new_conflict_source_documents": 8,
        "new_conflict_source_ids": sorted(new_by_source),
        "canonical_modified": False,
        "canonical_v8_manifest_sha256_preserved": _sha(V8_MANIFEST),
        "canonical_v8_time_view_sha256_preserved": _sha(V8_TIME_VIEW),
        "canonical_v8_freeze_sha256_preserved": _sha(V8_FREEZE),
        "human_freeze_approval_recorded": False,
        "approval_basis": "automated_manifest_time_view_integrity_and_8_source_sha_verification_no_human_signoff",
        "clinical_signoff": False,
        "statistical_signoff": False,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
        "confirmed_N": None,
        "required_before_execution": [
            "independent human freeze approval and independent human clinical confirmation/signoff for N1-N4",
            "independent clinical/license review for the 8 new conflict source documents",
            "author 60 hidden families x 3 variants (180 questions) with independent review and gold freeze",
            "complete exposure-aware text-key collision check after hidden question authoring",
            "clinical/statistical signoffs, confirmed_N, signed_resource_limits and scenario_grid_approved under the v7/v9 interpretation rule",
            "freeze hidden roster/gold and preregistration record before any hidden execution",
        ],
        "provenance": {
            "v8_manifest_sha256": _sha(V8_MANIFEST),
            "v8_time_view_sha256": _sha(V8_TIME_VIEW),
            "v8_freeze_sha256": _sha(V8_FREEZE),
            "candidates_sha256": _sha(CANDIDATES),
            "candidate_result_sha256": _sha(CANDIDATE_RESULT),
            "v9_manifest_sha256": manifest_sha,
            "v9_time_view_sha256": time_view_sha,
        },
    }
    V9_FREEZE.write_text(_pretty(freeze), encoding="utf-8")
    OUT_MD.write_text(render_md(manifest, time_view, freeze), encoding="utf-8")
    return freeze


def render_md(manifest: dict[str, Any], time_view: dict[str, Any], freeze: dict[str, Any]) -> str:
    lines = [
        "# v9 新语料与时间视图数据冻结（N1–N4）",
        "",
        f"**状态：** `{freeze['status']}`。数据级冻结；`human_freeze_approval_recorded=false`、`clinical_signoff=false`、`statistical_signoff=false`、`hidden_execution_allowed=false`。",
        "",
        f"- 文档数：{freeze['distinct_ok_documents']}（v8 冻结基线 74 + N1–N4 新来源 8）；重复/错误/部分：0/0/0",
        f"- 时间视图文档：{freeze['time_view_documents']}；未知年份：{freeze['time_view_unknown_year_count']}",
        f"- Manifest SHA256：`{freeze['corpus_manifest_sha256']}`",
        f"- Time-view SHA256：`{freeze['time_view_sha256']}`",
        f"- 新来源：{freeze['new_conflict_source_ids']}",
        "",
        "## 冻结内容",
        "",
        "- 新目录 `eval/src/benchmark/data/corpus_expansion_v2/`：`corpus_manifest.json`、`time_view_v9.json`、`freeze_v9.json`、`input/` 文本副本、`pdf/` 符号链接。",
        "- v8 的 manifest/time-view/freeze 保持不变；新语料只追加 N1–N4 的 8 篇暴露洁净来源。",
        f"- 新来源所属组：{sorted({d.get('candidate_group_id') for d in manifest['documents'] if d.get('candidate_group_id')})}；新来源年份已全部解析。",
        "",
        "## 执行前仍需",
        "",
    ]
    lines += [f"- {x}" for x in freeze["required_before_execution"]]
    lines.append("")
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    print(json.dumps({"status": r["status"], "docs": r["distinct_ok_documents"], "new_sources": r["new_conflict_source_documents"], "manifest_sha256": r["corpus_manifest_sha256"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

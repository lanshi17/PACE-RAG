"""Fail-closed staging preflight for the corpus/time-view expansion step.

Reads the canonical corpus manifest and an optional candidate PDF staging
directory. It never modifies canonical raw/corpus/evidence-store files.
"""

from __future__ import annotations

import argparse
import json
import sys
from collections import Counter
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmark.common.corpus import canonical_source_id, extract_page1_doi, extract_pdf_text, sha256_file  # noqa: E402

DEFAULT_MANIFEST = EVAL_ROOT / "src/benchmark/data/corpus/corpus_manifest.json"
DEFAULT_CANDIDATE_DIR = EVAL_ROOT / "src/benchmark/data/raw_expansion_v1"
DEFAULT_CANDIDATE_POOL = EVAL_ROOT / "reports/development-pilot-corpus-expansion-autopubmed.json"
DEFAULT_OUT = EVAL_ROOT / "reports/development-pilot-corpus-expansion-status.json"
SCHEMA_VERSION = "pace-corpus-expansion-preflight-v1"
REQUIRED_EXEMPT = 58
REQUIRED_BILATERAL = 62


def inspect_candidate_pdfs(candidate_dir: Path, existing: list[dict[str, Any]]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    if not candidate_dir.is_dir():
        return [], []
    existing_sha = {str(row.get("pdf_sha256")) for row in existing if row.get("pdf_sha256")}
    existing_dois = {str(row.get("page1_doi")) for row in existing if row.get("page1_doi")}
    existing_sources = {str(row.get("source_id")) for row in existing if row.get("source_id")}
    records = []
    for pdf in sorted(candidate_dir.glob("*.pdf")):
        sha = sha256_file(pdf)
        source = canonical_source_id(pdf)
        text, pages, warnings = extract_pdf_text(pdf)
        doi = extract_page1_doi(text) if text else None
        chars = len(text)
        status = "ok" if chars >= 1000 and not warnings else "partial" if chars > 0 else "error"
        duplicate = sha in existing_sha or (doi is not None and doi in existing_dois) or (
            source in existing_sources and doi is None
        )
        records.append(
            {
                "file": pdf.name,
                "source_id": source,
                "pdf_sha256": sha,
                "page_count": pages,
                "text_characters": chars,
                "page1_doi": doi,
                "status": "duplicate_existing" if duplicate else status,
                "warnings": warnings,
            }
        )
    new_unique = []
    seen_sha: set[str] = set()
    seen_dois: set[str] = set()
    for row in records:
        if row["status"] not in {"ok", "partial"}:
            continue
        if row["pdf_sha256"] in seen_sha or (row["page1_doi"] and row["page1_doi"] in seen_dois):
            row["status"] = "duplicate_within_candidate"
            continue
        seen_sha.add(row["pdf_sha256"])
        if row["page1_doi"]:
            seen_dois.add(row["page1_doi"])
        new_unique.append(row)
    return records, new_unique


def build_status(
    manifest_path: Path = DEFAULT_MANIFEST,
    candidate_dir: Path = DEFAULT_CANDIDATE_DIR,
    candidate_pool_path: Path = DEFAULT_CANDIDATE_POOL,
) -> dict[str, Any]:
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    documents = manifest.get("documents", [])
    existing_available = sum(1 for row in documents if row.get("status") == "ok")
    existing_ok = [row for row in documents if row.get("status") == "ok"]
    records, new_unique = inspect_candidate_pdfs(candidate_dir, existing_ok)
    total_distinct = existing_available + len(new_unique)
    candidate_pool = json.loads(candidate_pool_path.read_text(encoding="utf-8")) if candidate_pool_path.is_file() else {}
    candidate_pool_count = len(candidate_pool.get("candidates", []))
    if total_distinct >= REQUIRED_BILATERAL:
        status = "candidate_pdfs_sufficient_for_bilateral_frame_pending_freeze"
    elif total_distinct >= REQUIRED_EXEMPT:
        status = "candidate_pdfs_sufficient_for_missing_source_frame_pending_freeze"
    elif candidate_dir.is_dir() and records:
        status = "blocked_insufficient_distinct_candidate_pdfs"
    elif candidate_dir.is_dir():
        status = "blocked_candidate_directory_empty"
    else:
        status = "blocked_missing_candidate_pdf_directory"
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_corpus_expansion_staging_preflight_no_canonical_mutation",
        "status": status,
        "canonical_available_ok_pdfs": existing_available,
        "candidate_pdf_directory": str(candidate_dir.resolve().relative_to(REPO_ROOT)) if candidate_dir.resolve().is_relative_to(REPO_ROOT) else str(candidate_dir),
        "candidate_pdf_directory_present": candidate_dir.is_dir(),
        "candidate_pdf_records": records,
        "candidate_new_distinct_pdfs": len(new_unique),
        "total_distinct_pdfs_if_accepted": total_distinct,
        "required_distinct_pdfs_missing_source_exempt": REQUIRED_EXEMPT,
        "required_distinct_pdfs_with_bilateral_conflicts": REQUIRED_BILATERAL,
        "deficit_missing_source_exempt": max(0, REQUIRED_EXEMPT - total_distinct),
        "deficit_with_bilateral_conflicts": max(0, REQUIRED_BILATERAL - total_distinct),
        "metadata_candidate_pool_count": candidate_pool_count,
        "metadata_candidate_pool_path": str(candidate_pool_path.resolve().relative_to(REPO_ROOT)) if candidate_pool_path.resolve().is_relative_to(REPO_ROOT) else str(candidate_pool_path),
        "canonical_modified": False,
        "corpus_frozen": False,
        "time_view_frozen": False,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
        "provenance": {
            "manifest_sha256": __import__("hashlib").sha256(manifest_path.read_bytes()).hexdigest(),
        },
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--candidate-dir", type=Path, default=DEFAULT_CANDIDATE_DIR)
    parser.add_argument("--candidate-pool", type=Path, default=DEFAULT_CANDIDATE_POOL)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args(argv)
    try:
        result = build_status(args.manifest, args.candidate_dir, args.candidate_pool)
    except (FileNotFoundError, ValueError, KeyError, json.JSONDecodeError) as exc:
        print(json.dumps({"status": "fail_closed", "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": result["status"], "available": result["canonical_available_ok_pdfs"], "new_distinct": result["candidate_new_distinct_pdfs"], "total_if_accepted": result["total_distinct_pdfs_if_accepted"], "out": str(args.out)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

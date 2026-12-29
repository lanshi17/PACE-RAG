"""Offline provenance audit for evidence-source gaps in a frozen paired case.

This review is post-generation only. It compares the gold source map, the
available frozen source inventory, and the paired Judge verdicts; it never
changes the dataset or sends gold text to inference.
"""
from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[4]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import hashlib
import json
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
DEFAULT_QID = "PU-L3-026"
DEFAULT_RUN = REPO / "eval/src/benchmark/results/pace_research/paired_framework/20261115-pace-fragment-rerank-gpt41-control-diagnostic-v5"
DEFAULT_DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
DEFAULT_ANCHORS = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/anchors.json"
DEFAULT_SOURCE_CHECK = REPO / "eval/src/benchmark/results/pace_research/data/pace-data03-20261109-v1/china-source-check.json"
DEFAULT_OUT = REPO / "eval/src/benchmark/results/pace_research/paired_framework/20261115-pace-source-comparison-v9-prompt-diagnostic-v1/source-alignment-audit.json"
MISSING_SOURCE_ID = "China-screening-2022"


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _read_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def build_review(
    *,
    run_dir: Path = DEFAULT_RUN,
    dataset_path: Path = DEFAULT_DATASET,
    anchor_manifest_path: Path = DEFAULT_ANCHORS,
    source_check_path: Path = DEFAULT_SOURCE_CHECK,
    question_id: str = DEFAULT_QID,
    must_have_index: int = 4,
) -> dict[str, Any]:
    run_dir = Path(run_dir)
    dataset = {str(row["question_id"]): row for row in json.loads(Path(dataset_path).read_text(encoding="utf-8"))}
    question = dataset[str(question_id)]
    if not 1 <= must_have_index <= len(question.get("must_have_statements", [])):
        raise ValueError("must_have_index is outside the selected question's gold statements")

    manifest_rows = json.loads(Path(anchor_manifest_path).read_text(encoding="utf-8"))
    corpus_sources = sorted({str(row["source_id"]) for row in manifest_rows})
    source_check = json.loads(Path(source_check_path).read_text(encoding="utf-8"))
    source_record = source_check.get("china_screening", {})
    if source_record.get("source_id") != MISSING_SOURCE_ID:
        raise ValueError("source check does not bind the expected missing China source ID")

    protocol_path = run_dir / "protocol.json"
    cases_path = run_dir / "cases.jsonl"
    results_path = run_dir / "paired-results.json"
    protocol = json.loads(protocol_path.read_text(encoding="utf-8"))
    if protocol.get("protocol", {}).get("dataset_sha256") != _sha(dataset_path):
        raise ValueError("dataset fingerprint differs from the paired protocol")
    cases = {str(row["question_id"]): row for row in _read_jsonl(cases_path)}
    result = json.loads(results_path.read_text(encoding="utf-8"))
    if result.get("status") != "completed" or not result.get("all_answer_judges_scored"):
        raise ValueError("source alignment review requires a complete paired run")
    paired = {str(row["question_id"]): row for row in result["results"]}
    if question_id not in cases or question_id not in paired:
        raise ValueError("selected question is absent from the frozen run")

    gold_sources = sorted({
        str(row["guide"])
        for row in question.get("gold_sources", [])
        if isinstance(row, dict) and row.get("guide")
    })
    context_sources = {
        arm: sorted({str(item["source_id"]) for item in cases[question_id]["systems"][arm]})
        for arm in ("PACE", "ReMe")
    }
    verdicts = {}
    for arm in ("PACE", "ReMe"):
        claims = paired[question_id][arm]["judge"]["score"].get("claim_assessments", [])
        match = [row for row in claims if int(row.get("must_have_index", -1)) == must_have_index]
        if len(match) != 1:
            raise ValueError(f"expected one Judge claim assessment for {question_id}/{arm}/{must_have_index}")
        verdicts[arm] = {"verdict": match[0]["verdict"], "reason": match[0].get("reason", "")}

    missing_from_corpus = MISSING_SOURCE_ID not in corpus_sources
    return {
        "artifact": "pace-gold-source-alignment-review",
        "status": "completed_offline_source_gap_confirmed" if missing_from_corpus and source_record.get("status") == "unknown" else "review_required",
        "external_requests": 0,
        "inference_inputs_modified": False,
        "dataset_gold_modified": False,
        "question_id": str(question_id),
        "question": question["question"],
        "must_have_index": must_have_index,
        "must_have_statement": question["must_have_statements"][must_have_index - 1],
        "gold_source_ids": gold_sources,
        "gold_source_ids_cover_missing_source": MISSING_SOURCE_ID in gold_sources,
        "missing_source": {
            "source_id": MISSING_SOURCE_ID,
            "registry_status": source_record.get("status"),
            "original_obtained": source_record.get("original_file") is not None,
            "original_file": source_record.get("original_file"),
            "present_in_frozen_anchor_inventory": not missing_from_corpus,
        },
        "frozen_context_source_ids": context_sources,
        "judge_verdict_for_gold_item": verdicts,
        "interpretation": (
            "The gold item requests verification of a Chinese primary protocol, but the question-level gold source map lists only ISUOG and the Chinese source identity/original is unverified and absent from the frozen corpus. "
            "This is a source-coverage/gold-alignment limitation; the paired Judge verdicts do not isolate model reasoning quality for this item."
            if missing_from_corpus and source_record.get("status") == "unknown"
            else "Source coverage requires manual review before interpreting the paired Judge verdict."
        ),
        "source_artifacts": {
            name: {"path": str(path.relative_to(REPO)), "sha256": _sha(path)}
            for name, path in (
                ("dataset", Path(dataset_path)),
                ("anchor_manifest", Path(anchor_manifest_path)),
                ("china_source_check", Path(source_check_path)),
                ("protocol", protocol_path),
                ("cases", cases_path),
                ("paired_results", results_path),
            )
        },
    }


if __name__ == "__main__":
    payload = build_review()
    DEFAULT_OUT.parent.mkdir(parents=True, exist_ok=True)
    DEFAULT_OUT.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({key: payload[key] for key in ("status", "question_id", "gold_source_ids", "missing_source", "judge_verdict_for_gold_item")}, ensure_ascii=False))

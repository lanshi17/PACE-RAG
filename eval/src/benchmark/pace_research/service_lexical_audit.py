"""Audit lexical metric sensitivity of a frozen offline service replay."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from pathlib import Path
from typing import Any

from benchmark.pace_research.lexical_metric_audit import compare_claim
from benchmark.pace_research.rrf_context_candidate import DEFAULT_DATASET, DEFAULT_STORE
from benchmark.pace_research.service_facet_replay import DEFAULT_CASES, selected_evidence
from prenatal_rag.evidence_store import EvidenceStore


def _digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(source: Path, output: Path) -> dict[str, Any]:
    if output.exists():
        raise FileExistsError(output)
    inputs = [source, DEFAULT_CASES, DEFAULT_DATASET, DEFAULT_STORE / "evidence.sqlite3",
              Path(__file__), Path("eval/src/benchmark/pace_research/lexical_metric_audit.py"),
              Path("eval/src/benchmark/pace_research/gold_facet_evidence_coverage.py")]
    before = {str(path): _digest(path) for path in inputs}
    replay = json.loads(source.read_text(encoding="utf-8"))
    if replay.get("status") not in {"completed_local_offline", "completed_no_requests"} or replay.get("external_requests") != 0:
        raise ValueError("source must be a completed offline replay")
    if replay.get("input_binding", {}).get("cases_sha256") != before[str(DEFAULT_CASES)]:
        raise ValueError("replay cases hash mismatch")
    binding = replay.get("input_binding", {})
    db_hash = binding.get("evidence_store_sha256")
    if db_hash is not None and db_hash != before[str(DEFAULT_STORE / "evidence.sqlite3")]:
        raise ValueError("replay evidence store hash mismatch")
    if binding.get("dataset_sha256") is not None and binding["dataset_sha256"] != before[str(DEFAULT_DATASET)]:
        raise ValueError("replay dataset hash mismatch")
    if replay.get("status") == "completed_no_requests" and (db_hash is None or binding.get("dataset_sha256") is None):
        raise ValueError("native replay lacks evidence store or dataset binding")
    cases = [json.loads(line) for line in DEFAULT_CASES.read_text(encoding="utf-8").splitlines() if line.strip()]
    gold = {row["question_id"]: row for row in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))}
    case_by_id = {case["question_id"]: case for case in cases}
    if len(case_by_id) != len(cases):
        raise ValueError("duplicate case IDs")
    replay_rows = replay["rows"]
    replay_ids = [row["question_id"] for row in replay_rows]
    if len(set(replay_ids)) != len(replay_ids) or set(replay_ids) != set(case_by_id):
        raise ValueError("replay and case IDs are not identical and unique")
    with EvidenceStore(DEFAULT_STORE, read_only=True) as store:
        chunks = {chunk.anchor_id: chunk for chunk in store.iter_chunks()}
    rows = []
    for replay_row in replay_rows:
        qid = replay_row["question_id"]
        if case_by_id[qid]["question"] != gold[qid]["question"]:
            raise ValueError(f"question mismatch: {qid}")
        anchor_ids = replay_row["anchor_ids"]
        if "selected_items" in replay_row:
            evidence = selected_evidence(replay_row["selected_items"], chunks)
        else:
            evidence = [{"text": chunks[int(anchor)].text} for anchor in anchor_ids]
        for claim in gold[qid].get("must_have_statements", []):
            if str(claim).strip():
                rows.append({"question_id": qid, "claim": str(claim), "anchor_ids": anchor_ids,
                             **compare_claim(str(claim), evidence)})
    if not rows or before != {str(path): _digest(path) for path in inputs}:
        raise ValueError("empty audit or input drift")
    metrics = ("legacy_substring_union", "exact_token_union", "best_single_anchor_exact")
    summary = {"questions": len(replay_ids), "claims": len(rows),
               "claim_weighted_means": {key: round(statistics.fmean(row[key] for row in rows), 4) for key in metrics},
               "claims_with_substring_only_terms": sum(bool(row["substring_only_terms"]) for row in rows),
               "claims_with_distributed_terms": sum(bool(row["terms_distributed_across_anchors"]) for row in rows),
               "high_union_low_single": sum(row["legacy_substring_union"] >= 0.9 and row["best_single_anchor_exact"] < 0.5 for row in rows)}
    payload = {"artifact": "pace-service-lexical-sensitivity-audit", "status": "completed_local_offline_audit",
               "external_requests": 0, "input_sha256": before, "summary": summary, "rows": rows,
               "limitations": ["Lexical overlap is not semantic entailment or clinical correctness.",
                               "Single-anchor scores can understate legitimate multi-source support.",
                               "Post-hoc development-set audit; thresholds are review signals, not accuracy labels.",
                               *( ["Legacy replay lacks exact selected spans; scoring uses full anchors and cannot evaluate fragment selection."] if any("selected_items" not in row for row in replay_rows) else [] ),
                               *( ["The replay did not record a database hash; this audit binds the current database, not its historical identity."] if db_hash is None else [] )]}
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("x", encoding="utf-8") as stream:
        json.dump(payload, stream, ensure_ascii=False, indent=2)
        stream.write("\n")
    return payload


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    print(json.dumps(audit(args.source, args.out)["summary"], ensure_ascii=False))

"""Audit previously frozen PACE answer/Judge artifacts without model calls."""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
DEFAULT_INPUTS = (
    REPO / "eval/src/benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1/answers.json",
    REPO / "eval/src/benchmark/results/pace_research/diagnostics/pace-diag02br4r1-20261108-v1/answers.json",
)
DEFAULT_OUT = REPO / "docs/archive/2026-11-14/pace-answer-level-baseline-audit.json"
SIDECAR = REPO / "docs/archive/2026-11-09/pace-expert-content-review-sidecar-20261109.jsonl"
SIDECAR_MANIFEST = REPO / "docs/archive/2026-11-09/pace-expert-content-review-sidecar-20261109.manifest.json"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _metrics(rows: list[dict[str, Any]]) -> dict[str, Any]:
    score_names = ("answer_correctness", "faithfulness", "answer_relevance", "completeness")
    out: dict[str, Any] = {"n_rows": len(rows)}
    for name in score_names:
        values = [float(row["judge_scores"][name]) for row in rows]
        out[name] = {
            "mean": round(statistics.mean(values), 4),
            "median": round(statistics.median(values), 4),
            "min": min(values),
            "max": max(values),
        }
    generation = [float(row["judge_generation_score"]) for row in rows]
    out["judge_generation_score"] = {
        "mean": round(statistics.mean(generation), 4),
        "median": round(statistics.median(generation), 4),
        "min": min(generation),
        "max": max(generation),
    }
    return out


def run(*, inputs: tuple[Path, ...] = DEFAULT_INPUTS) -> dict[str, Any]:
    batches: list[dict[str, Any]] = []
    all_rows: list[dict[str, Any]] = []
    answer_hashes: dict[str, set[str]] = {}
    for path in inputs:
        payload = json.loads(Path(path).read_text(encoding="utf-8"))
        rows = [
            value
            for key, value in payload.items()
            if str(key).endswith("|P|0") and isinstance(value, dict) and isinstance(value.get("judge_scores"), dict)
        ]
        for row in rows:
            all_rows.append(row)
            answer_hashes.setdefault(str(row["unit_key"]), set()).add(str(row["answer_sha256"]))
        batches.append({
            "path": str(path.relative_to(REPO)) if path.is_relative_to(REPO) else str(path),
            "sha256": _sha(path),
            "n_p_arm_rows": len(rows),
            "question_ids": sorted(str(row["unit_key"]).split("|", 1)[0] for row in rows),
            "metrics": _metrics(rows) if rows else None,
            "judge_models": sorted({str(row.get("judge_model")) for row in rows}),
        })
    duplicate_drift = {
        unit: sorted(hashes) for unit, hashes in answer_hashes.items() if len(hashes) > 1
    }
    sidecar_rows = [
        json.loads(line)
        for line in SIDECAR.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    sidecar_p = [row for row in sidecar_rows if row.get("arm") == "P"]
    sidecar_verdicts: dict[str, int] = {}
    for row in sidecar_p:
        verdict = str(row.get("verdict", row.get("attestation_status", "unknown")))
        sidecar_verdicts[verdict] = sidecar_verdicts.get(verdict, 0) + 1
    sidecar_by_slot = {
        (row.get("question_id"), row.get("must_have_index"), row.get("arm")): row
        for row in sidecar_rows
    }
    sidecar_pair_differences = []
    for question_id, must_have_index in sorted(
        {(row.get("question_id"), row.get("must_have_index")) for row in sidecar_rows}
    ):
        p_row = sidecar_by_slot.get((question_id, must_have_index, "P"))
        s_row = sidecar_by_slot.get((question_id, must_have_index, "S_mmr"))
        if p_row and s_row and p_row.get("verdict") != s_row.get("verdict"):
            sidecar_pair_differences.append(
                {
                    "question_id": question_id,
                    "must_have_index": must_have_index,
                    "claim": p_row.get("must_have_text"),
                    "P": p_row.get("verdict"),
                    "S_mmr": s_row.get("verdict"),
                }
            )
    return {
        "artifact": "pace_answer_level_baseline_audit",
        "inputs": batches,
        "combined_p_arm_metrics": _metrics(all_rows) if all_rows else None,
        "unique_question_count": len(answer_hashes),
        "answer_hash_drift_across_batches": duplicate_drift,
        "comparability": {
            "reme_answer_artifacts_present": False,
            "same_generation_model_verified": False,
            "same_judge_protocol_verified": False,
            "answer_level_pace_vs_reme_claim_authorized": False,
            "reason": "frozen artifacts contain PACE P-arm answers and gpt-5 Judge scores only; no ReMe generated answers or paired Judge records",
        },
        "content_review_sidecar": {
            "path": str(SIDECAR.relative_to(REPO)),
            "sha256": _sha(SIDECAR),
            "manifest_sha256": _sha(SIDECAR_MANIFEST),
            "n_p_arm_slots": len(sidecar_p),
            "verdicts": sidecar_verdicts,
            "P_vs_S_mmr_differences": sidecar_pair_differences,
            "source_expert_signoff": bool(json.loads(SIDECAR_MANIFEST.read_text(encoding="utf-8")).get("source_expert_signoff")),
            "attestation_status": json.loads(SIDECAR_MANIFEST.read_text(encoding="utf-8")).get("attestation_status"),
        },
        "limitations": [
            "the two input batches repeat the same 10 P-arm answers, so combined metrics are not 20 independent questions",
            "the 10 questions are a diagnostic subset, not the 50-question target set",
            "Judge scores are historical artifacts and do not evaluate the new expanded-corpus or fragmentation profile",
            "no model/provider request was made by this audit",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    if args.out.exists():
        raise SystemExit(f"output exists; refusing to overwrite: {args.out}")
    result = run()
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"output": str(args.out), "combined": result["combined_p_arm_metrics"], "comparability": result["comparability"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

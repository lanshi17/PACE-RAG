"""Build a paired PACE prompt ablation from completed, hash-bound run artifacts.

This analysis pairs a PACE completeness-prompt candidate with the baseline
PACE-v2 ReMe-arm answers. Per question, the framework-specific evidence
contexts must match byte-for-byte after canonical JSON encoding. No model
requests are made.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import statistics
import sys
from pathlib import Path
from typing import Any, Mapping

REPO = Path(__file__).resolve().parents[2]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmark.pace_research.paired_framework_run import (  # noqa: E402
    _canonical_sha256,
    _paired_result_stats,
    _sha256_file,
)
from benchmark.qa.judge import claim_assessment_summary  # noqa: E402


def _json(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _prompt_version(spec: Mapping[str, Any], system: str) -> str | None:
    versions = spec.get("generation_prompt_versions")
    if isinstance(versions, Mapping):
        value = versions.get(system)
        if value is not None:
            return str(value)
    value = spec.get("generation_prompt_version")
    return str(value) if value is not None else None


def _prompt_sha256(spec: Mapping[str, Any], system: str) -> str | None:
    by_system = spec.get("generation_system_prompt_sha256_by_system")
    if isinstance(by_system, Mapping):
        value = by_system.get(system)
        if value is not None:
            return str(value)
    value = spec.get("generation_system_prompt_sha256")
    return str(value) if value is not None else None


def _rows_by_key(rows: list[dict[str, Any]], *, name: str) -> dict[tuple[str, str], dict[str, Any]]:
    result: dict[tuple[str, str], dict[str, Any]] = {}
    for row in rows:
        key = (str(row["question_id"]), str(row["system"]))
        if key in result:
            raise ValueError(f"duplicate {name} row for {key}")
        result[key] = row
    return result


def _metric_summary(candidate_rows: list[Mapping[str, Any]], baseline_rows: list[Mapping[str, Any]]) -> dict[str, Any]:
    fields = ("faithfulness", "answer_relevance", "completeness", "answer_correctness")
    pairs = {
        field: [
            (
                float(candidate["judge"]["score"]["scores"][field]),
                float(baseline["judge"]["score"]["scores"][field]),
            )
            for candidate, baseline in zip(candidate_rows, baseline_rows, strict=True)
        ]
        for field in fields
    }
    pairs["four_axis_mean"] = [
        (
            statistics.mean(float(row["judge"]["score"]["scores"][field]) for field in fields),
            statistics.mean(float(base["judge"]["score"]["scores"][field]) for field in fields),
        )
        for row, base in zip(candidate_rows, baseline_rows, strict=True)
    ]
    return {field: _paired_result_stats(values) for field, values in pairs.items()}


def build_paired_prompt_ablation(
    *,
    pace_run_dir: Path,
    reme_run_dir: Path,
    out_path: Path | None = None,
) -> dict[str, Any]:
    pace_run_dir = Path(pace_run_dir)
    reme_run_dir = Path(reme_run_dir)
    pace_protocol_payload = _json(pace_run_dir / "protocol.json")
    reme_protocol_payload = _json(reme_run_dir / "protocol.json")
    pace_spec = pace_protocol_payload["protocol"]
    reme_spec = reme_protocol_payload["protocol"]

    invariant_keys = (
        "dataset_sha256",
        "question_ids_sha256",
        "generation_model",
        "judge_model",
        "judge_reasoning_effort",
        "judge_mode",
        "judge_system_prompt_sha256",
        "safety_system_prompt_sha256",
        "context_renderer_version",
        "token_budget",
        "tokenizer",
        "route",
        "provider",
    )
    mismatches = {
        key: {"PACE_candidate": pace_spec.get(key), "ReMe_baseline": reme_spec.get(key)}
        for key in invariant_keys
        if pace_spec.get(key) != reme_spec.get(key)
    }
    if mismatches:
        raise ValueError(f"prompt ablation protocol mismatch outside intended PACE prompt: {mismatches}")
    candidate_prompt = _prompt_version(pace_spec, "PACE")
    candidate_reme_prompt = _prompt_version(pace_spec, "ReMe")
    baseline_reme_prompt = _prompt_version(reme_spec, "ReMe")
    baseline_pace_prompt = _prompt_version(reme_spec, "PACE")
    if candidate_prompt not in {
        "pace-v3-completeness",
        "pace-v4-evidence-linked-completeness",
        "pace-v5-evidence-linked-concise",
        "pace-v6-atomic-evidence-coverage",
    }:
        raise ValueError("candidate run is not a registered PACE completeness prompt")
    if candidate_reme_prompt != "pace-v2":
        raise ValueError("candidate run must keep the ReMe arm on pace-v2")
    if baseline_reme_prompt != "pace-v2" or baseline_pace_prompt != "pace-v2":
        raise ValueError("baseline ReMe run must use pace-v2")
    candidate_prompt_sha = _prompt_sha256(pace_spec, "PACE")
    baseline_prompt_sha = _prompt_sha256(reme_spec, "PACE")
    if candidate_prompt_sha == baseline_prompt_sha:
        raise ValueError("candidate and baseline generation prompts unexpectedly match")

    pace_preflight = _json(pace_run_dir / "preflight.json")
    reme_preflight = _json(reme_run_dir / "preflight.json")
    if pace_preflight.get("external_requests") != 0 or reme_preflight.get("external_requests") != 0:
        raise ValueError("both source runs must have frozen no-request preflight artifacts")

    pace_cases = {str(row["question_id"]): row for row in _jsonl(pace_run_dir / "cases.jsonl")}
    reme_cases = {str(row["question_id"]): row for row in _jsonl(reme_run_dir / "cases.jsonl")}
    qids = sorted(pace_cases)
    if len(qids) != 50 or set(qids) != set(reme_cases):
        raise ValueError("source runs must have exactly the same 50 questions")
    for qid in qids:
        if pace_cases[qid]["question"] != reme_cases[qid]["question"]:
            raise ValueError(f"question text mismatch: {qid}")
        for system in ("PACE", "ReMe"):
            if _canonical_sha256(pace_cases[qid]["systems"][system]) != _canonical_sha256(
                reme_cases[qid]["systems"][system]
            ):
                raise ValueError(f"evidence context mismatch for {qid}/{system}")
    if _canonical_sha256(qids) != pace_spec["question_ids_sha256"]:
        raise ValueError("question ID hash disagrees with the frozen protocol")

    pace_results = _json(pace_run_dir / "paired-results.json")
    reme_results = _json(reme_run_dir / "paired-results.json")
    if pace_results.get("status") != "completed" or reme_results.get("status") != "completed":
        raise ValueError("both source result sets must be complete")
    if not pace_results.get("all_generations_completed") or not pace_results.get("all_answer_judges_scored"):
        raise ValueError("candidate PACE run is incomplete")
    if not reme_results.get("all_generations_completed") or not reme_results.get("all_answer_judges_scored"):
        raise ValueError("baseline ReMe run is incomplete")

    pace_records = {str(row["question_id"]): row for row in pace_results["results"]}
    reme_records = {str(row["question_id"]): row for row in reme_results["results"]}
    if set(pace_records) != set(qids) or set(reme_records) != set(qids):
        raise ValueError("result question IDs do not match the frozen case set")

    records: list[dict[str, Any]] = []
    pace_v2_baseline_rows: list[dict[str, Any]] = []
    for qid in qids:
        p_row, r_row = pace_records[qid], reme_records[qid]
        p_gen, p_judge = p_row["PACE"]["generation"], p_row["PACE"]["judge"]
        r_gen, r_judge = r_row["ReMe"]["generation"], r_row["ReMe"]["judge"]
        if p_judge.get("status") != "scored" or r_judge.get("status") != "scored":
            raise ValueError(f"missing complete Judge score for {qid}")
        if p_gen.get("response_model") != pace_spec["generation_model"]:
            raise ValueError(f"PACE response model mismatch for {qid}")
        if r_gen.get("response_model") != reme_spec["generation_model"]:
            raise ValueError(f"ReMe response model mismatch for {qid}")
        if p_judge.get("response_model") != pace_spec["judge_model"]:
            raise ValueError(f"PACE Judge response model mismatch for {qid}")
        if r_judge.get("response_model") != reme_spec["judge_model"]:
            raise ValueError(f"ReMe Judge response model mismatch for {qid}")
        if p_gen.get("messages_sha256") != pace_cases[qid]["generation_messages_sha256"]["PACE"]:
            raise ValueError(f"PACE candidate output does not match its {candidate_prompt} prompt hash: {qid}")
        pace_v2_row = r_row["PACE"]
        pace_v2_gen = pace_v2_row["generation"]
        if pace_v2_gen.get("messages_sha256") != reme_cases[qid]["generation_messages_sha256"]["PACE"]:
            raise ValueError(f"PACE v2 baseline output does not match its v2 prompt hash: {qid}")
        if pace_v2_row["judge"].get("status") != "scored":
            raise ValueError(f"missing complete PACE-v2 Judge score for {qid}")
        if pace_v2_gen.get("response_model") != reme_spec["generation_model"]:
            raise ValueError(f"PACE-v2 baseline model mismatch for {qid}")
        if r_gen.get("messages_sha256") != reme_cases[qid]["generation_messages_sha256"]["ReMe"]:
            raise ValueError(f"ReMe baseline output does not match its v2 prompt hash: {qid}")
        if p_row["difficulty"] != r_row["difficulty"] or p_row["question_type"] != r_row["question_type"]:
            raise ValueError(f"question annotation mismatch: {qid}")
        records.append(
            {
                "question_id": qid,
                "question_type": p_row["question_type"],
                "difficulty": p_row["difficulty"],
                "PACE": {"answer": p_row["PACE"]["answer"], "generation": p_gen, "judge": p_judge},
                "ReMe": {"answer": r_row["ReMe"]["answer"], "generation": r_gen, "judge": r_judge},
            }
        )
        pace_v2_baseline_rows.append(pace_v2_row)

    framework_metrics = _metric_summary([row["PACE"] for row in records], [row["ReMe"] for row in records])
    prompt_delta_metrics = _metric_summary([row["PACE"] for row in records], pace_v2_baseline_rows)
    claim_support = {}
    for system in ("PACE", "ReMe"):
        assessments = [
            item
            for row in records
            for item in row[system]["judge"]["score"].get("claim_assessments", [])
        ]
        claim_support[system] = claim_assessment_summary(assessments)
    payload = {
        "artifact": "pace-only-prompt-ablation-against-reme-baseline",
        "status": "completed",
        "scope": "50-question single-turn comparison; PACE prompt changed, ReMe stays on its frozen baseline prompt",
        "intended_change": {
            "PACE_generation_prompt": candidate_prompt,
            "ReMe_generation_prompt": baseline_reme_prompt,
            "generation_model": pace_spec["generation_model"],
            "judge_model": pace_spec["judge_model"],
            "judge_reasoning_effort": pace_spec["judge_reasoning_effort"],
            "evidence_contexts_match_per_question": True,
            "dataset_sha256": pace_spec["dataset_sha256"],
            "question_ids_sha256": pace_spec["question_ids_sha256"],
        },
        "n_questions": len(records),
        "paired_metrics": {"n_questions_scored_paired": len(records), "n_questions_expected": len(records), "metrics": framework_metrics, "claim_support": claim_support},
        "pace_prompt_effect": {
            "candidate_prompt": candidate_prompt,
            "baseline_prompt": "pace-v2",
            "changed_arm": "PACE only",
            "metrics": prompt_delta_metrics,
            "interpretation": "Within-PACE paired prompt ablation; ReMe outputs are excluded from this prompt-effect estimate.",
        },
        "source_runs": {
            "pace_candidate": str(pace_run_dir),
            "pace_candidate_results_sha256": _sha256_file(pace_run_dir / "paired-results.json"),
            "reme_baseline": str(reme_run_dir),
            "reme_baseline_results_sha256": _sha256_file(reme_run_dir / "paired-results.json"),
            "pace_case_manifest_sha256": _sha256_file(pace_run_dir / "cases.jsonl"),
            "reme_case_manifest_sha256": _sha256_file(reme_run_dir / "cases.jsonl"),
        },
        "limitations": [
            "LLM-as-Judge is not expert adjudication.",
            "This tests answer completeness and grounding on one frozen 50-question set, not ReMe memory write/update/delete or cross-session behavior.",
            "The selected candidate generation outputs and baseline ReMe outputs were captured under separate completed runs; all per-question evidence contexts and model readbacks were verified before pairing.",
        ],
        "results": records,
    }
    if out_path is not None:
        out_path = Path(out_path)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--pace-run", type=Path, required=True)
    parser.add_argument("--reme-run", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    payload = build_paired_prompt_ablation(
        pace_run_dir=args.pace_run,
        reme_run_dir=args.reme_run,
        out_path=args.out,
    )
    print(json.dumps({"status": payload["status"], "n_questions": payload["n_questions"], "paired_metrics": payload["paired_metrics"]}, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

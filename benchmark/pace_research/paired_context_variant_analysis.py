"""Offline paired analysis for PACE-only context/rendering variants.

The candidate PACE context may differ, while the ReMe context, generation,
Judge, and model bindings remain frozen. This module sends no model requests.
"""

from __future__ import annotations

import hashlib
import json
import statistics
from pathlib import Path
from typing import Any, Mapping

from benchmark.pace_research.paired_framework_run import (
    _canonical_sha256,
    _paired_result_stats,
    _sha256_file,
)
from benchmark.qa.judge import claim_assessment_summary


def _json(path: Path) -> Any:
    return json.loads(Path(path).read_text(encoding="utf-8"))


def _jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in Path(path).read_text(encoding="utf-8").splitlines() if line.strip()]


def _version(spec: Mapping[str, Any], system: str) -> str | None:
    versions = spec.get("generation_prompt_versions")
    if isinstance(versions, Mapping) and versions.get(system) is not None:
        return str(versions[system])
    value = spec.get("generation_prompt_version")
    return str(value) if value is not None else None


def _sha(spec: Mapping[str, Any], system: str) -> str | None:
    by_system = spec.get("generation_system_prompt_sha256_by_system")
    if isinstance(by_system, Mapping) and by_system.get(system) is not None:
        return str(by_system[system])
    value = spec.get("generation_system_prompt_sha256")
    return str(value) if value is not None else None


def _by_qid(rows: list[dict[str, Any]], *, name: str) -> dict[str, dict[str, Any]]:
    result: dict[str, dict[str, Any]] = {}
    for row in rows:
        qid = str(row["question_id"])
        if qid in result:
            raise ValueError(f"duplicate {name} row for {qid}")
        result[qid] = row
    return result


def _unsupported_count(rows: list[Mapping[str, Any]]) -> int:
    return sum(
        item.get("verdict") == "expressed_unsupported"
        for row in rows
        for item in row.get("judge", {}).get("score", {}).get("claim_assessments", [])
    )


def _cap_distribution(caps: Mapping[str, int]) -> dict[str, int]:
    counts: dict[str, int] = {}
    for cap in caps.values():
        key = str(int(cap))
        counts[key] = counts.get(key, 0) + 1
    return dict(sorted(counts.items(), key=lambda item: int(item[0])))


def _generation_caps_by_qid(run_dir: Path, qids: list[str], system: str) -> dict[str, int]:
    """Resolve each selected arm's last completed generation output cap in a continuation chain."""
    run_dir = Path(run_dir).resolve()
    chain: list[Path] = []
    seen: set[Path] = set()
    current: Path | None = run_dir
    while current is not None:
        if current in seen:
            raise ValueError("generation cap lineage contains a continuation cycle")
        seen.add(current)
        chain.append(current)
        continuation_path = current / "continuation.json"
        if not continuation_path.exists():
            current = None
            continue
        parent = str(_json(continuation_path).get("parent_run_dir", ""))
        if not parent:
            current = None
        else:
            current = Path(parent)
            if not current.is_absolute():
                current = (Path.cwd() / current).resolve()

    caps: dict[str, int] = {}
    for path in reversed(chain):
        protocol_path = path / "protocol.json"
        if not protocol_path.exists():
            continue
        protocol = _json(protocol_path).get("protocol", {})
        fallback = int(protocol.get("generation_max_output_tokens", 0) or 0)
        if fallback <= 0:
            continue
        for qid in qids:
            caps.setdefault(qid, fallback)
        rows_path = path / "generation.jsonl"
        ledger_path = path / "budget-ledger.jsonl"
        if not rows_path.exists() or not ledger_path.exists():
            continue
        reserve_caps = {}
        for ledger_row in _jsonl(ledger_path):
            if ledger_row.get("event") != "reserve" or ledger_row.get("kind") != "generate":
                continue
            meta = ledger_row.get("meta", {})
            reserve_caps[int(ledger_row["seq"])] = {
                "system": str(meta.get("system", "")),
                "cap": int(meta.get("max_output_tokens", fallback)),
            }
        for row in _jsonl(rows_path):
            qid = str(row.get("question_id", ""))
            if (
                qid not in caps
                or str(row.get("system", "")) != system
                or row.get("origin") == "reused_from_parent_run"
                or row.get("status") != "response_received"
                or row.get("answer_status") != "completed"
            ):
                continue
            cap_record = reserve_caps.get(int(row.get("ledger_seq", -1)))
            if cap_record is not None and cap_record["system"] == system:
                caps[qid] = int(cap_record["cap"])
            else:
                caps[qid] = fallback
    return caps


def _metric_summary(candidate: list[Mapping[str, Any]], baseline: list[Mapping[str, Any]]) -> dict[str, Any]:
    fields = ("faithfulness", "answer_relevance", "completeness", "answer_correctness")
    pairs: dict[str, list[tuple[float, float]]] = {
        field: [
            (
                float(row["judge"]["score"]["scores"][field]),
                float(base["judge"]["score"]["scores"][field]),
            )
            for row, base in zip(candidate, baseline, strict=True)
        ]
        for field in fields
    }
    pairs["four_axis_mean"] = [
        (
            statistics.mean(float(row["judge"]["score"]["scores"][field]) for field in fields),
            statistics.mean(float(base["judge"]["score"]["scores"][field]) for field in fields),
        )
        for row, base in zip(candidate, baseline, strict=True)
    ]
    return {field: _paired_result_stats(values) for field, values in pairs.items()}


def analyze_context_variant(
    *,
    candidate_run_dir: Path,
    baseline_run_dir: Path,
    variant_name: str,
    pace_reference_run_dir: Path | None = None,
    out_path: Path | None = None,
) -> dict[str, Any]:
    """Compare candidate PACE answers against the frozen baseline ReMe answers.

    The ReMe context and its rendered generation messages must match exactly
    across runs. Candidate PACE contexts and prompt may differ from the ReMe
    baseline; both prompt versions are recorded. ``pace_reference_run_dir``
    optionally supplies an otherwise identical PACE run for an isolated
    context/rendering delta.
    """
    candidate_run_dir = Path(candidate_run_dir)
    baseline_run_dir = Path(baseline_run_dir)
    candidate_protocol = _json(candidate_run_dir / "protocol.json")["protocol"]
    baseline_protocol = _json(baseline_run_dir / "protocol.json")["protocol"]
    invariant_keys = (
        "dataset_sha256",
        "question_ids_sha256",
        "generation_model",
        "judge_model",
        "judge_reasoning_effort",
        "judge_mode",
        "judge_system_prompt_sha256",
        "safety_system_prompt_sha256",
        "judge_max_output_tokens",
        "safety_max_output_tokens",
        "token_budget",
        "tokenizer",
        "request_timeout_seconds",
        "route",
        "provider",
    )
    mismatches = {
        key: {"candidate": candidate_protocol.get(key), "baseline": baseline_protocol.get(key)}
        for key in invariant_keys
        if candidate_protocol.get(key) != baseline_protocol.get(key)
    }
    if mismatches:
        raise ValueError(f"context variant changed a non-context protocol field: {mismatches}")
    if _version(candidate_protocol, "ReMe") != _version(baseline_protocol, "ReMe"):
        raise ValueError("ReMe generation prompt changed during context analysis")
    if _sha(candidate_protocol, "ReMe") != _sha(baseline_protocol, "ReMe"):
        raise ValueError("ReMe system prompt changed during context analysis")

    candidate_cases = _by_qid(_jsonl(candidate_run_dir / "cases.jsonl"), name="candidate case")
    baseline_cases = _by_qid(_jsonl(baseline_run_dir / "cases.jsonl"), name="baseline case")
    qids = sorted(candidate_cases)
    if len(qids) != 50 or set(qids) != set(baseline_cases):
        raise ValueError("context variant runs must contain the same 50 question IDs")
    candidate_pace_caps = _generation_caps_by_qid(candidate_run_dir, qids, "PACE")
    candidate_reme_caps = _generation_caps_by_qid(candidate_run_dir, qids, "ReMe")
    baseline_reme_caps = _generation_caps_by_qid(baseline_run_dir, qids, "ReMe")
    missing_cap_rows = {
        label: sorted(set(qids) - set(caps))
        for label, caps in (
            ("candidate_PACE", candidate_pace_caps),
            ("candidate_ReMe", candidate_reme_caps),
            ("baseline_ReMe", baseline_reme_caps),
        )
        if set(caps) != set(qids)
    }
    if missing_cap_rows:
        raise ValueError(f"generation output cap metadata is incomplete: {missing_cap_rows}")
    reme_cap_mismatches = [
        {
            "question_id": qid,
            "candidate_ReMe": candidate_reme_caps[qid],
            "baseline_ReMe": baseline_reme_caps[qid],
        }
        for qid in qids
        if candidate_reme_caps[qid] != baseline_reme_caps[qid]
    ]
    if reme_cap_mismatches:
        raise ValueError(f"frozen ReMe generation output caps changed: {reme_cap_mismatches}")
    candidate_pace_reme_cap_mismatches = [
        {
            "question_id": qid,
            "candidate_PACE": candidate_pace_caps[qid],
            "baseline_ReMe": baseline_reme_caps[qid],
        }
        for qid in qids
        if candidate_pace_caps[qid] != baseline_reme_caps[qid]
    ]
    candidate_pace_reme_cap_matched_qids = [
        qid for qid in qids if candidate_pace_caps[qid] == baseline_reme_caps[qid]
    ]
    context_changed_qids: list[str] = []
    generation_messages_changed_qids: list[str] = []
    for qid in qids:
        candidate_case = candidate_cases[qid]
        baseline_case = baseline_cases[qid]
        if candidate_case["question"] != baseline_case["question"]:
            raise ValueError(f"question text mismatch for {qid}")
        if _canonical_sha256(candidate_case["systems"]["ReMe"]) != _canonical_sha256(
            baseline_case["systems"]["ReMe"]
        ):
            raise ValueError(f"ReMe evidence context mismatch for {qid}")
        if candidate_case["generation_messages_sha256"]["ReMe"] != baseline_case["generation_messages_sha256"]["ReMe"]:
            raise ValueError(f"ReMe generation message hash mismatch for {qid}")
        if _canonical_sha256(candidate_case["systems"]["PACE"]) != _canonical_sha256(
            baseline_case["systems"]["PACE"]
        ):
            context_changed_qids.append(qid)
        if candidate_case["generation_messages_sha256"]["PACE"] != baseline_case["generation_messages_sha256"]["PACE"]:
            generation_messages_changed_qids.append(qid)

    pace_context_effect = None
    if pace_reference_run_dir is not None:
        pace_reference_run_dir = Path(pace_reference_run_dir)
        reference_protocol = _json(pace_reference_run_dir / "protocol.json")["protocol"]
        reference_keys = (
            "dataset_sha256",
            "question_ids_sha256",
            "generation_model",
            "judge_model",
            "judge_reasoning_effort",
            "judge_mode",
            "judge_system_prompt_sha256",
            "safety_system_prompt_sha256",
            "judge_max_output_tokens",
            "safety_max_output_tokens",
            "token_budget",
            "tokenizer",
            "request_timeout_seconds",
            "route",
            "provider",
        )
        reference_mismatches = {
            key: {"candidate": candidate_protocol.get(key), "PACE_reference": reference_protocol.get(key)}
            for key in reference_keys
            if candidate_protocol.get(key) != reference_protocol.get(key)
        }
        if reference_mismatches:
            raise ValueError(f"PACE context reference changed an invariant protocol field: {reference_mismatches}")
        if _version(candidate_protocol, "PACE") != _version(reference_protocol, "PACE"):
            raise ValueError("PACE prompt changed in the isolated context comparison")
        if _sha(candidate_protocol, "PACE") != _sha(reference_protocol, "PACE"):
            raise ValueError("PACE system prompt changed in the isolated context comparison")
        reference_cases = _by_qid(_jsonl(pace_reference_run_dir / "cases.jsonl"), name="PACE reference case")
        if set(reference_cases) != set(qids):
            raise ValueError("PACE context reference question IDs differ")
        pace_context_changed_qids: list[str] = []
        pace_generation_messages_changed_qids: list[str] = []
        for qid in qids:
            if candidate_cases[qid]["question"] != reference_cases[qid]["question"]:
                raise ValueError(f"PACE context reference question text mismatch for {qid}")
            if _canonical_sha256(candidate_cases[qid]["systems"]["PACE"]) != _canonical_sha256(
                reference_cases[qid]["systems"]["PACE"]
            ):
                pace_context_changed_qids.append(qid)
            if candidate_cases[qid]["generation_messages_sha256"]["PACE"] != reference_cases[qid]["generation_messages_sha256"]["PACE"]:
                pace_generation_messages_changed_qids.append(qid)
        reference_results = _json(pace_reference_run_dir / "paired-results.json")
        if reference_results.get("status") != "completed":
            raise ValueError("PACE context reference run is not complete")
        if not reference_results.get("all_generations_completed") or not reference_results.get("all_answer_judges_scored"):
            raise ValueError("PACE context reference has incomplete generations or Judge scores")
        reference_rows = _by_qid(reference_results["results"], name="PACE reference result")
        if set(reference_rows) != set(qids):
            raise ValueError("PACE context reference result IDs differ")
        candidate_caps = candidate_pace_caps
        reference_caps = _generation_caps_by_qid(pace_reference_run_dir, qids, "PACE")
        missing_reference_cap_rows = {
            label: sorted(set(qids) - set(caps))
            for label, caps in (("candidate_PACE", candidate_caps), ("PACE_reference", reference_caps))
            if set(caps) != set(qids)
        }
        if missing_reference_cap_rows:
            raise ValueError(
                "PACE context reference output cap metadata is incomplete: "
                f"{missing_reference_cap_rows}"
            )
        excluded_cap_mismatch_qids = [
            qid for qid in qids if candidate_caps.get(qid) != reference_caps.get(qid)
        ]
        cap_mismatch_details = [
            {
                "question_id": qid,
                "candidate_PACE": candidate_caps[qid],
                "PACE_reference": reference_caps[qid],
            }
            for qid in excluded_cap_mismatch_qids
        ]
        if not pace_generation_messages_changed_qids:
            raise ValueError("PACE context reference has no changed generation messages")
        cap_matched_qids = [qid for qid in qids if qid not in set(excluded_cap_mismatch_qids)]
        context_effect_qids = [
            qid for qid in cap_matched_qids if qid in set(pace_generation_messages_changed_qids)
        ]
        if not context_effect_qids:
            raise ValueError("no changed PACE generation messages have matching output caps for the context effect")
    else:
        reference_cases = {}
        reference_rows = {}
        pace_context_changed_qids = []
        pace_generation_messages_changed_qids = []
        excluded_cap_mismatch_qids = []
        context_effect_qids = []

    candidate_results = _json(candidate_run_dir / "paired-results.json")
    baseline_results = _json(baseline_run_dir / "paired-results.json")
    for label, result in (("candidate", candidate_results), ("baseline", baseline_results)):
        if result.get("status") != "completed":
            raise ValueError(f"{label} run is not complete")
        if not result.get("all_generations_completed") or not result.get("all_answer_judges_scored"):
            raise ValueError(f"{label} run has incomplete generations or Judge scores")

    candidate_rows = _by_qid(candidate_results["results"], name="candidate result")
    baseline_rows = _by_qid(baseline_results["results"], name="baseline result")
    if set(candidate_rows) != set(qids) or set(baseline_rows) != set(qids):
        raise ValueError("result question IDs differ from the frozen case set")

    pair_rows: list[dict[str, Any]] = []
    candidate_pace_judges: list[Mapping[str, Any]] = []
    baseline_reme_judges: list[Mapping[str, Any]] = []
    for qid in qids:
        candidate_pace = candidate_rows[qid]["PACE"]
        candidate_reme = candidate_rows[qid]["ReMe"]
        baseline_reme = baseline_rows[qid]["ReMe"]
        for label, row, model_key in (
            ("candidate PACE generation", candidate_pace["generation"], "generation_model"),
            ("candidate PACE Judge", candidate_pace["judge"], "judge_model"),
            ("baseline ReMe generation", baseline_reme["generation"], "generation_model"),
            ("baseline ReMe Judge", baseline_reme["judge"], "judge_model"),
        ):
            if row.get("response_model") != candidate_protocol[model_key]:
                raise ValueError(f"{label} model readback mismatch for {qid}")
        if candidate_pace["generation"].get("messages_sha256") != candidate_cases[qid]["generation_messages_sha256"]["PACE"]:
            raise ValueError(f"candidate PACE output hash mismatch for {qid}")
        if baseline_reme["generation"].get("messages_sha256") != baseline_cases[qid]["generation_messages_sha256"]["ReMe"]:
            raise ValueError(f"baseline ReMe output hash mismatch for {qid}")
        if candidate_reme["generation"].get("messages_sha256") != baseline_reme["generation"].get("messages_sha256"):
            raise ValueError(f"candidate ReMe generation was not reused from baseline for {qid}")
        if candidate_reme["answer"] != baseline_reme["answer"]:
            raise ValueError(f"candidate ReMe answer differs from the frozen baseline for {qid}")
        if candidate_reme["judge"].get("score") != baseline_reme["judge"].get("score"):
            raise ValueError(f"candidate ReMe Judge result differs from the frozen baseline for {qid}")
        if candidate_pace["judge"].get("status") != "scored" or baseline_reme["judge"].get("status") != "scored":
            raise ValueError(f"missing complete PACE or ReMe Judge score for {qid}")
        candidate_pace_judges.append(candidate_pace)
        baseline_reme_judges.append(baseline_reme)
        pair_rows.append(
            {
                "question_id": qid,
                "question_type": candidate_rows[qid].get("question_type"),
                "difficulty": candidate_rows[qid].get("difficulty"),
                "PACE": candidate_pace,
                "ReMe": baseline_reme,
            }
        )

    if pace_reference_run_dir is not None:
        candidate_pace_rows: list[Mapping[str, Any]] = []
        reference_pace_rows: list[Mapping[str, Any]] = []
        for qid in context_effect_qids:
            candidate_pace = candidate_rows[qid]["PACE"]
            reference_pace = reference_rows[qid]["PACE"]
            if candidate_pace["generation"].get("response_model") != candidate_protocol["generation_model"]:
                raise ValueError(f"candidate PACE model readback mismatch in context effect for {qid}")
            if reference_pace["generation"].get("response_model") != reference_protocol["generation_model"]:
                raise ValueError(f"PACE reference model readback mismatch for {qid}")
            if candidate_pace["judge"].get("status") != "scored" or reference_pace["judge"].get("status") != "scored":
                raise ValueError(f"missing complete PACE context-effect Judge score for {qid}")
            if candidate_pace["judge"].get("response_model") != candidate_protocol["judge_model"]:
                raise ValueError(f"candidate PACE Judge model readback mismatch in context effect for {qid}")
            if reference_pace["judge"].get("response_model") != reference_protocol["judge_model"]:
                raise ValueError(f"PACE reference Judge model readback mismatch for {qid}")
            if reference_pace["generation"].get("messages_sha256") != reference_cases[qid]["generation_messages_sha256"]["PACE"]:
                raise ValueError(f"PACE reference generation hash mismatch for {qid}")
            candidate_pace_rows.append(candidate_pace)
            reference_pace_rows.append(reference_pace)
        pace_context_effect = {
            "reference_run": str(pace_reference_run_dir),
            "reference_results_sha256": _sha256_file(pace_reference_run_dir / "paired-results.json"),
            "validation": {
                "same_question_ids": True,
                "same_pace_prompt_and_model": True,
                "pace_selected_context_changed_questions": len(pace_context_changed_qids),
                "pace_selected_context_changed_question_ids": pace_context_changed_qids,
                "pace_rendered_generation_messages_changed_questions": len(pace_generation_messages_changed_qids),
                "pace_rendered_generation_messages_changed_question_ids": pace_generation_messages_changed_qids,
                "excluded_generation_cap_mismatch_question_ids": excluded_cap_mismatch_qids,
                "generation_output_cap_mismatches": cap_mismatch_details,
                "generation_output_caps_match_for_included_questions": True,
                "unchanged_rendered_message_question_ids": [
                    qid for qid in qids if qid not in set(pace_generation_messages_changed_qids)
                ],
                "candidate_generation_output_cap_distribution": _cap_distribution(candidate_caps),
                "reference_generation_output_cap_distribution": _cap_distribution(reference_caps),
            },
            "paired_metrics": {
                "n_questions_scored_paired": len(context_effect_qids),
                "n_questions_expected": len(qids),
                "n_questions_excluded_for_generation_cap_mismatch": len(excluded_cap_mismatch_qids),
                "n_questions_excluded_for_no_rendered_message_change": len(qids) - len(pace_generation_messages_changed_qids),
                "question_ids_scored_paired": context_effect_qids,
                "metrics": _metric_summary(candidate_pace_rows, reference_pace_rows),
            },
        }

    candidate_claims = [
        item
        for row in candidate_pace_judges
        for item in row["judge"]["score"].get("claim_assessments", [])
    ]
    reme_claims = [
        item
        for row in baseline_reme_judges
        for item in row["judge"]["score"].get("claim_assessments", [])
    ]
    payload = {
        "artifact": "pace-only-context-variant-analysis",
        "status": "completed",
        "variant_name": str(variant_name),
        "scope": "50-question PACE context/rendering variant against frozen ReMe-v2 answers; no model requests",
        "intended_change": {
            "PACE_generation_prompt": _version(candidate_protocol, "PACE"),
            "ReMe_generation_prompt": _version(baseline_protocol, "ReMe"),
            "candidate_context_renderer": candidate_protocol.get("context_renderer_version"),
            "baseline_context_renderer": baseline_protocol.get("context_renderer_version"),
            "candidate_generation_output_cap": candidate_protocol.get("generation_max_output_tokens"),
            "baseline_generation_output_cap": baseline_protocol.get("generation_max_output_tokens"),
            "candidate_judge_output_cap": candidate_protocol.get("judge_max_output_tokens"),
            "baseline_judge_output_cap": baseline_protocol.get("judge_max_output_tokens"),
        },
        "n_questions": len(qids),
        "validation": {
            "same_question_ids": True,
            "reme_contexts_match": True,
            "reme_generation_messages_match": True,
            "reme_answers_reused_exactly": True,
            "candidate_pace_context_changed_questions": len(context_changed_qids),
            "candidate_pace_context_changed_question_ids": context_changed_qids,
            "candidate_pace_generation_messages_changed_questions": len(generation_messages_changed_qids),
            "candidate_pace_generation_messages_changed_question_ids": generation_messages_changed_qids,
            "model_readbacks_verified": True,
            "all_candidate_and_baseline_scores_complete": True,
            "generation_output_caps": {
                "candidate_ReMe_matches_baseline_ReMe": True,
                "candidate_ReMe_vs_baseline_ReMe_mismatches": [],
                "candidate_PACE_vs_baseline_ReMe_mismatches": candidate_pace_reme_cap_mismatches,
                "candidate_PACE_vs_baseline_ReMe_cap_matched_question_ids": candidate_pace_reme_cap_matched_qids,
                "candidate_PACE_output_cap_distribution": _cap_distribution(candidate_pace_caps),
                "baseline_ReMe_output_cap_distribution": _cap_distribution(baseline_reme_caps),
            },
        },
        "paired_metrics": {
            "n_questions_scored_paired": len(pair_rows),
            "n_questions_expected": len(qids),
            "metrics": _metric_summary(candidate_pace_judges, baseline_reme_judges),
            "claim_support": {
                "PACE": claim_assessment_summary(candidate_claims),
                "ReMe": claim_assessment_summary(reme_claims),
            },
            "expressed_unsupported": {
                "PACE": sum(item.get("verdict") == "expressed_unsupported" for item in candidate_claims),
                "ReMe": sum(item.get("verdict") == "expressed_unsupported" for item in reme_claims),
            },
            "generation_cap_matched_sensitivity": {
                "n_questions_scored_paired": len(candidate_pace_reme_cap_matched_qids),
                "n_questions_expected": len(qids),
                "excluded_question_ids": [
                    item["question_id"] for item in candidate_pace_reme_cap_mismatches
                ],
                "metrics": _metric_summary(
                    [candidate_rows[qid]["PACE"] for qid in candidate_pace_reme_cap_matched_qids],
                    [baseline_rows[qid]["ReMe"] for qid in candidate_pace_reme_cap_matched_qids],
                ),
            },
        },
        "pace_context_effect": pace_context_effect,
        "source_runs": {
            "candidate": str(candidate_run_dir),
            "candidate_results_sha256": _sha256_file(candidate_run_dir / "paired-results.json"),
            "candidate_cases_sha256": _sha256_file(candidate_run_dir / "cases.jsonl"),
            "baseline": str(baseline_run_dir),
            "baseline_results_sha256": _sha256_file(baseline_run_dir / "paired-results.json"),
            "baseline_cases_sha256": _sha256_file(baseline_run_dir / "cases.jsonl"),
        },
        "limitations": [
            "LLM-as-Judge is not expert adjudication.",
            "This measures single-turn answer quality, not ReMe memory write/index/search/read lifecycle behavior.",
            "The 50-question result does not establish general superiority beyond this frozen dataset.",
        ],
        "results": pair_rows,
    }
    if out_path is not None:
        out_path = Path(out_path)
        if out_path.exists():
            raise FileExistsError(f"refusing to overwrite context variant analysis: {out_path}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload

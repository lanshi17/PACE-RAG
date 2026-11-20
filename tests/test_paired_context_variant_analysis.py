from __future__ import annotations

import json

import pytest

from benchmark.pace_research.paired_framework_run import _canonical_sha256
from benchmark.pace_research.paired_context_variant_analysis import analyze_context_variant


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.name.endswith(".jsonl"):
        path.write_text("".join(json.dumps(row) + "\n" for row in value), encoding="utf-8")
    else:
        path.write_text(json.dumps(value), encoding="utf-8")


def _run(
    run_dir,
    *,
    candidate: bool,
    pace_prompt: str = "pace-v4-evidence-linked-completeness",
    generation_cap: int = 1400,
    pace_cap_overrides: dict[str, int] | None = None,
    renderer_only: bool = False,
):
    qids = [f"Q{i:02d}" for i in range(50)]
    prompt_versions = {"PACE": pace_prompt, "ReMe": "pace-v2"}
    spec = {
        "dataset_sha256": "dataset",
        "question_ids_sha256": _canonical_sha256(qids),
        "generation_model": "gpt-4.1-mini",
        "judge_model": "gpt-5",
        "judge_reasoning_effort": "low",
        "judge_mode": "fixed-rubric",
        "judge_system_prompt_sha256": "judge",
        "safety_system_prompt_sha256": "safety",
        "context_renderer_version": "grouped" if candidate else "common",
        "generation_max_output_tokens": generation_cap,
        "judge_max_output_tokens": 3000,
        "safety_max_output_tokens": 1200,
        "token_budget": 8192,
        "tokenizer": "o200k_base",
        "route": "https://linxi.chat/v1",
        "provider": "openai",
        "generation_prompt_version": "arm-specific",
        "generation_prompt_versions": prompt_versions,
        "generation_system_prompt_sha256": f"combined-{pace_prompt}",
        "generation_system_prompt_sha256_by_system": {"PACE": f"sha-{pace_prompt}", "ReMe": "sha-pace-v2"},
    }
    cases = []
    records = []
    for qid in qids:
        remectx = [{"anchor_id": 1, "source_id": "R", "text": "ReMe evidence"}]
        pacectx = [{
            "candidate_id": 8,
            "fragment_id": "8:0",
            "source_id": "P",
            "text": "PACE grouped" if candidate and not renderer_only else "PACE evidence",
        }]
        hashes = {"PACE": f"{qid}-pace-{pace_prompt}-{'grouped' if candidate else 'base'}", "ReMe": f"{qid}-reme"}
        cases.append({
            "question_id": qid,
            "question": f"Question {qid}",
            "question_type": "measurement_standard",
            "difficulty": "L1",
            "systems": {"PACE": pacectx, "ReMe": remectx},
            "generation_messages_sha256": hashes,
        })
        row = {"question_id": qid, "question_type": "measurement_standard", "difficulty": "L1"}
        for system, score in (("PACE", 0.8 if candidate else 0.7), ("ReMe", 0.75)):
            row[system] = {
                "answer": f"{system} answer {qid}",
                "generation": {"response_model": "gpt-4.1-mini", "messages_sha256": hashes[system]},
                "judge": {
                    "status": "scored",
                    "response_model": "gpt-5",
                    "score": {
                        "scores": {k: score for k in ("faithfulness", "answer_relevance", "completeness", "answer_correctness")},
                        "claim_assessments": [],
                    },
                },
            }
        records.append(row)
    _write(run_dir / "protocol.json", {"protocol": spec})
    _write(run_dir / "preflight.json", {"external_requests": 0})
    _write(run_dir / "cases.jsonl", cases)
    _write(run_dir / "paired-results.json", {
        "status": "completed",
        "all_generations_completed": True,
        "all_answer_judges_scored": True,
        "results": records,
    })
    generation_rows = []
    ledger_rows = []
    seq = 0
    for qid in qids:
        for system in ("PACE", "ReMe"):
            cap = (pace_cap_overrides or {}).get(qid, 1400) if system == "PACE" else 1400
            generation_rows.append({
                "question_id": qid,
                "system": system,
                "origin": "generated",
                "status": "response_received",
                "answer_status": "completed",
                "ledger_seq": seq,
            })
            ledger_rows.append({
                "seq": seq,
                "event": "reserve",
                "kind": "generate",
                "meta": {"system": system, "max_output_tokens": cap},
            })
            seq += 1
    _write(run_dir / "generation.jsonl", generation_rows)
    _write(run_dir / "budget-ledger.jsonl", ledger_rows)


def test_context_variant_pairs_candidate_pace_with_frozen_reme(tmp_path):
    baseline, candidate = tmp_path / "baseline", tmp_path / "candidate"
    _run(baseline, candidate=False)
    _run(candidate, candidate=True)

    result = analyze_context_variant(
        candidate_run_dir=candidate,
        baseline_run_dir=baseline,
        variant_name="source-grouped-fragments-v1",
    )

    assert result["n_questions"] == 50
    assert result["validation"]["reme_contexts_match"] is True
    assert result["validation"]["reme_generation_messages_match"] is True
    assert result["paired_metrics"]["metrics"]["four_axis_mean"]["mean_paired_difference_pace_minus_reme"] == pytest.approx(0.05)


def test_context_variant_rejects_reme_context_drift(tmp_path):
    baseline, candidate = tmp_path / "baseline", tmp_path / "candidate"
    _run(baseline, candidate=False)
    _run(candidate, candidate=True)
    cases_path = candidate / "cases.jsonl"
    cases = [json.loads(line) for line in cases_path.read_text().splitlines()]
    cases[0]["systems"]["ReMe"][0]["text"] = "drifted"
    _write(cases_path, cases)

    with pytest.raises(ValueError, match="ReMe evidence context mismatch"):
        analyze_context_variant(candidate_run_dir=candidate, baseline_run_dir=baseline, variant_name="test")


def test_context_variant_rejects_unscored_or_model_mismatched_candidate(tmp_path):
    baseline, candidate = tmp_path / "baseline", tmp_path / "candidate"
    _run(baseline, candidate=False)
    _run(candidate, candidate=True)
    results_path = candidate / "paired-results.json"
    results = json.loads(results_path.read_text())
    results["results"][0]["PACE"]["judge"]["status"] = "incomplete_response"
    _write(results_path, results)

    with pytest.raises(ValueError, match="missing complete PACE or ReMe Judge score"):
        analyze_context_variant(candidate_run_dir=candidate, baseline_run_dir=baseline, variant_name="test")


def test_context_variant_allows_pace_prompt_change_when_reme_prompt_is_frozen(tmp_path):
    baseline, candidate = tmp_path / "baseline", tmp_path / "candidate"
    _run(baseline, candidate=False, pace_prompt="pace-v2")
    _run(candidate, candidate=True, pace_prompt="pace-v4-evidence-linked-completeness")

    result = analyze_context_variant(candidate_run_dir=candidate, baseline_run_dir=baseline, variant_name="test")

    assert result["intended_change"]["PACE_generation_prompt"] == "pace-v4-evidence-linked-completeness"
    assert result["intended_change"]["ReMe_generation_prompt"] == "pace-v2"


def test_context_variant_reports_pace_only_context_effect(tmp_path):
    baseline, candidate, reference = tmp_path / "baseline", tmp_path / "candidate", tmp_path / "reference"
    _run(baseline, candidate=False, pace_prompt="pace-v2")
    _run(candidate, candidate=True, pace_prompt="pace-v4-evidence-linked-completeness")
    _run(reference, candidate=False, pace_prompt="pace-v4-evidence-linked-completeness")

    result = analyze_context_variant(
        candidate_run_dir=candidate,
        baseline_run_dir=baseline,
        pace_reference_run_dir=reference,
        variant_name="test",
    )

    assert result["pace_context_effect"]["validation"]["same_question_ids"] is True
    assert result["pace_context_effect"]["validation"]["same_pace_prompt_and_model"] is True
    assert result["pace_context_effect"]["validation"]["pace_selected_context_changed_questions"] == 50
    assert result["pace_context_effect"]["validation"]["pace_rendered_generation_messages_changed_questions"] == 50
    assert result["pace_context_effect"]["paired_metrics"]["metrics"]["four_axis_mean"]["mean_paired_difference_pace_minus_reme"] == pytest.approx(0.1)


def test_context_variant_audits_and_excludes_per_question_generation_cap_mismatch(tmp_path):
    baseline, candidate, reference = tmp_path / "baseline", tmp_path / "candidate", tmp_path / "reference"
    _run(baseline, candidate=False)
    _run(candidate, candidate=True, generation_cap=2500, pace_cap_overrides={"Q00": 2500})
    _run(reference, candidate=False)

    result = analyze_context_variant(
        candidate_run_dir=candidate,
        baseline_run_dir=baseline,
        pace_reference_run_dir=reference,
        variant_name="test-cap-mismatch",
    )

    assert result["validation"]["generation_output_caps"]["candidate_ReMe_matches_baseline_ReMe"] is True
    assert result["validation"]["generation_output_caps"]["candidate_PACE_vs_baseline_ReMe_mismatches"] == [
        {"question_id": "Q00", "candidate_PACE": 2500, "baseline_ReMe": 1400}
    ]
    context_effect = result["pace_context_effect"]
    assert context_effect["validation"]["excluded_generation_cap_mismatch_question_ids"] == ["Q00"]
    assert context_effect["validation"]["generation_output_cap_mismatches"] == [
        {"question_id": "Q00", "candidate_PACE": 2500, "PACE_reference": 1400}
    ]
    assert context_effect["paired_metrics"]["n_questions_scored_paired"] == 49
    assert context_effect["paired_metrics"]["n_questions_excluded_for_generation_cap_mismatch"] == 1
    assert result["paired_metrics"]["generation_cap_matched_sensitivity"]["n_questions_scored_paired"] == 49


def test_context_variant_distinguishes_renderer_change_from_selection_change(tmp_path):
    baseline, candidate, reference = tmp_path / "baseline", tmp_path / "candidate", tmp_path / "reference"
    _run(baseline, candidate=False)
    _run(candidate, candidate=True, renderer_only=True)
    _run(reference, candidate=False)

    result = analyze_context_variant(
        candidate_run_dir=candidate,
        baseline_run_dir=baseline,
        pace_reference_run_dir=reference,
        variant_name="renderer-only",
    )

    validation = result["pace_context_effect"]["validation"]
    assert validation["pace_selected_context_changed_questions"] == 0
    assert validation["pace_rendered_generation_messages_changed_questions"] == 50

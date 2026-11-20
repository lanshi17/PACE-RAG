from __future__ import annotations

import json

from benchmark.pace_research.paired_framework_run import _canonical_sha256
from benchmark.pace_research.prompt_pair_ablation import build_paired_prompt_ablation


def _write(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    if path.name.endswith(".jsonl"):
        path.write_text("".join(json.dumps(row) + "\n" for row in value), encoding="utf-8")
    else:
        path.write_text(json.dumps(value), encoding="utf-8")


def _run_fixture(run_dir, *, prompt, pace_score, reme_score):
    qids = [f"Q{i:02d}" for i in range(50)]
    spec = {
        "dataset_sha256": "dataset",
        "question_ids_sha256": _canonical_sha256(qids),
        "generation_model": "gpt-4.1-mini",
        "judge_model": "gpt-5",
        "judge_reasoning_effort": "low",
        "judge_mode": "fixed-rubric",
        "judge_system_prompt_sha256": "judge-prompt",
        "safety_system_prompt_sha256": "safety-prompt",
        "context_renderer_version": "common-evidence-v1",
        "token_budget": 8192,
        "tokenizer": "o200k_base",
        "route": "https://linxi.chat/v1",
        "provider": "openai",
        "generation_prompt_version": "pace-v2" if prompt == "pace-v2" else "arm-specific",
        "generation_prompt_versions": {"PACE": prompt, "ReMe": "pace-v2"},
        "generation_system_prompt_sha256": f"{prompt}-sha",
        "generation_system_prompt_sha256_by_system": {
            "PACE": f"{prompt}-sha",
            "ReMe": "pace-v2-sha",
        },
    }
    cases = []
    results = []
    for qid in qids:
        contexts = {
            "PACE": [{"source_id": "S1", "text": "same PACE evidence"}],
            "ReMe": [{"source_id": "S2", "text": "same ReMe evidence"}],
        }
        messages = {"PACE": f"{qid}-{prompt}-p", "ReMe": f"{qid}-{prompt}-r"}
        cases.append({
            "question_id": qid,
            "question": f"Question {qid}",
            "question_type": "measurement_standard",
            "difficulty": "L1",
            "systems": contexts,
            "generation_messages_sha256": messages,
        })
        result_row = {"question_id": qid, "question_type": "measurement_standard", "difficulty": "L1"}
        for system, answer_score in (("PACE", pace_score), ("ReMe", reme_score)):
            result_row[system] = {
                "answer": f"answer {system} {qid}",
                "generation": {
                    "response_model": "gpt-4.1-mini",
                    "messages_sha256": messages[system],
                },
                "judge": {
                    "status": "scored",
                    "response_model": "gpt-5",
                    "score": {
                        "scores": {
                            "faithfulness": answer_score,
                            "answer_relevance": answer_score,
                            "completeness": answer_score,
                            "answer_correctness": answer_score,
                        },
                        "claim_assessments": [],
                    },
                },
            }
        results.append(result_row)
    _write(run_dir / "protocol.json", {"protocol": spec})
    _write(run_dir / "preflight.json", {"external_requests": 0})
    _write(run_dir / "cases.jsonl", cases)
    _write(run_dir / "paired-results.json", {
        "status": "completed",
        "all_generations_completed": True,
        "all_answer_judges_scored": True,
        "results": results,
    })


def test_ablation_pairs_only_matching_contexts_models_and_questions(tmp_path):
    candidate = tmp_path / "candidate"
    baseline = tmp_path / "baseline"
    _run_fixture(candidate, prompt="pace-v3-completeness", pace_score=0.9, reme_score=0.9)
    _run_fixture(baseline, prompt="pace-v2", pace_score=0.7, reme_score=0.8)

    result = build_paired_prompt_ablation(pace_run_dir=candidate, reme_run_dir=baseline)

    assert result["n_questions"] == 50
    assert result["pace_prompt_effect"]["metrics"]["completeness"]["mean_paired_difference_pace_minus_reme"] == 0.2
    assert result["paired_metrics"]["metrics"]["four_axis_mean"]["mean_paired_difference_pace_minus_reme"] == 0.1


def test_ablation_accepts_arm_specific_v4_protocol(tmp_path):
    candidate = tmp_path / "candidate"
    baseline = tmp_path / "baseline"
    _run_fixture(candidate, prompt="pace-v4-evidence-linked-completeness", pace_score=0.9, reme_score=0.9)
    _run_fixture(baseline, prompt="pace-v2", pace_score=0.7, reme_score=0.8)

    result = build_paired_prompt_ablation(pace_run_dir=candidate, reme_run_dir=baseline)

    assert result["intended_change"]["PACE_generation_prompt"] == "pace-v4-evidence-linked-completeness"
    assert result["pace_prompt_effect"]["candidate_prompt"] == "pace-v4-evidence-linked-completeness"


def test_ablation_accepts_registered_v5_candidate_prompt(tmp_path):
    candidate = tmp_path / "candidate"
    baseline = tmp_path / "baseline"
    _run_fixture(candidate, prompt="pace-v5-evidence-linked-concise", pace_score=0.9, reme_score=0.9)
    _run_fixture(baseline, prompt="pace-v2", pace_score=0.7, reme_score=0.8)

    result = build_paired_prompt_ablation(pace_run_dir=candidate, reme_run_dir=baseline)

    assert result["intended_change"]["PACE_generation_prompt"] == "pace-v5-evidence-linked-concise"


def test_ablation_accepts_registered_v6_atomic_coverage_candidate(tmp_path):
    candidate = tmp_path / "candidate"
    baseline = tmp_path / "baseline"
    _run_fixture(candidate, prompt="pace-v6-atomic-evidence-coverage", pace_score=0.9, reme_score=0.9)
    _run_fixture(baseline, prompt="pace-v2", pace_score=0.7, reme_score=0.8)

    result = build_paired_prompt_ablation(pace_run_dir=candidate, reme_run_dir=baseline)

    assert result["intended_change"]["PACE_generation_prompt"] == "pace-v6-atomic-evidence-coverage"


def test_ablation_rejects_any_evidence_context_change(tmp_path):
    candidate = tmp_path / "candidate"
    baseline = tmp_path / "baseline"
    _run_fixture(candidate, prompt="pace-v3-completeness", pace_score=0.9, reme_score=0.9)
    _run_fixture(baseline, prompt="pace-v2", pace_score=0.7, reme_score=0.8)
    cases_path = baseline / "cases.jsonl"
    cases = [json.loads(line) for line in cases_path.read_text().splitlines()]
    cases[0]["systems"]["PACE"][0]["text"] = "changed evidence"
    _write(cases_path, cases)

    try:
        build_paired_prompt_ablation(pace_run_dir=candidate, reme_run_dir=baseline)
    except ValueError as exc:
        assert "evidence context mismatch" in str(exc)
    else:
        raise AssertionError("evidence context mismatch must fail closed")

"""Smoke tests for the PACE-RAG EvalKit integration."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from evalkit.core import ComponentRegistry, load_project
from pace_rag_eval import register_components
from pace_rag_eval.experiment_plan import (
    expand_run_specs,
    load_plan,
    paired_contrast_stats,
    validate_plan,
)
from pace_rag_eval.prenatal_eval import (
    SUPPORTED_ARMS,
    budget_compliance,
    context_precision,
    context_recall,
    coverage_at_k,
    evaluate,
    gold_source_recall,
    load_samples,
    miss_at_k,
)

ROOT = Path(__file__).resolve().parent.parent
REPO = ROOT.parent


def test_project_manifest_and_data_load() -> None:
    project = load_project(ROOT / "evalkit.yaml")

    assert project.name == "pace-rag-eval"
    assert project.plugin == "pace_rag_eval"
    assert project.script == "src/pace_rag_eval/prenatal_eval.py"
    assert project.test == "target_predict"
    assert project.data.dataset == "pace_rag_eval_prenatal_qa"
    assert project.target.target == "pace_rag_eval_offline_selector"
    assert project.scoring.evaluator == "pace_rag_eval_retrieval_evaluator"
    assert project.data.config is not None
    assert project.data.config["dataset_id"] == "prenatal-qa-unified62-seed42"
    assert project.target.config is not None
    assert (REPO / project.target.config["snapshot"] / "retrieval.jsonl").is_file()


def test_plugin_registers_components() -> None:
    registry = ComponentRegistry()
    records = register_components(registry)
    kinds = {record.kind for record in records}
    assert {"dataset", "target", "metric", "evaluator"}.issubset(kinds)


def test_dataset_loads_manifest_verified_prenatal_questions() -> None:
    samples = load_samples()

    assert len(samples) == 62
    assert len({sample.sample_id for sample in samples}) == 62
    first = samples[0]
    assert first.sample_id == "PU-L3-PRE007"
    assert "question" in first.input
    assert "gold_answer" not in first.input
    assert first.reference and "gold_sources" in first.reference
    assert first.metadata["dataset_id"] == "prenatal-qa-unified62-seed42"


def test_retrieval_evaluator_scores_selected_gold_source() -> None:
    record = SimpleNamespace(
        prediction={
            "contexts": [
                {"anchor_id": 1, "source_id": "GUIDE-A", "text": "evidence text"},
            ],
            "tokens": 10,
            "token_budget": 100,
            "k": 16,
            "within_budget": True,
        },
        reference={
            "gold_sources": [{"guide": "GUIDE-A"}],
            "must_have_statements": [],
        },
    )

    assert context_precision(record)["score"] == pytest.approx(1.0)
    assert context_recall(record)["score"] == pytest.approx(1.0)
    assert coverage_at_k(record)["score"] == pytest.approx(1.0)
    assert miss_at_k(record)["score"] == pytest.approx(0.0)
    assert gold_source_recall(record)["score"] == pytest.approx(1.0)
    assert budget_compliance(record)["score"] == pytest.approx(1.0)
    results = evaluate(record)
    assert len(results) == 6


def test_budget_compliance_rejects_over_budget_prediction() -> None:
    record = SimpleNamespace(
        prediction={
            "contexts": [{"anchor_id": 1, "source_id": "GUIDE-A", "text": "x"}],
            "tokens": 101,
            "token_budget": 100,
            "k": 16,
            "within_budget": False,
        },
        reference={"gold_sources": [{"guide": "GUIDE-A"}], "must_have_statements": []},
    )

    assert budget_compliance(record)["score"] == pytest.approx(0.0)


def test_experiment_plan_expands_coupled_stages_and_reuses_shared_baseline() -> None:
    plan = load_plan(ROOT / "experiments" / "plan.yaml")

    assert plan["scope"]["evidence_status"] == "development_reuse"
    assert plan["scope"]["confirmatory_claim_allowed"] is False
    assert SUPPORTED_ARMS == ("A00", "A10", "A01", "A11", "S_mmr")

    specs, stage_experiments = expand_run_specs(plan)
    assert len(specs) == 9
    assert set(stage_experiments["S1_H1_factorial"]) == {"A00", "A10", "A01", "A11"}
    assert set(stage_experiments["S2_budget_screen"]) == {
        "A00_k8", "A11_k8", "A00_src1", "A11_src1",
    }
    assert stage_experiments["S3_mmr_comparison"]["A11"] == (
        stage_experiments["S1_H1_factorial"]["A11"]
    )
    exploratory = next(stage for stage in plan["stages"] if stage["id"] == "S2_budget_screen")
    assert exploratory["kind"] == "exploratory"
    assert exploratory["exploratory_slices"]["contrasts"] == [
        "A11_vs_A00_at_k8", "A11_vs_A00_at_src1",
    ]


def test_plan_guard_rejects_confirmatory_claim_on_development_data() -> None:
    plan = load_plan(ROOT / "experiments" / "plan.yaml")
    plan["scope"]["confirmatory_claim_allowed"] = True

    with pytest.raises(ValueError, match="confirmatory"):
        validate_plan(plan)


def test_paired_contrast_uses_common_paired_samples() -> None:
    per_experiment = {
        "A00": {"q1": 0.2, "q2": 0.4},
        "A11": {"q1": 0.6, "q2": 0.4},
    }

    stats = paired_contrast_stats(
        per_experiment,
        {"A11": 1.0, "A00": -1.0},
        n_boot=200,
        seed=42,
    )

    assert stats["n"] == 2
    assert stats["mean_diff"] == pytest.approx(0.2)
    assert stats["improved"] == 1
    assert stats["ties"] == 1
    assert stats["ci95"][0] <= stats["mean_diff"] <= stats["ci95"][1]

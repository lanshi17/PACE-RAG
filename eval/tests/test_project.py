"""Smoke tests for the PACE-RAG EvalKit integration."""

from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

import pytest

from evalkit.core import ComponentRegistry, load_project
from evalkit.core.plan import (
    PlanSpec,
    expand_plan_experiments,
    load_plan,
    validate_plan_references,
)
from pace_rag_eval import register_components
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
    assert {"dataset", "target", "test", "metric", "evaluator"}.issubset(kinds)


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


def test_experiment_plan_uses_standard_evalkit_plan_spec() -> None:
    plan = load_plan(ROOT / "configs" / "plan.yaml")
    validate_plan_references(plan)

    assert plan.schema_version == "1.0.0"
    assert plan.plan_id == "pace-rag-experiment-program-v1"
    assert plan.project == "../evalkit.yaml"
    assert plan.strict_lock is True
    assert SUPPORTED_ARMS == ("A00", "A10", "A01", "A11", "S_mmr")

    active = {
        stage_id: stage
        for stage_id, stage in plan.stages.items()
        if stage.status == "active"
    }
    assert set(active) == {
        "S1_H1_factorial",
        "S2_budget_screen",
        "S3_mmr_comparison",
    }
    for stage in active.values():
        assert stage.claim_scope == "development_reuse"
        assert stage.resolved_confirmatory_allowed() is False

    expanded = expand_plan_experiments(plan)
    assert len(expanded) == 9
    by_stage: dict[str, set[str]] = {}
    for item in expanded:
        by_stage.setdefault(item.stage_id, set()).add(item.experiment_id)
    assert by_stage["S1_H1_factorial"] == {
        "S1_A00",
        "S1_A10",
        "S1_A01",
        "S1_A11",
    }
    assert by_stage["S2_budget_screen"] == {
        "S2_A00_k8",
        "S2_A11_k8",
        "S2_A00_src1",
        "S2_A11_src1",
    }
    assert by_stage["S3_mmr_comparison"] == {"S3_S_mmr"}

    arms = {
        item.experiment_id: item.spec.target_config["arm"]
        for item in expanded
    }
    assert set(arms.values()) == set(SUPPORTED_ARMS)
    assert plan.contrasts["S3_S_mmr_vs_A11"].baseline == "S1_A11"

    blocked = plan.stages["M1_confirmatory_H2"]
    assert blocked.status == "blocked"
    assert blocked.claim_scope == "confirmatory"
    assert blocked.resolved_confirmatory_allowed() is False
    assert {
        plan.stages[stage_id].status
        for stage_id in (
            "X1_external_E1_E2_E3",
            "X2_controlled_E4_E5",
            "X3_reliability_E6_E7",
        )
    } == {"external"}


def test_plan_guard_rejects_confirmatory_claim_on_development_data() -> None:
    plan = load_plan(ROOT / "configs" / "plan.yaml")
    payload = plan.model_dump(mode="python")
    payload["stages"]["S1_H1_factorial"]["confirmatory_allowed"] = True

    with pytest.raises(ValueError, match="confirmatory"):
        PlanSpec.model_validate(payload)

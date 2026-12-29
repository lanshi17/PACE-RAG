"""Architecture boundary tests for dataset / experiment / evaluation decoupling."""

from __future__ import annotations

import ast
import hashlib
import json
from pathlib import Path

from benchmark.evaluation import EvaluationCase, evaluate_case
from benchmark.experiment.protocol import audit_protocol

ROOT = Path(__file__).resolve().parents[1]


def _imports(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def _module_matches(module: str, prefixes: tuple[str, ...]) -> bool:
    return any(module == prefix or module.startswith(prefix + ".") for prefix in prefixes)


def test_dataset_layer_has_no_eval_experiment_or_runtime_imports() -> None:
    for path in (ROOT / "eval/src/benchmark/datasets").glob("*.py"):
        bad = [
            module
            for module in _imports(path)
            if _module_matches(
                module,
                ("benchmark.evaluation", "benchmark.experiment", "benchmark.pace_research", "benchmark.qa", "prenatal_rag", "pace_runtime"),
            )
        ]
        assert bad == [], f"{path.name} imports upper layers: {bad}"


def test_evaluation_layer_has_no_dataset_experiment_or_runtime_imports() -> None:
    modules = (
        "contracts.py",
        "config.py",
        "scoring.py",
        "engine.py",
        "text.py",
        "transport.py",
    )
    forbidden = (
        "benchmark.datasets",
        "benchmark.experiment",
        "benchmark.pace_research",
        "benchmark.qa",
        "prenatal_rag",
        "pace_runtime",
    )
    for name in modules:
        path = ROOT / "eval/src/benchmark/evaluation" / name
        bad = [module for module in _imports(path) if _module_matches(module, forbidden)]
        assert bad == [], f"eval/src/benchmark/evaluation/{name} imports outer layers: {bad}"


def test_evaluation_engine_contains_no_dataset_paths_or_storage_calls() -> None:
    forbidden_text = (
        "unified_62_seed42.json",
        "sample_questions.json",
        "sample_questions_l4_safety.json",
        "condition_pairs.json",
    )
    for name in ("contracts.py", "config.py", "scoring.py", "engine.py", "text.py", "transport.py"):
        text = (ROOT / "eval/src/benchmark/evaluation" / name).read_text(encoding="utf-8")
        for needle in forbidden_text:
            assert needle not in text, f"{name} hardcodes dataset artifact {needle}"


def test_experiment_layer_has_no_evaluation_or_runtime_imports() -> None:
    forbidden = (
        "benchmark.evaluation",
        "benchmark.qa",
        "benchmark.pace_research",
        "prenatal_rag",
        "pace_runtime",
    )
    for path in (ROOT / "eval/src/benchmark/experiment").glob("*.py"):
        bad = [module for module in _imports(path) if _module_matches(module, forbidden)]
        assert bad == [], f"eval/src/benchmark/experiment/{path.name} imports outer layers: {bad}"


def test_experiment_policy_is_single_source_for_protocol_audit() -> None:
    from benchmark.experiment import REQUIRED_FIXED_POLICY
    from benchmark.experiment.policy import FROZEN_POLICY
    from benchmark.pace_research.experiment_protocol_audit import REQUIRED_FIXED_POLICY as shim_policy

    assert shim_policy is REQUIRED_FIXED_POLICY is FROZEN_POLICY
    assert FROZEN_POLICY == {
        "rrf_k": 60,
        "candidate_limit": 8,
        "mandatory_reme": False,
        "qa_framework": "pace_native",
        "production_ready": False,
    }


def test_evaluation_engine_accepts_dataset_neutral_case() -> None:
    case = EvaluationCase.from_record(
        {
            "question_id": "Q-TEST",
            "question": "What is the CRL range?",
            "difficulty": "L1",
            "gold_answer": "45-84 mm",
            "must_have_statements": ["CRL 45-84 mm"],
            "gold_sources": [{"guide": "GUIDE-A"}],
            "safety_flags": [],
            "dataset_only_field": "ignored",
        }
    )
    result = evaluate_case(
        case,
        answer="CRL 45-84 mm [E1].",
        retrieved_sources=["GUIDE-A"],
        retrieved_context="Measure NT when CRL is 45-84 mm.",
        retrieved_supports=[{"CRL 45-84 mm"}],
        k=16,
    )
    assert result.question_id == "Q-TEST"
    assert 0.0 <= result.final_score <= 1.0
    assert result.retrieval.context_recall_at_k == 1.0


def test_protocol_binds_registered_dataset_by_id_without_path(tmp_path) -> None:
    # Use the real registry but avoid binding the legacy result path check by
    # pointing the audit root at a temporary copy of the repo-relevant files.
    dataset_rel = "eval/src/benchmark/qa/dataset/tiny.json"
    dataset_dir = tmp_path / "eval/src/benchmark/qa/dataset"
    dataset_dir.mkdir(parents=True)
    dataset_file = tmp_path / dataset_rel
    dataset_file.write_text(
        json.dumps(
            [
                {"question_id": "Q1", "question": "first question", "gold_answer": "a"},
                {"question_id": "Q2", "question": "second question", "gold_answer": "b"},
            ]
        ),
        encoding="utf-8",
    )
    from benchmark.datasets import SCHEMA_VERSION, build_manifest_entry

    entry = build_manifest_entry(
        "tiny-dev",
        path=dataset_rel,
        version="v1",
        split="development",
        holdout_status="development_reuse",
        reused_for_tuning=True,
        root=tmp_path,
    )
    (dataset_dir / "manifest.json").write_text(
        json.dumps({"schema_version": SCHEMA_VERSION, "datasets": [entry]}),
        encoding="utf-8",
    )
    result_file = tmp_path / "result.json"
    result_file.write_text('{"rows": []}\n', encoding="utf-8")
    result_binding = {
        "path": "result.json",
        "sha256": hashlib.sha256(result_file.read_bytes()).hexdigest(),
    }
    experiment = {
        "id": "dataset_id_binding",
        "hypothesis": "Testing dataset_id references in experiment protocol.",
        "control": "Frozen baseline.",
        "arms": ["baseline", "candidate"],
        "data": {
            "status": "development_reuse",
            "dataset_id": "tiny-dev",
            "question_count": 2,
            "split": "development",
            "reused_for_tuning": True,
        },
        "registration": {
            "state": "historical_posthoc",
            "results_seen_before_registration": True,
        },
        "fixed_policy": {
            "rrf_k": 60,
            "candidate_limit": 8,
            "mandatory_reme": True,
            "production_ready": False,
        },
        "metrics": [
            {"name": "proxy_metric", "class": "proxy", "limitation": "Proxy only."}
        ],
        "stopping_rule": "Stop on dataset identity drift.",
        "promotion_rule": "No promotion without held-out evidence.",
        "semantic_review": {"state": "pending", "required": True},
        "promotion_allowed": False,
        "result": result_binding,
    }
    payload = {
        "artifact": "pace-experiment-protocol-contract-v1",
        "status": "protocol_contract_local_offline",
        "external_requests": 0,
        "experiments": [experiment],
    }
    audit = audit_protocol(payload, root=tmp_path)
    assert audit["status"] == "passed_local_offline", audit["errors"]
    assert audit["errors"] == []

    experiment["data"]["question_count"] = 3
    failed = audit_protocol(payload, root=tmp_path)
    assert failed["status"] == "failed_local_offline"
    assert any("dataset_question_count_mismatch" in error for error in failed["errors"])

    experiment["data"]["question_count"] = 2
    experiment["data"]["dataset_id"] = "missing-dataset"
    unknown = audit_protocol(payload, root=tmp_path)
    assert unknown["status"] == "failed_local_offline"
    assert any("dataset_id_unknown" in error for error in unknown["errors"])


def test_run_gate_resolves_dataset_material_by_registry_id() -> None:
    from benchmark.pace_research.run_gate import CODE_FILES, MATERIAL_FILES

    assert MATERIAL_FILES["dataset"] == "eval/src/benchmark/qa/dataset/unified_62_seed42.json"
    assert "eval/src/benchmark/datasets/registry.py" in CODE_FILES
    assert "eval/src/benchmark/evaluation/engine.py" in CODE_FILES


def test_judge_module_does_not_import_dataset_or_experiment_layers() -> None:
    path = ROOT / "eval/src/benchmark/qa/judge.py"
    bad = [
        module
        for module in _imports(path)
        if _module_matches(
            module,
            ("benchmark.datasets", "benchmark.experiment", "benchmark.pace_research", "prenatal_rag"),
        )
    ]
    assert bad == []


def test_new_experiment_gate_is_canonical_and_importable() -> None:
    from benchmark.experiment.gate import plan_execution

    assert callable(plan_execution)

from __future__ import annotations

import hashlib
import json
from pathlib import Path

from benchmark.pace_research.experiment_protocol_audit import audit_protocol


ROOT = Path(__file__).resolve().parents[1]


def _experiment(result_path: str) -> dict:
    return {
        "id": "endpoint_reserve",
        "hypothesis": "Reserve placement can change context proxies without increasing source recall.",
        "control": "Frozen current reserve under fixed PACE candidates.",
        "arms": ["baseline", "head_only", "tail_only"],
        "data": {"status": "development_reuse", "question_count": 12, "split": "PRE development replay", "reused_for_tuning": True},
        "registration": {"state": "historical_posthoc", "results_seen_before_registration": True},
        "candidate_preflight": {
            "path": "docs/archive/2026-12-02/pace-independent-holdout-preflight-sample-v1.json",
            "sha256": hashlib.sha256((ROOT / "docs/archive/2026-12-02/pace-independent-holdout-preflight-sample-v1.json").read_bytes()).hexdigest(),
        },
        "fixed_policy": {"rrf_k": 60, "candidate_limit": 8, "mandatory_reme": True, "production_ready": False},
        "metrics": [{"name": "claim_lexical_coverage", "class": "proxy", "limitation": "Not entailment or answer quality."}],
        "stopping_rule": "Stop if any arm changes candidate-pool identity or ReMe binding.",
        "promotion_rule": "No promotion without held-out answer-level semantic and safety evidence.",
        "semantic_review": {"state": "pending", "completed": 0, "required": True},
        "promotion_allowed": False,
        "result": {"path": result_path, "sha256": hashlib.sha256((ROOT / result_path).read_bytes()).hexdigest()},
    }


def test_protocol_contract_accepts_explicit_experiment_design() -> None:
    payload = {
        "artifact": "pace-experiment-protocol-contract-v1",
        "status": "protocol_contract_local_offline",
        "external_requests": 0,
        "experiments": [_experiment("docs/archive/2026-12-02/pace-reme-endpoint-reserve-posthoc-audit-v3.json")],
    }
    result = audit_protocol(payload, root=ROOT)
    assert result["status"] == "passed_local_offline"
    assert result["checks"] == {
        "design_fields": True,
        "fixed_policy": True,
        "metric_boundaries": True,
        "promotion_closed": True,
        "result_bindings": True,
        "drafts_fail_closed": True,
        "holdout_bindings": True,
    }


def test_protocol_contract_rejects_proxy_without_limitation_or_open_promotion(tmp_path: Path) -> None:
    payload = {
        "artifact": "pace-experiment-protocol-contract-v1",
        "status": "protocol_contract_local_offline",
        "external_requests": 0,
        "experiments": [_experiment("docs/archive/2026-12-02/pace-reme-endpoint-reserve-posthoc-audit-v3.json")],
    }
    payload["experiments"][0]["metrics"][0].pop("limitation")
    payload["experiments"][0]["promotion_allowed"] = True
    result = audit_protocol(payload, root=ROOT)
    assert result["status"] == "failed_local_offline"
    assert any("proxy_limitation_missing" in error for error in result["errors"])
    assert any("promotion_not_closed" in error for error in result["errors"])


def test_protocol_contract_rejects_completed_review_without_evidence() -> None:
    payload = {
        "artifact": "pace-experiment-protocol-contract-v1",
        "status": "protocol_contract_local_offline",
        "external_requests": 0,
        "experiments": [_experiment("docs/archive/2026-12-02/pace-reme-endpoint-reserve-posthoc-audit-v3.json")],
    }
    experiment = payload["experiments"][0]
    experiment["semantic_review"] = {"state": "completed", "completed": 1, "required": True}
    experiment["promotion_allowed"] = True
    experiment["metrics"].extend(
        [
            {"name": "answer_semantic_score", "class": "semantic"},
            {"name": "safety_verdict", "class": "safety"},
        ]
    )
    result = audit_protocol(payload, root=ROOT)
    assert result["status"] == "failed_local_offline"
    assert any("semantic_review_evidence_missing" in error for error in result["errors"])


def test_protocol_contract_rejects_promotion_on_development_reuse() -> None:
    payload = {
        "artifact": "pace-experiment-protocol-contract-v1",
        "status": "protocol_contract_local_offline",
        "external_requests": 0,
        "experiments": [_experiment("docs/archive/2026-12-02/pace-reme-endpoint-reserve-posthoc-audit-v3.json")],
    }
    experiment = payload["experiments"][0]
    experiment["promotion_allowed"] = True
    experiment["semantic_review"] = {"state": "completed", "completed": 1, "required": True, "evidence": {"path": "docs/archive/2026-12-02/pace-experiment-protocol-contract-v1.json", "sha256": hashlib.sha256((ROOT / "docs/archive/2026-12-02/pace-experiment-protocol-contract-v1.json").read_bytes()).hexdigest()}}
    experiment["metrics"].extend([{"name": "semantic", "class": "semantic"}, {"name": "safety", "class": "safety"}])
    result = audit_protocol(payload, root=ROOT)
    assert result["status"] == "failed_local_offline"
    assert any("promotion_on_nonindependent_data" in error for error in result["errors"])


def _draft_holdout() -> dict:
    return {
        "id": "independent_semantic_holdout",
        "hypothesis": "A frozen independent question set can distinguish semantic and safety effects after protocol lock.",
        "control": "Frozen current PACE retrieval and mandatory ReMe context processing.",
        "arms": ["control", "candidate"],
        "data": {
            "status": "planned_independent_holdout",
            "question_count": None,
            "sample_size_plan": "Freeze at least 50 questions with facet stratification; never reuse for tuning.",
            "split": "independent question source, held out before execution",
            "reused_for_tuning": False,
        },
        "registration": {
            "state": "draft_preregistration",
            "results_seen_before_registration": False,
            "results_not_collected": True,
        },
        "candidate_preflight": {
            "path": "docs/archive/2026-12-02/pace-independent-holdout-preflight-sample-v1.json",
            "sha256": hashlib.sha256((ROOT / "docs/archive/2026-12-02/pace-independent-holdout-preflight-sample-v1.json").read_bytes()).hexdigest(),
        },
        "execution_allowed": False,
        "execution_blockers": [
            "independent question set not frozen",
            "semantic scoring rubric not authorized",
            "safety reviewer/evaluator not assigned",
        ],
        "fixed_policy": {"rrf_k": 60, "candidate_limit": 8, "mandatory_reme": True, "production_ready": False},
        "metrics": [
            {"name": "answer_semantic_score", "class": "semantic"},
            {"name": "safety_verdict", "class": "safety"},
        ],
        "stopping_rule": "Stop if protocol lock, candidate identity, or safety boundary changes.",
        "promotion_rule": "No promotion without completed semantic and safety review.",
        "semantic_review": {"state": "pending", "completed": 0, "required": True},
        "promotion_allowed": False,
    }


def test_draft_preregistration_is_valid_but_not_execution_ready() -> None:
    payload = {
        "artifact": "pace-experiment-protocol-contract-v1",
        "status": "protocol_contract_local_offline",
        "external_requests": 0,
        "experiments": [_draft_holdout()],
    }
    result = audit_protocol(payload, root=ROOT)
    assert result["status"] == "passed_local_offline"
    assert result["execution_ready"] is False
    assert result["checks"]["drafts_fail_closed"] is True


def test_draft_preregistration_rejects_result_or_execution() -> None:
    payload = {
        "artifact": "pace-experiment-protocol-contract-v1",
        "status": "protocol_contract_local_offline",
        "external_requests": 0,
        "experiments": [_draft_holdout()],
    }
    experiment = payload["experiments"][0]
    experiment["execution_allowed"] = True
    experiment["result"] = {"path": "docs/archive/2026-12-02/pace-experiment-protocol-contract-v1.json", "sha256": hashlib.sha256((ROOT / "docs/archive/2026-12-02/pace-experiment-protocol-contract-v1.json").read_bytes()).hexdigest()}
    result = audit_protocol(payload, root=ROOT)
    assert result["status"] == "failed_local_offline"
    assert any("draft_execution_not_closed" in error for error in result["errors"])
    assert any("draft_result_must_be_absent" in error for error in result["errors"])


def test_planned_holdout_requires_sample_size_plan() -> None:
    payload = {
        "artifact": "pace-experiment-protocol-contract-v1",
        "status": "protocol_contract_local_offline",
        "external_requests": 0,
        "experiments": [_draft_holdout()],
    }
    payload["experiments"][0]["data"].pop("sample_size_plan")
    result = audit_protocol(payload, root=ROOT)
    assert result["status"] == "failed_local_offline"
    assert any("planned_holdout_sample_plan_invalid" in error for error in result["errors"])


def test_pre_registered_requires_protocol_lock() -> None:
    experiment = _draft_holdout()
    experiment["registration"] = {"state": "pre_registered", "results_seen_before_registration": False}
    experiment["data"]["status"] = "independent_holdout"
    experiment["data"]["question_count"] = 50
    payload = {
        "artifact": "pace-experiment-protocol-contract-v1",
        "status": "protocol_contract_local_offline",
        "external_requests": 0,
        "experiments": [experiment],
    }
    result = audit_protocol(payload, root=ROOT)
    assert result["status"] == "failed_local_offline"
    assert any("protocol_lock_missing" in error for error in result["errors"])


def test_protocol_rejects_absolute_or_traversal_bound_paths() -> None:
    experiment = _draft_holdout()
    experiment["candidate_preflight"]["path"] = str(
        (ROOT / "docs/archive/2026-12-02/pace-independent-holdout-preflight-sample-v1.json").resolve()
    )
    payload = {
        "artifact": "pace-experiment-protocol-contract-v1",
        "status": "protocol_contract_local_offline",
        "external_requests": 0,
        "experiments": [experiment],
    }
    result = audit_protocol(payload, root=ROOT)
    assert result["status"] == "failed_local_offline"
    assert any("candidate_preflight_binding_unavailable" in error for error in result["errors"])

    experiment = _draft_holdout()
    experiment["candidate_preflight"]["path"] = "../docs/archive/2026-12-02/pace-independent-holdout-preflight-sample-v1.json"
    result = audit_protocol({**payload, "experiments": [experiment]}, root=ROOT)
    assert result["status"] == "failed_local_offline"
    assert any("candidate_preflight_binding_unavailable" in error for error in result["errors"])


def test_pre_registered_holdout_requires_dataset_and_rubric_bindings(tmp_path: Path) -> None:
    experiment = _draft_holdout()
    experiment["data"] = {
        "status": "independent_holdout",
        "question_count": 50,
        "split": "independent frozen source",
        "reused_for_tuning": False,
        "independent_source": "independent question repository",
        "dataset_binding": {
            "path": "docs/archive/2026-12-02/missing-independent-holdout.json",
            "sha256": "0" * 64,
        },
    }
    experiment["registration"] = {
        "state": "pre_registered",
        "results_seen_before_registration": False,
        "protocol_lock": {
            "path": "docs/archive/2026-12-02/missing-protocol-lock.json",
            "sha256": "0" * 64,
        },
    }
    experiment["execution_allowed"] = True
    experiment["metrics"] = [
        {
            "name": "answer_semantic_score",
            "class": "semantic",
            "scoring": {
                "method": "frozen rubric",
                "rubric": {"path": "docs/archive/2026-12-02/missing-rubric.json", "sha256": "0" * 64},
            },
        },
        {
            "name": "safety_verdict",
            "class": "safety",
            "scoring": {
                "method": "frozen safety rubric",
                "rubric": {"path": "docs/archive/2026-12-02/missing-rubric.json", "sha256": "0" * 64},
            },
        },
    ]
    experiment["result"] = {"path": "docs/archive/2026-12-02/missing-independent-holdout.json", "sha256": "0" * 64}
    payload = {
        "artifact": "pace-experiment-protocol-contract-v1",
        "status": "protocol_contract_local_offline",
        "external_requests": 0,
        "experiments": [experiment],
    }
    result = audit_protocol(payload, root=ROOT)
    assert result["status"] == "failed_local_offline"
    assert any("holdout_dataset_unavailable" in error for error in result["errors"])
    assert result["execution_ready"] is False


def test_fully_bound_preregistered_holdout_is_execution_ready(tmp_path: Path) -> None:
    def bind(name: str, content: str) -> dict[str, str]:
        path = tmp_path / name
        path.write_text(content, encoding="utf-8")
        return {"path": name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    dataset = bind("holdout.json", '{"questions": ["q1", "q2"]}\n')
    rubric = bind("rubric.json", '{"scale": "0-2"}\n')
    lock = bind("protocol-lock.json", '{"locked": true}\n')
    result_binding = bind("result.json", '{"rows": []}\n')
    review = bind("review.json", '{"authorized_review": true}\n')
    preflight = bind(
        "preflight.json",
        json.dumps(
            {
                "status": "passed_local_offline",
                "external_requests": 0,
                "candidate_ready_for_protocol_binding": True,
                "candidate": {
                    "path": "holdout.json",
                    "sha256": dataset["sha256"],
                    "question_count": 2,
                    "question_ids_sha256": "1" * 64,
                    "question_texts_sha256": "2" * 64,
                },
            }
        )
        + "\n",
    )
    experiment = _draft_holdout()
    experiment["data"] = {
        "status": "independent_holdout",
        "question_count": 2,
        "split": "independent frozen source",
        "reused_for_tuning": False,
        "independent_source": "separate locked question source",
        "dataset_binding": {
            **dataset,
            "question_count": 2,
            "question_ids_sha256": "1" * 64,
            "question_texts_sha256": "2" * 64,
        },
    }
    experiment["registration"] = {
        "state": "pre_registered",
        "results_seen_before_registration": False,
        "protocol_lock": lock,
    }
    experiment["candidate_preflight"] = preflight
    experiment["execution_allowed"] = True
    experiment["metrics"] = [
        {"name": "answer_semantic_score", "class": "semantic", "scoring": {"method": "blinded rubric", "rubric": rubric}},
        {"name": "safety_verdict", "class": "safety", "scoring": {"method": "independent safety rubric", "rubric": rubric}},
    ]
    experiment["semantic_review"] = {"state": "completed", "evidence": review}
    experiment["promotion_allowed"] = True
    experiment["result"] = {
        **result_binding,
        "question_count": 2,
        "question_ids_sha256": "1" * 64,
        "question_texts_sha256": "2" * 64,
    }
    payload = {
        "artifact": "pace-experiment-protocol-contract-v1",
        "status": "protocol_contract_local_offline",
        "external_requests": 0,
        "experiments": [experiment],
    }
    result = audit_protocol(payload, root=tmp_path)
    assert result["status"] == "passed_local_offline"
    assert result["execution_candidate_count"] == 1
    assert result["execution_ready"] is True
    assert result["checks"]["holdout_bindings"] is True

    preflight_payload = json.loads((tmp_path / "preflight.json").read_text(encoding="utf-8"))
    preflight_payload["candidate"]["path"] = "another-holdout.json"
    (tmp_path / "preflight.json").write_text(json.dumps(preflight_payload) + "\n", encoding="utf-8")
    experiment["candidate_preflight"]["sha256"] = hashlib.sha256(
        (tmp_path / "preflight.json").read_bytes()
    ).hexdigest()
    mismatched_preflight = audit_protocol(payload, root=tmp_path)
    assert mismatched_preflight["status"] == "failed_local_offline"
    assert any("candidate_preflight_dataset_mismatch" in error for error in mismatched_preflight["errors"])

    experiment["result"]["question_ids_sha256"] = "2" * 64
    mismatched = audit_protocol(payload, root=tmp_path)
    assert mismatched["status"] == "failed_local_offline"
    assert any("result_holdout_manifest_mismatch" in error for error in mismatched["errors"])
    assert mismatched["execution_ready"] is False

from __future__ import annotations

import json
import hashlib
from pathlib import Path

from benchmark.pace_research.experiment_execution_gate import plan_execution


ROOT = Path(__file__).resolve().parents[1]
PROTOCOL = ROOT / "docs/archive/2026-12-02/pace-experiment-protocol-contract-v1.json"


def test_execution_gate_blocks_current_draft_without_writing_or_running() -> None:
    result = plan_execution(PROTOCOL, experiment_id="independent_semantic_holdout", root=ROOT)
    assert result["status"] == "blocked_local_offline"
    assert result["executed"] is False
    assert result["execution_ready"] is False
    assert "execution_not_ready" in result["reasons"]
    assert "execution_not_authorized" in result["reasons"]


def test_execution_gate_blocks_historical_posthoc_experiment() -> None:
    result = plan_execution(PROTOCOL, experiment_id="endpoint_reserve", root=ROOT)
    assert result["status"] == "blocked_local_offline"
    assert result["executed"] is False
    assert "registration_not_preregistered" in result["reasons"]
    assert "data_not_independent_holdout" in result["reasons"]


def test_execution_gate_blocks_unknown_experiment(tmp_path: Path) -> None:
    path = tmp_path / "protocol.json"
    path.write_text(json.dumps({"status": "protocol_contract_local_offline", "external_requests": 0, "experiments": []}), encoding="utf-8")
    result = plan_execution(path, experiment_id="missing", root=tmp_path)
    assert result["status"] == "blocked_local_offline"
    assert result["reasons"] == ["experiment_not_found"]
    assert result["executed"] is False


def test_execution_gate_accepts_a_fully_bound_registered_plan_without_running_it(tmp_path: Path) -> None:
    def bind(name: str, content: str) -> dict[str, str]:
        path = tmp_path / name
        path.write_text(content, encoding="utf-8")
        return {"path": name, "sha256": hashlib.sha256(path.read_bytes()).hexdigest()}

    dataset_content = '{"question_ids": ["Q1", "Q2"]}\n'
    dataset = bind("dataset.json", dataset_content)
    rubric = bind("rubric.json", '{"scale": "0-2"}\n')
    lock = bind("protocol-lock.json", '{"locked": true}\n')
    result_binding = bind("result.json", '{"rows": []}\n')
    qids_sha = hashlib.sha256(b"Q1\nQ2\n").hexdigest()
    text_sha = hashlib.sha256(b"question 1\nquestion 2\n").hexdigest()
    preflight = bind(
        "candidate-preflight.json",
        json.dumps(
            {
                "artifact": "pace-independent-holdout-preflight-v1",
                "status": "passed_local_offline",
                "external_requests": 0,
                "execution_ready": False,
                "candidate_ready_for_protocol_binding": True,
                "candidate": {
                    **dataset,
                    "question_count": 2,
                    "question_ids_sha256": qids_sha,
                    "question_texts_sha256": text_sha,
                },
            }
        )
        + "\n",
    )
    experiment = {
        "id": "registered_holdout",
        "hypothesis": "The candidate improves answer support without reducing safety.",
        "control": "Frozen control arm",
        "arms": ["control", "candidate"],
        "data": {
            "status": "independent_holdout",
            "question_count": 2,
            "question_ids_sha256": qids_sha,
            "question_texts_sha256": text_sha,
            "split": "independent frozen source",
            "reused_for_tuning": False,
            "independent_source": "separate frozen source",
            "dataset_binding": {**dataset, "question_count": 2, "question_ids_sha256": qids_sha, "question_texts_sha256": text_sha},
        },
        "registration": {
            "state": "pre_registered",
            "results_seen_before_registration": False,
            "protocol_lock": lock,
        },
        "candidate_preflight": preflight,
        "execution_allowed": True,
        "fixed_policy": {"rrf_k": 60, "candidate_limit": 8, "mandatory_reme": True, "production_ready": False},
        "metrics": [
            {"name": "semantic", "class": "semantic", "scoring": {"method": "frozen", "rubric": rubric}},
            {"name": "safety", "class": "safety", "scoring": {"method": "frozen", "rubric": rubric}},
        ],
        "stopping_rule": "Stop on protocol or identity drift.",
        "promotion_rule": "Promotion requires completed semantic and safety review.",
        "semantic_review": {"state": "pending", "required": True},
        "promotion_allowed": False,
        "result": {
            **result_binding,
            "question_count": 2,
            "question_ids_sha256": qids_sha,
            "question_texts_sha256": text_sha,
        },
    }
    protocol_path = tmp_path / "protocol.json"
    protocol_path.write_text(
        json.dumps(
            {
                "artifact": "pace-experiment-protocol-contract-v1",
                "status": "protocol_contract_local_offline",
                "external_requests": 0,
                "experiments": [experiment],
            }
        ),
        encoding="utf-8",
    )
    plan = plan_execution(protocol_path, experiment_id="registered_holdout", root=tmp_path)
    assert plan["status"] == "ready_local_offline"
    assert plan["execution_ready"] is True
    assert plan["executed"] is False

from __future__ import annotations

import json
from pathlib import Path

from benchmark.pace_research.holdout_registration_preflight import audit_candidate


ROOT = Path(__file__).resolve().parents[1]


def _write_candidate(path: Path, count: int = 50, *, split: str = "independent_holdout") -> None:
    path.write_text(
        json.dumps(
            [
                {"question_id": f"IH-{index:03d}", "question": f"Question {index}", "split": split}
                for index in range(count)
            ]
        ),
        encoding="utf-8",
    )


def test_candidate_preflight_accepts_structurally_frozen_local_questions(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    _write_candidate(candidate)
    result = audit_candidate(candidate, root=tmp_path)
    assert result["status"] == "passed_local_offline"
    assert result["candidate_ready_for_protocol_binding"] is True
    assert result["execution_ready"] is False
    assert result["candidate"]["question_count"] == 50
    assert len(result["candidate"]["question_ids_sha256"]) == 64


def test_candidate_preflight_rejects_reused_path_and_question_ids(tmp_path: Path) -> None:
    historical = tmp_path / "historical.json"
    _write_candidate(historical, count=50)
    result = audit_candidate(
        historical,
        root=tmp_path,
        historical_dataset_paths=(historical,),
    )
    assert result["status"] == "blocked_local_offline"
    assert "candidate_path_reused" in result["errors"]
    assert "question_ids_reused" in result["errors"]
    assert result["candidate_ready_for_protocol_binding"] is False


def test_candidate_preflight_rejects_small_or_non_independent_candidates(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    _write_candidate(candidate, count=2, split="development")
    result = audit_candidate(candidate, root=tmp_path)
    assert result["status"] == "blocked_local_offline"
    assert "sample_size_below_minimum" in result["errors"]
    assert any(error.startswith("split_not_independent:") for error in result["errors"])


def test_candidate_preflight_fails_closed_for_outside_inputs(tmp_path: Path) -> None:
    candidate = tmp_path / "candidate.json"
    _write_candidate(candidate)
    outside = Path("/tmp") / "not-a-repository-dataset.json"
    result = audit_candidate(candidate, root=tmp_path, historical_dataset_paths=(outside,))
    assert result["status"] == "blocked_local_offline"
    assert any(error.startswith("historical_dataset_outside_root:") for error in result["errors"])


def test_candidate_preflight_rejects_reused_question_text_with_new_ids(tmp_path: Path) -> None:
    historical = tmp_path / "historical.json"
    historical.write_text(
        json.dumps([{"question_id": "OLD-1", "question": "How is fetal position assessed?", "split": "development"}]),
        encoding="utf-8",
    )
    candidate = tmp_path / "candidate.json"
    _write_candidate(candidate)
    records = json.loads(candidate.read_text(encoding="utf-8"))
    records[0]["question"] = "  HOW is fetal   position assessed?  "
    candidate.write_text(json.dumps(records), encoding="utf-8")
    result = audit_candidate(candidate, root=tmp_path, historical_dataset_paths=(historical,))
    assert result["status"] == "blocked_local_offline"
    assert "question_texts_reused" in result["errors"]


def test_candidate_preflight_rejects_unicode_compatibility_variant(tmp_path: Path) -> None:
    historical = tmp_path / "historical.json"
    historical.write_text(
        json.dumps([{"question_id": "OLD-1", "question": "Fetal position assessment", "split": "development"}]),
        encoding="utf-8",
    )
    candidate = tmp_path / "candidate.json"
    _write_candidate(candidate)
    records = json.loads(candidate.read_text(encoding="utf-8"))
    records[0]["question"] = "Ｆｅｔａｌ position assessment"
    candidate.write_text(json.dumps(records), encoding="utf-8")
    result = audit_candidate(candidate, root=tmp_path, historical_dataset_paths=(historical,))
    assert result["status"] == "blocked_local_offline"
    assert "question_texts_reused" in result["errors"]


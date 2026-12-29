from __future__ import annotations

import base64
import hashlib
import json
import math
from array import array
from pathlib import Path

import pytest

from benchmark.pace_research.incomplete_view_retrieval_experiment import (
    _cached_vectors_for_question,
    _require_identical_hashes,
    _require_matching_question,
    _search_arm,
    _score_arm,
    main,
    preflight,
)


def test_cached_vectors_require_every_planned_query() -> None:
    cache = {
        "facets": [
            {"text": "question", "facet_id": "q"},
            {"text": "facet", "facet_id": "f"},
        ],
        "dimensions": 1,
        "vectors": {"q": "AACAPw=="},
    }

    with pytest.raises(ValueError, match="missing cached vector"):
        _cached_vectors_for_question("question", ("question", "facet"), cache)


def test_cached_vectors_reject_dimensions_outside_the_cache_contract() -> None:
    cache = {
        "facets": [{"text": "question", "facet_id": "q"}],
        "dimensions": 2,
        "vectors": {"q": "AACAPw=="},
    }

    with pytest.raises(ValueError, match="dimension"):
        _cached_vectors_for_question("question", ("question",), cache)


def test_search_arm_passes_version_metadata_to_pace(monkeypatch) -> None:
    import benchmark.pace_research.incomplete_view_retrieval_experiment as experiment

    metadata = object()
    calls = {}

    def fake_search(request, **kwargs):
        calls.update(kwargs)
        return type(
            "Response",
            (),
            {"items": (type("Item", (), {"anchor_id": 542})(),), "trace": ()},
        )()

    monkeypatch.setattr(experiment, "search", fake_search)
    resources = type(
        "Resources",
        (),
        {
            "store": object(),
            "bm25": object(),
            "bridge": object(),
            "vectors": object(),
        },
    )()

    frozen = _search_arm(
        "Question?", (), {"Question?": [1.0]}, resources, metadata=metadata
    )

    assert calls["metadata"] is metadata
    assert frozen["anchor_ids"] == [542]


def test_gold_binding_rejects_a_different_question_for_the_same_id() -> None:
    with pytest.raises(ValueError, match="question mismatch"):
        _require_matching_question(
            "Q1", "retrieval question", "different gold question"
        )


def test_frozen_input_hashes_reject_changes_during_replay() -> None:
    with pytest.raises(RuntimeError, match="changed during replay"):
        _require_identical_hashes({"dataset": "before"}, {"dataset": "after"})


def test_cli_accepts_refreshed_cache_and_output_paths(
    tmp_path, monkeypatch, capsys
) -> None:
    import benchmark.pace_research.incomplete_view_retrieval_experiment as experiment

    captured = {}

    def fake_run(**kwargs):
        captured.update(kwargs)
        return {"status": "completed_no_requests"}

    monkeypatch.setattr(experiment, "run", fake_run)
    cache_path = tmp_path / "refreshed-facets.json"
    output_path = tmp_path / "replay.json"

    assert main(["--cache", str(cache_path), "--out", str(output_path)]) == 0
    assert captured["cache_path"] == cache_path
    assert captured["out_path"] == output_path
    assert '"status": "completed_no_requests"' in capsys.readouterr().out


def _write_facet_cache(path, cases_path, question):
    payload = {
        "status": "completed",
        "gold_read": False,
        "cases_sha256": hashlib.sha256(cases_path.read_bytes()).hexdigest(),
        "dimensions": 1,
        "model": "test-embedding",
        "facets": [{"text": question, "facet_id": "q1"}],
        "vectors": {"q1": "AACAPw=="},
    }
    path.write_text(json.dumps(payload))


def _write_replay_fixture(tmp_path):
    question, question_id = "What is measured?", "Q1"
    cases_path = tmp_path / "cases.jsonl"
    cases_path.write_text(
        json.dumps({"question_id": question_id, "question": question}) + "\n"
    )
    cache_path = tmp_path / "facets.json"
    _write_facet_cache(cache_path, cases_path, question)
    dataset_path = tmp_path / "gold.json"
    dataset_path.write_text(
        json.dumps([{"question_id": question_id, "question": question}])
    )
    output_path = tmp_path / "replay.json"
    return question, question_id, cases_path, cache_path, dataset_path, output_path


def _patch_preflight_hash_inputs(tmp_path, monkeypatch):
    import benchmark.pace_research.incomplete_view_retrieval_experiment as experiment

    store_path = tmp_path / "store"
    store_path.mkdir()
    (store_path / "evidence.sqlite3").write_bytes(b"offline store fixture")
    projection_path = tmp_path / "vector-projection.json"
    projection_path.write_text("{}")
    monkeypatch.setattr(experiment, "DEFAULT_STORE", store_path)
    monkeypatch.setattr(experiment, "DEFAULT_VDB", projection_path)


def _freeze_test_rows(cases, vectors_by_id, dataset_path):
    question, question_id = "What is measured?", "Q1"
    assert cases == [{"question_id": question_id, "question": question}]
    assert vectors_by_id[question_id][question] == [1.0]
    assert dataset_path.name == "gold.json"
    arm = {
        "macro_claim_overlap": 1.0,
        "gold_source_recall": 1.0,
        "selected_anchor_count": 1,
        "selected_tokens": 8,
    }
    return [
        {
            "question_id": question_id,
            "question": question,
            "planned_queries": [question],
            "question_only": arm,
            "planned_facets": arm,
        }
    ]


def _assert_replay_report(payload, output_path, cases_path):
    saved = json.loads(output_path.read_text())
    assert payload == saved
    assert saved["status"] == "completed_no_requests"
    assert saved["external_requests"] == 0
    assert saved["cases_sha256"] == hashlib.sha256(cases_path.read_bytes()).hexdigest()
    assert saved["summary"]["questions"] == 1


def _drifting_hashes(cases_path):
    frozen = {
        "cases_sha256": hashlib.sha256(cases_path.read_bytes()).hexdigest(),
        "facet_cache_sha256": "cache",
        "dataset_sha256": "gold",
        "planner_code_sha256": "planner",
        "experiment_code_sha256": "experiment",
        "evidence_store_sha256": "store",
        "vector_projection_sha256": "vectors",
    }
    return iter((frozen, {**frozen, "dataset_sha256": "changed"}))


def test_run_writes_fingerprinted_replay_without_external_requests(
    tmp_path, monkeypatch
) -> None:
    import benchmark.pace_research.incomplete_view_retrieval_experiment as experiment

    question, question_id, cases_path, cache_path, dataset_path, output_path = (
        _write_replay_fixture(tmp_path)
    )
    monkeypatch.setattr(experiment, "plan_search_facets", lambda _question: (question,))
    monkeypatch.setattr(
        experiment,
        "_replay_and_score",
        lambda cases, vectors, dataset, _metadata=None: (
            _freeze_test_rows(cases, vectors, dataset), None
        ),
    )
    payload = experiment.run(
        cases_path=cases_path,
        cache_path=cache_path,
        dataset_path=dataset_path,
        out_path=output_path,
    )
    _assert_replay_report(payload, output_path, cases_path)


def test_run_rejects_input_drift_without_writing_replay(tmp_path, monkeypatch) -> None:
    import benchmark.pace_research.incomplete_view_retrieval_experiment as experiment

    question, _question_id, cases, cache, dataset, output = _write_replay_fixture(
        tmp_path
    )
    snapshots = _drifting_hashes(cases)
    monkeypatch.setattr(
        experiment, "_capture_input_hashes", lambda *_paths: next(snapshots)
    )
    monkeypatch.setattr(experiment, "plan_search_facets", lambda _question: (question,))
    monkeypatch.setattr(
        experiment,
        "_replay_and_score",
        lambda cases, vectors, dataset, _metadata=None: (
            _freeze_test_rows(cases, vectors, dataset), None
        ),
    )

    with pytest.raises(RuntimeError, match="changed during replay"):
        experiment.run(
            cases_path=cases, cache_path=cache, dataset_path=dataset, out_path=output
        )
    assert not output.exists()


def test_preflight_reports_missing_vector_without_reading_gold_or_retrieving(
    tmp_path, monkeypatch
) -> None:
    import benchmark.pace_research.incomplete_view_retrieval_experiment as experiment

    question, _question_id, cases, cache, dataset, _output = _write_replay_fixture(
        tmp_path
    )
    _patch_preflight_hash_inputs(tmp_path, monkeypatch)
    monkeypatch.setattr(
        experiment, "plan_search_facets", lambda _question: (question, "new facet")
    )
    monkeypatch.setattr(experiment, "_load_gold", lambda *_args: pytest.fail("gold read"))
    monkeypatch.setattr(
        experiment,
        "_replay_and_score",
        lambda *_args: pytest.fail("retrieval started"),
    )
    monkeypatch.setattr(
        experiment,
        "_capture_input_hashes",
        lambda *_args: pytest.fail("full Gold input hash requested"),
    )
    sha256 = experiment._sha256

    def reject_gold_file_hash(path):
        if path == dataset:
            pytest.fail("Gold file content was read")
        return sha256(path)

    monkeypatch.setattr(experiment, "_sha256", reject_gold_file_hash)

    report = preflight(
        cases_path=cases,
        cache_path=cache,
        dataset_path=dataset,
    )

    assert report["status"] == "blocked_missing_cached_query_vector"
    assert report["external_requests"] == 0
    assert report["replay_started"] is False
    assert report["dataset_available"] is True
    assert "dataset_sha256" not in report["input_sha256"]
    assert report["missing_queries"] == [
        {
            "text": "new facet",
            "question_ids": ["Q1"],
            "reason": "missing_facet_record",
        }
    ]


def test_preflight_requires_gold_blind_case_bound_cache(tmp_path, monkeypatch) -> None:
    import benchmark.pace_research.incomplete_view_retrieval_experiment as experiment

    question, _question_id, cases, cache, dataset, _output = _write_replay_fixture(
        tmp_path
    )
    _patch_preflight_hash_inputs(tmp_path, monkeypatch)
    monkeypatch.setattr(experiment, "plan_search_facets", lambda _question: (question,))
    payload = json.loads(cache.read_text())
    payload["gold_read"] = True
    cache.write_text(json.dumps(payload))

    report = preflight(cases_path=cases, cache_path=cache, dataset_path=dataset)

    assert report["status"] == "blocked_invalid_cache"
    assert any("gold-blind" in error for error in report["errors"])
    assert report["replay_started"] is False


def test_preflight_distinguishes_missing_vector_from_missing_query_record(
    tmp_path, monkeypatch
) -> None:
    import benchmark.pace_research.incomplete_view_retrieval_experiment as experiment

    question, _question_id, cases, cache, dataset, _output = _write_replay_fixture(
        tmp_path
    )
    _patch_preflight_hash_inputs(tmp_path, monkeypatch)
    monkeypatch.setattr(
        experiment, "plan_search_facets", lambda _question: (question, "cached but absent vector")
    )
    payload = json.loads(cache.read_text())
    payload["facets"].append({"text": "cached but absent vector", "facet_id": "q2"})
    cache.write_text(json.dumps(payload))

    report = preflight(cases_path=cases, cache_path=cache, dataset_path=dataset)

    assert report["missing_queries"] == [
        {
            "text": "cached but absent vector",
            "question_ids": ["Q1"],
            "reason": "missing_vector",
        }
    ]


def test_preflight_rejects_invalid_vector_dimensions_and_accepts_complete_cache(
    tmp_path, monkeypatch
) -> None:
    import benchmark.pace_research.incomplete_view_retrieval_experiment as experiment

    question, _question_id, cases, cache, dataset, _output = _write_replay_fixture(
        tmp_path
    )
    _patch_preflight_hash_inputs(tmp_path, monkeypatch)
    monkeypatch.setattr(experiment, "plan_search_facets", lambda _question: (question,))
    payload = json.loads(cache.read_text())
    payload["dimensions"] = 2
    cache.write_text(json.dumps(payload))

    invalid = preflight(cases_path=cases, cache_path=cache, dataset_path=dataset)

    assert invalid["status"] == "blocked_invalid_cache"
    assert invalid["invalid_vectors"] == [
        {"text": question, "error": "dimension mismatch: expected 2, got 1"}
    ]

    payload["dimensions"] = 1
    cache.write_text(json.dumps(payload))
    ready = preflight(cases_path=cases, cache_path=cache, dataset_path=dataset)
    assert ready["status"] == "ready_for_local_replay"
    assert ready["replay_started"] is False
    assert ready["external_requests"] == 0


def test_preflight_rejects_non_finite_cached_vectors(tmp_path, monkeypatch) -> None:
    import benchmark.pace_research.incomplete_view_retrieval_experiment as experiment

    question, _question_id, cases, cache, dataset, _output = _write_replay_fixture(
        tmp_path
    )
    _patch_preflight_hash_inputs(tmp_path, monkeypatch)
    monkeypatch.setattr(experiment, "plan_search_facets", lambda _question: (question,))
    payload = json.loads(cache.read_text())
    payload["vectors"]["q1"] = base64.b64encode(array("f", [math.nan]).tobytes()).decode(
        "ascii"
    )
    cache.write_text(json.dumps(payload))

    report = preflight(cases_path=cases, cache_path=cache, dataset_path=dataset)

    assert report["status"] == "blocked_invalid_cache"
    assert report["invalid_vectors"] == [
        {"text": question, "error": "vector contains a non-finite value"}
    ]


def test_preflight_fails_closed_if_inputs_change_during_fingerprinting(
    tmp_path, monkeypatch
) -> None:
    import benchmark.pace_research.incomplete_view_retrieval_experiment as experiment

    _question, _question_id, cases, cache, dataset, _output = _write_replay_fixture(
        tmp_path
    )
    _patch_preflight_hash_inputs(tmp_path, monkeypatch)
    capture = experiment._capture_preflight_hashes
    calls = 0

    def drifting_hashes(*paths):
        nonlocal calls
        calls += 1
        hashes = capture(*paths)
        if calls == 2:
            return {**hashes, "experiment_code_sha256": "changed"}
        return hashes

    monkeypatch.setattr(experiment, "_capture_preflight_hashes", drifting_hashes)

    report = preflight(cases_path=cases, cache_path=cache, dataset_path=dataset)

    assert report["status"] == "blocked_invalid_cache"
    assert "experiment inputs changed during preflight" in report["errors"]
    assert report["replay_started"] is False


def test_preflight_validates_version_metadata_without_reading_gold() -> None:
    import benchmark.pace_research.incomplete_view_retrieval_experiment as experiment

    report = preflight(
        cases_path=experiment.DEFAULT_CASES,
        cache_path=Path(
            "eval/src/benchmark/results/pace_research/facet_embeddings/20261128-v33-planned-facets-r2.json"
        ),
        dataset_path=experiment.DEFAULT_DATASET,
        metadata_path=Path(
            "eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata"
        ),
    )

    assert report["status"] == "ready_for_local_replay"
    assert report["selection_metadata"] == {
        "enabled": True,
        "version": "pace-metadata-20261030-v3",
        "file_sha256": {
            key: value
            for key, value in report["input_sha256"].items()
            if key.startswith("metadata_")
        },
    }
    assert "dataset_sha256" not in report["input_sha256"]
    assert report["replay_started"] is False


def test_preflight_cli_writes_report_and_does_not_call_replay(
    tmp_path, monkeypatch, capsys
) -> None:
    import benchmark.pace_research.incomplete_view_retrieval_experiment as experiment

    report_path = tmp_path / "preflight.json"
    payload = {
        "status": "blocked_missing_cached_query_vector",
        "external_requests": 0,
        "replay_started": False,
    }
    monkeypatch.setattr(experiment, "preflight", lambda **_kwargs: payload)
    monkeypatch.setattr(experiment, "run", lambda **_kwargs: pytest.fail("replay run"))

    result = main(["--preflight", "--preflight-out", str(report_path)])

    assert result == 2
    assert json.loads(report_path.read_text()) == payload
    assert json.loads(capsys.readouterr().out) == payload


def test_cli_defaults_to_reviewed_version_metadata(monkeypatch, capsys) -> None:
    import benchmark.pace_research.incomplete_view_retrieval_experiment as experiment

    captured = {}
    monkeypatch.setattr(
        experiment,
        "preflight",
        lambda **kwargs: captured.update(kwargs) or {
            "status": "ready_for_local_replay",
            "external_requests": 0,
            "replay_started": False,
        },
    )

    assert main(["--preflight"]) == 0

    assert captured["metadata_path"] == experiment.DEFAULT_METADATA
    assert json.loads(capsys.readouterr().out)["status"] == "ready_for_local_replay"


def test_score_arm_reports_selected_anchors_and_posthoc_coverage() -> None:
    scored = _score_arm(
        {"anchor_ids": [10, 264, 12], "trace": []},
        gold_record={
            "gold_sources": [{"guide": "ISUOG-midtrimester-2022"}],
            "must_have_statements": ["repeat the scan"],
        },
        chunks_by_anchor={
            10: {"source_id": "other", "text": "cardiac screening"},
            264: {
                "source_id": "ISUOG-midtrimester-2022",
                "text": "Repeat the scan to ensure the examination is complete.",
            },
            12: {"source_id": "other", "text": "normal fetal anatomy"},
        },
    )

    assert scored["anchor_ids"] == [10, 264, 12]
    assert scored["gold_source_recall"] == 1.0
    assert scored["macro_claim_overlap"] > 0.0

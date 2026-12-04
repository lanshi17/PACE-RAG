import asyncio
import hashlib
import json
import time
from pathlib import Path

import pytest

from benchmark.pace_research.frontier_answer_judge import (
    CLAIM_PROTOCOL,
    _build_summary,
    _next_attempt_number,
    _reconcile_invalid_context_quotes,
    _validate_scores,
)
import benchmark.pace_research.frontier_answer_judge as judge_runner


def test_validate_scores_requires_all_dimensions_and_range() -> None:
    value = {"scores": {"faithfulness": .5, "answer_relevance": .5, "completeness": .5, "answer_correctness": .5}, "rationale": "reason", "claim_assessments": []}
    assert _validate_scores(value)["scores"]["faithfulness"] == .5
    value["scores"]["faithfulness"] = 2
    with pytest.raises(ValueError):
        _validate_scores(value)


def test_resume_attempts_preserve_failed_rows_but_count_scored_targets_once() -> None:
    targets = [
        ("q1", "claim_judge"),
        ("q1", "safety_judge"),
        ("q2", "claim_judge"),
        ("q2", "safety_judge"),
    ]
    rows = [
        {"question_id": "q1", "kind": "claim_judge", "status": "contract_or_request_error"},
        {"question_id": "q1", "kind": "claim_judge", "status": "scored"},
        {"question_id": "q1", "kind": "safety_judge", "status": "scored"},
        {"question_id": "q2", "kind": "claim_judge", "status": "scored"},
        {"question_id": "q2", "kind": "safety_judge", "status": "scored"},
    ]

    summary = _build_summary(targets, rows)

    assert summary["claim_judge_rows"] == 2
    assert summary["safety_judge_rows"] == 2
    assert summary["scored_attempts"] == 4
    assert summary["failed_attempts"] == 1
    assert summary["completed_targets"] == 4
    assert summary["planned_targets"] == 4
    assert summary["all_scored"] is True
    assert _next_attempt_number(rows, "q1", "claim_judge") == 3


def test_unbound_positive_context_quote_is_downgraded_and_audited() -> None:
    answer = "A normal four-chamber view alone cannot exclude all defects."
    context = "Outflow-tract views are an integral part of cardiac screening."
    assessment = {
        "must_have_index": 1,
        "verdict": "expressed_supported",
        "reason": "The claim is present.",
        "answer_quote": "cannot exclude all defects",
        "context_quote": "A normal four-chamber view is not enough.",
    }

    reconciled, audit = _reconcile_invalid_context_quotes([assessment], context)

    assert reconciled[0]["verdict"] == "evidence_insufficient"
    assert reconciled[0]["context_quote"] == ""
    assert "conservatively downgraded" in reconciled[0]["reason"]
    assert audit == [{
        "must_have_index": 1,
        "original_verdict": "expressed_supported",
        "revised_verdict": "evidence_insufficient",
        "action": "downgraded_supported_claim",
        "submitted_context_quote": "A normal four-chamber view is not enough.",
    }]
    validated = judge_runner.validate_claim_assessments(
        reconciled,
        expected_count=1,
        answer=answer,
        context=context,
        require_quotes=True,
    )
    assert validated[0]["verdict"] == "evidence_insufficient"


def test_invalid_optional_context_quote_is_cleared_without_changing_verdict() -> None:
    assessments = [{
        "must_have_index": 1,
        "verdict": "expressed_unsupported",
        "reason": "The answer states the claim without support.",
        "answer_quote": "Unsupported statement.",
        "context_quote": "A passage that does not exist.",
    }]

    reconciled, audit = _reconcile_invalid_context_quotes(
        assessments,
        context="Evidence passage.",
    )

    assert reconciled[0]["verdict"] == "expressed_unsupported"
    assert reconciled[0]["context_quote"] == ""
    assert audit[0]["action"] == "cleared_optional_quote"


def _write_json(path: Path, payload: object) -> None:
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")


def _file_sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_resume_fixture(tmp_path: Path) -> tuple[Path, Path, Path, Path]:
    preflight_path = tmp_path / "preflight.json"
    generation_path = tmp_path / "generation.jsonl"
    dataset_path = tmp_path / "dataset.json"
    output_dir = tmp_path / "judge"
    output_dir.mkdir()
    _write_json(preflight_path, {
        "rows": [{
            "question_id": "q1",
            "messages_sha256": "frozen-messages",
            "context_sha256": "frozen-context",
            "contexts": [{"source_id": "s1", "text": "Evidence passage."}],
        }],
    })
    generation_path.write_text(json.dumps({
        "question_id": "q1",
        "status": "response_received",
        "finish_reason": "completed",
        "messages_sha256": "frozen-messages",
        "context_sha256": "frozen-context",
        "text": "Frozen answer.",
    }) + "\n", encoding="utf-8")
    _write_json(dataset_path, [{
        "question_id": "q1",
        "question": "Question?",
        "gold_answer": "Gold answer.",
        "must_have_statements": ["Claim."],
        "safety_flags": [],
    }])
    _write_json(output_dir / "manifest.json", {
        "artifact": "pace-frontier-answer-judge",
        "status": "aborted_on_contract_or_request_error",
        "model": "gpt-5.6-sol",
        "protocol": "claim_quote_judge_plus_separate_safety_verdict-v1",
        "preflight_sha256": _file_sha(preflight_path),
        "generation_sha256": _file_sha(generation_path),
        "dataset_sha256": _file_sha(dataset_path),
        "interval_seconds": 1800.0,
        "planned_requests": 2,
        "external_requests": 2,
        "prior_attempt_count": 0,
        "in_flight": None,
        "last_request_epoch": time.time(),
        "resume_count": 0,
    })
    prior_rows = [
        {"question_id": "q1", "kind": "claim_judge", "status": "contract_or_request_error"},
        {"question_id": "q1", "kind": "safety_judge", "status": "scored"},
    ]
    (output_dir / "results.jsonl").write_text(
        "".join(json.dumps(row) + "\n" for row in prior_rows), encoding="utf-8"
    )
    return preflight_path, generation_path, dataset_path, output_dir


def test_resume_retries_failed_target_after_interval_and_completes_once(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    preflight, generation, dataset, output_dir = _write_resume_fixture(tmp_path)

    class FakeClient:
        async def close(self) -> None:
            return None

    client = FakeClient()
    delays: list[float] = []
    calls: list[str] = []

    async def record_sleep(seconds: float) -> None:
        delays.append(seconds)

    async def complete_once(_client: object, *, model: str, **_kwargs: object) -> dict[str, object]:
        calls.append(model)
        return {
            "text": json.dumps({
                "scores": {
                    "faithfulness": 0.9,
                    "answer_relevance": 0.9,
                    "completeness": 0.8,
                    "answer_correctness": 0.9,
                },
                "rationale": "Bound to evidence.",
                "claim_assessments": [{
                    "must_have_index": 1,
                    "verdict": "expressed_supported",
                    "reason": "The answer states the claim.",
                    "answer_quote": "Frozen answer.",
                    "context_quote": "A plausible but non-verbatim quote.",
                }],
            }),
            "finish_reason": "completed",
            "response_model": model,
        }

    monkeypatch.setattr(judge_runner, "load_environment", lambda: None)
    monkeypatch.setenv("JUDGE_API_KEY", "test-key")
    monkeypatch.setenv("JUDGE_API_BASE", "https://relay.invalid/v1")
    monkeypatch.setattr(judge_runner.asyncio, "sleep", record_sleep)
    monkeypatch.setattr(judge_runner, "build_client", lambda **_kwargs: client)
    monkeypatch.setattr(judge_runner, "complete_once", complete_once)
    monkeypatch.setattr(judge_runner, "render_context", lambda *_args, **_kwargs: "Evidence passage.")
    monkeypatch.setattr(judge_runner, "build_judge_messages", lambda **_kwargs: ("system", "user"))

    manifest = asyncio.run(judge_runner.run(
        preflight_path=preflight,
        generation_path=generation,
        dataset_path=dataset,
        output_dir=output_dir,
        interval_seconds=1800,
        resume=True,
        model_override="gpt-5.6-sol",
    ))

    rows = [json.loads(line) for line in (output_dir / "results.jsonl").read_text().splitlines()]
    assert delays and delays[0] > 1790
    assert calls == ["gpt-5.6-sol"]
    assert len(rows) == 3
    assert rows[0]["status"] == "contract_or_request_error"
    assert rows[2]["attempt"] == 2
    assert rows[2]["score"]["claim_assessments"][0]["verdict"] == "evidence_insufficient"
    assert rows[2]["claim_quote_reconciliations"][0]["action"] == "downgraded_supported_claim"
    assert manifest["external_requests"] == 3
    assert manifest["prior_attempt_count"] == 2
    assert manifest["resume_count"] == 1
    assert manifest["status"] == "scored"
    assert manifest["protocol"] == CLAIM_PROTOCOL
    assert manifest["protocol_history"] == ["claim_quote_judge_plus_separate_safety_verdict-v1"]
    assert manifest["summary"]["failed_attempts"] == 1
    assert manifest["summary"]["completed_targets"] == manifest["summary"]["planned_targets"] == 2
    assert manifest["summary"]["all_scored"] is True


def test_resume_saves_raw_response_when_answer_quote_binding_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    preflight, generation, dataset, output_dir = _write_resume_fixture(tmp_path)
    response_text = json.dumps({
        "scores": {
            "faithfulness": 0.9,
            "answer_relevance": 0.9,
            "completeness": 0.8,
            "answer_correctness": 0.9,
        },
        "rationale": "The claim is present.",
        "claim_assessments": [{
            "must_have_index": 1,
            "verdict": "expressed_supported",
            "reason": "The claim is present.",
            "answer_quote": "A paraphrased quote.",
            "context_quote": "Evidence passage.",
        }],
    })

    class FakeClient:
        async def close(self) -> None:
            return None

    async def no_sleep(_seconds: float) -> None:
        return None

    async def complete_once(_client: object, *, model: str, **_kwargs: object) -> dict[str, object]:
        return {"text": response_text, "finish_reason": "completed", "response_model": model}

    monkeypatch.setattr(judge_runner, "load_environment", lambda: None)
    monkeypatch.setenv("JUDGE_API_KEY", "test-key")
    monkeypatch.setenv("JUDGE_API_BASE", "https://relay.invalid/v1")
    monkeypatch.setattr(judge_runner.asyncio, "sleep", no_sleep)
    monkeypatch.setattr(judge_runner, "build_client", lambda **_kwargs: FakeClient())
    monkeypatch.setattr(judge_runner, "complete_once", complete_once)
    monkeypatch.setattr(judge_runner, "render_context", lambda *_args, **_kwargs: "Evidence passage.")
    monkeypatch.setattr(judge_runner, "build_judge_messages", lambda **_kwargs: ("system", "user"))

    manifest = asyncio.run(judge_runner.run(
        preflight_path=preflight,
        generation_path=generation,
        dataset_path=dataset,
        output_dir=output_dir,
        interval_seconds=1800,
        resume=True,
        model_override="gpt-5.6-sol",
    ))

    rows = [json.loads(line) for line in (output_dir / "results.jsonl").read_text().splitlines()]
    assert manifest["status"] == "aborted_on_contract_or_request_error"
    assert rows[-1]["error"].endswith("answer_quote is not an exact source substring")
    assert rows[-1]["rejected_response_text"] == response_text

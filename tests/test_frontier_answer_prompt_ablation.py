from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from benchmark.pace_research.frontier_answer_prompt_ablation import (
    PROMPT_VERSION,
    _ablate_row,
    _summary,
    run,
)
from benchmark.pace_research.paired_framework_run import render_generation_messages


def _canonical_sha(value: object) -> str:
    encoded = json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    return hashlib.sha256(encoded).hexdigest()


def _source_row() -> dict[str, object]:
    question = "Suppose two verified guidelines disagree. How should the answer be structured?"
    contexts = [{"source_id": "guideline-a", "text": "The first passage recommends view A."}]
    system, user = render_generation_messages(
        question,
        contexts,
        prompt_version="pace-v33-evidence-obligation-minimality",
    )
    return {
        "question_id": "PRE001",
        "question": question,
        "contexts": contexts,
        "context_sha256": _canonical_sha(contexts),
        "system_prompt": system,
        "user_prompt": user,
        "messages_sha256": _canonical_sha({"system": system, "user": user}),
    }


def _write_source_preflight(path: Path) -> dict[str, object]:
    row = _source_row()
    payload: dict[str, object] = {
        "artifact": "pace-frontier-answer-preflight",
        "status": "ready_no_requests",
        "external_requests": 0,
        "prompt_version": "pace-v33-evidence-obligation-minimality",
        "question_count": 1,
        "rows": [row],
    }
    path.write_text(json.dumps(payload, ensure_ascii=False), encoding="utf-8")
    return payload


def test_prompt_ablation_reuses_context_and_changes_only_system_prompt(tmp_path: Path) -> None:
    source_path = tmp_path / "source.json"
    output_path = tmp_path / "v34.json"
    source = _write_source_preflight(source_path)

    result = run(source_preflight_path=source_path, out_path=output_path)

    source_row = source["rows"][0]
    result_row = result["rows"][0]
    assert result["status"] == "ready_no_requests"
    assert result["external_requests"] == 0
    assert result["prompt_version"] == PROMPT_VERSION
    assert result["source_preflight_sha256"] == hashlib.sha256(source_path.read_bytes()).hexdigest()
    assert result_row["contexts"] == source_row["contexts"]
    assert result_row["context_sha256"] == source_row["context_sha256"]
    assert result_row["user_prompt"] == source_row["user_prompt"]
    assert result_row["system_prompt"] != source_row["system_prompt"]
    assert result_row["messages_sha256"] != source_row["messages_sha256"]


def test_prompt_ablation_rejects_modified_source_bindings(tmp_path: Path) -> None:
    source_path = tmp_path / "source.json"
    _write_source_preflight(source_path)
    source = json.loads(source_path.read_text(encoding="utf-8"))
    source["rows"][0]["contexts"][0]["text"] = "Changed after the source freeze."
    source_path.write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match="context hash mismatch"):
        run(source_preflight_path=source_path, out_path=tmp_path / "v34.json")


@pytest.mark.parametrize(
    ("mutation", "message"),
    [
        ("root", "JSON object"),
        ("status", "frozen"),
        ("version", "prompt version"),
        ("count", "question count"),
        ("row_type", "JSON objects"),
        ("duplicate_id", "unique and nonempty"),
        ("question_shape", "question or context shape"),
        ("system_prompt", "registered v33 prompt"),
        ("message_hash", "message hash mismatch"),
    ],
)
def test_prompt_ablation_rejects_invalid_source_contracts(
    tmp_path: Path, mutation: str, message: str
) -> None:
    source_path = tmp_path / "source.json"
    source = _write_source_preflight(source_path)
    if mutation == "root":
        source_path.write_text("[]", encoding="utf-8")
    elif mutation == "row_type":
        source["rows"] = ["not an object"]
    elif mutation == "duplicate_id":
        source["rows"].append(dict(source["rows"][0]))
        source["question_count"] = 2
    elif mutation == "question_shape":
        source["rows"][0]["question"] = None
    elif mutation == "system_prompt":
        source["rows"][0]["system_prompt"] = "not the v33 prompt"
    elif mutation == "message_hash":
        source["rows"][0]["user_prompt"] = "changed after freezing"
    elif mutation == "status":
        source["status"] = "completed"
    elif mutation == "version":
        source["prompt_version"] = "pace-v32-evidence-obligation-ledger"
    else:
        source["question_count"] = 0
    if mutation != "root":
        source_path.write_text(json.dumps(source, ensure_ascii=False), encoding="utf-8")

    with pytest.raises(ValueError, match=message):
        run(source_preflight_path=source_path, out_path=tmp_path / "v34.json")


def test_prompt_ablation_rejects_user_message_changes(monkeypatch: pytest.MonkeyPatch) -> None:
    import benchmark.pace_research.frontier_answer_prompt_ablation as ablation

    monkeypatch.setattr(ablation, "render_generation_messages", lambda *args, **kwargs: ("v34", "changed"))

    with pytest.raises(ValueError, match="changed user message"):
        _ablate_row(_source_row())


def test_prompt_ablation_never_overwrites_or_reuses_source_path(tmp_path: Path) -> None:
    source_path = tmp_path / "source.json"
    _write_source_preflight(source_path)

    with pytest.raises(ValueError, match="paths must differ"):
        run(source_preflight_path=source_path, out_path=source_path)

    output_path = tmp_path / "existing.json"
    output_path.write_text("{}", encoding="utf-8")
    with pytest.raises(FileExistsError, match="refusing to overwrite"):
        run(source_preflight_path=source_path, out_path=output_path)


def test_prompt_ablation_cli_summary_does_not_include_prompt_text() -> None:
    summary = _summary({
        "status": "ready_no_requests",
        "prompt_version": PROMPT_VERSION,
        "question_count": 12,
        "external_requests": 0,
        "source_preflight_sha256": "a" * 64,
        "rows": [{"system_prompt": "large prompt text"}],
    })

    assert summary == {
        "status": "ready_no_requests",
        "prompt_version": PROMPT_VERSION,
        "question_count": 12,
        "external_requests": 0,
        "source_preflight_sha256": "a" * 64,
    }

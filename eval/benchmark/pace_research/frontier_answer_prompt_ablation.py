"""Freeze a prompt-only answer ablation over an existing frontier context."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from benchmark.pace_research.paired_framework_run import render_generation_messages
from prenatal_rag.evidence.pace_package import PACE_SYSTEM_PROMPT_V33

SOURCE_PREFLIGHT = Path("docs/archive/2026-11-29/pace-frontier-answer-preflight-v2.json")
OUT = Path("docs/archive/2026-11-30/pace-frontier-answer-preflight-v34.json")
SOURCE_PROMPT_VERSION = "pace-v33-evidence-obligation-minimality"
PROMPT_VERSION = "pace-v34-hypothetical-procedure-response"


def _sha(value: Any) -> str:
    encoded = value if isinstance(value, bytes) else json.dumps(
        value, ensure_ascii=False, sort_keys=True, separators=(",", ":")
    ).encode()
    return hashlib.sha256(encoded).hexdigest()


def _validate_source_row(row: dict[str, Any]) -> None:
    question_id = str(row.get("question_id") or "<missing>")
    if not isinstance(row.get("question"), str) or not isinstance(row.get("contexts"), list):
        raise ValueError(f"question or context shape is invalid for {question_id}")
    if row.get("system_prompt") != PACE_SYSTEM_PROMPT_V33:
        raise ValueError(f"source system prompt is not the registered v33 prompt for {question_id}")
    if _sha(row["contexts"]) != row.get("context_sha256"):
        raise ValueError(f"context hash mismatch for {question_id}")
    messages = {"system": row.get("system_prompt"), "user": row.get("user_prompt")}
    if _sha(messages) != row.get("messages_sha256"):
        raise ValueError(f"message hash mismatch for {question_id}")


def _validate_source(payload: Any) -> list[dict[str, Any]]:
    if not isinstance(payload, dict):
        raise ValueError("source preflight must be a JSON object")
    if payload.get("status") != "ready_no_requests" or payload.get("external_requests") != 0:
        raise ValueError("source preflight must be frozen and request-free")
    if payload.get("prompt_version") != SOURCE_PROMPT_VERSION:
        raise ValueError("source preflight prompt version does not match the v33 control")
    rows = payload.get("rows")
    if not isinstance(rows, list) or len(rows) != payload.get("question_count") or not rows:
        raise ValueError("source preflight question count mismatch")
    if any(not isinstance(row, dict) for row in rows):
        raise ValueError("source preflight rows must be JSON objects")
    question_ids = [str(row.get("question_id") or "") for row in rows]
    if any(not question_id for question_id in question_ids) or len(set(question_ids)) != len(rows):
        raise ValueError("source preflight question IDs must be unique and nonempty")
    for row in rows:
        _validate_source_row(row)
    return rows


def _ablate_row(source_row: dict[str, Any]) -> dict[str, Any]:
    system, user = render_generation_messages(
        str(source_row["question"]),
        source_row["contexts"],
        prompt_version=PROMPT_VERSION,
    )
    if user != source_row["user_prompt"]:
        raise ValueError(f"prompt ablation changed user message for {source_row['question_id']}")
    return {
        **source_row,
        "source_messages_sha256": source_row["messages_sha256"],
        "source_system_prompt_sha256": _sha(source_row["system_prompt"]),
        "system_prompt": system,
        "user_prompt": user,
        "system_prompt_sha256": _sha(system),
        "user_prompt_sha256": _sha(user),
        "messages_sha256": _sha({"system": system, "user": user}),
    }


def _ablation_metadata(source_path: Path) -> dict[str, Any]:
    return {
        "artifact": "pace-frontier-answer-prompt-ablation-preflight",
        "status": "ready_no_requests",
        "external_requests": 0,
        "source_preflight_path": str(source_path),
        "source_preflight_sha256": _sha(source_path.read_bytes()),
        "source_prompt_version": SOURCE_PROMPT_VERSION,
        "prompt_version": PROMPT_VERSION,
        "ablation_axis": "system prompt only; frozen question, selected contexts, and user message are reused",
        "gold_isolation": "No gold fields, model calls, or judge calls are used.",
    }


def _build_payload(source: dict[str, Any], source_path: Path, rows: list[dict[str, Any]]) -> dict[str, Any]:
    payload = {
        key: value
        for key, value in source.items()
        if key not in {"artifact", "status", "external_requests", "prompt_version", "rows"}
    }
    payload.update(_ablation_metadata(source_path))
    payload["question_count"] = len(rows)
    payload["rows"] = rows
    payload["next_step"] = "Run sequential generation, then PACE verification and the same independent answer/safety judge protocol."
    return payload


def run(*, source_preflight_path: Path = SOURCE_PREFLIGHT, out_path: Path = OUT) -> dict[str, Any]:
    if source_preflight_path.resolve() == out_path.resolve():
        raise ValueError("source and output preflight paths must differ")
    if out_path.exists():
        raise FileExistsError(f"refusing to overwrite {out_path}")
    source = json.loads(source_preflight_path.read_text(encoding="utf-8"))
    source_rows = _validate_source(source)
    rows = [_ablate_row(row) for row in source_rows]
    payload = _build_payload(source, source_preflight_path, rows)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def _summary(payload: dict[str, Any]) -> dict[str, Any]:
    return {
        "status": payload["status"],
        "prompt_version": payload["prompt_version"],
        "question_count": payload["question_count"],
        "external_requests": payload["external_requests"],
        "source_preflight_sha256": payload["source_preflight_sha256"],
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--source-preflight", type=Path, default=SOURCE_PREFLIGHT)
    parser.add_argument("--out", type=Path, default=OUT)
    arguments = parser.parse_args()
    summary = _summary(run(source_preflight_path=arguments.source_preflight, out_path=arguments.out))
    print(json.dumps(summary, ensure_ascii=False))

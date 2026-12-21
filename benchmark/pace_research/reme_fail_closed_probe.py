"""Offline fail-closed probe when mandatory ReMe context processing fails."""

from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path
from typing import Any

from prenatal_rag.service.contracts import SearchRequest
from pace_runtime import qa

REPO = Path(__file__).resolve().parents[2]
DEFAULT_OUT = REPO / "docs/archive/2026-12-02/pace-reme-fail-closed-probe-v1.json"


class _FailingOptimizer:
    def optimize_response(self, _response: Any) -> Any:
        raise RuntimeError("synthetic ReMe context failure")


class _Client:
    def __init__(self) -> None:
        self.search_calls = 0
        self.verify_calls = 0

    def search(self, _request: SearchRequest) -> Any:
        self.search_calls += 1
        return object()

    def verify(self, _request: Any) -> Any:
        self.verify_calls += 1
        raise AssertionError("verify must not run after ReMe failure")


async def _async_case(client: _Client) -> dict[str, Any]:
    async def generate(_messages: list[dict[str, Any]]) -> str:
        raise AssertionError("generation must not run after ReMe failure")

    try:
        await qa.run_qa_with_reme(
            client,
            SearchRequest(question="Which evidence applies?"),
            history=(),
            source_refs={},
            recover_source=lambda _ref: "",
            eligible_tool_names=(),
            decision_model=object(),
            token_counter=lambda _messages: 1,
            max_input_tokens=128,
            generate=generate,
            safety_required=False,
        )
    except RuntimeError as exc:
        return {"status": "raised_expected", "error": str(exc)}
    return {"status": "did_not_raise", "error": ""}


def run(*, out: Path | None = DEFAULT_OUT) -> dict[str, Any]:
    original = qa.ReMeContextOptimizer
    original_step = qa.create_reme_compaction_step
    qa.ReMeContextOptimizer = _FailingOptimizer
    qa.create_reme_compaction_step = lambda **_kwargs: object()
    sync_client = _Client()
    async_client = _Client()
    sync_result: dict[str, Any]
    try:
        try:
            qa.run_qa_local_experiment(
                sync_client,
                SearchRequest(question="Which evidence applies?"),
                generate=lambda _system, _user: (_ for _ in ()).throw(
                    AssertionError("generation must not run after ReMe failure")
                ),
                safety_required=False,
            )
        except RuntimeError as exc:
            sync_result = {"status": "raised_expected", "error": str(exc)}
        else:
            sync_result = {"status": "did_not_raise", "error": ""}
        async_result = asyncio.run(_async_case(async_client))
    finally:
        qa.ReMeContextOptimizer = original
        qa.create_reme_compaction_step = original_step
    errors: list[str] = []
    for name, result in (("sync", sync_result), ("async", async_result)):
        if result["status"] != "raised_expected":
            errors.append(f"{name}_did_not_fail_closed")
    if sync_client.verify_calls or async_client.verify_calls:
        errors.append("verify_called_after_reme_failure")
    payload = {
        "artifact": "pace-reme-fail-closed-probe",
        "status": "passed_local_offline" if not errors else "failed_local_offline",
        "external_requests": 0,
        "sync": sync_result,
        "async": async_result,
        "sync_search_calls": sync_client.search_calls,
        "async_search_calls": async_client.search_calls,
        "sync_verify_calls": sync_client.verify_calls,
        "async_verify_calls": async_client.verify_calls,
        "errors": errors,
        "limitations": [
            "Synthetic optimizer failure; verifies fail-closed control flow, not semantic answer quality.",
            "No model, ReMe SDK or external service was invoked.",
        ],
    }
    if out is not None:
        out = Path(out)
        if out.exists():
            raise FileExistsError(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return payload


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    result = run(out=args.out)
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "passed_local_offline" else 1


if __name__ == "__main__":
    raise SystemExit(main())


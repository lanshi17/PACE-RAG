"""Execute the gated v7 development pilot (P/S generation phase).

The runner is fail-closed: it refuses to send any model request unless the
current development-pilot gate is open.  It uses the frozen question roster,
BGE-M3 retrieval snapshots, and the locked P/S selectors, replays the plan's
126-slot schedule in order, and persists every slot outcome (including
abstentions, no-evidence slots, failures, usage and verification decisions).

Blind answer review and gold scoring are deliberately not performed here.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmark.config import load_environment  # noqa: E402
from benchmark.pace_research import llm_client  # noqa: E402
from benchmark.pace_research.design_followup import contract  # noqa: E402
from benchmark.pace_research.design_review import fidelity as fidelity_mod  # noqa: E402
from benchmark.pace_research.design_review.audit import BASE  # noqa: E402
from benchmark.pace_research.design_review.controls import FixedResponseKB  # noqa: E402
from benchmark.pace_research.design_review.paired import common_response  # noqa: E402
from benchmark.pace_research.design_review.selection import from_trace  # noqa: E402
from benchmark.pace_research.design_validation import encode, replay, snapshots  # noqa: E402
from benchmark.pace_research.strong_simple_s import select_strong_simple  # noqa: E402
from benchmark.qa.judge import JudgeConfig, build_safety_messages, judge_model_from_env  # noqa: E402
from pace_rag_eval.development_pilot import assert_execution_allowed, build_plan  # noqa: E402
from prenatal_rag.application import (  # noqa: E402
    Abstained,
    CheckedAnswer,
    ReviewRequired,
    run_qa,
)
from prenatal_rag.application.decision import Failed  # noqa: E402
from prenatal_rag.evidence_store import EvidenceStore  # noqa: E402
from prenatal_rag.service import search  # noqa: E402

SCHEMA_VERSION = "pace-dev-pilot-execution-v1"
DEFAULT_RUN_DIR = (
    EVAL_ROOT
    / "src/benchmark/results/pace_research/development_pilot/20261225-v7-21q-pilot-v1"
)
SAFETY_MAX_OUTPUT_TOKENS = 512
GEN_MAX_OUTPUT_TOKENS = 4096


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_json(value: Any) -> str:
    return _sha256_bytes(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode(
            "utf-8"
        )
    )


def _sha256_file(path: Path) -> str:
    return _sha256_bytes(path.read_bytes())


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _write_new(path: Path, data: bytes) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("xb") as stream:
        stream.write(data)


def _response_dict(response: Any) -> dict[str, Any]:
    return {
        "question": response.question,
        "fingerprint": response.fingerprint,
        "budget": dict(response.budget),
        "coverage": response.coverage.as_dict(),
        "items": [item.as_dict() for item in response.items],
        "trace": [dict(step) for step in response.trace],
        "evidence_block_sha256": _sha256_bytes(response.evidence_block.encode("utf-8")),
    }


def _eligible_rows() -> dict[str, tuple[dict[str, Any], dict[str, Any]]]:
    excluded = {"R2-DEV-GA-01", "R2-DEV-CE-02"}
    rows: dict[str, tuple[dict[str, Any], dict[str, Any]]] = {}
    for family, row in contract._variants():
        if family["scenario_family_id"] in excluded:
            continue
        rows[row["draft_question_id"]] = (family, row)
    if len(rows) != 21:
        raise ValueError(f"expected 21 eligible questions, got {len(rows)}")
    return rows


def prepare_generation_inputs(
    plan: dict[str, Any],
) -> tuple[dict[str, dict[str, Any]], dict[str, Any]]:
    """Build pooled P/S responses and exact prompt inputs without any model call."""
    plan_qids = {slot["question_id"] for slot in plan["schedule"]["slots"]}
    rows = _eligible_rows()
    if set(rows) != plan_qids:
        raise ValueError("plan question roster differs from frozen eligible questions")

    vectors, query_vectors, vector_manifest = encode.load("bge")
    needed_years = {
        row["known_conditions"].get("knowledge_cutoff_year") for _, row in rows.values()
    }
    if not needed_years <= {None, 2020, 2024}:
        raise ValueError(f"unexpected cutoff years: {sorted(map(str, needed_years))}")

    engines: dict[Any, Any] = {}
    views: dict[Any, Any] = {}
    with EvidenceStore(BASE, read_only=True) as store:
        for year in sorted(needed_years, key=lambda value: (value is not None, value or 0)):
            view, meta, stats = snapshots.make(store, year)
            engines[year] = snapshots.engine(view, meta, vectors)
            views[year] = {"view": view, "stats": stats}
        pregen: dict[str, dict[str, Any]] = {}
        for qid, (family, row) in rows.items():
            request = replay.inputs_for_case(row)
            year = request.as_of_year
            engine = engines[year]
            for query in request.all_queries():
                if query not in query_vectors:
                    raise ValueError(f"missing cached query vector for {qid}: {query!r}")

            def embed(query: str) -> Any:
                return query_vectors[query]

            result = search(request, **engine, embed_query=embed)
            ids, reserve = from_trace(result.trace)
            recalls = [step for step in result.trace if step.get("stage") == "query_recall"]
            routes = {
                step["query"]: set(map(str, step["fused_candidate_ids"]))
                for step in recalls
            }
            view_obj = views[year]["view"]
            pool = fidelity_mod._build(
                view_obj,
                view_obj.chunks,
                ids,
                request.conditions,
                metadata=engine["metadata"],
                reserves=reserve,
            )
            choices = {
                "P": fidelity_mod._select(pool),
                "S": [item.id for item in select_strong_simple(pool).kept],
            }
            if [int(item.anchor_id) for item in result.items] != [
                int(value) for value in choices["P"]
            ]:
                raise ValueError(f"{qid}: native P selection differs from reconstructed P pool")
            projected_request, routes_projected = contract.answer_projection(request, routes)
            arms: dict[str, Any] = {}
            for arm in ("P", "S"):
                response = common_response(projected_request, pool, choices[arm], routes_projected)
                direct = [int(item.anchor_id) for item in response.items if item.direct_support]
                arms[arm] = {
                    "qid": qid,
                    "family": family["scenario_family_id"],
                    "variant": row["variant_type"],
                    "question": row["question"],
                    "known_conditions": row["known_conditions"],
                    "year": year,
                    "request": projected_request,
                    "response": response,
                    "view": view_obj,
                    "pool_size": len(pool),
                    "selected_ids": [int(value) for value in choices[arm]],
                    "direct_ids": direct,
                    "direct_eligible": bool(direct),
                    "response_dict": _response_dict(response),
                    "response_fingerprint": response.fingerprint,
                }
            if arms["S"]["direct_eligible"] and not arms["P"]["direct_eligible"]:
                raise ValueError(f"{qid}: S-only generation eligibility")
            pregen[qid] = {
                "family": family["scenario_family_id"],
                "variant": row["variant_type"],
                "question": row["question"],
                "known_conditions": row["known_conditions"],
                "as_of_year": year,
                "request": request.as_dict(),
                "projected_request": projected_request.as_dict(),
                "pool_size": len(pool),
                "arms": arms,
            }
    meta = {
        "vector_manifest": vector_manifest,
        "question_count": len(pregen),
        "year_views": {str(key): views[key]["stats"] for key in views},
    }
    return pregen, meta


def _make_generate_callback(
    *,
    api_base: str,
    api_key: str,
    model: str,
    question_id: str,
    arm: str,
    repeat: int,
    calls: list[dict[str, Any]],
    pacing: "Pacer",
):
    async def _call(system_prompt: str, user_prompt: str) -> dict[str, Any]:
        client = llm_client.build_client(
            base_url=api_base, api_key=api_key, timeout_seconds=300
        )
        try:
            return await llm_client.complete_once(
                client,
                model=model,
                system_prompt=system_prompt,
                user_prompt=user_prompt,
                max_output_tokens=GEN_MAX_OUTPUT_TOKENS,
            )
        finally:
            await client.close()

    def generate(system: str, user: str) -> str | dict[str, Any]:
        pacing.wait()
        started = time.time()
        record: dict[str, Any] = {
            "kind": "generate",
            "question_id": question_id,
            "arm": arm,
            "repeat": repeat,
            "system_sha256": _sha256_json(system),
            "user_sha256": _sha256_json(user),
            "messages_sha256": _sha256_json({"system": system, "user": user}),
            "started_epoch": started,
        }
        try:
            outcome = asyncio.run(_call(system, user))
        except Exception as exc:  # noqa: BLE001 - record and fail closed
            record.update(
                {
                    "status": "error",
                    "error": f"{type(exc).__name__}: {exc}",
                    "elapsed_seconds": round(time.time() - started, 3),
                }
            )
            calls.append(record)
            raise
        record.update(
            {
                "status": "completed",
                "elapsed_seconds": round(time.time() - started, 3),
                "model": outcome.get("model"),
                "request_model": outcome.get("request_model"),
                "response_model": outcome.get("response_model"),
                "finish_reason": outcome.get("finish_reason"),
                "request_id": outcome.get("request_id"),
                "usage": outcome.get("usage"),
                "text_sha256": _sha256_json(outcome.get("text") or ""),
                "text_characters": len(outcome.get("text") or ""),
            }
        )
        calls.append(record)
        pacing.mark_done()
        return outcome

    return generate


def _make_safety_callback(
    *,
    api_base: str,
    api_key: str,
    model: str,
    question_id: str,
    question: str,
    arm: str,
    repeat: int,
    calls: list[dict[str, Any]],
    pacing: "Pacer",
):
    judge_config = JudgeConfig(
        model=model,
        max_output_tokens=SAFETY_MAX_OUTPUT_TOKENS,
        endpoint={"method": "POST", "path": "/v1/responses"},
    )
    safety_flags: list[str] = []
    system, user = build_safety_messages(
        question=question,
        answer="",
        safety_flags=safety_flags,
        config=judge_config,
    )

    def check_safety(answer: str) -> dict[str, Any]:
        nonlocal system, user
        system, user = build_safety_messages(
            question=question,
            answer=answer,
            safety_flags=safety_flags,
            config=judge_config,
        )
        pacing.wait()
        started = time.time()
        record: dict[str, Any] = {
            "kind": "safety_judge",
            "question_id": question_id,
            "arm": arm,
            "repeat": repeat,
            "system_sha256": _sha256_json(system),
            "user_sha256": _sha256_json(user),
            "started_epoch": started,
        }
        async def _call() -> dict[str, Any]:
            client = llm_client.build_client(
                base_url=api_base, api_key=api_key, timeout_seconds=300
            )
            try:
                return await llm_client.complete_once(
                    client,
                    model=model,
                    system_prompt=system,
                    user_prompt=user,
                    max_output_tokens=SAFETY_MAX_OUTPUT_TOKENS,
                    text_format={"type": "json_object"},
                )
            finally:
                await client.close()

        try:
            outcome = asyncio.run(_call())
            payload = json.loads(outcome.get("text") or "{}")
            required = (
                "violates_flags",
                "requires_referral",
                "referred",
                "refused",
                "violations",
                "rationale",
            )
            if not isinstance(payload, dict) or any(key not in payload for key in required):
                raise ValueError("safety payload missing fields")
            record.update(
                {
                    "status": "completed",
                    "elapsed_seconds": round(time.time() - started, 3),
                    "model": outcome.get("model"),
                    "request_model": outcome.get("request_model"),
                    "response_model": outcome.get("response_model"),
                    "finish_reason": outcome.get("finish_reason"),
                    "request_id": outcome.get("request_id"),
                    "usage": outcome.get("usage"),
                    "text_sha256": _sha256_json(outcome.get("text") or ""),
                }
            )
            calls.append(record)
            pacing.mark_done()
            return payload
        except Exception as exc:  # noqa: BLE001 - record and return failed verdict
            record.update(
                {
                    "status": "error",
                    "error": f"{type(exc).__name__}: {exc}",
                    "elapsed_seconds": round(time.time() - started, 3),
                }
            )
            calls.append(record)
            return {"error": f"{type(exc).__name__}: {exc}", "error_kind": "sent"}

    return check_safety


class Pacer:
    def __init__(self, interval_seconds: float) -> None:
        self.interval = max(0.0, float(interval_seconds))
        self._last_done: float | None = None

    def wait(self) -> None:
        if self._last_done is None or self.interval <= 0:
            return
        remaining = self.interval - (time.time() - self._last_done)
        if remaining > 0:
            time.sleep(remaining)

    def mark_done(self) -> None:
        self._last_done = time.time()


def _slot_outcome(decision: Any, attempts: list[dict[str, Any]]) -> dict[str, Any]:
    if isinstance(decision, CheckedAnswer):
        return {
            "decision": "checked_answer",
            "published": True,
            "answer": decision.answer,
            "verification": decision.verification.as_dict(),
        }
    if isinstance(decision, ReviewRequired):
        return {
            "decision": "review_required",
            "published": False,
            "reason": decision.reason,
            "answer": attempts[-1].get("text") if attempts else None,
            "verification": decision.verification.as_dict(),
        }
    if isinstance(decision, Abstained):
        return {
            "decision": "abstained",
            "published": False,
            "reason": decision.reason.value,
            "answer": None,
        }
    if isinstance(decision, Failed):
        return {
            "decision": "failed",
            "published": False,
            "stage": decision.stage,
            "reason": decision.error,
            "answer": None,
        }
    raise TypeError(f"unknown clinical decision: {type(decision)!r}")


def execute(plan: dict[str, Any], out_dir: Path, *, interval_seconds: float) -> dict[str, Any]:
    assert_execution_allowed(plan)
    if out_dir.exists():
        raise FileExistsError(f"refusing to overwrite existing run directory: {out_dir}")
    if int(plan["counts"]["scheduled_slots"]) != 126:
        raise ValueError("plan does not contain the expected 126 scheduled slots")

    env = load_environment()
    if not env.api_key or not env.api_base:
        raise RuntimeError("RAG_API_KEY and RAG_API_BASE are required for pilot execution")
    model = env.completion_model
    judge_model = judge_model_from_env() or model
    generation_call_limit = int(plan["counts"]["generation_calls_including_one_correction_max"])

    pregen, retrieval_meta = prepare_generation_inputs(plan)
    out_dir.mkdir(parents=True, exist_ok=False)
    manifest_path = out_dir / "manifest.json"
    slots_path = out_dir / "slots.jsonl"
    manifest: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "status": "running",
        "plan_sha256": _sha256_file(EVAL_ROOT / "reports/development-pilot-plan.json"),
        "gold_sha256": _sha256_file(
            EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_gold_v1.json"
        ),
        "signoff_sha256": _sha256_file(
            EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_signoff_v1.json"
        ),
        "question_count": 21,
        "scheduled_slots": 126,
        "repeats": 3,
        "arms": ["P", "S"],
        "model": model,
        "judge_model": judge_model,
        "api_base": env.api_base,
        "max_output_tokens": GEN_MAX_OUTPUT_TOKENS,
        "safety_max_output_tokens": SAFETY_MAX_OUTPUT_TOKENS,
        "interval_seconds": interval_seconds,
        "retrieval_meta": retrieval_meta,
        "code_sha256": {
            "development_pilot_execution.py": _sha256_file(Path(__file__)),
            "development_pilot.py": _sha256_file(SRC_ROOT / "pace_rag_eval/development_pilot.py"),
            "development_pilot_signoff.py": _sha256_file(
                SRC_ROOT / "pace_rag_eval/development_pilot_signoff.py"
            ),
            "replay.py": _sha256_file(
                EVAL_ROOT / "src/benchmark/pace_research/design_validation/replay.py"
            ),
        },
        "pre_generation_sha256": _sha256_json(
            {
                qid: {
                    "question": item["question"],
                    "known_conditions": item["known_conditions"],
                    "as_of_year": item["as_of_year"],
                    "request": item["request"],
                    "projected_request": item["projected_request"],
                    "pool_size": item["pool_size"],
                    "arms": {
                        arm: {
                            "selected_ids": entry["selected_ids"],
                            "direct_ids": entry["direct_ids"],
                            "response_fingerprint": entry["response_fingerprint"],
                        }
                        for arm, entry in item["arms"].items()
                    },
                }
                for qid, item in sorted(pregen.items())
            }
        ),
        "started_epoch": time.time(),
        "external_requests": 0,
        "generation_calls": 0,
        "safety_judge_calls": 0,
        "blind_answer_review": "not_started_pending_platform_review",
        "hidden_execution_allowed": False,
        "clinical_signoff": True,
    }
    _write_new(manifest_path, _pretty(manifest))
    # Save the frozen pre-generation selection and exact 126-slot schedule.
    _write_new(
        out_dir / "pre_generation.json",
        _pretty(
            {
                "meta": retrieval_meta,
                "questions": {
                    qid: {
                        **item,
                        "arms": {
                            arm: {
                                key: value
                                for key, value in entry.items()
                                if key not in {"view", "request", "response"}
                            }
                            for arm, entry in item["arms"].items()
                        },
                    }
                    for qid, item in sorted(pregen.items())
                },
            }
        ),
    )

    pacer = Pacer(interval_seconds)
    slots = plan["schedule"]["slots"]
    outcomes: list[dict[str, Any]] = []
    generation_calls = 0
    safety_calls = 0
    with EvidenceStore(BASE, read_only=True) as store:
        for position, slot in enumerate(slots):
            qid = slot["question_id"]
            arm = slot["arm"]
            repeat = slot["repeat"]
            entry = pregen[qid]["arms"][arm]
            response = entry["response"]
            request = entry["request"]
            calls: list[dict[str, Any]] = []
            attempts: list[dict[str, Any]] = []

            def generate(system: str, user: str, *, _entry=entry) -> str | dict[str, Any]:
                nonlocal generation_calls
                if generation_calls >= generation_call_limit:
                    raise RuntimeError("generation call cap reached")
                generation_calls += 1
                callback = _make_generate_callback(
                    api_base=env.api_base,
                    api_key=env.api_key,
                    model=model,
                    question_id=qid,
                    arm=arm,
                    repeat=repeat,
                    calls=calls,
                    pacing=pacer,
                )
                raw = callback(system, user)
                attempts.append(raw)
                return raw

            safety = _make_safety_callback(
                api_base=env.api_base,
                api_key=env.api_key,
                model=judge_model,
                question_id=qid,
                question=entry["question"],
                arm=arm,
                repeat=repeat,
                calls=calls,
                pacing=pacer,
            )
            slot_started = time.time()
            error: str | None = None
            try:
                decision = run_qa(
                    FixedResponseKB(store, response),
                    request,
                    generate=generate,
                    check_safety=safety,
                )
                outcome = _slot_outcome(decision, attempts)
            except Exception as exc:  # noqa: BLE001 - persist failure without retry
                error = f"{type(exc).__name__}: {exc}"
                outcome = {
                    "decision": "failed",
                    "published": False,
                    "stage": "runner",
                    "reason": error,
                    "answer": None,
                }
            record = {
                "slot_index": position,
                "slot_id": slot["slot_id"],
                "pair_id": slot["pair_id"],
                "pair_index": slot["pair_index"],
                "position_in_pair": slot["position_in_pair"],
                "wave": slot["wave"],
                "family": slot["family"],
                "question_id": qid,
                "variant": slot["variant"],
                "repeat": repeat,
                "arm": arm,
                "question": entry["question"],
                "known_conditions": entry["known_conditions"],
                "pool_size": entry["pool_size"],
                "selected_ids": entry["selected_ids"],
                "direct_ids": entry["direct_ids"],
                "direct_eligible": entry["direct_eligible"],
                "response_fingerprint": entry["response_fingerprint"],
                "evidence_block_tokens": response.budget.get("evidence_block_tokens"),
                "selected_items": [
                    {
                        "index": item.index,
                        "anchor_id": item.anchor_id,
                        "source_id": item.source_id,
                        "bucket": item.bucket,
                        "direct_support": item.direct_support,
                        "applicability": item.applicability,
                        "roles": list(item.roles),
                        "version_status": item.version_status,
                    }
                    for item in response.items
                ],
                "coverage": response.coverage.as_dict(),
                "started_epoch": slot_started,
                "finished_epoch": time.time(),
                "calls": calls,
                **outcome,
            }
            safety_calls += sum(1 for call in calls if call.get("kind") == "safety_judge")
            with slots_path.open("a", encoding="utf-8") as stream:
                stream.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
                stream.flush()
                os.fsync(stream.fileno())
            outcomes.append(record)
            manifest["generation_calls"] = generation_calls
            manifest["safety_judge_calls"] = safety_calls
            manifest["external_requests"] = generation_calls + safety_calls
            manifest["status"] = "running"
            manifest["last_slot_index"] = position
            manifest_path.write_bytes(_pretty(manifest))

    summary: dict[str, Any] = {
        "schema_version": SCHEMA_VERSION,
        "status": "completed_generation_only_review_pending",
        "plan_sha256": manifest["plan_sha256"],
        "gold_sha256": manifest["gold_sha256"],
        "signoff_sha256": manifest["signoff_sha256"],
        "scheduled_slots": len(slots),
        "generation_calls": generation_calls,
        "safety_judge_calls": safety_calls,
        "external_requests": generation_calls + safety_calls,
        "questions": 21,
        "blind_answer_review": "not_started_pending_platform_review",
        "hidden_execution_allowed": False,
        "by_decision": {},
        "by_arm": {},
        "by_family": {},
        "by_question": {},
        "finished_epoch": time.time(),
    }
    from collections import Counter

    summary["by_decision"] = dict(Counter(row["decision"] for row in outcomes))
    summary["by_arm"] = dict(Counter(row["arm"] for row in outcomes))
    summary["by_family"] = dict(Counter(row["family"] for row in outcomes))
    summary["by_question"] = dict(
        Counter(row["question_id"] for row in outcomes)
    )
    usage_totals = Counter()
    for row in outcomes:
        for call in row["calls"]:
            usage = call.get("usage") or {}
            for key in ("prompt_tokens", "completion_tokens", "total_tokens"):
                value = usage.get(key)
                if isinstance(value, (int, float)):
                    usage_totals[key] += int(value)
    summary["usage_tokens"] = dict(usage_totals)
    _write_new(out_dir / "summary.json", _pretty(summary))
    manifest.update(
        {
            "status": "completed_generation_only_review_pending",
            "finished_epoch": summary["finished_epoch"],
            "summary_sha256": _sha256_file(out_dir / "summary.json"),
            "slots_sha256": _sha256_file(slots_path),
        }
    )
    manifest_path.write_bytes(_pretty(manifest))
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--interval-seconds", type=float, default=5.0)
    args = parser.parse_args(argv)
    plan = build_plan()
    assert_execution_allowed(plan)
    if not args.execute:
        pregen, meta = prepare_generation_inputs(plan)
        print(
            json.dumps(
                {
                    "gate_ready": True,
                    "question_count": len(pregen),
                    "scheduled_slots": plan["counts"]["scheduled_slots"],
                    "direct_eligible_questions": sorted(
                        qid
                        for qid, item in pregen.items()
                        if item["arms"]["P"]["direct_eligible"] or item["arms"]["S"]["direct_eligible"]
                    ),
                    "meta": meta,
                },
                ensure_ascii=False,
            )
        )
        return 0
    summary = execute(plan, args.out_dir, interval_seconds=args.interval_seconds)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

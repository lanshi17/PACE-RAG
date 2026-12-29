"""Offline-only gpt-6-luna:stable revision material.

The model name is accepted as an auditable identity, but it is deliberately
not executable: this repository has no provider, production route,
credential environment variable, or official price for it.
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

MODEL = "gpt-6-luna:stable"
RESPONSES_ENDPOINT = {"method": "POST", "path": "/v1/responses"}
REPO = Path(__file__).resolve().parents[4]
PROTOCOL = REPO / "eval/src/benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1/candidate-protocol.json"
PROTOCOL_SHA256 = "4f54c76a5d917d44c3f4559715b45fd58724c4176427dc984d877dc995e05921"


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _canon(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def candidate_batch_spec(*, batch_id: str = "pace-gpt6-luna-revision-20261109-v1") -> dict[str, Any]:
    """Return a serialisable, non-runnable candidate spec."""
    return {
        "batch_id": batch_id,
        "status": "offline_candidate_blocked",
        "model": MODEL,
        "gen_model": MODEL,
        "judge_model": MODEL,
        "generation_prompt_version": "pace-v2",
        "model_registry_status": "identified_unresolved",
        "provider": None,
        "api_base": None,
        "route_status": "unresolved",
        "credential_env": None,
        "endpoints": {"generate": dict(RESPONSES_ENDPOINT), "judge": dict(RESPONSES_ENDPOINT)},
        "gen_max_output_tokens": 4096,
        "judge_max_output_tokens": 4096,
        "message_schema": "Responses API input=[{role,content}], output_text/output blocks",
        "budget": {
            "token_budget": 8192,
            "planned_requests": None,
            "cost_cap_usd": None,
            "pricing_status": "unresolved",
            "official_price": None,
        },
        "production_authorized": False,
        "executed": False,
        "external_requests": 0,
        "blockers": [
            "provider 未登记",
            "production route/api_base 未登记",
            "credential_env 未登记",
            "官方 Standard 价格未登记，预算金额不可计算",
        ],
        "required_resolution": ["provider", "route/api_base", "credential_env", "official pricing source"],
    }


def local_stub_spec(*, batch_id: str = "pace-gpt6-luna-local-stub-20261109-v1") -> dict[str, Any]:
    """Return an isolated loopback stub spec for contract tests only."""
    spec = candidate_batch_spec(batch_id=batch_id)
    spec.update({
        "status": "offline_stub_only",
        "provider": "local_stub",
        "api_base": "http://127.0.0.1",
        "route_status": "loopback_test_only",
        "credential_env": {"generate": "LOCAL_STUB_KEY", "judge": "LOCAL_STUB_KEY"},
        "production_authorized": False,
    })
    return spec


def build_real50_candidate(
    out: Path,
    *,
    run_id: str = "PACE-SOTA-A-01-real50-20261109-v1",
) -> dict[str, Any]:
    """Build an independent, unresolved real50 candidate without side effects.

    This deliberately does not reuse the historical gpt-5 builder: the SOTA
    model has no registered provider, route, credential binding, or official
    price.  Those fields remain ``None`` so any execution path fails closed.
    """
    from benchmark.pace_research.coord01_local import current_code, load_protocol
    from benchmark.pace_research.run_gate import material_fingerprint, plan_requests

    protocol = load_protocol()
    if _sha(PROTOCOL) != PROTOCOL_SHA256:
        raise RuntimeError("fixed protocol hash drift")
    run_prefix, separator, run_suffix = run_id.partition("-real50-")
    if not separator or not run_prefix or not run_suffix:
        raise ValueError("run_id must contain a non-empty '-real50-' prefix and suffix")
    blocks = protocol["blocking"]["blocks"]
    out.mkdir(parents=True, exist_ok=True)
    specs = []
    for block in blocks:
        qids = list(block["question_ids"])
        safety = list(block["safety_question_ids"])
        plan = plan_requests(question_ids=qids, safety_question_ids=safety,
                             arms=["P", "A11", "S_mmr"], repeats=1)
        specs.append({
            "batch_id": f"{run_prefix}-real50-{block['block_id']}-{run_suffix}",
            "question_ids": qids, "safety_question_ids": safety,
            "arms": ["P", "A11", "S_mmr"], "repeats": 1,
            "k": 16, "token_budget": 8192, "max_per_source": 2,
            "mmr_lambda": 0.7, "gen_model": MODEL, "judge_model": MODEL,
            "generation_prompt_version": "pace-v2",
            "provider": None, "api_base": None,
            "endpoints": {"generate": dict(RESPONSES_ENDPOINT), "judge": dict(RESPONSES_ENDPOINT)},
            "gen_max_output_tokens": 4096, "judge_max_output_tokens": 4096,
            "message_overhead_tokens": 16, "message_overhead_is_estimate": True,
            "planned_requests": plan["planned_requests"],
            "cost_cap_usd": None,
            "prices": None, "price_source": None,
            "credential_env": None, "route_status": "unresolved",
            "model_registry_status": "identified_unresolved",
            "local_fixture": False, "production_authorized": False, "executed": False,
            "external_requests": 0, "cost_cap_is_authorization": False,
            "budget_status": "unresolved", "pricing_status": "unresolved",
            "safety_judge": bool(safety),
        })
    manifest = {
        "artifact": "pace_sota_a01_real50_candidate",
        "run_id": run_id,
        "protocol_path": str(PROTOCOL.relative_to(REPO)),
        "protocol_sha256": PROTOCOL_SHA256,
        "blocks": [b["block_id"] for b in blocks],
        "block_questions": {b["block_id"]: list(b["question_ids"]) for b in blocks},
        "block_batches": {b["block_id"]: s["batch_id"] for b, s in zip(blocks, specs)},
        "block_max_requests": {b["block_id"]: s["planned_requests"] for b, s in zip(blocks, specs)},
        "global_max_requests": sum(s["planned_requests"] for s in specs),
        "global_cost_cap_usd": None,
        "arms": ["P", "A11", "S_mmr"], "repeats": 1,
        "gen_model": MODEL, "judge_model": MODEL,
        "generation_prompt_version": "pace-v2",
        "provider": None, "route": None, "credential_env": None,
        "endpoints": {"generate": dict(RESPONSES_ENDPOINT), "judge": dict(RESPONSES_ENDPOINT)},
        "prices": None, "price_source": None,
        "model_registry_status": "identified_unresolved",
        "code_sha256": current_code(), "material_sha256": material_fingerprint(),
        "production_authorized": False, "executed": False, "external_requests": 0,
        "status": "offline_candidate_blocked",
        "blockers": ["provider unresolved", "route/api_base unresolved", "credential_env unresolved", "official pricing unresolved"],
    }
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    for block, spec in zip(blocks, specs):
        d = out / "specs"; d.mkdir(exist_ok=True)
        (d / f"{block['block_id']}.json").write_text(json.dumps(spec, ensure_ascii=False, indent=2) + "\n")
    (out / "candidate.json").write_text(json.dumps({
        "artifact": manifest["artifact"], "run_id": manifest["run_id"],
        "status": manifest["status"], "external_requests": 0,
        "production_authorized": False, "executed": False,
        "planned_requests": manifest["global_max_requests"], "cost_cap_usd": None,
        "model": MODEL, "interface": "Responses",
    }, ensure_ascii=False, indent=2) + "\n")
    return manifest


def preview_real50_candidate(candidate_dir: Path) -> dict[str, Any]:
    """Pure read-only preview; unresolved runtime bindings must stay blocked."""
    from benchmark.pace_research.coord01_local import current_code
    from benchmark.pace_research.run_gate import material_fingerprint, plan_requests

    d = Path(candidate_dir)
    checks: dict[str, bool] = {}
    errors: list[str] = []
    try:
        m = json.loads((d / "manifest.json").read_text())
        p = json.loads(PROTOCOL.read_text())
        ss = [json.loads((d / "specs" / f"{b}.json").read_text()) for b in m["blocks"]]
        checks["protocol_hash"] = _sha(PROTOCOL) == PROTOCOL_SHA256 == m.get("protocol_sha256")
        checks["blocks_questions"] = m["blocks"] == ["B1", "B2", "B3", "B4", "B5"] and sum(len(s["question_ids"]) for s in ss) == 50
        checks["unique_questions"] = len({q for s in ss for q in s["question_ids"]}) == 50
        checks["requests"] = m["global_max_requests"] == 309 and [s["planned_requests"] for s in ss] == [60, 60, 60, 60, 69]
        checks["model_interface"] = all(s["gen_model"] == MODEL and s["judge_model"] == MODEL and s["endpoints"] == {"generate": dict(RESPONSES_ENDPOINT), "judge": dict(RESPONSES_ENDPOINT)} for s in ss)
        checks["prompt_version"] = m.get("generation_prompt_version") == "pace-v2" and all(s.get("generation_prompt_version") == "pace-v2" for s in ss)
        checks["unresolved_fail_closed"] = all(s.get("provider") is None and s.get("api_base") is None and s.get("credential_env") is None and s.get("prices") is None and s.get("cost_cap_usd") is None and s.get("production_authorized") is False and s.get("executed") is False for s in ss)
        checks["code_current"] = m.get("code_sha256") == current_code()
        checks["material_current"] = m.get("material_sha256") == material_fingerprint()
        checks["no_external_requests"] = m.get("external_requests") == 0 and not (d / "run").exists()
        checks["plan_formula"] = all(s["planned_requests"] == plan_requests(question_ids=s["question_ids"], safety_question_ids=s["safety_question_ids"], arms=s["arms"], repeats=s["repeats"])["planned_requests"] for s in ss)
    except Exception as exc:
        errors.append(f"{type(exc).__name__}: {exc}")
        checks.setdefault("load", False)
    return {"status": "offline_candidate_blocked", "ok": bool(checks) and all(checks.values()), "checks": checks, "errors": errors, "external_requests": 0, "authorization": {"production_authorized": False, "release_record": None}, "note": "preview only; unresolved provider/route/credential/pricing intentionally fail closed"}


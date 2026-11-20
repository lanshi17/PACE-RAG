import json

from benchmark.pace_research.gpt6_luna_candidate import (
    build_real50_candidate,
    candidate_batch_spec,
    local_stub_spec,
    preview_real50_candidate,
)
from benchmark.pace_research.official_pricing import MODEL_REGISTRY, official_price_for, price_matches_official
from benchmark.pace_research.run_gate import GateError, _check_spec


def test_luna_is_explicitly_known_but_unresolved():
    assert MODEL_REGISTRY["gpt-6-luna:stable"]["status"] == "identified_unresolved"
    info = official_price_for("gpt-6-luna:stable")
    assert info["pricing_status"] == "unresolved"
    assert price_matches_official("gpt-6-luna:stable", input_price=1, cached_input_price=1, output_price=1) is None


def test_candidate_is_non_runnable_and_auditable():
    spec = candidate_batch_spec()
    assert spec["gen_model"] == spec["judge_model"] == "gpt-6-luna:stable"
    assert spec["generation_prompt_version"] == "pace-v2"
    assert spec["endpoints"]["generate"] == {"method": "POST", "path": "/v1/responses"}
    assert spec["provider"] is None and spec["api_base"] is None and spec["credential_env"] is None
    assert spec["budget"]["cost_cap_usd"] is None
    assert spec["external_requests"] == 0


def test_production_gate_rejects_unresolved_luna():
    spec = {
        "batch_id": "luna",
        "question_ids": ["q1"],
        "arms": ["P", "A11", "S_mmr"],
        "k": 16,
        "token_budget": 8192,
        "max_per_source": 2,
        "mmr_lambda": 0.7,
        "repeats": 1,
        "gen_model": "gpt-6-luna:stable",
        "judge_model": "gpt-6-luna:stable",
        "provider": "unknown",
        "api_base": "http://127.0.0.1",
        "endpoints": {"generate": {"method": "POST", "path": "/v1/responses"}, "judge": {"method": "POST", "path": "/v1/responses"}},
        "gen_max_output_tokens": 4096,
        "judge_max_output_tokens": 4096,
        "message_overhead_tokens": 16,
        "planned_requests": 6,
        "cost_cap_usd": 1.0,
        "prices": {"input": 1.25, "cached_input": 0.125, "output": 10.0, "tier": "Standard"},
        "safety_judge": False,
    }
    try:
        _check_spec(spec, None)
    except GateError as exc:
        assert "gpt-6-luna:stable" in str(exc)
    else:
        raise AssertionError("unresolved model must be rejected")


def test_local_stub_has_explicit_loopback_binding():
    spec = local_stub_spec()
    assert spec["api_base"] == "http://127.0.0.1"
    assert spec["provider"] == "local_stub"
    assert spec["production_authorized"] is False


def test_new_real50_candidate_binds_v2_and_current_code_but_stays_blocked(tmp_path):
    candidate_dir = tmp_path / "real50-candidate"
    run_id = "PACE-SOTA-A-01R1-real50-20261113-v1"
    manifest = build_real50_candidate(candidate_dir, run_id=run_id)

    assert manifest["run_id"] == run_id
    assert manifest["generation_prompt_version"] == "pace-v2"
    report = preview_real50_candidate(candidate_dir)

    assert report["ok"] is True
    assert report["external_requests"] == 0
    assert report["authorization"]["production_authorized"] is False
    specs = [json.loads(path.read_text()) for path in sorted((candidate_dir / "specs").glob("*.json"))]
    assert len(specs) == 5
    assert all(spec["generation_prompt_version"] == "pace-v2" for spec in specs)
    assert all(spec["provider"] is None and spec["api_base"] is None for spec in specs)


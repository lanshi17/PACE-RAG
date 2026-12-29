"""PACE-EVAL-05-PREFLIGHT 回归：规格/计划/离线等价/模拟/审计/只读/CLI 边界。"""

from __future__ import annotations

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
MODULE = "benchmark.pace_research.eval05_preflight"
PROTOCOL = REPO / "eval/src/benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1/candidate-protocol.json"
DELIVERY = REPO / "eval/src/benchmark/results/pace_research/eval/pace-eval05-preflight-r3-20261102-v1"
TIKTOKEN = REPO / "eval/src/benchmark/results/pace_research/diagnostics/pace-diag02ar2-20261031-v1/runtime/tiktoken-cache"


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
    env.pop("NODE_USE_ENV_PROXY", None)
    env["TIKTOKEN_CACHE_DIR"] = str(TIKTOKEN)
    env["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    env["PYTHONPATH"] = str(REPO) + os.pathsep + str(REPO / "src") + os.pathsep + str(REPO / "eval")
    return env


def _run(out: Path, protocol: Path = PROTOCOL, timeout: int = 1200) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-u", "-m", MODULE, "--protocol", str(protocol), "--out", str(out)],
        cwd=REPO, env=_env(), capture_output=True, text=True, timeout=timeout,
    )


@pytest.fixture(scope="module")
def protocol() -> dict:
    return json.loads(PROTOCOL.read_text(encoding="utf-8"))


@pytest.fixture(scope="module")
def specs(protocol) -> dict:
    from benchmark.pace_research.eval05_preflight import spec_errors, build_specs

    built = build_specs(protocol)
    assert spec_errors(built, protocol) == []
    return built


@pytest.fixture(scope="module")
def offline_data(protocol) -> dict:
    from benchmark.pace_research.eval05_preflight import rebuild_offline

    return rebuild_offline(protocol)


@pytest.fixture(scope="module")
def schedule(protocol, offline_data) -> dict:
    from benchmark.pace_research.eval05_preflight import bound_schedule, build_schedule, schedule_errors

    built = build_schedule(protocol)
    bound_schedule(built, offline_data, protocol)
    assert schedule_errors(built, protocol, offline_data) == []
    return built


def test_protocol_hash_pinned(tmp_path) -> None:
    from benchmark.pace_research.eval05_preflight import PreflightError, load_protocol

    data = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    data["fixed_inputs"]["question_ids"][0] = "PU-L9-999"
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(data), encoding="utf-8")
    with pytest.raises(PreflightError):
        load_protocol(bad)


def test_specs_draft_and_budget(specs) -> None:
    total = specs["total"]
    assert total["batch_id"] is None
    assert total["executed"] is False and total["production_authorized"] is False
    assert total["planned_requests"] == 309 and total["n_units"] == 150
    assert total["endpoints"] == {"generate": {"method": "POST", "path": "/v1/responses"},
                                  "judge": {"method": "POST", "path": "/v1/responses"}}
    assert total["safety_judge"] is True
    assert total["cost_cap_is_authorization"] is False
    assert total["frozen_inputs"]
    assert set(total["metadata"]["files"]) == {"schema.json", "anchor-metadata.jsonl", "relations.jsonl",
        "comparison-config.json", "source-family-review.json", "source-catalog.jsonl",
        "role-review-corrections.jsonl", "coverage.json"}
    assert len(total["metadata"]["source_text_sha256"]) >= 20
    assert specs["totals"]["budget_sum_usd"] == "19.999999"
    assert specs["totals"]["rounding_remainder_usd"] == "0.000001"
    assert [b["planned_requests"] for b in specs["blocks"]] == [60, 60, 60, 60, 69]
    assert all(b["batch_id"] is None for b in specs["blocks"])
    assert [b["safety_judge"] for b in specs["blocks"]] == [False, False, False, False, True]
    assert all(b["cost_cap_is_authorization"] is False for b in specs["blocks"])


def test_protocol_mutation_rejected(protocol) -> None:
    from benchmark.pace_research.eval05_preflight import PreflightError, build_specs

    bad = copy.deepcopy(protocol)
    bad["selection_and_generation"]["gen_model"] = "fake"
    with pytest.raises(PreflightError):
        build_specs(bad)


def test_gate_compatibility(specs) -> None:
    from benchmark.pace_research.eval05_preflight import gate_compatibility

    results = gate_compatibility(specs)
    assert len(results) == 6
    assert all(r["gate_compatible"] for r in results), results


def test_spec_rejections(protocol, specs) -> None:
    from benchmark.pace_research.eval05_preflight import spec_errors

    def mutate(fn) -> dict:
        clone = copy.deepcopy(specs)
        fn(clone)
        return clone

    def set_batch(s):
        s["total"]["batch_id"] = "prod-1"

    def set_exec(s):
        s["total"]["executed"] = True

    def set_auth(s):
        s["total"]["production_authorized"] = True

    def swap_q(s):
        s["total"]["question_ids"][0] = "PU-L9-999"

    def swap_safety(s):
        s["total"]["safety_question_ids"][0] = "PU-L1-001"

    def swap_arm(s):
        s["blocks"][0]["arms"] = ["P", "A11"]

    def swap_repeat(s):
        s["blocks"][0]["repeats"] = 2

    def nan_budget(s):
        s["blocks"][0]["cost_cap_usd"] = "NaN"

    def inf_budget(s):
        s["blocks"][1]["cost_cap_usd"] = "Infinity"

    def bool_budget(s):
        s["blocks"][2]["cost_cap_usd"] = True

    def negative(s):
        s["blocks"][3]["cost_cap_usd"] = "-1"

    def wrong_sum(s):
        s["blocks"][0]["cost_cap_usd"] = "3.8"

    def wrong_order(s):
        s["blocks"][0], s["blocks"][1] = s["blocks"][1], s["blocks"][0]

    def wrong_req(s):
        s["blocks"][4]["planned_requests"] = 70

    def wrong_model(s):
        s["total"]["gen_model"] = "fake"

    def block_auth(s):
        s["blocks"][0]["production_authorized"] = True

    def fake_remainder(s):
        s["totals"]["rounding_remainder_usd"] = "0.000000"

    def wrong_endpoint(s):
        s["total"]["endpoints"]["judge"]["path"] = "/v1/chat"

    def missing_metadata(s):
        s["total"]["metadata"]["files"].pop("schema.json")

    def block_model(s):
        s["blocks"][0]["gen_model"] = "fake"

    def block_endpoint(s):
        s["blocks"][1]["endpoints"]["judge"]["path"] = "/v1/chat"

    def block_output_cap(s):
        s["blocks"][2]["judge_max_output_tokens"] = 2048

    def block_safety_true(s):
        s["blocks"][3]["safety_judge"] = True

    def block_metadata_empty(s):
        s["blocks"][0]["metadata"] = {}

    def block_cost_cap(s):
        s["blocks"][1]["cost_cap_usd"] = "3.88"

    def total_repeats_bool(s):
        s["total"]["repeats"] = True

    def total_nq_1(s):
        s["total"]["n_questions"] = 1

    def total_frozen_removed(s):
        s["total"]["frozen_inputs"] = {}

    def total_cap_auth(s):
        s["total"]["cost_cap_is_authorization"] = True

    def total_version(s):
        s["total"]["selection_config_version"] = "WRONG"

    def total_nq_float(s):
        s["total"]["n_questions"] = 50.0

    def total_ns_float(s):
        s["total"]["n_safety"] = 3.0

    def total_nu_float(s):
        s["total"]["n_units"] = 150.0

    def block_version(s):
        s["blocks"][0]["selection_config_version"] = "WRONG"

    def block_ns_false(s):
        s["blocks"][0]["n_safety"] = False

    def block_nq_float(s):
        s["blocks"][0]["n_questions"] = 10.0

    def block_order_float(s):
        s["blocks"][0]["order"] = 1.0

    for fn in (set_batch, set_exec, set_auth, swap_q, swap_safety, swap_arm, swap_repeat,
               nan_budget, inf_budget, bool_budget, negative, wrong_sum, wrong_order, wrong_req,
               wrong_model, block_auth, fake_remainder, wrong_endpoint, missing_metadata,
               block_model, block_endpoint, block_output_cap, block_safety_true,
               block_metadata_empty, block_cost_cap, total_repeats_bool, total_nq_1,
               total_frozen_removed, total_cap_auth, total_version, total_nq_float,
               total_ns_float, total_nu_float, block_version, block_ns_false,
               block_nq_float, block_order_float):
        assert spec_errors(mutate(fn), protocol), fn.__name__


def test_schedule_150_309(schedule) -> None:
    units, steps = schedule["units"], schedule["steps"]
    assert len(units) == 150 and len(steps) == 309
    assert len({u["unit_key"] for u in units}) == 150
    assert len({s["logical_key"] for s in steps}) == 309
    assert [s["step_index"] for s in steps] == list(range(1, 310))
    assert sum(1 for s in steps if s["kind"] == "safety_judge") == 9
    assert sum(1 for u in units if u["is_safety"]) == 9
    blocks = [sum(1 for s in steps if s["block_id"] == f"B{i}") for i in range(1, 6)]
    assert blocks == [60, 60, 60, 60, 69]


def test_schedule_rejections(protocol, schedule, offline_data) -> None:
    from benchmark.pace_research.eval05_preflight import schedule_errors

    def expect_reject(mutate) -> None:
        clone = copy.deepcopy(schedule)
        mutate(clone)
        assert schedule_errors(clone, protocol, offline_data), mutate.__name__

    def dup(s):
        s["steps"].append(copy.deepcopy(s["steps"][0]))

    def bad_pre(s):
        s["steps"][1]["prerequisite"] = "B1|PU-L1-001|0|A11|generate"

    def missing(s):
        s["steps"] = [x for x in s["steps"] if x["kind"] != "safety_judge"]

    def kind_lies(s):
        s["steps"][0]["kind"] = "judge_answer"

    def swap_first(s):
        s["steps"][0], s["steps"][1] = s["steps"][1], s["steps"][0]
        for i, x in enumerate(s["steps"], 1):
            x["step_index"] = i

    def rename(s):
        for x in s["steps"]:
            parts = x["logical_key"].split("|")
            parts[1] = "PU-L9-999"
            x["logical_key"] = "|".join(parts)
            x["question_id"] = "PU-L9-999"

    def b2_first(s):
        b2 = [x for x in s["steps"] if x["block_id"] == "B2"]
        rest = [x for x in s["steps"] if x["block_id"] != "B2"]
        s["steps"] = b2 + rest
        for i, x in enumerate(s["steps"], 1):
            x["step_index"] = i

    def input_zero(s):
        s["steps"][0]["binding"]["input_tokens_estimate"] = 0

    def hash_fake(s):
        s["steps"][0]["binding"]["messages_sha256"] = "0" * 64

    def cost_zero(s):
        s["steps"][0]["binding"]["estimated_cost_usd"] = "0"

    def binding_missing(s):
        s["steps"][0].pop("binding")

    def judge_binding_missing(s):
        s["steps"][1].pop("binding")

    def unit_arm_lie(s):
        s["units"][0]["arm"] = "EXTRA"

    def top_cap_one(s):
        s["steps"][0]["output_cap_tokens"] = 1

    def unit_generate_step(s):
        s["units"][0]["generate_step"] = "WRONG"

    def unit_is_safety(s):
        s["units"][0]["is_safety"] = True

    def binding_cap_float(s):
        s["steps"][0]["binding"]["output_cap_tokens"] = 4096.0

    def fully_renamed_protocol(s, protocol):
        bad = copy.deepcopy(protocol)
        for block in bad["blocking"]["blocks"]:
            block["question_ids"] = [q.replace("PU-L1", "PU-L9") for q in block["question_ids"]]
        bad["fixed_inputs"]["question_ids"] = [q.replace("PU-L1", "PU-L9") for q in bad["fixed_inputs"]["question_ids"]]
        return bad

    for fn in (dup, bad_pre, missing, kind_lies, swap_first, rename, b2_first,
               input_zero, hash_fake, cost_zero, binding_missing, judge_binding_missing,
               unit_arm_lie, top_cap_one, unit_generate_step, unit_is_safety, binding_cap_float):
        expect_reject(fn)
    bad_protocol = fully_renamed_protocol(None, protocol)
    assert schedule_errors(schedule, bad_protocol, offline_data)
    assert schedule_errors(schedule)  # 省略 protocol 必须拒绝


@pytest.fixture(scope="module")
def offline(offline_data) -> dict:
    from benchmark.pace_research.eval05_preflight import compare_offline

    return {"rebuilt": offline_data, "comparison": compare_offline(offline_data)}


def test_offline_equivalence(offline) -> None:
    comparison = offline["comparison"]
    assert comparison["n_rows"] == 150
    assert comparison["object_equal"] is True
    assert comparison["summary_equal"] is True
    hashes = offline["rebuilt"]["hashes"]
    assert len(hashes) == 150
    for row in hashes.values():
        assert row["messages_sha256"] and row["system_prompt_sha256"]
        assert row["raw_message_tokens"] > 0
        assert row["reservation_message_sha256"] != row["canonical_messages_sha256"]
    first = hashes["PU-L1-001|P|0"]
    assert first["raw_message_tokens"] == 8018


def test_current_source_offline_rebuild_is_available(protocol) -> None:
    """运行时协调器需要与当前选择规则绑定的独立基线。"""
    from benchmark.pace_research.eval05_preflight import rebuild_offline

    current = rebuild_offline(protocol, frozen_rules=False)
    assert current["n_units"] == 150
    assert len(current["hashes"]) == 150
    assert all(row["messages_sha256"] and row["evidence_block_sha256"] for row in current["hashes"].values())


def test_simulation_matrix(protocol) -> None:
    from benchmark.pace_research.eval05_preflight import simulate

    result = simulate(protocol)
    assert result["all_hold"] is True
    by_name = {s["scenario"]: s for s in result["scenarios"]}
    assert by_name["pending_reservations_occupy_cap"]["rejected_reason"] == "budget_insufficient"
    assert by_name["negative_reservation_rejected"]["reason"] == "invalid_amount"
    assert by_name["started_block_stops_after_halt"]["reason"] == "global_halt"
    assert by_name["started_block_stops_after_halt"]["total"] is None
    assert by_name["duplicate_settlement_rejected"]["reason"] == "double_settlement"
    assert by_name["actual_exceeds_reserved_halts"]["halted"] is True
    assert by_name["close_with_pending_rejected"]["reason"] == "close_with_pending"
    assert by_name["unit_retry_rejected"]["reason"] == "unit_already_reserved"
    assert by_name["block_cap_enforced"]["reason"] == "block_cap_exceeded"
    assert by_name["block_cap_counts_settled_known"]["reason"] == "block_cap_exceeded"
    assert by_name["invalid_settlement_retains_reserve"]["occupied"] == "0.8"
    assert by_name["invalid_settlement_retains_reserve"]["reserved_retained"] is True
    assert by_name["over_settlement_retains_reserve"]["occupied"] == "0.9"
    assert by_name["over_settlement_retains_reserve"]["actual_recorded"] is True
    assert by_name["unknown_handle_halts"]["halted"] is True
    assert [r[1] for r in by_name["unknown_handle_halts"]["rejections"]] == ["global_halt", "global_halt"]
    assert by_name["duplicate_settlement_halts"]["halted"] is True
    assert [r[1] for r in by_name["duplicate_settlement_halts"]["rejections"]] == ["global_halt", "global_halt"]
    assert by_name["unknown_not_reclaimable"]["unknown"] == "0.5"
    assert by_name["b1_normal_close"]["b2_can_start"] is True


def test_production_audit() -> None:
    from benchmark.pace_research.eval05_preflight import audit_production

    audit = audit_production()
    assert audit["findings"]["evidence_store_constructor"]["read_only_supported"] is True
    assert audit["findings"]["evidence_store_constructor"]["write_initialization_risk"] is False
    assert audit["findings"]["run_gated_constructs_store"]["line"]
    assert audit["findings"]["run_gated_constructs_store"]["read_only"] is True
    assert audit["production_readonly_ready"] is True
    assert audit["cross_block_coordination_ready"] is False
    assert audit["required_before_release"]


def test_margin_audit() -> None:
    from benchmark.pace_research.eval05_preflight import margin_audit

    audit = margin_audit()
    assert audit["batches"]["EVAL04"]["n_reserves"] == 64
    assert audit["batches"]["LIVE02"]["n_reserves"] == 6
    assert audit["overall"]["n_reconstructed"] == 70
    assert audit["overall"]["n_mismatch"] == 0
    assert audit["overall"]["n_usage_pairs"] == 69
    assert audit["overall"]["diff_min"] == -6 and audit["overall"]["diff_max"] == -6
    assert audit["safety_denominator_zero"] is True
    assert audit["reconstructable_from_messages"] is True
    assert audit["margin_tokens"] == 16
    assert audit["margin_status"] == "still_estimate_not_calibrated"
    assert audit["calibration_claimed"] is False


def test_offline_readonly_store_subprocess() -> None:
    code = (
        "import json,sys\n"
        "sys.path.insert(0, '.')\n"
        "from benchmark.pace_research.eval05_preflight import install_db_guard, rebuild_offline, load_protocol\n"
        "events=[]\n"
        "install_db_guard(events)\n"
        "rebuild_offline(load_protocol())\n"
        "print(json.dumps([e for e in events if e['original']]))\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=_env(),
                          capture_output=True, text=True, timeout=600)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    original = json.loads(proc.stdout.strip().splitlines()[-1])
    assert original and all(e["mode"] == "ro" for e in original)


def test_inputs_bind_r2_count() -> None:
    inputs = json.loads((REPO / "docs/archive/2026-11-02/pace-eval05-preflight-r3-inputs.json").read_text(encoding="utf-8"))
    assert inputs["frozen_input_count"] == len(inputs["frozen_inputs"]) == 2034
    assert inputs["task_id"] == "PACE-EVAL-05-PREFLIGHT-R3"


def test_freeze_readonly(protocol) -> None:
    from benchmark.pace_research.eval05_preflight import freeze_check

    inputs = json.loads((REPO / "docs/archive/2026-12-02/pace-eval05-preflight-r6-http-line-current-inputs.json").read_text(encoding="utf-8"))
    check = freeze_check(inputs)
    assert check["frozen"]["declared"] == 2033
    assert check["frozen"]["ok"] is True
    assert check["runtime"]["ok"] is True
    assert check["probes"]["verified"] == 127
    assert check["database"]["quick_check"] == "ok"
    assert check["database"]["sidecars"] == []
    assert check["readonly_original_db"] is True


def test_cli_rejects_corrupt_protocol_without_output(tmp_path) -> None:
    data = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    data["blocking"]["blocks"][0]["planned_requests"] = 61
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps(data), encoding="utf-8")
    out = tmp_path / "must-not-exist"
    proc = _run(out, bad)
    assert proc.returncode == 1
    assert not out.exists()


def _run_final(tmp_path, monkeypatch, offline_data, failure: str) -> int:
    import copy as _copy

    from benchmark.pace_research import eval05_preflight as m

    monkeypatch.setattr(m, "rebuild_offline", lambda protocol: _copy.deepcopy(offline_data))
    if failure == "schedule":
        monkeypatch.setattr(m, "schedule_errors", lambda s, p, o=None: ["injected schedule failure"])
    elif failure == "offline":
        monkeypatch.setattr(m, "compare_offline", lambda rebuilt: {
            "object_equal": False, "summary_equal": True, "n_rows": 150,
            "frozen_per_question_sha256": "x", "rebuilt_per_question_sha256": "y",
            "frozen_summary_sha256": "x", "rebuilt_summary_sha256": "y",
            "byte_identical": False, "diffs": []})
    out = tmp_path / f"out-{failure}"
    rc = m.run(protocol_path=Path("eval/src/benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1/candidate-protocol.json"),
               out=out,
               inputs_path=REPO / "docs/archive/2026-12-02/pace-eval05-preflight-r6-http-line-current-inputs.json")
    return rc, out


def test_final_validation_failures_write_nothing(tmp_path, monkeypatch, offline_data) -> None:
    for failure in ("schedule", "offline"):
        rc, out = _run_final(tmp_path, monkeypatch, offline_data, failure)
        assert rc == 1, failure
        assert not out.exists(), failure


def test_final_freeze_drift_prevents_output(tmp_path, monkeypatch, offline_data, capsys) -> None:
    from benchmark.pace_research import eval05_preflight as m

    original = m.freeze_check
    calls = 0

    def drift_on_final(inputs):
        nonlocal calls
        calls += 1
        result = original(inputs)
        if calls == 2:
            result["runtime"]["ok"] = False
            result["runtime"]["n_mismatched"] = 1
            result["runtime"]["mismatched"] = ["injected-change.py"]
        return result

    monkeypatch.setattr(m, "freeze_check", drift_on_final)
    monkeypatch.setattr(m, "rebuild_offline", lambda _: copy.deepcopy(offline_data))
    monkeypatch.setattr(m, "local_validation_status", lambda: {"status": "pass", "reason": "fixture"})
    out = tmp_path / "drift"
    rc = m.run(protocol_path=PROTOCOL, out=out,
               inputs_path=REPO / "docs/archive/2026-12-02/pace-eval05-preflight-r6-http-line-current-inputs.json")
    result = json.loads(capsys.readouterr().out)
    assert rc == 1 and not out.exists() and calls == 2
    assert result["final_freeze"]["runtime"]["mismatched"] == ["injected-change.py"]


def test_final_supplement_drift_prevents_output(tmp_path, monkeypatch, offline_data, capsys) -> None:
    import hashlib

    from benchmark.pace_research import eval05_preflight as m

    manifest = REPO / "docs/archive/2026-12-02/pace-eval05-preflight-r6-http-line-current-inputs.json"
    supplement = tmp_path / "supplement.json"
    supplement.write_text(json.dumps({
        "artifact": "pace-eval05-safety-contract-supplement",
        "manifest_sha256": hashlib.sha256(manifest.read_bytes()).hexdigest(),
        "files_sha256": {"eval/src/benchmark/pace_research/eval05_preflight.py": hashlib.sha256(Path(m.__file__).read_bytes()).hexdigest()},
    }))
    digest = hashlib.sha256(supplement.read_bytes()).hexdigest()
    original = m.validate_supplement
    calls = 0

    def drift_on_final(*args, **kwargs):
        nonlocal calls
        calls += 1
        if calls == 2:
            raise ValueError("injected supplement drift")
        return original(*args, **kwargs)

    monkeypatch.setattr(m, "validate_supplement", drift_on_final)
    monkeypatch.setattr(m, "rebuild_offline", lambda _: copy.deepcopy(offline_data))
    monkeypatch.setattr(m, "local_validation_status", lambda: {"status": "pass", "reason": "fixture"})
    out = tmp_path / "supplement-drift"
    rc = m.run(protocol_path=PROTOCOL, out=out,
               inputs_path=manifest,
               supplement_path=supplement, supplement_sha256=digest)
    result = json.loads(capsys.readouterr().out)
    assert rc == 1 and not out.exists() and calls == 2
    assert any("injected supplement drift" in item for item in result["final_errors"])


def test_run_normal_writes_package(tmp_path, monkeypatch, offline_data) -> None:
    import copy as _copy

    from benchmark.pace_research import eval05_preflight as m

    monkeypatch.setattr(m, "rebuild_offline", lambda protocol: _copy.deepcopy(offline_data))
    out = tmp_path / "normal"
    rc = m.run(protocol_path=Path("eval/src/benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1/candidate-protocol.json"),
               out=out,
               inputs_path=REPO / "docs/archive/2026-12-02/pace-eval05-preflight-r6-http-line-current-inputs.json")
    assert rc == 0
    readiness = json.loads((out / "release-readiness.json").read_text(encoding="utf-8"))
    status = {i["id"]: i["status"] for i in readiness["items"]}
    assert status["R1"] == "pass" and status["R2"] == "pass" and status["R3"] == "pass"
    assert status["R5"] == "pass" and status["R7"] == "pass"
    assert status["R6"] == "blocked" and readiness["blocked_are_production_only"] is True


def test_cli_collision_refused(tmp_path) -> None:
    out = tmp_path / "out"
    out.mkdir()
    proc = _run(out)
    assert proc.returncode == 2
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    assert payload["status"] == "refused" and payload["writes"] == 0


def test_run_accepts_explicit_rebound_inputs_without_changing_default(monkeypatch, tmp_path) -> None:
    from benchmark.pace_research import eval05_preflight as m

    selected = REPO / "docs/archive/2026-12-02/pace-eval05-preflight-r6-http-line-current-inputs.json"
    observed = {}

    def fake_freeze(inputs):
        observed["inputs"] = inputs
        return {"frozen": {"ok": True}, "runtime": {"ok": True}, "probes": {"ok": True}}

    monkeypatch.setattr(m, "freeze_check", fake_freeze)
    monkeypatch.setattr(m, "spec_errors", lambda specs, protocol: ["stop-after-input-binding"])
    rc = m.run(
        protocol_path=Path("eval/src/benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1/candidate-protocol.json"),
        out=tmp_path / "out",
        check_only=True,
        inputs_path=selected,
    )
    assert rc == 1
    assert observed["inputs"]["task_id"] == "PACE-EVAL-05-PREFLIGHT-R6-HTTP-LINE-CURRENT"


def test_explicit_inputs_rejects_omitted_source_entries_before_freeze(monkeypatch, tmp_path, capsys) -> None:
    from benchmark.pace_research import eval05_preflight as m

    source = REPO / "docs/archive/2026-12-02/pace-eval05-preflight-r6-http-line-current-inputs.json"
    payload = json.loads(source.read_text(encoding="utf-8"))
    path = next(iter(payload["frozen_inputs"]))
    del payload["frozen_inputs"][path]
    payload["frozen_input_count"] -= 1
    payload["rebound_files"] = [item for item in payload["rebound_files"] if item != path]
    candidate = tmp_path / "tampered.json"
    candidate.write_text(json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(m, "freeze_check", lambda _: pytest.fail("freeze must not run"))
    out = tmp_path / "out"
    rc = m.run(protocol_path=PROTOCOL, out=out, check_only=True, inputs_path=candidate)
    assert rc == 1 and not out.exists()
    assert json.loads(capsys.readouterr().out)["failure_stage"] == "input_lineage"


def test_explicit_inputs_rejects_empty_manifest(tmp_path, capsys) -> None:
    from benchmark.pace_research import eval05_preflight as m

    candidate = tmp_path / "empty.json"
    candidate.write_text(json.dumps({"frozen_inputs": {}, "immutable_runtime_sha256": {}}))
    assert m.run(protocol_path=PROTOCOL, out=tmp_path / "out", check_only=True, inputs_path=candidate) == 1
    assert json.loads(capsys.readouterr().out)["failure_stage"] == "input_lineage"


def test_explicit_input_snapshot_is_used_after_file_changes(monkeypatch, tmp_path) -> None:
    from benchmark.pace_research import eval05_preflight as m
    from benchmark.pace_research import rebind_preflight_inputs as rebind

    candidate = tmp_path / "candidate.json"
    candidate.write_bytes((REPO / "docs/archive/2026-12-02/pace-eval05-preflight-r6-http-line-current-inputs.json").read_bytes())
    real_validate = rebind.validate_rebound_manifest
    observed = {}

    def validate_then_replace(*args, **kwargs):
        result = real_validate(*args, **kwargs)
        candidate.write_text(json.dumps({"frozen_inputs": {}, "immutable_runtime_sha256": {}}))
        return result

    def fake_freeze(inputs):
        observed["task_id"] = inputs["task_id"]
        return {"frozen": {"ok": True}, "runtime": {"ok": True}, "probes": {"ok": True}}

    monkeypatch.setattr(rebind, "validate_rebound_manifest", validate_then_replace)
    monkeypatch.setattr(m, "freeze_check", fake_freeze)
    monkeypatch.setattr(m, "spec_errors", lambda *_: ["stop"])
    assert m.run(protocol_path=PROTOCOL, out=tmp_path / "out", check_only=True, inputs_path=candidate) == 1
    assert observed["task_id"] == "PACE-EVAL-05-PREFLIGHT-R6-HTTP-LINE-CURRENT"


def test_network_guard_blocks_non_loopback() -> None:
    """独立子进程运行，避免同进程内更早安装的外层 audit hook 抢先。"""
    code = (
        "import socket\n"
        "from benchmark.pace_research.eval05_preflight import PreflightError, install_network_guard\n"
        "blocked = install_network_guard()\n"
        "sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)\n"
        "try:\n"
        "    sock.connect(('192.0.2.1', 9))\n"
        "except PreflightError as exc:\n"
        "    assert '192.0.2.1' in str(exc) or '192.0.2.1' in blocked\n"
        "    print('guard-ok')\n"
        "else:\n"
        "    raise SystemExit('guard did not block')\n"
        "finally:\n"
        "    sock.close()\n"
    )
    proc = subprocess.run([sys.executable, "-c", code], cwd=REPO, env=_env(),
                          capture_output=True, text=True, timeout=120)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "guard-ok" in proc.stdout


def test_no_sender_or_credentials() -> None:
    source = (REPO / "eval/src/benchmark/pace_research/eval05_preflight.py").read_text(encoding="utf-8")
    for forbidden in ("AsyncOpenAI", "litellm", "run_gated(", "OPENAI_API_KEY", "requests.post"):
        assert forbidden not in source

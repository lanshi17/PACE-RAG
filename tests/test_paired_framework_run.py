from __future__ import annotations

import asyncio
import copy
import json

import benchmark.pace_research.paired_framework_run as paired_run
import pytest
from benchmark.pace_research.paired_framework_run import (
    _gateway_error_fields,
    _ObservationRouter,
    _build_paired_clients,
    _prune_reused_generation_requests,
    load_continuation_seed,
    build_paired_cases,
    build_pace_rerank_control_cases,
    estimate_request_cost_usd,
    _request_failure_reason,
    generation_prompt_for_system,
    render_context,
    render_generation_messages,
)


def test_continuation_prioritizes_unattempted_judges_and_preserves_arm_order() -> None:
    cases = [{"question_id": "Q1"}, {"question_id": "Q2"}, {"question_id": "Q3"}]
    parent = [
        {"question_id": "Q1", "system": "PACE", "status": "judge_contract_error"},
        {"question_id": "Q1", "system": "ReMe", "status": "scored"},
        {"question_id": "Q2", "system": "PACE", "status": "request_error"},
        {"question_id": "Q2", "system": "ReMe", "status": "scored"},
        {"question_id": "Q3", "system": "PACE", "status": "scored"},
        {"question_id": "Q3", "system": "ReMe", "status": "not_attempted"},
    ]
    schedule = paired_run._judge_schedule(cases, parent)
    assert [(item[1]["question_id"], item[2][0]) for item in schedule] == [
        ("Q3", "ReMe"), ("Q2", "PACE"), ("Q1", "PACE")
    ]
    assert [item[2] for item in paired_run._judge_schedule(cases)] == [
        ("ReMe", "PACE"), ("PACE", "ReMe"), ("ReMe", "PACE")
    ]


def _inputs() -> tuple[list[dict], dict, dict, list[dict]]:
    dataset = [
        {
            "question_id": "Q1",
            "question": "What is the measurement?",
            "question_type": "measurement_standard",
            "difficulty": "L1",
            "gold_answer": "The answer is 12 mm.",
            "must_have_statements": ["12 mm"],
            "safety_flags": [],
        }
    ]
    comparison = {
        "records": [
            {
                "question_id": "Q1",
                "systems": {
                    "ReMe_expanded_ordered_pack": {"selected_anchor_ids": [7]},
                    "PACE_fragmented_expanded_BM25": {},
                },
                "pace_selector": {
                    "selected_fragments": [
                        {"anchor_id": 8, "fragment_id": "8:0", "source_id": "S2", "text": "pace evidence"}
                    ]
                },
            }
        ]
    }
    reme_results = {
        "rows": [
            {
                "question_id": "Q1",
                "results": [
                    {
                        "path": "digest/anchors/7.md",
                        "text": "# Evidence 7\n\n[Part 1/1]\nreme evidence",
                    }
                ],
            }
        ]
    }
    manifest = [
        {"anchor_id": 7, "source_id": "S1"},
        {"anchor_id": 8, "source_id": "S2"},
    ]
    return dataset, comparison, reme_results, manifest


def test_build_cases_restores_native_reme_text_and_pace_fragments() -> None:
    dataset, comparison, reme_results, manifest = _inputs()

    cases = build_paired_cases(dataset, comparison, reme_results, manifest)

    assert len(cases) == 1
    assert cases[0]["systems"]["ReMe"][0] == {
        "anchor_id": 7,
        "source_id": "S1",
        "text": "reme evidence",
    }
    assert cases[0]["systems"]["PACE"][0]["text"] == "pace evidence"


def test_generation_messages_share_renderer_and_exclude_gold() -> None:
    dataset, comparison, reme_results, manifest = _inputs()
    case = build_paired_cases(dataset, comparison, reme_results, manifest)[0]

    reme = render_generation_messages(case["question"], case["systems"]["ReMe"])
    pace = render_generation_messages(case["question"], case["systems"]["PACE"])

    assert reme[0] == pace[0]
    assert "[E1] (来源:S1) reme evidence" in reme[1]
    assert "[E1] (来源:S2) pace evidence" in pace[1]
    assert "12 mm" not in reme[1]
    assert "12 mm" not in pace[1]


def test_fragment_rerank_diagnostic_compares_candidate_with_original_pace_only() -> None:
    dataset, control_comparison, reme_results, manifest = _inputs()
    dataset_sha = "dataset-fingerprint"
    control_comparison["experiment"] = "pace-expanded-corpus-sentence-fragment-bm25-20261113-v1"
    control_comparison["materials"] = {"dataset_sha256": dataset_sha}
    control_comparison["records"][0]["pace_selector"]["n_selected"] = 1
    candidate_comparison = copy.deepcopy(control_comparison)
    candidate_comparison["experiment"] = "pace-fragment-reranked-within-frozen-bm25-top16-v1"
    candidate_comparison["external_requests"] = 0
    candidate_comparison["counterfactual"] = {"method": "rerank frozen fragments"}
    candidate_comparison["records"][0]["pace_selector"]["selected_fragments"] = [
        {"anchor_id": 8, "fragment_id": "8:1", "source_id": "S2", "text": "reranked evidence"}
    ]

    candidate_cases = build_paired_cases(dataset, candidate_comparison, reme_results, manifest)
    control_cases = build_paired_cases(dataset, control_comparison, reme_results, manifest)
    paired, audit = build_pace_rerank_control_cases(
        candidate_cases,
        control_cases,
        candidate_comparison,
        control_comparison,
        dataset_sha256=dataset_sha,
    )

    assert paired[0]["systems"]["PACE"][0]["text"] == "reranked evidence"
    assert paired[0]["systems"]["ReMe"][0]["text"] == "pace evidence"
    assert audit["changed_question_ids"] == ["Q1"]
    assert audit["candidate_arm"] == "reranked PACE fragment selection"
    assert audit["control_arm"] == "original PACE fragment selection"
    pace_prompt, pace_user = render_generation_messages(
        paired[0]["question"], paired[0]["systems"]["PACE"],
        prompt_version="pace-v4-evidence-linked-completeness",
    )
    control_prompt, control_user = render_generation_messages(
        paired[0]["question"], paired[0]["systems"]["ReMe"],
        prompt_version="pace-v4-evidence-linked-completeness",
    )
    assert pace_prompt == control_prompt
    assert pace_user != control_user
    assert "12 mm" not in pace_user
    assert "12 mm" not in control_user


def test_fragment_rerank_diagnostic_rejects_nonselection_input_drift() -> None:
    dataset, control_comparison, reme_results, manifest = _inputs()
    dataset_sha = "dataset-fingerprint"
    control_comparison["experiment"] = "pace-expanded-corpus-sentence-fragment-bm25-20261113-v1"
    control_comparison["materials"] = {"dataset_sha256": dataset_sha}
    candidate_comparison = copy.deepcopy(control_comparison)
    candidate_comparison["experiment"] = "pace-fragment-reranked-within-frozen-bm25-top16-v1"
    candidate_comparison["records"][0]["n_fragments"] = 2
    candidate_cases = build_paired_cases(dataset, candidate_comparison, reme_results, manifest)
    control_cases = build_paired_cases(dataset, control_comparison, reme_results, manifest)

    with pytest.raises(ValueError, match="differ beyond selected PACE fragments"):
        build_pace_rerank_control_cases(
            candidate_cases,
            control_cases,
            candidate_comparison,
            control_comparison,
            dataset_sha256=dataset_sha,
        )


def test_diagnostic_project_budget_overrun_fails_before_creating_run_dir(tmp_path) -> None:
    run_dir = tmp_path / "over-budget"

    with pytest.raises(ValueError, match=r"project \$100 bound"):
        paired_run.prepare_run(
            run_dir=run_dir,
            cost_cap_usd=0.7,
            diagnostic_question_ids=["Q1"],
            diagnostic_prior_exposure_usd=99.4,
            diagnostic_pace_control_comparison_path=tmp_path / "unused-control.json",
        )

    assert not run_dir.exists()


def test_prepare_run_resolves_repo_relative_material_paths(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("RAG_API_KEY", "test-key")
    monkeypatch.setenv("RAG_API_BASE", "https://relay.example/v1")
    monkeypatch.setenv("JUDGE_API_KEY", "test-key")
    monkeypatch.setenv("JUDGE_API_BASE", "https://relay.example/v1")
    monkeypatch.setenv("RAG_COMPLETION_MODEL", "gpt-4.1-mini")
    monkeypatch.setenv("JUDGE_COMPLETION_MODEL", "gpt-5")
    monkeypatch.setenv("RAG_MODEL_PROVIDER", "openai")
    output = paired_run.prepare_run(
        run_dir=tmp_path / "relative-path-preflight",
        dataset_path="eval/src/benchmark/qa/dataset/unified_62_seed42.json",
        comparison_path="tmp/pace-reme-plus-pipeline-comparison-20261117-v47.json",
        reme_results_path="tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/reme-results.json",
        anchor_manifest_path="tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/anchors.json",
        cost_cap_usd=10.0,
        request_interval_seconds=5.0,
        generation_max_output_tokens=512,
        judge_max_output_tokens=512,
        safety_max_output_tokens=256,
        generation_prompt_versions={"PACE": "pace-reme-plus-facet-contract", "ReMe": "pace-v2"},
    )

    assert output["protocol"]["request_interval_seconds"] == 5.0
    protocol = json.loads((tmp_path / "relative-path-preflight" / "protocol.json").read_text())
    assert protocol["status"] == "preflight_passed_no_requests_sent"
    assert protocol["materials"]["comparison"]["path"] == "tmp/pace-reme-plus-pipeline-comparison-20261117-v47.json"
    validated = paired_run._validate_frozen_run(tmp_path / "relative-path-preflight")
    assert validated[0]["protocol"]["request_interval_seconds"] == 5.0


@pytest.mark.parametrize("version", ["pace-v11-compact-facet-contract", "pace-v12-atomic-coverage-concise", "pace-v13-qualifier-fidelity", "pace-v14-branch-preserving", "pace-v15-branch-complete-contract", "pace-v16-branch-relevance-contract", "pace-v17-topic-neighbor-completeness", "pace-v18-relevance-gated-neighbors", "pace-v19-dating-qualifier-priority", "pace-v20-strict-gestational-boundary", "pace-v21-recommendation-strength-fidelity", "pace-v22-verbatim-modality-boundary"])
def test_prepare_run_rejects_unsafe_caps_for_new_reme_plus_candidates(tmp_path, monkeypatch, version) -> None:
    monkeypatch.setenv("RAG_API_KEY", "test-key")
    monkeypatch.setenv("RAG_API_BASE", "https://relay.example/v1")
    monkeypatch.setenv("JUDGE_API_KEY", "test-key")
    monkeypatch.setenv("JUDGE_API_BASE", "https://relay.example/v1")
    monkeypatch.setenv("RAG_COMPLETION_MODEL", "gpt-4.1-mini")
    monkeypatch.setenv("JUDGE_COMPLETION_MODEL", "gpt-5")
    monkeypatch.setenv("RAG_MODEL_PROVIDER", "openai")
    run_dir = tmp_path / version
    with pytest.raises(ValueError, match="preflight rejected unsafe output caps"):
        paired_run.prepare_run(
            run_dir=run_dir,
            dataset_path="eval/src/benchmark/qa/dataset/unified_62_seed42.json",
            comparison_path="tmp/pace-reme-plus-pipeline-comparison-20261117-v47.json",
            reme_results_path="tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/reme-results.json",
            anchor_manifest_path="tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/anchors.json",
            cost_cap_usd=10.0,
            request_interval_seconds=5.0,
            generation_max_output_tokens=200,
            judge_max_output_tokens=512,
            safety_max_output_tokens=256,
            generation_prompt_versions={"PACE": version, "ReMe": "pace-v2"},
        )
    assert not run_dir.exists()


def test_fragment_grouped_renderer_reduces_source_repetition_and_keeps_citations() -> None:
    contexts = [
        {"candidate_id": 8, "fragment_id": "8:1", "source_id": "S1", "text": "second part"},
        {"candidate_id": 9, "fragment_id": "9:0", "source_id": "S2", "text": "other source"},
        {"candidate_id": 8, "fragment_id": "8:0", "source_id": "S1", "text": "first part"},
    ]

    rendered = render_context(contexts, version="source-grouped-fragments-v1")

    assert rendered == (
        "[来源:S1；锚点:8]\n[E1] first part\n[E2] second part\n\n"
        "[来源:S2；锚点:9]\n[E3] other source"
    )


def test_fragment_grouped_renderer_leaves_native_reme_context_unchanged() -> None:
    contexts = [
        {"anchor_id": 7, "source_id": "S1", "text": "first"},
        {"anchor_id": 8, "source_id": "S1", "text": "second"},
    ]

    assert render_context(contexts, version="source-grouped-fragments-v1") == render_context(
        contexts, version="common-evidence-v1"
    )


def test_fragment_grouped_renderer_rejects_mixed_fragment_metadata() -> None:
    contexts = [
        {"candidate_id": 8, "fragment_id": "8:0", "source_id": "S1", "text": "fragment"},
        {"anchor_id": 9, "source_id": "S2", "text": "whole anchor"},
    ]

    with pytest.raises(ValueError, match="all context items must include fragment metadata"):
        render_context(contexts, version="source-grouped-fragments-v1")


def test_arm_specific_prompt_profile_changes_only_pace_system_prompt() -> None:
    case = {
        "question": "Question?",
        "systems": {
            "PACE": [{"source_id": "S1", "text": "same context"}],
            "ReMe": [{"source_id": "S1", "text": "same context"}],
        },
    }
    spec = {"generation_prompt_versions": {"PACE": "pace-v4-evidence-linked-completeness", "ReMe": "pace-v2"}}
    pace_prompt = generation_prompt_for_system(spec, "PACE")
    reme_prompt = generation_prompt_for_system(spec, "ReMe")
    pace = render_generation_messages(case["question"], case["systems"]["PACE"], prompt_version=pace_prompt)
    reme = render_generation_messages(case["question"], case["systems"]["ReMe"], prompt_version=reme_prompt)

    assert pace[0] != reme[0]
    assert pace[1] == reme[1]


def test_v6_atomic_coverage_prompt_is_registered_for_paired_runs() -> None:
    spec = {
        "generation_prompt_versions": {
            "PACE": "pace-v6-atomic-evidence-coverage",
            "ReMe": "pace-v2",
        }
    }

    prompt = generation_prompt_for_system(spec, "PACE")
    messages = render_generation_messages(
        "List each required item.",
        [{"source_id": "S1", "text": "Evidence."}],
        prompt_version=prompt,
    )

    assert prompt == "pace-v6-atomic-evidence-coverage"
    assert "每个独立要求拆成原子项" in messages[0]


def test_execute_run_rejects_parent_prepared_reuse_before_sending_requests(monkeypatch, tmp_path) -> None:
    protocol_payload = {
        "continuation_preparation": {
            "parent_run_dir": "frozen-parent",
            "child_request_plan_excludes_reused_generation": True,
            "reme_only_generation_reuse": True,
        }
    }
    monkeypatch.setattr(
        paired_run,
        "_validate_frozen_run",
        lambda run_dir: (protocol_payload, [], [], {}),
    )

    with pytest.raises(ValueError, match="must be executed with the continue command"):
        paired_run.execute_run(tmp_path)


def test_cost_reservation_uses_full_input_and_output_caps_with_margin() -> None:
    estimate = estimate_request_cost_usd(
        "gpt-5-mini", input_tokens=1000, max_output_tokens=1000, safety_factor=2.0
    )

    assert estimate == 0.0045


def test_gateway_error_body_request_id_is_preserved_separately() -> None:
    class GatewayError(Exception):
        body = {
            "error": {
                "code": "model_not_found",
                "message": "No available channel (request id: req-123_A)",
            }
        }

    result = _gateway_error_fields(GatewayError("404"))

    assert result == {
        "gateway_error_code": "model_not_found",
        "gateway_error_request_id": "req-123_A",
    }


def test_shared_relay_uses_rag_credentials_for_judge_when_judge_vars_are_absent(monkeypatch) -> None:
    monkeypatch.setattr(paired_run, "load_environment", lambda: None)
    for key in (
        "JUDGE_API_KEY",
        "JUDGE_API_BASE",
        "RAG_API_KEY",
        "RAG_API_BASE",
        "RAG_COMPLETION_MODEL",
        "JUDGE_COMPLETION_MODEL",
        "RAG_MODEL_PROVIDER",
    ):
        monkeypatch.delenv(key, raising=False)
    monkeypatch.setenv("RAG_API_KEY", "shared-relay-key")
    monkeypatch.setenv("RAG_API_BASE", "https://relay.example/v1")
    monkeypatch.setenv("RAG_COMPLETION_MODEL", "gpt-4.1-mini")
    monkeypatch.setenv("JUDGE_COMPLETION_MODEL", "gpt-5")
    monkeypatch.setenv("RAG_MODEL_PROVIDER", "openai")

    bindings = paired_run._load_environment_bindings()

    assert bindings["judge_key"] == "shared-relay-key"
    assert bindings["judge_route"] == "https://relay.example/v1"


def test_observation_router_isolates_sequential_request_sinks() -> None:
    from types import SimpleNamespace

    from benchmark.pace_research.transport import ObservationSink

    router = _ObservationRouter()
    first = ObservationSink()
    second = ObservationSink()
    response = SimpleNamespace(status_code=200, headers={"x-request-id": "req-1"}, http_version="HTTP/1.1")

    router.set_active(first)
    asyncio.run(router.async_hook(response))
    router.set_active(second)
    response.headers = {"x-request-id": "req-2"}
    asyncio.run(router.async_hook(response))
    router.set_active(None)

    assert first.snapshot()["request_id"] == "req-1"
    assert second.snapshot()["request_id"] == "req-2"


def test_identical_credentials_share_one_http_client_pool(monkeypatch) -> None:
    created = []

    class DummyClient:
        def __init__(self, role):
            self.role = role

    def build_client(**kwargs):
        client = DummyClient(len(created))
        created.append((kwargs, client))
        return client

    monkeypatch.setattr(paired_run, "build_client", build_client)
    bindings = {
        "generation_route": "https://linxi.chat/v1",
        "judge_route": "https://linxi.chat/v1",
        "generation_key": "same-token",
        "judge_key": "same-token",
    }

    clients, routers = _build_paired_clients(bindings)

    assert len(created) == 1
    assert clients["generation"] is clients["judge"]
    assert routers["generation"] is routers["judge"]


def test_distinct_credentials_keep_separate_http_client_pools(monkeypatch) -> None:
    created = []

    class DummyClient:
        pass

    def build_client(**kwargs):
        client = DummyClient()
        created.append(client)
        return client

    monkeypatch.setattr(paired_run, "build_client", build_client)
    bindings = {
        "generation_route": "https://linxi.chat/v1",
        "judge_route": "https://linxi.chat/v1",
        "generation_key": "generation-token",
        "judge_key": "judge-token",
    }

    clients, routers = _build_paired_clients(bindings)

    assert len(created) == 2
    assert clients["generation"] is not clients["judge"]
    assert routers["generation"] is not routers["judge"]


def test_continuation_preflight_excludes_reused_generation_reservations() -> None:
    plan = {
        "requests": [
            {"kind": "generate", "question_id": "Q1", "system": "PACE", "reserved_cost_usd": 1.0},
            {"kind": "generate", "question_id": "Q1", "system": "ReMe", "reserved_cost_usd": 1.0},
            {"kind": "judge_answer", "question_id": "Q1", "system": "PACE", "reserved_cost_usd": 2.0},
            {"kind": "judge_safety", "question_id": "Q4", "system": "ReMe", "reserved_cost_usd": 3.0},
        ],
        "reservation_safety_factor": 2.0,
    }

    result = _prune_reused_generation_requests(
        plan,
        {("Q1", "PACE"), ("Q1", "ReMe")},
        {("Q1", "ReMe")},
        {("Q4", "ReMe")},
    )

    assert result["requests"] == [{
        "kind": "judge_answer", "question_id": "Q1", "system": "PACE", "reserved_cost_usd": 2.0
    }]
    assert result["max_requests"] == 1
    assert result["n_generation_requests"] == 0
    assert result["n_answer_judge_requests"] == 1
    assert result["n_safety_judge_requests"] == 0
    assert result["reserved_cost_usd_upper_bound"] == 2.0


def test_any_gateway_request_error_stops_the_paired_run_without_retry() -> None:
    reason = _request_failure_reason(
        {
            "status": "request_error",
            "question_id": "Q1",
            "system": "PACE",
            "http_status": 404,
            "gateway_error_code": "model_not_found",
        },
        stage="generation request",
    )

    assert reason == "generation request failed for Q1/PACE (HTTP 404, model_not_found); run stopped without retry"


@pytest.mark.parametrize("status", ["incomplete_response", "empty_response"])
def test_unusable_judge_response_stops_the_run(status) -> None:
    reason = paired_run._judge_failure_reason(
        {"status": status, "question_id": "Q1", "system": "PACE", "error": "bad result"},
        stage="answer Judge",
    )
    assert status in reason
    assert paired_run._judge_failure_reason({"status": "scored"}, stage="answer Judge") is None


def test_judge_contract_error_is_recorded_but_does_not_abort_remaining_questions() -> None:
    assert paired_run._judge_failure_reason(
        {"status": "judge_contract_error", "question_id": "Q1", "system": "PACE"},
        stage="answer Judge",
    ) is None


def test_execution_aborts_on_first_failed_request(tmp_path, monkeypatch) -> None:
    calls = []

    async def fail_first_request(**kwargs):
        calls.append(kwargs["system_name"])
        return {
            "status": "request_error",
            "kind": "generate",
            "question_id": "Q1",
            "system": kwargs["system_name"],
            "http_status": 404,
            "gateway_error_code": "model_not_found",
            "send_state": "sent",
            "error": "404 model_not_found",
        }

    monkeypatch.setattr(paired_run, "_request_once", fail_first_request)
    (tmp_path / "preflight.json").write_text(json.dumps({"max_requests": 4}), encoding="utf-8")
    case = {
        "question_id": "Q1",
        "question": "Question?",
        "question_type": "measurement_standard",
        "difficulty": "L1",
        "systems": {
            "PACE": [{"source_id": "S1", "text": "evidence"}],
            "ReMe": [{"source_id": "S2", "text": "evidence"}],
        },
    }
    result = asyncio.run(
        paired_run._execute_async(
            run_dir=tmp_path,
            protocol_payload={
                "protocol": {
                    "generation_model": "gpt-5-mini",
                    "judge_model": "gpt-5",
                    "judge_reasoning_effort": "low",
                    "generation_max_output_tokens": 100,
                    "judge_max_output_tokens": 100,
                    "safety_max_output_tokens": 100,
                },
                "cost_cap_usd": 10.0,
                "cost_cap_basis": "test only",
            },
            cases=[case],
            dataset_rows=[{
                "question_id": "Q1",
                "gold_answer": "gold",
                "must_have_statements": [],
                "safety_flags": [],
            }],
            bindings={"generation_route": "https://example.invalid/v1", "generation_key": "x", "judge_route": "https://example.invalid/v1", "judge_key": "x"},
        )
    )

    assert calls == ["PACE"]
    assert result["status"] == "aborted_on_request_error"
    assert result["all_generations_completed"] is False
    assert result["all_answer_judges_scored"] is False


def test_continuation_reuses_only_completed_answers_with_matching_messages(tmp_path) -> None:
    parent = tmp_path / "parent"
    parent.mkdir()
    common_protocol = {
        "dataset_sha256": "dataset",
        "question_ids_sha256": "qids",
        "generation_model": "gpt-4.1-mini",
        "judge_model": "gpt-5",
        "judge_reasoning_effort": "low",
        "generation_prompt_version": "pace-v2",
        "judge_mode": "same-judge",
        "token_budget": 8192,
        "tokenizer": "o200k_base",
        "provider": "openai",
        "route": "https://linxi.chat/v1",
        "pricing_sha256": "prices",
        "context_renderer_version": "common-evidence-v1",
        "generation_max_output_tokens": 1400,
        "judge_max_output_tokens": 1200,
        "safety_max_output_tokens": 600,
        "request_timeout_seconds": 180,
        "generation_system_prompt_sha256": "gen",
        "judge_system_prompt_sha256": "judge",
        "safety_system_prompt_sha256": "safety",
    }
    parent_cases = [{
        "question_id": "Q1",
        "generation_messages_sha256": {"PACE": "pace-hash", "ReMe": "reme-hash"},
    }]
    (parent / "protocol.json").write_text(json.dumps({
        "protocol": common_protocol,
        "materials": {"dataset": {"sha256": "dataset"}},
    }), encoding="utf-8")
    (parent / "cases.jsonl").write_text(json.dumps(parent_cases[0]) + "\n", encoding="utf-8")
    (parent / "run-status.json").write_text(json.dumps({"status": "aborted_on_request_error"}), encoding="utf-8")
    (parent / "paired-results.json").write_text(json.dumps({
        "budget_ledger_state": {"known_actual_cost_usd": 0.1, "reserved_upper_bound_usd": 0.01},
    }), encoding="utf-8")
    gen_rows = [
        {"status": "response_received", "answer_status": "completed", "question_id": "Q1", "system": "ReMe",
         "text": "answer", "messages_sha256": "reme-hash", "request_model": "gpt-4.1-mini",
         "response_model": "gpt-4.1-mini", "ledger_seq": 5},
        {"status": "request_error", "answer_status": "request_error", "question_id": "Q1", "system": "PACE",
         "messages_sha256": "pace-hash", "request_model": "gpt-4.1-mini", "ledger_seq": 6},
        {"status": "not_attempted", "answer_status": "not_attempted", "question_id": "Q1", "system": "PACE"},
    ]
    (parent / "generation.jsonl").write_text("".join(json.dumps(row) + "\n" for row in gen_rows), encoding="utf-8")
    child_payload = {
        "protocol": common_protocol,
        "cost_cap_usd": 9.85,
        "materials": {"dataset": {"sha256": "dataset"}},
    }
    child_payload["protocol"] = dict(common_protocol)
    child_payload["protocol"].update({
        "judge_model": "gpt-4.1-mini",
        "judge_max_output_tokens": 1800,
        "safety_max_output_tokens": 1200,
        "judge_system_prompt_sha256": "judge-v2",
        "safety_system_prompt_sha256": "safety-v2",
        "pricing_sha256": "new-prices",
        "judge_mode": "same-rubric-fresh-judge",
    })
    cases = [{"question_id": "Q1", "generation_messages_sha256": {"PACE": "pace-hash", "ReMe": "reme-hash"}}]

    result = load_continuation_seed(parent, child_payload, cases)

    assert set(result["seed_generation"]) == {("Q1", "ReMe")}
    assert result["seed_generation"][("Q1", "ReMe")]["text"] == "answer"
    assert result["prior_attempt_counts"] == {("Q1", "ReMe"): 1, ("Q1", "PACE"): 1}
    assert result["parent_exposure_usd"] == 0.11


def test_continuation_rejects_changed_messages_or_aggregate_cap(tmp_path) -> None:
    parent = tmp_path / "parent"
    parent.mkdir()
    common_protocol = {
        "dataset_sha256": "dataset", "question_ids_sha256": "qids", "generation_model": "gpt-4.1-mini",
        "judge_model": "gpt-5", "generation_prompt_version": "pace-v2", "judge_mode": "same-judge",
        "judge_reasoning_effort": "low",
        "token_budget": 8192, "tokenizer": "o200k_base", "provider": "openai", "route": "https://linxi.chat/v1",
        "pricing_sha256": "prices", "context_renderer_version": "common-evidence-v1",
        "generation_max_output_tokens": 1400, "judge_max_output_tokens": 1200, "safety_max_output_tokens": 600,
        "request_timeout_seconds": 180, "generation_system_prompt_sha256": "gen", "judge_system_prompt_sha256": "judge",
        "safety_system_prompt_sha256": "safety",
    }
    (parent / "protocol.json").write_text(json.dumps({"protocol": common_protocol, "materials": {"dataset": {"sha256": "dataset"}}}), encoding="utf-8")
    (parent / "cases.jsonl").write_text(json.dumps({"question_id": "Q1", "generation_messages_sha256": {"PACE": "p", "ReMe": "r"}})+"\n", encoding="utf-8")
    (parent / "run-status.json").write_text(json.dumps({"status": "aborted_on_request_error"}), encoding="utf-8")
    (parent / "paired-results.json").write_text(json.dumps({"budget_ledger_state": {"known_actual_cost_usd": 0.2, "reserved_upper_bound_usd": 0.1}}), encoding="utf-8")
    (parent / "generation.jsonl").write_text("", encoding="utf-8")
    child_payload = {"protocol": common_protocol, "cost_cap_usd": 99.8, "materials": {"dataset": {"sha256": "dataset"}}}

    with pytest.raises(ValueError, match="aggregate cost cap"):
        load_continuation_seed(parent, child_payload, [{"question_id": "Q1", "generation_messages_sha256": {"PACE": "p", "ReMe": "r"}}])

    child_payload["cost_cap_usd"] = 49.0
    with pytest.raises(ValueError, match="message hash"):
        load_continuation_seed(parent, child_payload, [{"question_id": "Q1", "generation_messages_sha256": {"PACE": "changed", "ReMe": "r"}}])

    child_payload["protocol"] = {**common_protocol, "generation_max_output_tokens": 2500}
    child_payload["cost_cap_usd"] = 3.0
    result = load_continuation_seed(
        parent,
        child_payload,
        [{"question_id": "Q1", "generation_messages_sha256": {"PACE": "p", "ReMe": "r"}}],
    )
    assert result["seed_generation"] == {}

    child_payload["protocol"] = {**common_protocol, "generation_max_output_tokens": 1200}
    with pytest.raises(ValueError, match="generation output limit cannot decrease"):
        load_continuation_seed(
            parent,
            child_payload,
            [{"question_id": "Q1", "generation_messages_sha256": {"PACE": "p", "ReMe": "r"}}],
        )


def test_partial_continuation_reuses_only_matching_question_rows(tmp_path) -> None:
    parent = tmp_path / "parent"
    parent.mkdir()
    spec = {
        "dataset_sha256": "dataset", "question_ids_sha256": "qids", "generation_model": "gpt-4.1-mini",
        "judge_model": "gpt-5", "generation_prompt_version": "pace-v22", "judge_mode": "same-judge",
        "judge_reasoning_effort": "low", "token_budget": 8192, "tokenizer": "o200k_base",
        "provider": "openai", "route": "https://linxi.chat/v1", "pricing_sha256": "prices",
        "context_renderer_version": "common-evidence-v1", "generation_max_output_tokens": 1400,
        "judge_max_output_tokens": 1200, "safety_max_output_tokens": 600, "request_timeout_seconds": 180,
        "generation_system_prompt_sha256": "gen", "judge_system_prompt_sha256": "judge",
        "safety_system_prompt_sha256": "safety",
    }
    cases = [
        {"question_id": "Q1", "generation_messages_sha256": {"PACE": "p1", "ReMe": "r1"}},
        {"question_id": "Q2", "generation_messages_sha256": {"PACE": "p2-old", "ReMe": "r2"}},
    ]
    (parent / "protocol.json").write_text(json.dumps({"protocol": spec, "materials": {"dataset": {"sha256": "dataset"}}}), encoding="utf-8")
    (parent / "cases.jsonl").write_text("".join(json.dumps(row) + "\n" for row in cases), encoding="utf-8")
    (parent / "run-status.json").write_text(json.dumps({"status": "completed"}), encoding="utf-8")
    (parent / "paired-results.json").write_text(json.dumps({"budget_ledger_state": {"known_actual_cost_usd": 0.1, "reserved_upper_bound_usd": 0.0}}), encoding="utf-8")
    rows = []
    for qid, arm, digest in (("Q1", "PACE", "p1"), ("Q1", "ReMe", "r1"), ("Q2", "PACE", "p2-old"), ("Q2", "ReMe", "r2")):
        rows.append({"status": "response_received", "answer_status": "completed", "question_id": qid, "system": arm,
                     "text": f"{qid}-{arm}", "messages_sha256": digest, "request_model": "gpt-4.1-mini",
                     "response_model": "gpt-4.1-mini", "ledger_seq": len(rows) + 1})
    (parent / "generation.jsonl").write_text("".join(json.dumps(row) + "\n" for row in rows), encoding="utf-8")
    payload = {"protocol": spec, "cost_cap_usd": 1.0, "materials": {"dataset": {"sha256": "dataset"}}}
    child_cases = [
        {"question_id": "Q1", "generation_messages_sha256": {"PACE": "p1", "ReMe": "r1"}},
        {"question_id": "Q2", "generation_messages_sha256": {"PACE": "p2-new", "ReMe": "r2"}},
    ]
    result = load_continuation_seed(parent, payload, child_cases, allow_partial_completed_generation_reuse=True)
    assert set(result["seed_generation"]) == {("Q1", "PACE"), ("Q1", "ReMe"), ("Q2", "ReMe")}


def test_completeness_ablation_can_reuse_only_reme_generation(tmp_path) -> None:
    parent = tmp_path / "parent"
    parent.mkdir()
    parent_spec = {
        "dataset_sha256": "dataset", "question_ids_sha256": "qids", "generation_model": "gpt-4.1-mini",
        "judge_model": "gpt-5", "generation_prompt_version": "pace-v2", "judge_mode": "judge-v1",
        "judge_reasoning_effort": "low", "token_budget": 8192, "tokenizer": "o200k_base",
        "provider": "openai", "route": "https://linxi.chat/v1", "pricing_sha256": "prices",
        "context_renderer_version": "common-evidence-v1", "generation_max_output_tokens": 1400,
        "judge_max_output_tokens": 1800, "safety_max_output_tokens": 1200, "request_timeout_seconds": 180,
        "generation_system_prompt_sha256": "v2", "judge_system_prompt_sha256": "judge",
        "safety_system_prompt_sha256": "safety",
    }
    cases = [{"question_id": "Q1", "generation_messages_sha256": {"PACE": "pace-v2-hash", "ReMe": "reme-hash"}}]
    (parent / "protocol.json").write_text(json.dumps({"protocol": parent_spec, "materials": {"dataset": {"sha256": "dataset"}}}), encoding="utf-8")
    (parent / "run-status.json").write_text(json.dumps({"status": "completed"}), encoding="utf-8")
    (parent / "paired-results.json").write_text(json.dumps({"budget_ledger_state": {"known_actual_cost_usd": 0.1, "reserved_upper_bound_usd": 0.0}}), encoding="utf-8")
    (parent / "cases.jsonl").write_text(json.dumps(cases[0])+"\n",encoding="utf-8")
    (parent / "generation.jsonl").write_text("".join(json.dumps({
        "status":"response_received","answer_status":"completed","question_id":"Q1","system":system,
        "text":system+" answer","messages_sha256":digest,"request_model":"gpt-4.1-mini",
        "response_model":"gpt-4.1-mini","ledger_seq":i,
    })+"\n" for i,(system,digest) in enumerate((("PACE","pace-v2-hash"),("ReMe","reme-hash")),1)),encoding="utf-8")
    child_spec = dict(parent_spec)
    child_spec.update({
        "generation_prompt_version": "arm-specific",
        "generation_prompt_versions": {"PACE": "pace-v3-completeness", "ReMe": "pace-v2"},
        "generation_system_prompt_sha256": "combined-v3",
        "generation_system_prompt_sha256_by_system": {"PACE": "v3", "ReMe": "v2"},
        "context_renderer_version": "source-grouped-fragments-v1",
    })
    payload={"protocol":child_spec,"cost_cap_usd":9.8,"materials":{"dataset":{"sha256":"dataset"}}}

    result=load_continuation_seed(parent,payload,[{"question_id":"Q1","generation_messages_sha256":{"PACE":"pace-v3-hash","ReMe":"reme-hash"}}],allow_reme_only_generation_prompt_change=True)

    assert set(result["seed_generation"])=={("Q1","ReMe")}
    assert result["seed_generation"][("Q1", "ReMe")]["text"] == "ReMe answer"
    with pytest.raises(ValueError, match="continuation protocol mismatch"):
        load_continuation_seed(parent,payload,[{"question_id":"Q1","generation_messages_sha256":{"PACE":"pace-v3-hash","ReMe":"reme-hash"}}])


def test_reme_only_reuse_allows_a_strict_subset_diagnostic(tmp_path) -> None:
    """A single-question ReMe+ diagnostic may reuse one row from a frozen parent."""
    parent = tmp_path / "parent"
    parent.mkdir()
    parent_spec = {
        "dataset_sha256": "dataset", "question_ids_sha256": "parent-qids", "generation_model": "gpt-4o-mini",
        "judge_model": "gpt-5", "generation_prompt_version": "pace-v2", "generation_prompt_versions": {"ReMe": "pace-v2"},
        "generation_system_prompt_sha256": "reme-v2", "generation_system_prompt_sha256_by_system": {"ReMe": "reme-v2"},
        "judge_mode": "judge-v1", "judge_reasoning_effort": "low", "token_budget": 8192, "tokenizer": "o200k_base",
        "provider": "openai", "route": "https://linxi.chat/v1", "pricing_sha256": "prices",
        "context_renderer_version": "common-evidence-v1", "generation_max_output_tokens": 1400,
        "judge_max_output_tokens": 1800, "safety_max_output_tokens": 1200, "request_timeout_seconds": 180,
        "judge_system_prompt_sha256": "judge", "safety_system_prompt_sha256": "safety",
    }
    parent_cases = [
        {"question_id": "Q1", "generation_messages_sha256": {"PACE": "p1", "ReMe": "r1"}},
        {"question_id": "Q2", "generation_messages_sha256": {"PACE": "p2", "ReMe": "r2"}},
    ]
    (parent / "protocol.json").write_text(json.dumps({"protocol": parent_spec, "materials": {"dataset": {"sha256": "dataset"}}}), encoding="utf-8")
    (parent / "run-status.json").write_text(json.dumps({"status": "completed"}), encoding="utf-8")
    (parent / "paired-results.json").write_text(json.dumps({"budget_ledger_state": {"known_actual_cost_usd": 0.1, "reserved_upper_bound_usd": 0.0}}), encoding="utf-8")
    (parent / "cases.jsonl").write_text("".join(json.dumps(row) + "\n" for row in parent_cases), encoding="utf-8")
    parent_generation = [
        {
            "status": "response_received", "answer_status": "completed", "question_id": "Q1", "system": "ReMe",
            "text": "answer", "messages_sha256": "r1", "request_model": "gpt-4o-mini",
            "response_model": "gpt-4o-mini", "ledger_seq": 1,
        },
        {
            "status": "response_received", "answer_status": "completed", "question_id": "Q2", "system": "ReMe",
            "text": "unselected parent answer", "messages_sha256": "r2", "request_model": "gpt-4o-mini",
            "response_model": "gpt-4o-mini", "ledger_seq": 2,
        },
    ]
    (parent / "generation.jsonl").write_text("".join(json.dumps(row) + "\n" for row in parent_generation), encoding="utf-8")
    child_spec = dict(parent_spec)
    child_spec["question_ids_sha256"] = "child-qids"
    payload = {"protocol": child_spec, "cost_cap_usd": 0.01, "materials": {"dataset": {"sha256": "dataset"}}}

    result = load_continuation_seed(
        parent,
        payload,
        [{"question_id": "Q1", "generation_messages_sha256": {"PACE": "new-p", "ReMe": "r1"}}],
        allow_reme_only_generation_prompt_change=True,
    )

    assert set(result["seed_generation"]) == {("Q1", "ReMe")}

    # ReMe-only diagnostics may lower the fresh PACE cap while reusing the
    # parent's completed ReMe answer; the reused arm does not consume the
    # child generation request.
    low_cap_payload = {
        "protocol": {**child_spec, "generation_max_output_tokens": 512},
        "cost_cap_usd": 0.01,
        "materials": {"dataset": {"sha256": "dataset"}},
    }
    low_cap = load_continuation_seed(
        parent,
        low_cap_payload,
        [{"question_id": "Q1", "generation_messages_sha256": {"PACE": "new-p", "ReMe": "r1"}}],
        allow_reme_only_generation_prompt_change=True,
    )
    assert set(low_cap["seed_generation"]) == {("Q1", "ReMe")}

    with pytest.raises(ValueError, match="not a subset of the parent"):
        load_continuation_seed(
            parent,
            payload,
            [{"question_id": "Q3", "generation_messages_sha256": {"PACE": "new-p", "ReMe": "r3"}}],
            allow_reme_only_generation_prompt_change=True,
        )


def test_shared_pace_context_diagnostic_copies_context_without_mutating_parent():
    from benchmark.pace_research.paired_framework_run import share_pace_context_for_prompt_diagnostic

    cases = [{"question_id": "Q1", "systems": {
        "PACE": [{"source_id": "pace-source", "text": "PACE evidence"}],
        "ReMe": [{"source_id": "reme-source", "text": "ReMe evidence"}],
    }, "evaluation": {"gold_answer": "gold"}}]
    result = share_pace_context_for_prompt_diagnostic(cases)
    assert result[0]["systems"]["PACE"] == result[0]["systems"]["ReMe"]
    assert result[0]["systems"]["PACE"] is not result[0]["systems"]["ReMe"]
    assert result[0]["systems"]["ReMe"] is not cases[0]["systems"]["ReMe"]
    assert cases[0]["systems"]["ReMe"][0]["source_id"] == "reme-source"
    assert result[0]["evaluation"] == cases[0]["evaluation"]


def test_protocol_binds_nonzero_request_interval() -> None:
    specs = paired_run.build_protocol_specs(
        dataset_sha256="dataset",
        question_ids=["Q1"],
        generation_model="gpt-4o-mini",
        judge_model="gpt-4o-mini",
        provider="openai",
        route="https://relay.example/v1",
        pricing={"queried_at": "today", "api_tier": "Standard", "currency": "USD"},
        request_interval_seconds=5,
    )
    assert specs[0]["request_interval_seconds"] == 5.0

    quote_spec = paired_run.build_protocol_specs(
        dataset_sha256="dataset", question_ids=["Q1"], generation_model="gpt-4o-mini",
        judge_model="gpt-4o-mini", provider="openai", route="https://relay.example/v1",
        pricing={"queried_at": "today", "api_tier": "Standard", "currency": "USD"},
        request_interval_seconds=5, require_claim_quotes=True,
    )[0]
    assert quote_spec["judge_mode"] != specs[0]["judge_mode"]
    assert quote_spec["judge_system_prompt_sha256"] != specs[0]["judge_system_prompt_sha256"]

    default_specs = paired_run.build_protocol_specs(
        dataset_sha256="dataset",
        question_ids=["Q1"],
        generation_model="gpt-4o-mini",
        judge_model="gpt-4o-mini",
        provider="openai",
        route="https://relay.example/v1",
        pricing={"queried_at": "today", "api_tier": "Standard", "currency": "USD"},
    )
    assert default_specs[0]["request_interval_seconds"] == 5.0

    unpaced_specs = paired_run.build_protocol_specs(
        dataset_sha256="dataset",
        question_ids=["Q1"],
        generation_model="gpt-4o-mini",
        judge_model="gpt-4o-mini",
        provider="openai",
        route="https://relay.example/v1",
        pricing={"queried_at": "today", "api_tier": "Standard", "currency": "USD"},
        request_interval_seconds=0,
    )
    assert unpaced_specs[0]["request_interval_seconds"] == 0.0

    with pytest.raises(ValueError, match="request_interval_seconds"):
        paired_run.build_protocol_specs(
            dataset_sha256="dataset",
            question_ids=["Q1"],
            generation_model="gpt-4o-mini",
            judge_model="gpt-4o-mini",
            provider="openai",
            route="https://relay.example/v1",
            pricing={"queried_at": "today", "api_tier": "Standard", "currency": "USD"},
            request_interval_seconds=-1,
        )



def test_seal_interrupted_run_is_offline_and_preserves_ledger(tmp_path):
    from benchmark.pace_research.budget_ledger import BudgetLedger
    from benchmark.pace_research.paired_framework_run import seal_interrupted_run
    run = tmp_path / 'run'
    run.mkdir()
    ledger=BudgetLedger(run/'budget-ledger.jsonl',batch_id='paired-run',max_requests=2,cost_cap_usd=1.0)
    seq=ledger.reserve(kind='generate',est_cost_usd=.2,meta={'x':1})
    ledger.response(seq,actual_cost_usd=.1,usage={'prompt_tokens':1,'completion_tokens':1,'total_tokens':2})
    (run/'protocol.json').write_text(json.dumps({'cost_cap_usd':1.0}))
    (run/'preflight.json').write_text(json.dumps({'max_requests':2}))
    (run/'run-status.json').write_text(json.dumps({'status':'generation_in_progress'}))
    result=seal_interrupted_run(run,reason='operator stop')
    assert result['status']=='operator_terminated'
    assert result['budget_ledger_state']['known_actual_cost_usd']==.1
    assert (run/'paired-run.closed.json').exists()
    assert not (run/'paired-results.json').exists()
    assert json.loads((run/'run-status.json').read_text())['status']=='operator_terminated'


def test_seal_interrupted_refuses_active_owner(tmp_path):
    import fcntl
    from benchmark.pace_research.budget_ledger import BudgetLedger
    from benchmark.pace_research.paired_framework_run import seal_interrupted_run
    run = tmp_path / 'run'
    run.mkdir()
    BudgetLedger(run/'budget-ledger.jsonl', batch_id='paired-run', max_requests=1, cost_cap_usd=1.0)
    (run/'protocol.json').write_text(json.dumps({'cost_cap_usd':1.0}))
    (run/'preflight.json').write_text(json.dumps({'max_requests':1}))
    with (run/'.execution.lock').open('a+') as handle:
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
        with pytest.raises(RuntimeError, match='active'):
            seal_interrupted_run(run, reason='test')
    assert not (run/'paired-run.closed.json').exists()


def test_seal_interrupted_rejects_preflight_without_ledger(tmp_path):
    from benchmark.pace_research.paired_framework_run import seal_interrupted_run
    run = tmp_path / 'run'
    run.mkdir()
    (run/'protocol.json').write_text(json.dumps({'cost_cap_usd':1.0}))
    (run/'preflight.json').write_text(json.dumps({'max_requests':1}))
    with pytest.raises((FileNotFoundError, ValueError)):
        seal_interrupted_run(run, reason='not executed')
    assert not (run/'paired-run.closed.json').exists()
    assert not (run/'paired-run.manifest.json').exists()

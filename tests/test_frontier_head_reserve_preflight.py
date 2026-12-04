from __future__ import annotations

import hashlib
from types import SimpleNamespace

import pytest

from benchmark.pace_research.frontier_head_reserve_preflight import (
    CACHE,
    CASES,
    EVIDENCE_STORE,
    _head_reserve_ids,
    _validate_rendered_bindings,
    run,
)
from benchmark.pace_research.paired_framework_run import render_context
from prenatal_rag.service import SearchRequest


def test_variant_coverage_uses_per_query_candidates(monkeypatch) -> None:
    import benchmark.pace_research.frontier_head_reserve_preflight as preflight

    selection = SimpleNamespace(missing_roles=(), incomplete_reasons=(), comparison=SimpleNamespace(missing=()))
    items = (SimpleNamespace(index=1, anchor_id="10"), SimpleNamespace(index=2, anchor_id="20"))
    package = SimpleNamespace(items=items, budget={}, trace=(), evidence_block_sha256="sha", evidence_block="evidence")
    monkeypatch.setattr(preflight, "_run_selection", lambda **kwargs: selection)
    monkeypatch.setattr(preflight, "build_package_from_selection", lambda **kwargs: package)
    request = SearchRequest(question="first", queries=("second",))
    response = preflight._variant_response(
        question="first", queries=("first", "second"), request=request,
        retrieval_trace=(
            {"stage": "query_recall", "query": "first", "fused_candidate_ids": [10]},
            {"stage": "query_recall", "query": "second", "fused_candidate_ids": [20]},
        ),
        ranking=[10, 20], reserve_ids=set(), resources=None,
    )
    attribution = next(step for step in response.trace if step["stage"] == "facet_evidence_attribution")
    assert attribution["facet_evidence_indices"] == {"first": [1], "second": [2]}
    assert response.coverage.uncovered_facets == ()
    with pytest.raises(ValueError, match="attribution missing"):
        preflight._variant_response(
            question="first", queries=("first", "second"), request=request,
            retrieval_trace=(), ranking=[10, 20], reserve_ids=set(), resources=None,
        )


def test_head_reserves_only_add_surviving_query_heads() -> None:
    assert _head_reserve_ids(
        [[1, 2, 3], [4, 5, 6]], [1, 2, 4, 5, 6, 3], {3}
    ) == {1, 3, 4}


def test_single_query_keeps_production_reserve_behavior() -> None:
    assert _head_reserve_ids([[1, 2, 3]], [1, 2, 3], {2}) == {2}


def test_frozen_binding_uses_rendered_label_after_reordering() -> None:
    text = "The threshold is 6 mm."
    digest = hashlib.sha256(text.encode()).hexdigest()
    contexts = [{
        "label": "E1", "pace_index": 7, "anchor_id": 42,
        "source_id": "guide", "text": text, "text_sha256": digest,
    }]
    bindings = [{
        "label": "E1", "pace_index": 7, "anchor_id": 42,
        "source_id": "guide", "text_sha256": digest,
    }]
    prompt = "证据片段：\n" + render_context(contexts, version="common-evidence-v1")

    _validate_rendered_bindings(contexts, bindings, prompt)

    for bad_binding in (
        {**bindings[0], "label": "E7"},
        {**bindings[0], "pace_index": 8},
        {**bindings[0], "anchor_id": 99},
        {**bindings[0], "source_id": "wrong"},
        {**bindings[0], "text_sha256": "incorrect"},
    ):
        with pytest.raises(ValueError, match="binding mismatch"):
            _validate_rendered_bindings(contexts, [bad_binding], prompt)
    with pytest.raises(ValueError, match="expected rendered evidence"):
        _validate_rendered_bindings(contexts, bindings, "different prompt")
    with pytest.raises(ValueError, match="counts differ"):
        _validate_rendered_bindings(contexts, [], prompt)


@pytest.mark.skipif(
    not CASES.is_file()
    or not CACHE.is_file()
    or not (EVIDENCE_STORE / "evidence.sqlite3").is_file(),
    reason="local PRE replay inputs are unavailable",
)
def test_preflight_freezes_paired_arms_through_mandatory_reme_context_stage(
    tmp_path,
) -> None:
    payload = run(output_path=tmp_path / "head-reserve-preflight.json")

    assert payload["status"] == "ready_no_requests"
    assert payload["external_requests"] == 0
    assert payload["question_count"] == 24
    assert payload["case_count"] == 12
    assert payload["arm_count"] == 24
    assert all(
        row["context_optimizer"] == "ReMeContextOptimizer"
        and row["selection_budget"]["within_budget"]
        and row["reme_context_tokens"] <= 8192
        for row in payload["rows"]
    )
    assert all(
        binding["label"] == f"E{index}"
        and binding["anchor_id"] == context["anchor_id"]
        and binding["pace_index"] == context["pace_index"]
        for row in payload["rows"]
        for index, (binding, context) in enumerate(
            zip(row["evidence_bindings"], row["contexts"], strict=True), 1
        )
    )
    case_ids = {row["case_id"] for row in payload["rows"]}
    assert len(case_ids) == 12

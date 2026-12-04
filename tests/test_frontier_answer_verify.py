import hashlib
import json
from types import SimpleNamespace

import pytest

import benchmark.pace_research.frontier_answer_verify as verifier
from benchmark.pace_research.frontier_answer_verify import run


def test_verify_overwrite_guard(tmp_path) -> None:
    target = tmp_path / "verify.json"
    target.write_text("{}")
    try:
        run(out_path=target)
    except FileExistsError:
        pass
    else:
        raise AssertionError("expected overwrite protection")


def test_verify_accepts_bound_reuse_and_rejects_misnumbered_bindings(
    tmp_path, monkeypatch
) -> None:
    text = "The threshold is 6 mm."
    digest = hashlib.sha256(text.encode()).hexdigest()
    context = {"anchor_id": 42, "source_id": "guide", "text": text}
    binding = {
        "label": "E1", "anchor_id": 42, "source_id": "guide",
        "text_sha256": digest, "bucket": "primary_support",
        "applicability": "Applicable", "roles": ["guideline"],
    }
    frozen_rows = [
        {"question_id": qid, "case_id": "case", "arm": arm,
         "messages_sha256": "shared", "context_sha256": context_hash,
         "contexts": [context], "evidence_bindings": [binding]}
        for qid, arm, context_hash in (
            ("case::baseline", "baseline", "base-context"),
            ("case::variant", "variant", "variant-context"),
        )
    ]
    answers = [
        {"question_id": "case::baseline", "status": "response_received",
         "finish_reason": "completed", "messages_sha256": "shared",
         "context_sha256": "base-context", "text": "6 mm [E1]."},
        {"question_id": "case::variant", "status": "reused_identical_messages",
         "finish_reason": "completed", "messages_sha256": "shared",
         "context_sha256": "variant-context", "text": "6 mm [E1].",
         "reused_from_question_id": "case::baseline"},
    ]
    preflight_path = tmp_path / "preflight.json"
    generation_path = tmp_path / "generation.jsonl"
    preflight_path.write_text(json.dumps({"route": "paired", "rows": frozen_rows}))
    generation_path.write_text("".join(json.dumps(row) + "\n" for row in answers))

    class FakeStore:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            pass

    def fake_verify(request, *, store):
        assert request.safety_required is True
        assert request.items[0].index == 1
        return SimpleNamespace(
            citations={"status": "mapped"}, version={"status": "unknown_relations"},
            claim_binding={"safe_to_publish": True},
            safety={"status": "safety_pending"}, publishable=False,
        )

    monkeypatch.setattr(verifier, "EvidenceStore", FakeStore)
    monkeypatch.setattr(verifier, "verify", fake_verify)
    payload = run(
        preflight_path=preflight_path, results_path=generation_path,
        out_path=tmp_path / "valid.json",
    )
    assert [row["arm"] for row in payload["rows"]] == ["baseline", "variant"]
    assert payload["summary"]["safety_pending"] == 2
    assert payload["summary"]["publishable_count"] == 0
    assert payload["summary"]["service_publishable_count"] == 0
    assert payload["summary"]["blocked_by_reason"] == {"safety:safety_pending": 2}
    assert payload["summary"]["blocked_gate_counts"] == {"safety:safety_pending": 2}

    frozen_rows[0]["evidence_bindings"][0]["label"] = "E7"
    preflight_path.write_text(json.dumps({"route": "paired", "rows": frozen_rows}))
    with pytest.raises(ValueError, match="rendered citation binding mismatch"):
        run(preflight_path=preflight_path, results_path=generation_path,
            out_path=tmp_path / "invalid.json")


def test_diagnostics_list_claim_binding_and_safety_blockers_without_changing_gate() -> None:
    blockers = verifier._diagnostic_blockers(
        SimpleNamespace(
            citations={"status": "mapped"},
            version={"status": "unknown_relations"},
            claim_binding={
                "safe_to_publish": False,
                "summary": {"n_numeric_or_boundary_gaps": 2, "n_uncited_claims": 0},
            },
            safety={"status": "safety_pending", "safety_passed": None, "review_required": True},
            publishable=False,
        ),
        "verification:not_publishable",
    )
    assert blockers == (
        "claim_binding:numeric_or_boundary_support_gap",
        "safety:safety_pending",
    )

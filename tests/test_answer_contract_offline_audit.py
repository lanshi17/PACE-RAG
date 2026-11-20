from __future__ import annotations

from benchmark.pace_research.answer_contract_offline_audit import audit, _synthetic_result
from prenatal_rag.evidence.reme_plus_pipeline import audit_reme_plus_answer


def test_audit_retains_the_original_evidence_numbering_after_routing(monkeypatch) -> None:
    from dataclasses import replace
    import benchmark.pace_research.answer_contract_offline_audit as module

    rerank = module.rerank_reme_context

    def reversed_routing(*args, **kwargs):
        ranked = rerank(*args, **kwargs)
        return replace(ranked, ordered_fragments=tuple(reversed(args[1])))

    monkeypatch.setattr(module, "rerank_reme_context", reversed_routing)
    result = _synthetic_result(
        "What is the bladder size?",
        [
            {"source_id": "first", "text": "Unrelated background at 42 mm."},
            {"source_id": "second", "text": "The bladder size is less than 7 mm."},
        ],
    )
    assert [x.source_id for x in result.context.ordered_fragments] == ["first", "second"]
    report = audit_reme_plus_answer("The bladder is under 7 mm [E2].", result)
    assert report["cited_indices"] == [2]
    assert report["numeric_support_gaps"] == []


def test_answer_contract_audit_covers_each_system_on_completed_run() -> None:
    result = audit()
    assert result["question_count"] == 50
    for arm in ("PACE", "ReMe"):
        assert result["summary"][arm]["n_questions"] == 50
        assert sum(result["summary"][arm]["status_counts"].values()) == 50


def test_answer_contract_audit_rejects_incomplete_run(tmp_path) -> None:
    import json
    import pytest

    (tmp_path / "paired-results.json").write_text(json.dumps({"status": "aborted_on_request_error"}))
    with pytest.raises(ValueError, match="requires a complete paired answer batch"):
        audit(run_dir=tmp_path)

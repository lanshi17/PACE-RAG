"""Offline medical adapter and matched-pair invariants."""

from dataclasses import replace
import json

import pytest

from benchmark.medical.data_ops import corpus
from benchmark.medical.data_ops.datasets import QARecord
from benchmark.medical.retrievers.base import RetrievalHit
from benchmark.medical.runner.harness import _record, _reusable
from benchmark.medical.runner.replay_native_qa import replay_cell, summarize
from benchmark.medical.systems.ours import NativeQA, OursPACE
from prenatal_rag.application.decision import ChoicePolicy, Fallback, Instruction, Reason


Q = QARecord("q", "Exam?", {"A": "one", "B": "two"}, "B", "two", dataset="medqa")
H = RetrievalHit("id", "doc", "passage", 1 / 61, 0)


def answer(raw, *, hits=(H,), system=None, record=Q):
    system = system or NativeQA(None)
    system.retrieve = lambda query, k: list(hits)
    messages = []
    values = iter(raw)

    def generate(prompt):
        messages.append(prompt)
        return next(values)

    result = system.answer_question(record, 5, generate)
    return result, messages


def test_unchanged_prompt_and_choice_only_recovery():
    result, messages = answer(["[E1]\nINSUFFICIENT EVIDENCE", "B", "b"])
    assert result.choice == "B" and not result.abstained and not result.citations
    assert result.meta["decision"] == "ExamChoice" and result.meta["publication_ready"] is False
    assert result.meta["primary_reason"] == Reason.MODEL
    assert result.meta["generation_calls"] == 3
    assert messages[0] == OursPACE(None).mcq_prompt(Q, "[E1] passage")
    assert messages[1] == messages[2] == OursPACE(None, enable_m4=False).mcq_prompt(Q, "[E1] passage")
    changed, same = answer(["[E1]\nINSUFFICIENT EVIDENCE", "B", "b"], record=replace(Q, answer="A", answer_text="one"))
    assert result == changed and messages == same
    json.dumps(result.meta)


def test_cited_choice_retained_and_disagreement_abstains():
    result, _ = answer(["[E1] Answer: A"])
    assert result.citations == ["id"] and result.choice == "A"
    assert result.meta["generation_calls"] == 1
    result, _ = answer(["INSUFFICIENT EVIDENCE", "A", "B"])
    assert result.abstained and result.meta["abstention_reason"] == Reason.DISAGREEMENT
    assert not result.choice and not result.citations


def test_pre_gate_and_post_gate_are_independent():
    for system in (OursPACE(None), NativeQA(None)):
        for hits, reason in [((), Reason.NO_EVIDENCE), ((replace(H, score=0.01),), Reason.LOW_SCORE)]:
            result, calls = answer([], hits=hits, system=system)
            assert result.abstained and result.meta["abstention_reason"] == reason
            assert not result.meta["generated"] and not calls
    result, calls = answer(["A"], hits=[replace(H, score=0.01)],
                           system=NativeQA(None, ChoicePolicy(score_gate=False, require_citations=False)))
    assert result.choice == "A" and len(calls) == 1
    gated, same_calls = answer(["A"], system=NativeQA(None, ChoicePolicy()))
    assert gated.meta["abstention_reason"] == Reason.MISSING_CITATION
    assert calls == same_calls
    other, diff = answer(["A"], system=NativeQA(None, ChoicePolicy(Instruction.CITE_IF_RELEVANT)))
    assert diff != calls and other.abstained
    assert len({NativeQA(None, p).NAME for p in (ChoicePolicy(), ChoicePolicy(score_gate=False),
                ChoicePolicy(require_citations=False), ChoicePolicy(fallback=Fallback.SINGLE))}) == 4


def test_conflict_does_not_enable_unverified_fallback():
    hits = [replace(H, text="X is safe."), replace(H, text="X is unsafe.", chunk_id="b")]
    OursPACE.detect_conflicts(hits)
    result, _ = answer(["INSUFFICIENT EVIDENCE"], hits=hits)
    assert result.meta["abstention_reason"] == Reason.CONFLICT


def test_failures_are_excluded_and_abstentions_included():
    rows = []
    for texts in [["[E1] Answer: B"], ["INSUFFICIENT EVIDENCE", "A", "B"], [""], ["A", ""]]:
        out, _ = answer(texts)
        rows.append(_record("test", Q, 5, 0, out, None))
    assert list(map(_reusable, rows)) == [True, True, False, False]
    m = summarize(rows)
    assert m["answer_coverage"] == m["accuracy"] == 0.5
    assert m["answered_accuracy"] == 1 and m["failures"] == 2
    assert summarize(rows[1:])["answered_accuracy"] is None


def test_paired_replay_refuses_context_drift_and_missing_votes():
    base = {"dataset": Q.dataset, "qid": Q.qid, "gold": Q.answer, "k": 5, "choice": "",
            "abstained": True, "answer_text": "INSUFFICIENT EVIDENCE", "meta": {"conflict_pairs": 0},
            "context_ids": ["id"], "acc": 0}
    rows = [{**base, "ablation": arm, "repeat": i} for i in range(3) for arm in ("ours_full", "ours_no_m4")]
    with pytest.raises(ValueError):
        replay_cell([Q], rows[:-1])
    rows[1]["context_ids"] = ["other"]
    with pytest.raises(ValueError):
        replay_cell([Q], rows)


def test_expanded_corpus_preserves_ids_and_never_writes_historical_cache(monkeypatch, tmp_path):
    path = tmp_path / "sample.parquet"
    corpus.pd.DataFrame({"id": ["one", "two"], "content": ["same", "same"]}).to_parquet(path)
    items = corpus._textbook_chunks(path, expected=2)
    assert [c.chunk_id for c in items] == ["medrag:one", "medrag:two"]
    with pytest.raises(ValueError):
        corpus._textbook_chunks(path)
    corpus.pd.DataFrame({"id": ["one", "one"], "content": ["a", "b"]}).to_parquet(path)
    with pytest.raises(ValueError):
        corpus._textbook_chunks(path, expected=2)
    monkeypatch.setattr(corpus, "CORPUS_PATH", tmp_path / "base.jsonl")
    corpus.CORPUS_PATH.write_text("")
    monkeypatch.setattr(corpus, "_textbook_chunks", lambda _: items)
    assert corpus.qa_corpus(textbooks=True) == items
    assert corpus.qa_corpus(textbooks=False) == []
    assert corpus.CORPUS_PATH.read_text() == ""


def test_exact_quote_checks_packed_passage():
    hit = replace(H, text="One exact passage in the supplied evidence.")
    system = NativeQA(None, ChoicePolicy(Instruction.QUOTE))
    accepted, _ = answer(["[E1] One exact passage in the supplied evidence.\nAnswer: A"], hits=[hit], system=system)
    assert accepted.citations == ["id"] and accepted.choice == "A"
    rejected, _ = answer(["[E1] A different passage in the supplied evidence.\nAnswer: A"], hits=[hit], system=system)
    assert rejected.abstained and rejected.meta["abstention_reason"] == Reason.INVALID_CITATION


def test_isolated_native_protocol_only():
    from benchmark.medical.runner.run_shared_qa import run

    with pytest.raises(ValueError, match="isolated"):
        run(("e1",), textbooks=True)
    with pytest.raises(ValueError, match="isolated"):
        run(("native_qa", "e7"))


def test_timeout_on_retry_keeps_first_decision_separate_from_failure():
    system = NativeQA(None)
    system.retrieve = lambda query, k: [H]

    def generate(messages):
        if "only the supplied evidence" in messages[0]["content"]:
            return "INSUFFICIENT EVIDENCE"
        raise TimeoutError("generation timeout")

    out = system.answer_question(Q, 5, generate)
    assert not out.abstained and out.meta["stage"] == "generation"
    assert out.meta["primary_reason"] == Reason.MODEL and out.meta["generation_calls"] == 2
    assert not _reusable(_record("test", Q, 5, 0, out, None))


def test_baseline_comparison_resamples_questions_and_counts_abstentions():
    from benchmark.medical.runner.native_baselines import compare, metrics

    correct = {"acc": 1, "abstained": False}
    skipped = {"acc": 0, "abstained": True}
    group = {"x": [correct] * 3 + [skipped] * 3, "y": [skipped] * 6}
    assert metrics(group["x"])["accuracy"] == 0.5
    assert metrics(group["x"])["conditional"] == 1
    assert metrics(group["y"])["conditional"] is None
    assert compare([group], "x", "y") == {"delta": 0.5, "ci95": [0.0, 1.0]}

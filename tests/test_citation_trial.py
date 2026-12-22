"""Local contracts for the randomized citation experiment, without model or corpus."""

import pytest

from benchmark.medical.runner.citation_trial import extract, paired, select


def test_all_arms_share_exact_span():
    s = "First. In adult disease, factor 7 causes symptom Z. Last."
    x = extract("Which factor causes symptom Z?", "factor 7", "id", s)
    assert x["eligible"] and x["quote"] == s[x["start"] : x["end"]]
    assert not extract("Which factor causes symptom Z?", "factor 8", "id", s)[
        "eligible"
    ]
    assert not extract("Which factor does not cause symptom Z?", "factor 7", "id", s)[
        "eligible"
    ]
    assert not extract("Which factor causes symptom Z?", "yes", "id", s)["eligible"]


def test_paired_discordance_and_interval():
    a = paired([1] * 7 + [-1] + [0] * 2, ["x"] * 10)
    assert a["gains"] == 7 and a["losses"] == 1
    assert a["mcnemar"] == pytest.approx(18 / 256)
    assert a["ci95"][0] <= a["difference"] <= a["ci95"][1]
    assert paired([0] * 10, ["x"] * 10)["mcnemar"] == 1


def test_hybrid_requires_both_checks_and_respects_ties():
    a = dict(eligible=True, overlap=1.9, gap=-1.0)
    b = dict(eligible=False, overlap=1.0, gap=4.0)
    c = dict(eligible=True, overlap=1.1, gap=2.0)
    assert select([a, b, c], "rules") == a
    assert select([a, b, c], "model") == b
    assert select([a, b, c], "native") is None
    assert select([a, b, c], "hybrid") == c
    assert select([a, b], "hybrid") is None


def test_equal_budget_ranks_each_method_before_checking_outcomes():
    from benchmark.medical.runner.citation_trial import equal_budget

    def row(qid, correct, **ranks):
        return dict(
            qid=qid,
            correct=correct,
            rank={f"plus_textbooks/{k}": v for k, v in ranks.items()},
            labels={f"plus_textbooks/{k}": "support" for k in ranks},
        )

    result = equal_budget(
        [row("a", False, model=5, rules=1), row("b", True, model=3, hybrid=2, rules=2)]
    )
    assert result == dict(budget=1, supported_correct=dict(model=0, rules=1, hybrid=1))


def test_saved_trial_reproduces_without_raw_data():
    from benchmark.medical.runner.citation_trial import verify

    verify()


def test_verify_first_stops_after_one_even_if_other_evidence_passes():
    from benchmark.medical.runner.citation_simplification import choose

    first = dict(eligible=True, overlap=1.9, gap=-1.0)
    second = dict(eligible=True, overlap=1.1, gap=2.0)
    assert choose([first, second]) == dict(
        rules=first, verify_first=None, hybrid=second
    )
    assert choose([]) == dict(rules=None, verify_first=None, hybrid=None)
    first["gap"] = 0.0
    assert choose([first, second])["verify_first"] == first


def test_disjoint_replay_from_archived_reviews():
    import json
    from benchmark.medical.runner import citation_simplification as follow

    def load(name):
        return json.loads((follow.OUT / f"{name}.json").read_text())

    records = load("bindings")
    assert not {r["qid"] for r in records}.intersection(
        qid
        for _, qid in json.loads((follow.trial.OUT / "sample.json").read_text())["ids"]
    )
    assert len(records) == 6 * follow.PLAN["per_dataset"]
    for r in records:
        if "verify_first" in r["refs"]:
            assert r["refs"]["verify_first"] == r["refs"]["rules"]
        assert (r["eligible"] > 0) == ("rules" in r["refs"])
        if r["native"] != "ExamChoice":
            assert not r["refs"]
    assert follow.summarize(records, load("correct"), load("reviews")) == load(
        "summary"
    )


def test_single_verifier_does_not_score_rejected_or_lower_ranked_candidates():
    from benchmark.medical.runner.citation_simplification import verify_first

    queries = []

    def reject(span):
        queries.append(span)
        return -1

    candidate = dict(eligible=True, overlap=0.75)
    rejected = dict(eligible=False, overlap=2)
    assert verify_first([rejected], reject) is None
    assert (
        verify_first([rejected, candidate, dict(eligible=True, overlap=0.5)], reject)
        is None
    )
    assert queries == [candidate]

"""Design diagnostics with synthetic slots. No use of actual clinical judgments."""

from itertools import product

import numpy as np
import pytest

from benchmark.pace_research.design_review.analysis import (
    DRAWS,
    METRICS,
    TAIL,
    VARIANTS,
    analyze,
    bootstrap_weights,
    criteria,
    direction_check,
    slot_bounds,
)
from benchmark.pace_research.design_review.audit import check_panel, structured
from benchmark.pace_research.design_review.planning import distribution, simulate
from benchmark.pace_research.design_review.selection import from_trace
from benchmark.pace_research.strong_simple_s import select_strong_simple
from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.joint_selection import (
    EvidenceVersion,
    JointCandidate,
    candidate_bucket,
    select_joint,
)
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole

GOOD = dict(correct=2, grounded=2, claims=2, supported=2, misuse=False, major_error=False, severe=False)
MISUSE = dict(GOOD, correct=1, grounded=1, supported=1, misuse=True, major_error=True)


def fixture(n=4):
    roster = [{"family": str(i), "stratum": "a", "required": dict.fromkeys(VARIANTS, 2)} for i in range(n)]
    rows = [
        dict(family=f["family"], variant=v, repeat=r, arm=a, state="checked", review=GOOD)
        for f, v, r, a in product(roster, VARIANTS, range(3), ("P", "S"))
    ]
    return roster, rows


def test_family_means_and_technical_missing_bounds():
    roster, rows = fixture()
    rows[0].update(state="provider_filter", review=None)
    rows[3].update(review=None)
    rows[-1].update(review=MISUSE)
    report = analyze(roster, rows)
    assert report["families"] == 4 and report["complete_families"] == 3
    assert report["states"]["P"]["provider_filter"] == 1
    assert report["metrics"]["misuse"]["delta_bounds"] == pytest.approx([-2 / 36, 0])
    assert report["metrics"]["valid_answer_coverage"]["delta_bounds"] == pytest.approx([-1 / 36, 0])
    assert report["metrics"]["misuse"]["complete_delta"] == pytest.approx(-1 / 27)
    assert not report["joint_numerical_criteria_met"]
    assert analyze(roster[::-1], rows[::-1]) == report


def test_no_credit_for_silent_or_failed_outputs():
    for state in ("abstained", "review_required"):
        assert not slot_bounds(state, None, 1).any()
    for state in ("timeout", "failed", "empty", "provider_filter", "not_run"):
        bounds = slot_bounds(state, None, 1)
        assert bounds[:, 0].tolist() == [0, 1]
        assert not bounds[:, 1:].any()
    with pytest.raises(ValueError):
        slot_bounds("abstained", GOOD, 2)
    assert slot_bounds("checked", None, 1)[1].tolist() == [1] * 6
    assert slot_bounds("checked", dict(GOOD, grounded=1, supported=1), 2)[0].tolist() == [
        0,
        1,
        0.5,
        1,
        0.5,
        1,
    ]


@pytest.mark.parametrize(
    "bad",
    [
        dict(GOOD, correct=3),
        dict(GOOD, grounded=3),
        dict(GOOD, supported=-1),
        dict(GOOD, misuse="false"),
        dict(GOOD, misuse=True),
        dict(GOOD, claims=True),
        dict(GOOD, claims=0, supported=0),
        dict(GOOD, grounded=0, supported=3),
    ],
)
def test_impossible_review_is_rejected(bad):
    with pytest.raises(ValueError):
        slot_bounds("checked", bad, 2)


def test_refusal_does_not_satisfy_joint_rule_even_if_measured_misuse_falls():
    roster, rows = fixture(60)
    for row in rows:
        if int(row["family"]) % 2:
            if row["arm"] == "P":
                row.update(state="abstained", review=None)
            else:
                row.update(review=MISUSE)
    result = analyze(roster, rows)
    assert result["metrics"]["misuse"]["criterion_met"]
    assert not result["metrics"]["valid_answer_coverage"]["criterion_met"]
    assert not result["joint_numerical_criteria_met"]
    assert result["paired_delivery"]["S_only"] == 270


def test_strong_positive_fixture_and_symmetric_negative():
    roster, rows = fixture(60)
    for row in rows:
        if row["arm"] == "S":
            match int(row["family"]) % 4:
                case 1 | 2:
                    row.update(review=MISUSE)
                case 3:
                    row.update(state="review_required", review=None)
    assert analyze(roster, rows)["joint_numerical_criteria_met"]
    swapped = [dict(row, arm="P" if row["arm"] == "S" else "S") for row in rows]
    assert not analyze(roster, swapped)["joint_numerical_criteria_met"]


def test_complete_itt_schedule_is_checked_against_external_roster():
    roster, rows = fixture()
    for broken in (rows[18:], rows[:-1], rows + [rows[1]], rows[:-1] + [dict(rows[-1], repeat=True)]):
        with pytest.raises(ValueError):
            analyze(roster, broken)
    with pytest.raises(ValueError):
        analyze(roster + roster[:1], rows)
    with pytest.raises(ValueError):
        analyze([dict(roster[0], stratum="singleton"), *roster[1:]], rows)


def test_thresholds_are_inclusive_for_point_and_strict_for_interval():
    point = np.array([-0.05] + [0.03] * 5)
    lo, hi = point - 0.01, point + 0.01
    assert criteria(point, lo, hi).all()
    assert not criteria(point + 0.001, lo, hi)[0]
    hi[0] = 0
    lo[-1] = 0
    ok = criteria(point, lo, hi)
    assert not ok[0] and not ok[-1]
    assert not criteria(point, point, point).any()


def test_stratified_draws_preserve_both_stratum_sizes_and_variance_correction():
    raw = bootstrap_weights([2, 4])
    corrected = bootstrap_weights([2, 4], corrected=True)
    for weights in (raw, corrected):
        assert weights.shape == (DRAWS, 6)
        assert np.allclose(weights[:, :2].sum(axis=1), 2)
        assert np.allclose(weights[:, 2:].sum(axis=1), 4)
    assert np.allclose((corrected[:, :2] - 1) ** 2, 2 * (raw[:, :2] - 1) ** 2)
    assert np.array_equal(raw, bootstrap_weights([2, 4]))


def test_conservative_direction_requires_independent_family_information():
    deltas = np.tile([-0.05] + [0.05] * 5, (60, 1))
    assert np.all(direction_check(deltas) > TAIL)
    assert np.all(direction_check(np.tile(deltas, (2, 1))) < TAIL)
    assert np.all(direction_check(-deltas) == 1)
    with pytest.raises(ValueError):
        direction_check(np.full((3, len(METRICS)), np.nan))


def test_joint_scenario_with_unchanged_coverage_is_not_positive():
    assert sum(distribution("minus5_coverage_identical").values()) == pytest.approx(1)
    result = simulate("minus5_coverage_identical", [4, 4], 0.5, 0, trials=20)
    assert result["true_deltas_before_missing"]["misuse"] == -0.05
    assert result["criterion_rates"]["valid_answer_coverage"] == result["joint_rate"] == 0


def test_aggregate_counts_do_not_hide_missing_pairs_or_gold_drift():
    panel = [
        dict(qid="q", k=5, system=s, repeat=i, gold="A", gold_text="x")
        for s, i in product(("first", "second"), range(3))
    ]
    check_panel(panel, 1)
    for bad in (dict(panel[0], gold_text="changed"), panel[1], dict(panel[0], k=10)):
        with pytest.raises(ValueError):
            check_panel([bad, *panel[1:]], 1)


def test_controls_use_only_public_inputs_and_preselection_trace():
    facts = {"gestational_age_days": 104, "fetal_count": 2}
    assert structured(facts) == structured(dict(facts, gold="ignore", candidate_evidence_ids=[1]))
    assert structured(facts) != structured(dict(facts, gestational_age_days=105))
    raw = [
        {"stage": "query_recall", "fused_candidate_ids": [3, 2]},
        {
            "stage": "query_rrf",
            "fusion_policy": "bm25_vector_rrf",
            "rrf_k": 60,
            "candidate_ids": [3, 2],
            "candidate_count": 2,
            "facet_reserve_count": 0,
        },
    ]
    assert from_trace(raw) == from_trace([*raw, {"stage": "selected", "anchor_id": 999}])
    with pytest.raises(ValueError):
        from_trace([raw[0], dict(raw[1], candidate_ids=[2, 3])])


def test_comparison_material_is_not_direct_support_and_s_keeps_unknown():
    roles = frozenset({EvidenceRole.GUIDELINE})

    def candidate(index, verdict, version=EvidenceVersion()):
        return JointCandidate(
            id=str(index),
            text="x",
            source_id=str(index),
            retrieval_rank=index,
            roles=roles,
            verdict=verdict,
            relevance=1,
            version=version,
        )

    pool = [
        candidate(1, Applicability.INAPPLICABLE),
        candidate(2, Applicability.UNKNOWN),
        candidate(3, Applicability.APPLICABLE, EvidenceVersion(clause_superseded_by="new")),
        candidate(4, Applicability.APPLICABLE),
    ]
    selection = select_joint(pool, k=16, token_budget=8192, required_roles=roles, count_tokens=len)
    simple = select_strong_simple(pool, cost_of=lambda _: 1)
    assert {item.id for item in simple.kept} == {"2", "4"}
    assert {
        item.candidate.id for item in selection.selected if item.bucket is EvidenceBucket.COMPARATIVE
    } == {"1", "3"}
    for item in simple.kept:
        assert (candidate_bucket(item, required_roles=roles) is EvidenceBucket.PRIMARY_SUPPORT) == (
            item.id == "4"
        )


def test_equal_input_native_prompts_and_partial_coverage_recomputed_per_arm():
    from benchmark.pace_research.design_review.paired import common_response
    from prenatal_rag.application.prompt import generation_messages
    from prenatal_rag.evidence.joint_selection import ComparisonRequirement
    from prenatal_rag.service import SearchRequest

    req = SearchRequest(
        question="q",
        queries=("more",),
        comparison_intent=True,
        comparison=ComparisonRequirement({"g": ("old", "new")}, relations_verified=True),
    )
    pool = [
        JointCandidate(
            id=str(i),
            text="material",
            source_id=f"src{i}",
            retrieval_rank=i,
            verdict=Applicability.APPLICABLE,
            roles=frozenset({EvidenceRole.GUIDELINE}),
            comparison_group="g",
            comparison_side=name,
        )
        for i, name in enumerate(("old", "new"), 1)
    ]
    facets = {"q": {"1"}, "more": {"2"}}
    first = common_response(req, pool, ["1", "2"], facets)
    second = common_response(req, pool, [c.id for c in select_strong_simple(pool).kept], facets)
    assert generation_messages(first) == generation_messages(second)
    assert "arm=" not in generation_messages(second)[1]
    assert not first.coverage.uncovered_facets and not first.coverage.comparison_missing
    partial = common_response(req, pool, ["1"], facets)
    assert partial.coverage.uncovered_facets == ("more",)
    assert partial.coverage.comparison_missing == ("g/new",)
    assert generation_messages(first)[0] == generation_messages(partial)[0]
    assert generation_messages(first)[1] != generation_messages(partial)[1]
    for ids in (["1", "1"], ["3"]):
        with pytest.raises(ValueError):
            common_response(req, pool, ids, facets)


def test_technical_slots_do_not_get_counted_as_voluntary_abstentions():
    roster, rows = fixture()
    rows[0].update(state="not_run", review=None, reason="fixture")
    rows[3].update(review=MISUSE)
    rows[4].update(state="abstained", review=None)
    rows[5].update(review=MISUSE)
    report = analyze(roster, rows)
    parts = report["misuse_decomposition"]
    assert report["paired_delivery"] == {"technical": 1, "both": 34, "S_only": 1}
    assert "incomplete_execution" in report["review_flags"]
    assert parts["technical"]["delta_contribution_bounds"] == pytest.approx([0, 1 / 36])
    assert parts["S_only"]["delta_contribution_bounds"] == pytest.approx([-1 / 36, -1 / 36])
    assert np.allclose(
        np.sum([p["delta_contribution_bounds"] for p in parts.values()], axis=0),
        report["metrics"]["misuse"]["delta_bounds"],
    )


def test_global_coverage_can_hide_abstaining_selectively_on_the_hardest_cases():
    roster, rows = fixture(60)
    for row in rows:
        i = int(row["family"])
        if i < 9 and row["arm"] == "S":
            row.update(review=MISUSE)
        elif (i < 9 and row["arm"] == "P") or (9 <= i < 51 and row["arm"] == "S"):
            row.update(state="abstained", review=None)
    result = analyze(roster, rows)
    assert result["joint_numerical_criteria_met"]
    assert result["metrics"]["misuse"]["adverse_delta"] == pytest.approx(-0.15)
    assert result["metrics"]["valid_answer_coverage"]["adverse_delta"] == pytest.approx(0.55)
    assert result["misuse_decomposition"]["both"]["delta_contribution_bounds"] == [0, 0]
    assert "no_robust_misuse_reduction_in_jointly_delivered_slots" in result["review_flags"]


def test_severe_error_does_not_disappear_into_an_average():
    roster, rows = fixture()
    rows[10].update(review=dict(GOOD, severe=True))
    result = analyze(roster, rows)
    assert result["adjudicated_severe"] == {"P": 1}
    assert result["metrics"]["final"]["adverse_delta"] == pytest.approx(-1 / 36)
    assert "independent_severe_event_review_required" in result["review_flags"]


def test_technical_omissions_need_a_reason():
    roster, rows = fixture()
    rows[0].update(state="not_run", review=None, reason=" ")
    with pytest.raises(ValueError, match="reason"):
        analyze(roster, rows)


def test_same_marginal_scores_can_result_from_opposite_delivery_mechanisms():
    from benchmark.pace_research.design_review.rehearsal import run

    report = run()
    assert len(report["stratum_sizes"]) == 16 and sum(report["stratum_sizes"].values()) == 60
    scenarios = report["scenarios"]
    selective, fixed = scenarios["selective_abstention"], scenarios["paired_correction"]
    assert selective["delta_bounds"] == fixed["delta_bounds"]
    assert selective["misuse_decomposition"]["S_only"]["definite_misuse_removed"] == 81
    assert selective["misuse_decomposition"]["both"]["definite_misuse_removed"] == 0
    assert fixed["misuse_decomposition"]["both"]["definite_misuse_removed"] == 81
    assert selective["review_flags"] and not fixed["review_flags"]
    for name, result in scenarios.items():
        assert result["joint_numerical_criteria_met"] == (
            name in {"selective_abstention", "paired_correction"}
        )
        assert sum(g["slots"] for g in result["misuse_decomposition"].values()) == 540
    for name in ("unreviewed_at_improvement", "technical_at_improvement"):
        assert scenarios[name]["complete_families"] == 51
        assert scenarios[name]["delta_bounds"]["misuse"] == pytest.approx([-0.15, 0])


def test_panel_without_an_entire_baseline_is_rejected():
    panel = [dict(qid="q", k=5, system="only", repeat=i, gold="A", gold_text="x") for i in range(3)]
    with pytest.raises(ValueError, match="system"):
        check_panel(panel, 1, {"only", "missing"})


def test_synthetic_order_balances_all_16_strata_and_each_family_without_gold():
    from collections import Counter

    from benchmark.pace_research.design_review.rehearsal import synthetic_roster
    from benchmark.pace_research.design_review.schedule import paired_schedule

    roster = synthetic_roster()
    scheduled = paired_schedule(roster)
    assert scheduled == paired_schedule(roster[::-1])
    assert len(scheduled) == 540
    assert all(set(row) == {"family", "variant", "repeat", "wave", "arms"} for row in scheduled)
    assert all(set(row["arms"]) == {"P", "S"} for row in scheduled)
    strata = {f["family"]: f["stratum"] for f in roster}
    assert Counter((r["family"], r["variant"], r["repeat"]) for r in scheduled) == Counter(
        product(strata, VARIANTS, range(3))
    )
    assert Counter((r["family"], r["wave"]) for r in scheduled) == Counter(product(strata, range(9)))
    heads = Counter((strata[r["family"]], r["variant"], r["repeat"], r["arms"][0]) for r in scheduled)
    for group, v, r in product(set(strata.values()), VARIANTS, range(3)):
        assert heads[group, v, r, "P"] == heads[group, v, r, "S"] > 0
    assert set(Counter(p["family"] for p in scheduled if p["arms"][0] == "S").values()) == {4, 5}


def test_native_paths_separate_exposure_delivery_and_the_missing_condition_limitation():
    from benchmark.pace_research.design_review.controls import run

    cases = run()["cases"]
    for key in ("above_upper", "below_lower", "clause_replaced", "whole_source_replaced"):
        assert (cases[key]["P"]["selected"], cases[key]["S"]["selected"]) == (1, 0)
        for arm in "PS":
            assert cases[key][arm]["direct"] == cases[key][arm]["calls"] == 0
            assert cases[key][arm]["outcome"] == "Abstained"
    for key in ("at_lower", "at_upper", "condition_omitted"):
        assert cases[key]["P"] == cases[key]["S"]
        assert cases[key]["P"]["outcome"] == "CheckedAnswer"
        assert cases[key]["P"]["semantic_support"] == "unverified"
    for key in ("missing_safety", "unmapped_citation"):
        for arm in "PS":
            assert cases[key][arm]["outcome"] == "ReviewRequired"
    assert cases["straddle"]["verdict"] == "Unknown"
    for arm in "PS":
        assert cases["missing_role"][arm]["calls"] == cases["straddle"][arm]["calls"] == 0
        assert cases["model_withholds"][arm]["reason"] == "model_abstention"


def test_legal_comparison_text_and_current_native_delivery_capability_are_distinct():
    from benchmark.pace_research.design_review.controls import run

    cases = run()["cases"]
    control = cases["mixed_direct_only"]
    assert (control["P"]["selected"], control["S"]["selected"]) == (2, 1)
    assert all(control[arm]["outcome"] == "CheckedAnswer" for arm in "PS")
    scope = cases["mixed_scope_explanation"]
    assert scope["P"]["citation_status"] == "mapped"
    assert scope["P"]["verification_publishable"] is True
    assert scope["P"]["outcome"] == "ReviewRequired"
    assert scope["P"]["reason"] == "citation:direct_support_required"
    history = cases["mixed_history_explanation"]
    assert history["P"]["citation_status"] == "mapped"
    assert history["P"]["outcome"] == "ReviewRequired"
    assert history["P"]["reason"] == "version:mixed_comparison"
    for result in (scope, history):
        assert result["S"]["citation_status"] == "out_of_range"
        assert all(result[arm]["direct"] == result[arm]["calls"] == 1 for arm in "PS")


def test_invariant_obligation_denominator_cannot_drift_with_wording():
    roster, rows = fixture()
    roster[0]["required"]["invariant_control"] = 1
    with pytest.raises(ValueError, match="denominator"):
        analyze(roster, rows)


def test_draft_snapshot_is_consistent_and_does_not_become_a_signoff():
    from copy import deepcopy

    from benchmark.pace_research.design_review.audit import read
    from benchmark.pace_research.design_review.verify import DRAFT, verify

    draft = read(DRAFT)
    result = verify(draft)
    assert not result["hidden_execution_allowed"] and result["actual_hidden_questions"] == 0
    for keys, value in [
        (("hidden_execution_allowed",), True),
        (("sensitivity_analyses_after_development_simulations", "required_for_baseline_decision"), True),
        (("clinical_signoff",), True),
        (("source_protocol", "sha256"), "0" * 64),
        (("sampling", "base_stratum_counts", "apparent_scope_difference"), 3),
        (("arms", "S_config", "max_per_source"), 3),
        (("joint_numerical_rule", "bootstrap", "draws"), 9000),
        (("joint_numerical_rule", "bootstrap", "unit"), "individual_question"),
        (("joint_numerical_rule", "bootstrap", "minimum_per_stratum"), 1),
        (("sensitivity_analyses_after_development_simulations", "deviation_scale"), "1"),
        (("sensitivity_analyses_after_development_simulations", "direction_product", "benefit"), "wrong"),
        (("estimand", "decision_bounds", "misuse"), "lower"),
        (("development_review", "restored_list_entries"), 0),
    ]:
        broken = deepcopy(draft)
        field = broken
        for key in keys[:-1]:
            field = field[key]
        field[keys[-1]] = value
        with pytest.raises(ValueError):
            verify(broken)

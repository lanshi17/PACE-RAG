"""Design checks only. No private materials, platform, or generation required."""

from copy import deepcopy
from itertools import combinations, product
from math import prod

import pytest

from benchmark.pace_research.design_review import analysis, feasibility, rehearsal, sampling, stress
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_v6 import arbitration as arb
from benchmark.pace_research.design_v6 import controls, draw, frame, handoff, planning, schedule, simulation


def test_suggestions_keep_duplicates_split_rows_and_abstentions_distinct():
    declared = arb.definitions("C1 red\nC2 blue")
    parsed, errors = arb.entries(
        "第1题：甲 1→C1+C2；2（占位）→无。\n乙 3→C1/C2。\n第2题：甲 3→C1；4→C2→C3。\n未知 5→无。"
    )
    assert len(errors) == 1

    def flags(k, text="x"):
        return set(
            arb.flags(parsed.get(str(k), []), question=1, alias="甲", original=text, declared=declared)
        )

    assert not flags(1) and not flags(2, "无")
    assert flags(2) == {"placeholder_mismatch"}
    assert flags(3) == {"different_side", "different_question", "repeated_position", "ambiguous_target"}
    assert flags(4) == {"multiple_arrows", "undeclared_reference", "different_question"}
    assert flags(5) == {"missing"}
    with pytest.raises(ValueError, match="duplicate"):
        arb.definitions("C1 marked\nC1 repeated")


def item(fid, h="version_scope", **kwargs):
    return {
        "family": fid,
        "stratum": h,
        "eligible": True,
        "isolation": "clear",
        "sources": ["shared"],
        "version_chains": ["fixed"],
        "axis": "x",
        "links": ["template:" + fid, "scenario:" + fid],
        "decision_keys": [fid],
        "variants": {
            v: {"id": fid + v, "question": fid + " " + v, "facts": {"x": v == "condition_change"}}
            for v in analysis.VARIANTS
        },
        **kwargs,
    }


def test_shared_pdf_vs_shared_decision_and_rejected_bridge():
    rows = [item("a"), item("b"), item("c", decision_keys=["a"])]
    groups, removed = sampling.screen(frame.scenario_frame(rows), {"scenario:previous"})
    assert groups["version_scope"] == [["a", "c"], ["b"]]
    assert removed["linked_alternates"] == 1
    rows.append(item("rejected", decision_keys=["a", "previous"], eligible=False, exclusion_reason="bridge"))
    groups, removed = sampling.screen(frame.scenario_frame(rows), {"decision:previous"})
    assert groups["version_scope"] == [["b"]]
    assert removed["development_connected"] == 3
    with pytest.raises(ValueError, match="unique stratum"):
        sampling.screen(
            frame.scenario_frame(rows[:2] + [item("x", "exact_boundary", decision_keys=["a"])]), {"other"}
        )


def test_conditional_capacity_requires_bilateral_record_and_unique_tiers():
    rows = []
    for r in rehearsal.synthetic_roster():
        row = item(r["family"], r["stratum"])
        if row["stratum"] == sampling.CONFLICT:
            row.update(
                same_scope_confirmed=True,
                conflict_record="review",
                sources=["a", "b"],
                conflict_sides=["a", "b"],
            )
        rows.append(row)
    estimate = frame.capacity(rows, [])
    assert estimate["deficits"] == {} and estimate["max_scale_from_capacity_only"] == 1
    assert not estimate["hidden_execution_allowed"]
    conflict = next(r for r in rows if r["stratum"] == sampling.CONFLICT)
    conflict["sources"] = ["a"]
    with pytest.raises(ValueError, match="conflict sources"):
        frame.scenario_frame(rows)


def test_source_shortfall_against_brute_force():
    target = {"a": 1, "b": 1, "c": 2}
    for choices in product([("a",), ("b",), ("a", "c"), ("b", "c")], repeat=4):
        matched = max(
            sum(min(assignments.count(k), v) for k, v in target.items()) for assignments in product(*choices)
        )
        assert frame.competition(choices, target)["shortfall"] == 4 - matched


def test_freeze_full_frame_before_independent_stratified_draw():
    rows = []
    for h, n in stress.quotas(2).items():
        for i in range(n):
            row = item(f"{h}.{i}", h)
            if h == sampling.CONFLICT:
                row.update(
                    same_scope_confirmed=True,
                    conflict_record="review",
                    sources=["x", "y"],
                    conflict_sides=["x", "y"],
                )
            rows.append(row)
    rows.append(item("alternate", rows[0]["stratum"], decision_keys=rows[0]["decision_keys"]))
    exposure = ["decision:prior"]
    frozen = draw.freeze_representatives(
        rows,
        exposure,
        frozen_frame=frame.capacity(rows, exposure)["frame_sha256"],
        representative_seed=10,
        schedule_seed=11,
    )
    representatives = {r["family"] for r in frozen["representatives"]}
    assert len(representatives) == 120 and len(representatives & {"alternate", rows[0]["family"]}) == 1
    records = [
        dict(
            family=r["family"],
            frame_row_sha256=fingerprint(r),
            gold={
                v["id"]: dict(id=v["id"], required=["a"], forbidden=[], definitions={"a": "alpha"})
                for v in r["variants"].values()
            },
        )
        for r in rows
        if r["family"] in representatives
    ]

    def check(*, data=rows, registry=exposure, template=frozen, forms=records, scale=1, seed=12, seal=None):
        return draw.draw(
            data,
            registry,
            template,
            forms,
            scale=scale,
            draw_seed=seed,
            seal=seal or draw.commitment(template, forms, scale, seed),
        )

    sample = check()
    keep = {r["family"] for r in sample["roster"]}
    assert len(keep) == 60 and set(sample["source_links"]) == keep
    assert sample["order"] == [p for p in frozen["order"] if p["family"] in keep]
    assert sample["probability_numerator_denominator"] == {h: [n, 2 * n] for h, n in stress.quotas().items()}
    assert not sample["hidden_execution_allowed"] and sample == check(data=rows[::-1])
    assert sample != check(seed=42)
    for kwargs in (
        dict(seed=42, seal=sample["draw_commitment"]),
        dict(registry=[]),
        dict(scale=3),
        dict(seed=11),
        dict(forms=records[1:]),
        dict(template=dict(frozen, order=frozen["order"][::-1])),
    ):
        with pytest.raises(ValueError):
            check(**kwargs)
    damaged = deepcopy(records)
    damaged[0]["gold"][damaged[0]["family"] + "base"]["definitions"]["a"] = "beta"
    with pytest.raises(ValueError, match="paraphrase"):
        check(forms=damaged)


def test_schedule_across_multiples_and_frozen_subset():
    metrics = schedule.run()
    assert metrics["v5"]["first_arm_fixed_in_all_nine"] == 60
    assert metrics["proposed"]["first_arm_fixed_in_all_three"] == 0
    assert metrics["fixed_subset_60_of_120_no_rebalance"]["max_first_count_difference"]["family"] == 1
    people = rehearsal.synthetic_roster()
    first = schedule.allocate(people, seed=1)
    assert first != schedule.allocate(people, seed=2)
    seal = fingerprint(first)
    with pytest.raises(ValueError, match="drift"):
        schedule.restrict(first[::-1], people, people[1:], seed=1, seal=seal)
    subset = schedule.restrict(first, people, people[1:], seed=1, seal=seal)
    assert subset == [p for p in first if p["family"] != people[0]["family"]]
    for bad in (first[::-1], [dict(first[0], arms=["P", "S", "S"]), *first[1:]]):
        with pytest.raises(ValueError):
            schedule.balance(people, bad)


def test_finite_null_and_product_inversion():
    null = frame.finite_null()
    assert null["family_direction_tail"] < 0.001
    assert null["incorrect_nine_independent_copies_tail"] > 0.17
    for values in ([-1, 0, 1], [1] * 8, [-0.1] * 3 + [0.2] * 39):
        low, high = frame.direction_limits(values, values)
        assert low <= sum(values) / len(values) <= high
        assert (low >= 0) == (prod(1 + 0.9 * x for x in values) >= 40)
        assert [low, high] == pytest.approx(
            [-v for v in frame.direction_limits([-x for x in values], [-x for x in values])[::-1]]
        )
    assert frame.direction_limits([-1] * 9, [1] * 9) == [-1, 1]
    with pytest.raises(ValueError):
        frame.direction_limits([1], [0])


def test_enumerated_unequal_strata_verify_zero_boundary_including_within_source_ties():
    # The fixed 2:4 mix has mean zero even with unequal source group inventory sizes.
    factors = [
        prod(1 + 0.9 * x for x in left + right)
        for left, right in product(combinations([1] * 5, 2), combinations([-1] * 6 + [1] * 2, 4))
    ]
    assert sum(factors) / len(factors) <= 1.0


def test_joint_grid_respects_worst_law_resources_and_omissions():
    limits = dict(
        generation_calls=4320, initial_answer_reads=4400, answer_arbitrations=3000, other_family_cap=200
    )
    args = stress.quotas(4), limits, ["a", "b"]
    cells, b = planning.grid(*args)
    assert cells == [(60, "a"), (60, "b"), (120, "a"), (120, "b")]
    data = [dict(families=n, alternative=h, worlds=b, joint_wins=b) for n, h in cells]
    assert planning.propose(*args, data)["proposed_N_only"] == 60
    data[1]["joint_wins"] = int(0.8 * b)
    assert planning.propose(*args, data)["proposed_N_only"] == 120
    data[2]["joint_wins"] = 0
    assert planning.propose(*args, data)["proposed_N_only"] is None
    for bad in [data[:-1], data[:-1] + data[:1], data[1:] + [dict(data[0], worlds=b + 1)]]:
        with pytest.raises(ValueError):
            planning.propose(*args, bad)
    assert planning.needs(60)["minimum_definite_S_errors_if_P_perfect"] == 39


def test_handoff_rejects_resealed_drift_and_unexplained_absence():
    roster, order, plan, runtime, rows, *_ = controls.synthetic_batch()
    seal = fingerprint([roster, order, plan, runtime])

    def audit(records):
        return handoff.audit(
            roster, order, plan, runtime, records, frozen_inputs=seal, sealed_execution=fingerprint(records)
        )

    audit(rows)
    for change in (
        {"wave": 15},
        {"runtime_sha256": fingerprint("different")},
        {"selection_sha256": fingerprint("new")},
        {"pool_sha256": None},
        {"state": "not_run", "reason": "missing", "delivered_sha256": None},
        {"state": "timeout", "delivered_sha256": None},
    ):
        with pytest.raises(ValueError):
            audit([dict(rows[0], **change), *rows[1:]])
    with pytest.raises(ValueError):
        audit(rows[:-1])
    with pytest.raises(ValueError):
        audit([rows[1], rows[0], *rows[2:]])


def test_finite_population_refuses_missing_cells_and_matches_full_census_decision():
    roster = rehearsal.synthetic_roster()
    settings = dict(capacity=stress.quotas(), scale=1, seed=0)
    for case in ("paired_correction", "identical", "reverse"):
        rows = rehearsal.paired_rows(roster, rehearsal.CASES[case])
        profiles = feasibility.pilot_blocks(roster, rows)
        output = simulation.simulate([(profiles, False), (profiles, True)], worlds=2, **settings)
        reference = stress.evaluate(roster, rows)
        assert output["joint_numerical"] == 2 * reference["proposed_numeric_intersection"]
        assert output["joint_wins"] == int(reference["proposed_numeric_intersection"])
        assert output["integrity_pauses"] == 1
    for bad in ([], [(profiles, False)] * 2, [({}, False)], [(dict(profiles, version_scope=[]), False)]):
        with pytest.raises(ValueError):
            simulation.simulate(bad, worlds=1, **settings)


def test_eligibility_and_delivery_tables_preserve_both_actual_and_adverse_totals():
    roster = rehearsal.synthetic_roster()[:2]
    plan = controls.synthetic_batch()[2][:6]
    for arm in "PS":
        plan[0][arm]["first_prompt_sha256"] = None
    plan[1]["S"]["first_prompt_sha256"] = None
    plan[2]["P"] = dict(plan[2]["S"])
    observations = []
    # S then P. The first two questions cannot generate in either arm and only in P, respectively.
    pairs = ("WW WW WW WM WC WF CU UM FW MW MM CF " + "CC " * 6).split()
    for j, code in enumerate(pairs):
        question = plan[j // 3]
        for arm, letter in zip("SP", code, strict=True):
            state, review = rehearsal.STATES[letter]
            observations.append(
                dict(
                    family=question["family"],
                    variant=question["variant"],
                    repeat=j % 3,
                    arm=arm,
                    state=state,
                    review=review,
                    reason="test" if letter == "F" else None,
                )
            )
    result = handoff.decompose(roster, plan, observations, sealed_plan=fingerprint(plan))
    assert result["pairs"] == 18
    assert result["actual_delivered_misuse_bounds"] == pytest.approx([0, 2 / 18])
    assert result["adverse_misuse"] == pytest.approx(4 / 18)
    groups = result["by_opportunity"]
    assert {k: r["pairs"] for k, r in groups.items()} == {
        "neither": 3,
        "P_only": 3,
        "both_identical": 3,
        "both_different": 9,
    }
    assert result["by_delivery"]["technical"] == {
        "pairs": 3,
        "actual_misuse_contribution": [0, 0],
        "adverse_misuse_contribution": 2 / 18,
    }
    for alerts, deviations in ((None, []), (0, None), (-1, []), (0, [""])):
        with pytest.raises(ValueError, match="explicit"):
            handoff.interpretation({}, any_reader_alerts=alerts, integrity_deviations=deviations)


def test_any_single_endpoint_at_null_prevents_joint_claim():
    # Deliberate metric-level controls for the decision function, not clinical profiles.
    for j, metric in enumerate(analysis.METRICS):
        profile = [-1.0, 1.0, 1.0, 1.0, 1.0, 1.0, 0.0]
        profile[j] = 0.0
        universe = {h: [profile] + [[0.0] * 7] * (n - 1) for h, n in stress.quotas().items()}
        result = simulation.simulate([(universe, False)], capacity=stress.quotas(), scale=1, worlds=1, seed=0)
        assert result["joint_wins"] == 0 and result["endpoint_failures"][metric] == 1
        assert sum(result["endpoint_failures"].values()) == 1


def test_matched_marginals_safety_and_missing_read_end_to_end():
    result = controls.run()
    examples = result["interpretation_controls"]
    assert examples["selective_abstention"]["minimum_qualified_replacement"] == 0
    assert examples["paired_replacement"]["minimum_qualified_replacement"] == 81
    for name in ("P_unreviewed", "P_outage_at_improvement", "S_outage", "identical", "reversed"):
        assert examples[name]["interpretation_limit"] == "joint_criterion_not_met"
    assert examples["runtime_change_despite_positive_pattern"]["interpretation_limit"] == "pause_preserve_ITT"
    full = result["end_to_end_alert_control"]
    assert full["review_alerts"] == {"arbitration_requested": 2, "severe_alert_slots_any_reader": 1}
    assert full["unresolved_checked_by_read"] == {"A": 1, "B": 0, "adjudicated": 0}
    assert (
        full["result"]["joint_numerical_rule"]
        and full["result"]["interpretation_limit"] == "pause_preserve_ITT"
    )


def test_failure_has_zero_delivered_quality_while_missing_review_is_unknown():
    groups = rehearsal.synthetic_roster()
    rows = rehearsal.paired_rows(groups, rehearsal.CASES["paired_correction"])
    original = handoff.limits(groups, rows)
    for arm in "PS":
        changed = deepcopy(rows)
        for row in changed:
            if row["arm"] == arm:
                row.update(state="timeout", review=None, reason="fixture")
        failed = handoff.limits(groups, changed)
        for row in changed:
            if row["arm"] == arm:
                row.update(state="checked", review=None)
        missed = handoff.limits(groups, changed)
        assert failed["misuse"] == missed["misuse"]
        for metric in analysis.METRICS:
            assert missed[metric][0] <= original[metric][0] and missed[metric][1] >= original[metric][1]
        for metric in analysis.METRICS[1:]:
            assert failed[metric][0] == missed[metric][0]
            if arm == "P":
                assert failed[metric][1] < missed[metric][1]
            else:
                assert failed[metric][1] == missed[metric][1]


def test_design_snapshot_cannot_authorize_execution_or_relax_the_preceding_rule():
    from benchmark.pace_research.design_review.audit import read
    from benchmark.pace_research.design_v6 import verify

    draft = read(verify.DRAFT)
    assert draft == verify.expected()
    assert draft["schema_version"] == "pace-confirmatory-protocol-v6-frozen"
    assert draft["status"] == verify.FROZEN_STATUS
    freeze = read(verify.FREEZE)
    assert freeze == verify.freeze_record()
    assert freeze["status"] == verify.FROZEN_STATUS
    assert all(freeze["closed_gates"][key] is False for key in verify.CLOSED)
    assert draft["diagnostic_snapshot_sha256"][str(verify.FREEZE.relative_to(verify.REPO))] == (
        verify.digest(verify.FREEZE)
    )
    assert draft["confirmed_N"] is None
    assert all(draft[k] is False for k in verify.CLOSED)
    assert draft["development_recommendations"]["groups"] == 9
    assert draft["development_recommendations"]["approved_gold_in_snapshot"] == 0
    for path, new in (
        (("hidden_execution_allowed",), True),
        (("H2_supported",), True),
        (("statistical_signoff",), True),
        (("confirmed_N",), 60),
        (("sampling", "rebalance_sample"), True),
        (("planning", "MC_tolerance"), 0.1),
        (("intersection", "v2_ordinary_all_six", "misuse_max_point_delta"), -0.01),
        (("intersection", "additional_all_six_direction", "min_product"), 20),
        (("search", "primary_encoder"), "posthoc"),
    ):
        modified = deepcopy(draft)
        target = modified
        for key in path[:-1]:
            target = target[key]
        target[path[-1]] = new
        with pytest.raises(ValueError, match="frozen"):
            verify.verify(modified)

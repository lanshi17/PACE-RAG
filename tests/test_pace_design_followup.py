"""Independent arithmetic, input-drift, and operator handoff checks using no new clinical opinions."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy
from dataclasses import replace
from itertools import product
from math import comb


import numpy as np
import pytest

from benchmark.pace_research.design_followup import (
    limits,
    opportunity,
    pilot,
    priority,
    readers,
    reconcile,
    verification,
)
from benchmark.pace_research.design_review import analysis as a
from benchmark.pace_research.design_review import calibration as c
from benchmark.pace_research.design_review import pilot_materials as pm
from benchmark.pace_research.design_review import ratings, rehearsal, stress
from benchmark.pace_research.design_review.audit import REPO, read
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_review.schedule import paired_schedule
from benchmark.qa import label_studio_review as ls
from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.joint_selection import EvidenceVersion, JointCandidate
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import SearchRequest

V4 = REPO / "docs/2026-12-21/v4"


def test_readers_binary_overlap_agreement_has_a_perfect_hint_only_rival():
    data = readers.audit()
    assert data == read(V4 / "reader-audit.json")
    assert data["A_last_to_B_first_seconds"] > 0
    assert data["submission_times_estimate_work_duration"] is False
    assert data["independence_proven_by_timestamps"] is False
    for profile in data["applicability_by_reader"].values():
        assert profile["constant_Applicable_matches"] == 26
        assert profile["family_with_any_non_Applicable"] == 1
    hints = data["displayed_overlap_cues"]
    assert (hints["questions_with_id"], hints["questions_without_id"]) == (16, 11)
    assert hints["unflagged_families_with_at_least_one_id"] == ["R2-DEV-GA-02"]
    assert all(
        x["hint_presence_matches_binary_decision"] == 27
        for x in hints["by_reader"].values()
    )
    assert all(
        x["displayed_historical_id_in_rationale"] == 16
        for x in hints["by_reader"].values()
    )
    assert not hints["causal_hint_effect_identified"]
    for entry in data["sensitivity_if_shared_material_connects_families"].values():
        assert entry["component_count"] == 7
        assert sum(map(len, entry["components"])) == 9


def test_dependency_components_preserve_transitive_bridges_and_unrelated_families():
    assert readers.linked_sets(
        {"a": {"1"}, "b": {"2"}, "c": {"3"}, "d": {"1", "2"}}
    ) == [["a", "b", "d"], ["c"]]
    with pytest.raises(ValueError):
        readers.linked_sets({"a": set()})


def _candidate(i, **kwargs):
    base = JointCandidate(
        str(i),
        f"word-{i}",
        "one",
        i,
        roles=priority.CONFIG.required_roles,
        verdict=Applicability.APPLICABLE,
    )
    return replace(base, **kwargs)


@pytest.mark.parametrize(
    "invalid",
    [
        {"anchor_valid": False},
        {"metadata": {"reference_only": True}},
        {"roles": frozenset()},
        {"verdict": Applicability.INAPPLICABLE},
        {"verdict": Applicability.UNKNOWN},
        {"version": EvidenceVersion(clause_superseded_by="later")},
        {"version": EvidenceVersion(source_superseded_by="later")},
        {"text": "blue " * 9000},
    ],
)
def test_direct_opportunity_uses_full_predicate_and_cost(invalid):
    pool = [_candidate(1, **invalid), _candidate(2, relevance=0)]
    assert priority._first_gain(pool, priority.f._direct(pool)) == {"2"}
    assert not priority._first_gain(pool[:1], priority.f._direct(pool[:1]))


def test_p_and_direct_first_have_common_eligibility_but_can_select_different_direct_sets(
    tmp_path,
):
    control = priority.capacity_control()
    assert len(control["P"]) == 3 and len(control["D"]) == 2
    assert set(control["P"]) == set(control["D_no_cap"])
    with pytest.raises(ValueError, match="outside"):
        priority._first_gain([_candidate(1, relevance=1.01)], {"1"})
    pool = [
        _candidate(1, verdict=Applicability.UNKNOWN, relevance=1),
        _candidate(2, verdict=Applicability.UNKNOWN, relevance=0.8),
        _candidate(3, relevance=0),
    ]
    with EvidenceStore(tmp_path / "probe") as store:
        request = SearchRequest(question="first", queries=("second", "third"))
        routes = {"first": {"1", "2"}, "second": {"3"}, "third": set()}
        r = priority._probe(store, request, routes, pool)["policies"]
    assert r["P"]["direct"] == r["D"]["direct"] == ["3"]
    assert r["P_canonical"] == r["D_canonical"]
    assert not r["S"]["prompt"] and not r["S_reorder_only"]["prompt"]
    assert r["D"]["only_indirect"] == ["first"] and r["D"]["gaps"] == ["third"]
    assert r["D"]["direct_routes"] == {"first": [], "second": ["3"], "third": []}


def test_headroom_does_not_assign_an_effect_to_nonshared_opportunities():
    rows = opportunity.headroom(read(V4 / "priority.json")["panels"])
    assert rows == read(V4 / "headroom.json")
    assert opportunity.required_drop(50, 12, 10, 0) == pytest.approx(5 / 24)
    assert opportunity.required_drop(50, 12, 10, 0.05) == 0.25
    assert opportunity.required_drop(27, 6, 0, 0, identical=3) == 0.45
    assert opportunity.required_drop(30, 0, 1, 0) is None
    assert opportunity.required_drop(10, 6, 1, 0, identical=6) is None
    for values in [(0, 0, 0, 0), (2, 2, 1, 0), (1, 1, 0, 1.01), (1, 0, 1, -0.1)]:
        with pytest.raises(ValueError):
            opportunity.required_drop(*values)


def test_verification_controls_do_not_generalize_numeric_or_negation_checks():
    run = verification.run()
    assert run == read(V4 / "verification.json")
    assert run["external_calls"] == 0 and run["cases"] == 72
    assert {r["semantic_support"] for r in run["records"]} == {"unverified"}
    assert {r["citation_status"] for r in run["records"]} == {"mapped"}
    t = run["checked_out_of_four_per_cell"]
    for layout in verification.LAYOUTS:
        assert t[layout]["absent_number"] == t[layout]["negation"] == 0
        assert t[layout]["matching"] == t[layout]["wrong_color"] == 4
        for case in ("other_groups_number", "other_groups_both"):
            assert t[layout][case] == (0 if layout == "split_cite_alpha" else 4)
    old = run["initial_exploration_outside_grid"]["records"]
    assert old["negation"]["outcome"] == "CheckedAnswer"
    assert old["missing_citation"]["calls"] == 2


def test_fixed_gate_preserves_v3_sparse_marginals_not_per_slot_eligibility():
    law, s, p = opportunity._law()
    old, prob, baseline_s, baseline_p = c.pairs("sparse_opportunity")
    assert {k: round(v * 100) for k, v in law.items() if v} == old
    assert np.allclose(
        np.array(list(law.values())) @ (p - s), prob @ (baseline_p - baseline_s)
    )
    rng = np.random.default_rng(91)
    codes, gate = opportunity._batch(rng, 100, 10, family_share=0, added_risk=0.05)
    assert gate.shape == (100, 10, 3, 1)
    assert np.all((codes >= 3) == (gate == 2)) and np.all((codes > 0) == (gate > 0))
    assert np.any(codes[:, :, :, 0] != codes[:, :, :, 1])
    same, _ = opportunity._batch(rng, 100, 10, family_share=1, added_risk=0.05)
    assert np.all(same == same[:, :, :1, :1])
    equal, _ = opportunity._batch(rng, 100, 10, same_inputs=1)
    assert set(equal.reshape(-1)) == {0, 1, 5, 6}


def test_fixed_gate_no_extra_effect_and_loss_order():
    report = opportunity.simulate("equal", 1, same_inputs=1, worlds=5)
    assert report["v3_joint_passed"] == report["point_target_passed"] == 0
    assert report["pre_loss_P_minus_S"]["misuse"] == 0
    scores = np.array([[[[c.CODES["C"]] * 3] * 3]])
    for s, p, loss, adverse, failed in (
        (1, 1, 1, [1, 0, 0, 0, 0, 0], 1),
        (0, 0, 1, [1, -1, -1, -1, -1, -1], 0),
        (1, 0, 0, [0, 1, 1, 1, 1, 1], 1),
    ):
        d, outage = opportunity._adverse(
            np.random.default_rng(37),
            scores.copy(),
            scores.copy(),
            missing=loss,
            question_loss=True,
            s_outage=s,
            p_outage=p,
        )
        assert d[0, :, 0].tolist() == adverse and outage[0, 0] == failed
    with pytest.raises(ValueError):
        opportunity.simulate("bad", 1, added_risk=-0.1)


def test_equal_means_hide_incompatible_paired_direction_probabilities():
    result = limits.run()
    assert result == read(V4 / "limits.json")
    x, y = result["scenarios"].values()
    assert x["means"] == y["means"]
    assert x["expected_log_misuse_factor"] > 0 > y["expected_log_misuse_factor"]
    assert y["all_positive_N_upper_bound"] < 0.4
    for n in (60, 240, 480):
        # In the no-loss law six favorable families first pass 1.9**6 >= 40.
        exact = sum(
            comb(n, i) * 0.06**i * 0.94 ** (n - i)
            for i in range(max(6, n // 20), n + 1)
        )
        assert x["probability_misuse_point_and_product_only"][str(n)] == pytest.approx(
            exact
        )
    mass = 0
    for path in product(("MC", "CM", "tie"), repeat=7):
        good, bad = path.count("MC"), path.count("CM")
        if 19**good >= 40 * 10 ** (good + bad) and 20 * (good - bad) >= 7:
            mass += 0.12**good * 0.06**bad * 0.82 ** (7 - good - bad)
    assert mass == pytest.approx(
        limits.event_ceiling(7, limits.LAWS["disjoint_misuse"])
    )


def _simulated_first_read(tmp_path):
    receipt = read(reconcile.RECEIPT)
    tasks = ls.build_r2_third_initial_tasks()
    for i, task in enumerate(tasks):
        code = task["data"]["worksheet_code"]
        tid = receipt["task_id_by_worksheet"][code]
        result = []
        for name, alias in (
            ("independence_confirm", "confirmed"),
            ("intent", "reserve"),
            ("source_check", "checked" if i else "incomplete"),
        ):
            result.append(
                {
                    "from_name": name,
                    "to_name": "worksheet_code"
                    if name == "independence_confirm"
                    else "question",
                    "type": "choices",
                    "origin": "manual",
                    "value": {"choices": [alias]},
                }
            )
        for name in ("known_missing", "scope_use", "obligations", "uncertainty_reason"):
            result.append(
                {
                    "from_name": name,
                    "to_name": "question",
                    "type": "textarea",
                    "origin": "manual",
                    "value": {"text": [f"dummy-{i}-{name}", "second input"]},
                }
            )
        task.update(
            id=tid,
            project=receipt["project_id"],
            total_annotations=1,
            annotations=[
                {
                    "id": 7000 + i,
                    "task": tid,
                    "project": receipt["project_id"],
                    "completed_by": {"id": 40001, "email": "synthetic@invalid.test"},
                    "created_at": "2026-12-20T10:00:00Z",
                    "updated_at": "2026-12-20T10:00:00Z",
                    "result": result,
                }
            ],
        )
    raw, initial, manifest = (
        tmp_path / f"{name}.json" for name in ("raw", "initial", "manifest")
    )
    raw.write_bytes(ls._pretty_bytes(tasks[::-1]))
    ls.export_r2_third_initial(raw, initial, manifest, receipt_path=reconcile.RECEIPT)
    return raw, initial, manifest


def test_post_lock_second_assignment_has_449_positions_without_account_or_overlap_data(
    tmp_path, monkeypatch
):
    def no_connection(*args, **kwargs):
        pytest.fail("no upload in offline tests")

    monkeypatch.setattr(ls, "api_request", no_connection)
    raw, initial, manifest = _simulated_first_read(tmp_path)
    output = tmp_path / "private"
    audit = reconcile.prepare(raw, initial, manifest, output, handover_reviewed=True)
    assert audit == {
        "prepared_locally": 9,
        "positions": 449,
        "pending_source_checks": 1,
        "uploaded": False,
        "gold_created": False,
    }
    assert not (output.stat().st_mode & 0o077)
    assert all(not (file.stat().st_mode & 0o077) for file in output.iterdir())
    tasks, custody = read(output / "tasks.json"), read(output / "custodian-only.json")
    key = custody["private_key"]
    assert sorted(Counter(x["first_side"] for x in key.values()).values()) == [4, 5]
    assert len(tasks) == len(key) == 9
    display = (output / "tasks.json").read_text()
    for field in (
        "synthetic@",
        "completed_by",
        "reviewer_id",
        "closest_hist_id",
        "PU-",
        "heuristic_score",
        "R2-DEV-",
        "derived_relationship",
        "private_key",
        "family_id",
    ):
        assert field not in display
    assert display.count("待补核") == 1
    assert display.count("second input") == 27 * 4
    template = pm.ledger()
    packages = reconcile._opinions()
    for task in tasks:
        data = task["data"]
        group = key[data["group"]]
        ledger = template["families"][group["family"]]
        assert set(map(tuple, group["positions"].values())) == {
            (v, ref) for v, case in ledger["cases"].items() for ref in case["mapping"]
        }
        for i, variant in enumerate(a.VARIANTS, 1):
            qid = ledger["cases"][variant]["question_id"]
            assert data[f"q{i}"].startswith(packages["A"][qid]["question"])
            assert "保留判断" in data[f"first{i}"]
            for number, (var, ref) in group["positions"].items():
                if var != variant:
                    continue
                side, field, idx = ref.split("/")
                category, label = reconcile.FIELDS[field]
                value = packages[side][qid][category][label][int(idx) - 1]
                alias = "甲" if side == group["first_side"] else "乙"
                assert (
                    f"{number}　{alias}　{label}　{value}"
                    in data[f"opinions{i}"].splitlines()
                )
    with pytest.raises(FileExistsError):
        reconcile.prepare(raw, initial, manifest, output, handover_reviewed=True)


@pytest.mark.parametrize(
    "change",
    ["no_handover", "stop", "omission", "new_submission", "initial", "manifest"],
)
def test_never_prepare_after_unverified_or_changed_initial(tmp_path, change):
    raw, initial, manifest = _simulated_first_read(tmp_path)
    tasks = read(raw)
    if change == "stop":
        tasks[0]["annotations"][0]["result"][0]["value"]["choices"] = [
            "cannot_confirm_stop"
        ]
    if change == "omission":
        tasks.pop()
    if change == "new_submission":
        tasks[0]["annotations"][0]["id"] = 1000000
    if change in ("initial", "manifest"):
        path = initial if change == "initial" else manifest
        path.write_bytes(path.read_bytes() + b" ")
    raw.write_bytes(ls._pretty_bytes(tasks))
    output = tmp_path / "no-release"
    with pytest.raises(ValueError):
        reconcile.prepare(
            raw, initial, manifest, output, handover_reviewed=change != "no_handover"
        )
    assert not output.exists()


def _pilot_fixture():
    roster = rehearsal.synthetic_roster()
    plan = []
    observations = []
    for i, (row, variant) in enumerate(product(roster, a.VARIANTS)):
        family = row["family"]
        g = pilot.GROUPS[i % 4]
        q = {
            "family": family,
            "variant": variant,
            "pool_sha256": fingerprint([family, variant]),
        }
        for arm in "PS":
            enabled = g.startswith("both") or (arm == "P" and g == "P_only")
            selection = fingerprint(
                [g, arm if g in ("both_different", "P_only") else "same"]
            )
            q[arm] = {
                "selection_sha256": selection,
                "first_prompt_sha256": selection if enabled else None,
            }
            for repeat in range(3):
                code = (
                    ("W", "C", "M", "F", "U")[(i + repeat + int(arm == "S")) % 5]
                    if enabled
                    else "W"
                )
                state, review = rehearsal.STATES[code]
                observations.append(
                    {
                        "family": family,
                        "variant": variant,
                        "repeat": repeat,
                        "arm": arm,
                        "state": state,
                        "reason": state,
                        "review": review,
                    }
                )
        plan.append(q)
    return roster, plan, observations


def test_pilot_contributions_reconstruct_the_complete_v3_denominator_with_failures():
    roster, plan, rows = _pilot_fixture()
    result = pilot.describe(roster, plan, rows, sealed_plan=fingerprint(plan))
    full = stress.evaluate(roster, rows)
    assert result["stress_P_minus_S"] == pytest.approx(full["stress_adverse_deltas"])
    assert result["pairs"] == full["pairs"] == 540
    assert result["actual_delivered_misuse_bounds"] == pytest.approx(
        full["actual_delivered_misuse_delta_bounds"]
    )
    groups = result["by_opportunity"]
    assert [g["questions"] for g in groups.values()] == [45] * 4
    assert groups["neither"]["adverse_misuse_contribution"] == 0
    assert groups["P_only"]["adverse_misuse_contribution"] >= 0
    assert result["opportunity_ceiling"]["eligible_S_questions"] == 90
    assert not result["hidden_execution_allowed"]
    small = pilot.describe(
        roster[:1], plan[:3], rows[:18], sealed_plan=fingerprint(plan[:3])
    )
    assert small["pairs"] == 9 and small["confirmed_N"] is None
    with pytest.raises(ValueError):
        pilot.describe(roster, plan, rows[:-1], sealed_plan=fingerprint(plan))
    with pytest.raises(ValueError):
        pilot.describe(roster, plan, rows, sealed_plan=fingerprint(plan[1:]))
    rows[0].update(state="checked", review=rehearsal.CORRECT)
    with pytest.raises(ValueError, match="ineligible"):
        pilot.describe(roster, plan, rows, sealed_plan=fingerprint(plan))


@pytest.mark.parametrize(
    "mutation",
    [
        "missing_call",
        "wrong_pool",
        "wrong_selection",
        "extra_call",
        "ineligible_review",
        "missing_slot",
        "S_only",
        "silent_outage",
    ],
)
def test_bound_opportunities_reject_technical_drift(mutation):
    roster, plan, _ = _pilot_fixture()
    roster, plan = roster[:2], plan[:6]
    keyed = {(q["family"], q["variant"]): q for q in plan}
    logs = []
    for row in paired_schedule(roster):
        q = keyed[row["family"], row["variant"]]
        for arm in row["arms"]:
            logs.append(
                {
                    **{k: row[k] for k in ("wave", "family", "variant", "repeat")},
                    "arm": arm,
                    **q[arm],
                    "pool_sha256": q["pool_sha256"],
                    "runtime_sha256": "0" * 64,
                    "state": "abstained",
                    "delivered_sha256": None,
                }
            )

    def check():
        return pilot.audit_handoff(
            roster,
            plan,
            logs,
            sealed_plan=fingerprint(plan),
            sealed_execution=fingerprint(logs),
            runtime_sha256="0" * 64,
        )

    assert check() == ratings.audit_handoff(
        roster, logs, sealed_execution=fingerprint(logs), runtime_sha256="0" * 64
    )
    on = next(r for r in logs if r["first_prompt_sha256"])
    off = next(r for r in logs if r["first_prompt_sha256"] is None)
    if mutation == "missing_call":
        on["first_prompt_sha256"] = None
    if mutation == "wrong_pool":
        on["pool_sha256"] = "9" * 64
    if mutation == "wrong_selection":
        on["selection_sha256"] = "9" * 64
    if mutation == "extra_call":
        off["first_prompt_sha256"] = "8" * 64
    if mutation == "ineligible_review":
        off["state"] = "review_required"
    if mutation == "missing_slot":
        logs.pop()
    if mutation == "S_only":
        plan[1]["P"]["first_prompt_sha256"] = None
        plan[1]["S"]["first_prompt_sha256"] = "8" * 64
    if mutation == "silent_outage":
        on.update(state="timeout", reason="timeout", first_prompt_sha256=None)
        assert check()
        on.pop("reason")
    with pytest.raises(ValueError):
        check()


def test_expansions_only_drive_retrieval_after_the_proposed_projection(tmp_path):
    from benchmark.pace_research.design_followup import contract

    question = "Which marker is stored in the fixture record?"
    queries = contract.plan_search_facets(question)[1:]
    request = SearchRequest(question=question, queries=queries)
    facets = {question: {"1"}, queries[0]: {"2"}}
    projected_request, projected_facets = contract.answer_projection(request, facets)
    assert projected_request.queries == ()
    assert projected_facets == {question: {"1"}} and len(facets) == 2
    with pytest.raises(ValueError):
        contract.answer_projection(request, {question: {"1"}})
    with EvidenceStore(tmp_path / "fixture") as store:
        grid = contract._fixed(store)
        pool = [_candidate(1), _candidate(2)]
        views = priority._probe(store, request, facets, pool, project=True)["policies"]
    assert grid == read(V4 / "contract.json")["retrieval_only_control"]
    for name, results in grid["results"].items():
        assert results["all_plain"]["reason"] == (
            "coverage:facet_line_not_routed"
            if name == "covered"
            else "coverage:unacknowledged_gaps"
        )
        assert results["all_plain"]["calls"] == 2
        assert (
            results["all_ack"]["outcome"]
            == results["projected_plain"]["outcome"]
            == "CheckedAnswer"
        )
        assert results["all_plain"]["probe_in_first_prompt"]
        assert not results["projected_plain"]["probe_in_first_prompt"]
    for policy in "PSD":
        assert views[policy]["contract"]["changed"]
        assert views[policy]["contract"]["probes"] == 1
        assert views[policy]["contract"]["projected_prompt"] != views[policy]["prompt"]


def test_explicit_scope_of_lexical_experiment():
    data = read(V4 / "contract.json")
    r2 = data["R2"]
    assert (
        r2["cached_question_or_facet_text_matches"]
        == r2["chunks_with_any_CJK_token"]
        == 0
    )
    assert r2["unique_planned_strings"] == 41
    assert (
        r2["summary"]["identical_top8_scores_after_dropping_CJK"]
        == len(r2["records"])
        == 27
    )
    assert sum(r["raw_bm25_hits"] == 0 for r in r2["records"]) == 3
    assert sum(r["non_temporal_author_anchor_hits"] is None for r in r2["records"]) == 3
    assert data["minimum_exclusion_registry"]["distinct_normalized_strings"] == 218
    assert not data["minimum_exclusion_registry"]["semantic_isolation_verified"]


@pytest.mark.parametrize(
    "failure", ["missing", "duplicates", "altered", "summary", "bad_outcome"]
)
def test_preserve_all_scenarios_and_refuse_revised_decisions(failure):
    from benchmark.pace_research.design_followup import verify_v4

    data = read(V4 / "fixed-gates.json")
    verify_v4.check_simulation(data)
    if failure == "missing":
        data["rows"].pop()
    elif failure == "duplicates":
        data["rows"][0] = data["rows"][1]
    elif failure == "altered":
        data["rows"][0]["simulated_gate_counts_questions"]["both"] -= 1
    elif failure == "summary":
        data["rows"][0]["pre_loss_P_minus_S"]["misuse"] = 1
    elif failure == "bad_outcome":
        data["rows"][0]["v3_joint_passed"] += 1
    with pytest.raises(ValueError):
        verify_v4.check_simulation(data)


def test_status_and_design_cannot_be_promoted_by_a_machine_check():
    from benchmark.pace_research.design_followup import verify_v4

    draft = read(verify_v4.DRAFT)
    result = verify_v4.verify(draft)
    assert result["pending_adjudication"] == 27 and result["confirmed_N"] is None
    assert result["simulation_cells_v4"] == 45 and result["simulation_cells_v3"] == 47
    assert not result["H2_supported"] and not result["hidden_execution_allowed"]
    assert not result["evidence_review_passed"]
    for k in (
        "clinical_signoff",
        "statistical_signoff",
        "registered",
        "hidden_execution_allowed",
        "evidence_review_passed",
        "H2_supported",
        "automatic_acceptance",
    ):
        with pytest.raises(ValueError, match="binding drift"):
            verify_v4.verify(dict(draft, **{k: True}))
    for test in (
        "change threshold",
        "change baseline",
        "drop guard",
        "approval",
        "unlock",
    ):
        changed = deepcopy(draft)
        if test == "change threshold":
            changed["proposed_intersection"]["additional_all_six_direction"][
                "min_product"
            ] = 20
        if test == "change baseline":
            changed["arms"]["S"] = "D"
        if test == "drop guard":
            changed["estimand"]["quality_guards"].pop()
        if test == "approval":
            changed["sampling"]["confirmed_N"] = 480
        if test == "unlock":
            changed["pending_expert_records"]["third_read_lock_verified"] = True
        with pytest.raises(ValueError, match="binding drift"):
            verify_v4.verify(changed)


def test_arbitration_is_separately_assigned_bound_recovered_and_not_rubber_stamped(
    tmp_path,
):
    from benchmark.pace_research.design_followup import return_review

    raw, initial, manifest = _simulated_first_read(tmp_path)
    directory = tmp_path / "internal"
    reconcile.prepare(raw, initial, manifest, directory, handover_reviewed=True)
    blank = tmp_path / "blank.json"
    receipt = tmp_path / "second-receipt.json"
    exported = tmp_path / "second-full.json"
    archive = tmp_path / "second-lock.json"
    tasks = [
        dict(t, id=30000 + i, project=800, total_annotations=0, annotations=[])
        for i, t in enumerate(read(directory / "tasks.json"))
    ]
    blank.write_bytes(ls._pretty_bytes(tasks))
    assert (
        return_review.bind(directory, initial, manifest, blank, receipt)["bound_groups"]
        == 9
    )
    for i, task in enumerate(tasks):
        fields = [
            {
                "from_name": name,
                "type": "textarea",
                "value": {"text": ["dummy", "again"]},
                "to_name": "group",
                "origin": "manual",
            }
            for name in reconcile.FIELDS_TO_REVIEW
        ]
        fields.append(
            {
                "from_name": "disposition",
                "type": "choices",
                "to_name": "group",
                "value": {"choices": ["pending" if i == 0 else "resolved"]},
            }
        )
        task.update(
            total_annotations=1,
            annotations=[
                {
                    "id": 900 + i,
                    "project": 800,
                    "task": task["id"],
                    "result": fields,
                    "completed_by": 2,
                    "created_at": "2026-12-21T01:00:00Z",
                    "updated_at": "2026-12-21T01:00:00Z",
                }
            ],
        )

    def collect(data):
        exported.write_bytes(ls._pretty_bytes(data[::-1]))
        return return_review.collect(
            directory, initial, manifest, exported, receipt, blank, archive
        )

    for change in (
        "wrong_project",
        "missing",
        "same_old",
        "repeat",
        "timing",
        "modified",
        "alias",
        "empty",
    ):
        bad = deepcopy(tasks)
        ann = bad[0]["annotations"][0]
        if change == "wrong_project":
            bad[1]["project"] = 59
        if change == "missing":
            bad.pop()
        if change == "same_old":
            for task in bad:
                task["project"] = 59
        if change == "repeat":
            ann["id"] = bad[1]["annotations"][0]["id"]
        if change == "timing":
            ann["created_at"] = "2026-12-15T10:00:00Z"
        if change == "modified":
            bad[0]["data"]["q1"] = "altered"
        if change == "alias":
            ann["result"][-1]["value"]["choices"] = ["approved"]
        if change == "empty":
            ann["result"][0]["value"]["text"] = ["  "]
        with pytest.raises(ValueError):
            collect(bad)
        assert not archive.exists()
    result = collect(tasks)
    assert result == {
        "saved_groups": 9,
        "content_mapping_verified": False,
        "gold_created": False,
    }
    assert read(archive)["clinical_signoff"] is False
    assert read(archive)["records"]["仲裁组 01"]["mapping"] == "dummy\nagain"
    assert read(archive)["records"]["仲裁组 01"]["disposition"] == "pending"
    with pytest.raises(FileExistsError):
        collect(tasks)
    with pytest.raises(ValueError):
        return_review.bind(
            directory, initial, manifest, exported, tmp_path / "late.json"
        )

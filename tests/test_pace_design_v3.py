"""Non-clinical checks of the prospective protocol, using public rosters and artificial effects."""

from copy import deepcopy
from itertools import product
from math import log

import numpy as np
import pytest

from benchmark.pace_research.design_review import (
    calibration,
    feasibility,
    pilot_materials,
    ratings,
    sampling,
    stress,
)
from benchmark.pace_research.design_review.analysis import (
    METRICS,
    VARIANTS,
    analyze,
    direction_check,
    slot_bounds,
)
from benchmark.pace_research.design_review.audit import R2, REPO, read
from benchmark.pace_research.design_review.rehearsal import (
    CASES,
    paired_rows,
    synthetic_roster,
)

ARTIFACTS = REPO / "docs/2026-12-20/v3"
EXPOSED = {sampling.text_key("Public case 2")}


def family(fid, stratum="version_scope"):
    r = {
        "family": fid,
        "stratum": stratum,
        "eligible": True,
        "isolation": "clear",
        "sources": ["shared-book"],
        "version_chains": ["series-1"],
        "axis": "x",
        "links": ["scenario:" + fid, "template:" + fid],
        "variants": {
            v: {
                "id": fid + "-" + v,
                "question": fid + " " + v,
                "facts": {"x": v == "condition_change", "constant": True},
            }
            for v in VARIANTS
        },
    }
    if stratum == sampling.CONFLICT:
        r.update(
            same_scope_confirmed=True,
            conflict_sides=["passage-1", "passage-2"],
            conflict_record="record-" + fid,
        )
    return r


def frame_and_gold():
    frame = [family(f["family"], f["stratum"]) for f in synthetic_roster()]
    records = []
    for f in frame:
        items = {
            v["id"]: {
                "id": v["id"],
                "required": ["a"],
                "forbidden": ["b"],
                "definitions": {"a": "color", "b": "shape"},
            }
            for v in f["variants"].values()
        }
        records.append(
            {
                "family": f["family"],
                "frame_row_sha256": sampling.fingerprint(f),
                "gold": items,
            }
        )
    return frame, records


def bind(frame, records):
    return sampling.bind_roster(
        frame,
        EXPOSED,
        records,
        scale=1,
        private_seed=187,
        frozen_digest=sampling.frame_digest(frame, EXPOSED),
        frozen_records=sampling.fingerprint(records),
    )


def test_linked_exclusion_through_rejected_unselected_bridge():
    a, b, c, d, e = [family(x) for x in "abcde"]
    a["variants"]["invariant_control"]["question"] = " ＰｕｂｌｉｃＣＡＳＥ　２ "
    b.update(eligible=False, exclusion_reason="not assessable")
    b["links"].extend(["template:a", "scenario:c"])
    d["links"].append("template:e")
    groups, removed = sampling.screen([a, b, c, d, e], EXPOSED)
    assert groups["version_scope"] == [["d", "e"]]
    assert removed["development_connected"] == 3 and removed["linked_alternates"] == 1
    # Matching stems join components without explicit IDs.
    b["links"] = ["template:b", "scenario:c"]
    b["variants"]["base"]["question"] = a["variants"]["condition_change"]["question"]
    assert sampling.screen([c, b, a], EXPOSED)[1]["development_connected"] == 3


def test_pending_or_mixed_lineage_and_unsupported_conflicts():
    a, b = family("a"), family("b", "population_scope")
    b["links"].append("scenario:a")
    with pytest.raises(ValueError, match="stratum"):
        sampling.screen([a, b], EXPOSED)
    a["isolation"] = "unresolved"
    with pytest.raises(ValueError, match="unresolved"):
        sampling.screen([a], EXPOSED)
    c = family("z", sampling.CONFLICT)
    c["conflict_sides"] = ["one", "one"]
    with pytest.raises(ValueError, match="conflict"):
        sampling.screen([c], EXPOSED)
    with pytest.raises(ValueError, match="insufficient"):
        sampling.draw(
            [b],
            EXPOSED,
            private_seed=2,
            scale=1,
            frozen_digest=sampling.frame_digest([b], EXPOSED),
        )


def test_frozen_sampling_is_order_invariant_and_preserves_strata():
    frame, records = frame_and_gold()
    roster = bind(frame, records)
    assert len(roster) == 60 and roster == bind(frame[::-1], records[::-1])
    assert all(r["required"] == dict.fromkeys(VARIANTS, 1) for r in roster)
    frozen = sampling.frame_digest(frame, EXPOSED)
    frame[0]["variants"]["base"]["question"] += " different"
    with pytest.raises(ValueError, match="drift"):
        sampling.draw(frame, EXPOSED, private_seed=187, scale=1, frozen_digest=frozen)
    with pytest.raises(ValueError, match="binding"):
        bind(frame, records)


@pytest.mark.parametrize(
    "mutation",
    [
        "wrong_fact",
        "type_change",
        "same_ids_wrong_def",
        "substitute",
        "source",
        "template",
        "gold_count_only",
        "slot_lost",
        "record_order",
    ],
)
def test_reject_question_or_concept_substitution(mutation):
    frame, records = frame_and_gold()
    f = frame[0]
    v = f["variants"]["invariant_control"]
    gold = records[0]["gold"][v["id"]]
    if mutation == "wrong_fact":
        f["variants"]["condition_change"]["facts"]["x"] = False
    elif mutation == "type_change":
        v["facts"]["constant"] = 1
    elif mutation == "same_ids_wrong_def":
        gold["definitions"]["a"] = "color2"
    elif mutation == "substitute":
        records[0]["family"] = "spare"
    elif mutation == "source":
        f["sources"] = ["book2"]
    elif mutation == "template":
        f["links"].append("template:rewrite")
    elif mutation == "gold_count_only":
        gold["required"] = ["other"]
    elif mutation == "slot_lost":
        records.pop()
    else:
        gold["id"] = "different-id"
    with pytest.raises(ValueError):
        bind(frame, records)


def test_sheet_and_mapping_keep_all_recovered_positions_out_of_first_read():
    sheet = pilot_materials.first_read()
    assert sheet == (ARTIFACTS / "third-reader.md").read_text()
    assert sheet.count("## ") == 27 and "R2-DEV-" not in sheet and "相似度" not in sheet
    blank = pilot_materials.ledger()
    assert pilot_materials.check_ledger(blank)["original_list_positions"] == 449
    assert pilot_materials.check_ledger(blank)["family_status"] == {"pending": 9}
    for f in blank["families"].values():
        for v in f["cases"].values():
            assert sheet.count("## " + v["worksheet"]) == 1
    target = next(iter(blank["families"].values()))
    target["cases"]["base"]["mapping"].popitem()
    with pytest.raises(ValueError, match="lost"):
        pilot_materials.check_ledger(blank)


def test_ledger_refuses_implicit_resolutions_and_wrong_denominators():
    data = pilot_materials.ledger()
    f = next(iter(data["families"].values()))
    f.update(
        disposition="resolved",
        rationale="fixture",
        concepts={
            "a": {"statement": "blue", "basis": "test"},
            "b": {"statement": "green", "basis": "test"},
        },
    )
    for v in f["cases"].values():
        v.update(intent="answer", required=["a"], scope_and_use="fixture")
        for link in v["mapping"].values():
            link.update(reason="recorded separately")
    assert pilot_materials.check_ledger(data)["gold_created"] is False
    f["cases"]["invariant_control"]["required"] = ["b"]
    with pytest.raises(ValueError, match="paraphrase"):
        pilot_materials.check_ledger(data)
    next(iter(f["cases"]["base"]["mapping"].values()))["reason"] = None
    with pytest.raises(ValueError, match="opinion"):
        pilot_materials.check_ledger(data)
    assert len(read(R2 / "hidden_allocation.json")["slots"]) == 60


def reading(variant="base"):
    rubric = {
        "question": "Q " + variant,
        "required": {"o": "state color"},
        "forbidden": {"b": "guess shape"},
    }
    return dict(rubric, answer="Blue [E1].", sources={"E1": "Blue card."})


def completed(code, packet, error=False):
    form = ratings.blank_form(code, packet)
    form.update(
        required={"o": {"result": "correct" if error else "grounded", "claims": ["1"]}},
        forbidden={"b": False},
        major_error=False,
        severe=False,
        rationale="fixture",
    )
    form["claims"]["1"] = {
        "span": "Blue",
        "use": "current",
        "source_ids": ["E1"],
        "basis": "fixture",
        "supported": not error,
        "misuse": error,
    }
    return form


def review_batch():
    packets = {v: reading(v) for v in VARIANTS}
    hashes = {
        v: sampling.fingerprint({k: p[k] for k in ("question", "required", "forbidden")})
        for v, p in packets.items()
    }
    roster = [
        {
            "family": f,
            "stratum": "pilot",
            "required": dict.fromkeys(VARIANTS, 1),
            "rubric_sha256": hashes,
        }
        for f in ("one", "two")
    ]
    assignments, forms = [], []
    for i, (f, v, r, a) in enumerate(product(roster, VARIANTS, range(3), "PS")):
        row = {
            "family": f["family"],
            "variant": v,
            "repeat": r,
            "arm": a,
            "state": "abstained",
        }
        if i < 4:
            codes = {s: f"{s}{i}" for s in "ABC"}
            row.update(state="checked", packet=packets[v], codes=codes)
            for side in "ABC" if i in (1, 2) else "AB":
                forms.append(
                    completed(
                        codes[side],
                        packets[v],
                        error=i == 0 or (i == 1 and side == "A") or (i == 2 and side != "A"),
                    )
                )
        assignments.append(row)
    return roster, assignments, forms


def read_batch(roster, assignments, forms):
    return ratings.join_reviews(
        roster,
        assignments,
        forms,
        sealed_assignment=sampling.fingerprint(assignments),
        sealed_delivery=ratings._assignment_digest(assignments),
    )


def run_log(roster, assignments):
    from benchmark.pace_research.design_review.schedule import paired_schedule

    planned = {(a["family"], a["variant"], a["repeat"], a["arm"]): a for a in assignments}
    result = []
    for p in paired_schedule(roster):
        for arm in p["arms"]:
            a = planned[p["family"], p["variant"], p["repeat"], arm]
            packet = a.get("packet")
            result.append(
                {
                    **{k: a[k] for k in (*ratings.SLOT, "state")},
                    "wave": p["wave"],
                    "pool_sha256": "1" * 64,
                    "runtime_sha256": "2" * 64,
                    "selection_sha256": "3" * 64,
                    "first_prompt_sha256": "4" * 64,
                    "delivered_sha256": sampling.fingerprint(
                        {k: packet[k] for k in ("question", "answer", "sources")}
                    )
                    if packet
                    else None,
                }
            )
    return result


def test_blinding_cannot_swap_arms_or_repeats_after_delivery_lock():
    roster, a, forms = review_batch()
    a[0]["packet"] = dict(a[0]["packet"], answer="Blue card [E1].")
    for form in forms:
        if form["code"] in a[0]["codes"].values():
            form["packet_sha256"] = sampling.fingerprint([form["code"], a[0]["packet"]])
    log = run_log(roster, a)
    sealed = ratings.audit_handoff(
        roster, log, sealed_execution=sampling.fingerprint(log), runtime_sha256="2" * 64
    )

    # Assignment order can differ from the independently locked execution order.
    def check():
        return ratings.join_reviews(
            roster,
            a,
            forms,
            sealed_assignment=sampling.fingerprint(a),
            sealed_delivery=sealed,
        )

    assert check()[1]["arbitration_requested"] == 2
    a[0]["arm"], a[1]["arm"] = a[1]["arm"], a[0]["arm"]
    with pytest.raises(ValueError, match="sealed execution"):
        check()


@pytest.mark.parametrize(
    "field",
    [
        "runtime_sha256",
        "pool_sha256",
        "first_prompt_sha256",
        "selection_sha256",
        "wave",
        "arm",
        "repeat",
        "delivered_sha256",
    ],
)
def test_run_log_verifies_common_inputs_and_immutable_scheduling(field):
    roster, a, _ = review_batch()
    log = run_log(roster, a)
    record = next(x for x in log if x["state"] == "checked")
    record[field] = {
        "wave": 42,
        "repeat": True,
        "arm": "none",
        "delivered_sha256": None,
    }.get(field, "8" * 64)
    with pytest.raises(ValueError):
        ratings.audit_handoff(
            roster,
            log,
            sealed_execution=sampling.fingerprint(log),
            runtime_sha256="2" * 64,
        )


def test_per_reader_sensitivity_arbitration_and_agreement():
    roster, a, forms = review_batch()
    outputs, qc = read_batch(roster, a, forms[::-1])
    assert qc == {"arbitration_requested": 2, "severe_alert_slots_any_reader": 0}
    assert all(len(v) == 36 for v in outputs.values())
    report = ratings.agreement(roster, outputs)
    assert report["both_yes_A_only_B_only_both_no"] == [1, 1, 1, 1]
    assert report["measures"]["kappa"]["value"] == 0
    assert report["measures"]["positive"]["value"] == 0.5
    assert report["measures"]["negative"]["value"] == 0.5
    assert report["measures"]["positive"]["interval"] is None
    assert ratings.agreement(roster, outputs, "severe")["measures"]["positive"]["value"] is None
    assert analyze(roster, outputs["adjudicated"])["paired_delivery"] == {
        "both": 2,
        "neither": 16,
    }


def test_never_impute_consensus_on_missing_reader_or_severe_disagreement():
    roster, a, forms = review_batch()
    bycode = {f["code"]: f for f in forms}
    bycode["A1"].update(unresolved="unclear", severe=True)
    bycode["A2"].update(unresolved="unclear")
    bycode["C2"].update(unresolved="unclear")
    outputs, qc = read_batch(roster, a, forms)
    assert qc["severe_alert_slots_any_reader"] == 1
    assert outputs["adjudicated"][1]["review"] is not None
    assert outputs["adjudicated"][2]["review"] is None
    assert ratings.agreement(roster, outputs)["unresolved_by_reader"] == {"A": 2}
    assert analyze(roster, outputs["adjudicated"])["unresolved_delivered_reviews"] == {"P": 1}


@pytest.mark.parametrize(
    "mutation",
    [
        "form_duplicate",
        "no_arbitration",
        "same_scores_diff_use",
        "hidden_arm",
        "different_answer",
        "wrong_rubric",
        "extra",
        "missing",
        "wrong_key",
    ],
)
def test_reject_bad_review_import(mutation):
    roster, a, forms = review_batch()
    if mutation == "form_duplicate":
        forms.append(forms[0])
    elif mutation == "no_arbitration":
        forms = [f for f in forms if f["code"] != "C1"]
    elif mutation == "same_scores_diff_use":
        forms[0]["claims"]["1"]["use"] = "scope"
    elif mutation == "hidden_arm":
        a[0]["packet"]["arm"] = "P"
    elif mutation == "different_answer":
        a[0]["packet"]["answer"] = "different"
    elif mutation == "wrong_rubric":
        a[0]["packet"]["required"]["o"] = "state shape"
    elif mutation == "extra":
        forms.append(completed("unexpected", a[0]["packet"]))
    elif mutation == "missing":
        a.pop()
    else:
        a[0]["codes"]["A"] = a[1]["codes"]["A"]
    with pytest.raises(ValueError):
        read_batch(roster, a, forms)


def test_support_and_concept_scoring_does_not_silently_change_denominators():
    packet = reading()
    form = completed("x", packet)
    form["forbidden"]["b"] = True
    review = ratings.score(form, "x", packet)
    assert review["major_error"] and slot_bounds("checked", review, 1)[0, 1] == 0
    form["claims"]["1"]["source_ids"] = []
    with pytest.raises(ValueError, match="source"):
        ratings.score(form, "x", packet)
    form["claims"]["1"]["use"] = "clarification"
    assert ratings.score(form, "x", packet)["grounded"] == 1
    form["claims"]["1"]["supported"] = False
    with pytest.raises(ValueError, match="unsupported"):
        ratings.score(form, "x", packet)
    form["required"]["o"]["claims"] = ["1", "1"]
    with pytest.raises(ValueError, match="obligation"):
        ratings.score(form, "x", packet)


def test_synthetic_direction_and_delivery_counterexamples():
    results = stress.rehearse()["results"]
    assert results == read(ARTIFACTS / "counterexamples.json")["results"]
    assert (
        results["S_outage"]["v2_ordinary_all"] and not results["S_outage"]["proposed_numeric_intersection"]
    )
    assert results["P_outage_at_improvement"]["actual_delivered_misuse_delta_bounds"] == pytest.approx(
        [-0.15, -0.15]
    )
    assert results["P_outage_at_improvement"]["v2_adverse_deltas"]["misuse"] == 0
    assert results["P_unreviewed"]["actual_delivered_misuse_delta_bounds"] == pytest.approx([-0.15, 0])
    for scenario, net in (
        ("selective_abstention", 0),
        ("paired_replacement", 81),
        ("under_supported", 0),
        ("one_replacement_among_abstentions", 1),
        ("one_severe", 80),
    ):
        r = results[scenario]
        assert r["proposed_numeric_intersection"]
        assert (
            r["adverse_net_misuses_removed"] == 81
            and r["net_qualified_repair_counts"]["minimum_net"] == net
        )
        assert sum(r["v2_adverse_misuse_decomposition"].values()) == pytest.approx(-0.15)
    assert "qualified_repair_only_partial" in results["one_replacement_among_abstentions"]["flags"]
    assert "independent_severe_event_review_required" in results["one_severe"]["flags"]
    for i in range(2):
        net = results[f"permutation_{i}"]["net_qualified_repair_counts"]
        assert (net["minimum_net"], net["maximum_net"]) == (0, 180)
        assert net["scheduled_net"] == 180 * (1 - i)
    assert not any(results[k]["proposed_numeric_intersection"] for k in ("identical", "reversed"))


def test_exact_opportunity_limit_is_necessary_only():
    assert stress.minimum_opportunities(60) == 39 and stress.minimum_opportunities(120) == 54
    assert stress.minimum_opportunities(2) is None
    assert stress.opportunity_ceiling([1] * 38 + [0] * 22)["maximum_log_product"] < log(40)
    assert stress.opportunity_ceiling([1] * 39 + [0] * 21)["maximum_log_product"] >= log(40)
    assert stress.opportunity_ceiling([9] * 4 + [3] + [0] * 55)["maximum_log_product"] < log(40)
    with pytest.raises(ValueError):
        stress.opportunity_ceiling([True])
    with pytest.raises(ValueError):
        stress.direction_bounds(np.zeros((60, 6)), np.full(60, -0.02))


def test_generation_eligibility_is_shared_by_all_repeats_of_one_question():
    assert stress.minimum_opportunities(60, whole_questions=True) == 15
    assert stress.minimum_opportunities(120, whole_questions=True) == 18
    assert stress.minimum_opportunities(2, whole_questions=True) is None
    assert 1.3**14 < 40 <= 1.3**15
    assert 1.2**4 * 1.3**11 < 40 <= 1.2**3 * 1.3**12
    key = "minimum_definite_S_misuses_if_P_perfect"
    assert stress.eligibility_screen([1] * 14 + [0] * 46)[key] is None
    assert stress.eligibility_screen([1] * 15 + [0] * 45)[key] == 42
    assert stress.eligibility_screen([3] * 5 + [0] * 55)[key] is None
    assert stress.eligibility_screen([1] * 39 + [0] * 21)[key] == 39
    assert stress.eligibility_screen([0] * 60)[key] is None
    assert stress.eligibility_screen([1] * 15 + [0] * 105)[key] is None
    for bad in ([], [True], [4], [-1], [0.5]):
        with pytest.raises(ValueError):
            stress.eligibility_screen(bad)


def test_opportunity_screen_matches_exact_integer_products_for_unequal_capacities():
    # For e S errors and no P errors, a family's factor is (10 + e) / 10.
    # Independently optimize every attainable event count without log rounding.
    for n, ones, twos, threes in (
        (60, 0, 1, 5),
        (60, 1, 1, 5),
        (60, 3, 4, 5),
        (60, 12, 1, 2),
        (60, 22, 15, 12),
        (120, 9, 3, 1),
        (120, 9, 3, 2),
    ):
        profile = [1] * ones + [2] * twos + [3] * threes
        profile += [0] * (n - len(profile))
        best = {0: 1}
        for eligible in profile:
            updated = {}
            for used, numerator in best.items():
                for extra in range(3 * eligible + 1):
                    total = used + extra
                    updated[total] = max(updated.get(total, 0), numerator * (10 + extra))
            best = updated
        limit = min((m for m, t in best.items() if 20 * m >= 9 * n and t >= 40 * 10**n), default=None)
        for order in (profile, profile[::-1]):
            assert stress.eligibility_screen(order)["minimum_definite_S_misuses_if_P_perfect"] == limit


@pytest.mark.parametrize("field", METRICS)
def test_calibration_null_only_for_targeted_field(field):
    _, prob, s, p = calibration.pairs("null_" + field)
    delta = prob @ (p - s)
    delta[0] *= -1
    i = METRICS.index(field)
    assert abs(delta[i]) < 1e-12 and min(np.delete(delta, i)) > 0


def test_profile_distribution_and_technical_perturbations():
    _, prob, s, p = calibration.pairs("benefit")
    assert 0.5 * sum(calibration._stratified_law("benefit")) == pytest.approx(prob)
    assert prob @ (p - s) == pytest.approx([-0.08, 0.20, 0.12, 0.14, 0.14, 0.08])
    for params in (
        dict(p_outage=1),
        dict(s_outage=1),
        dict(missing=1, shared_missing=True),
        dict(heterogeneity=True),
    ):
        r = calibration.simulate("benefit", 1, worlds=8, **params)
        assert r["joint_rates"]["ordinary"] >= r["joint_rates"]["proposed"]
        if "heterogeneity" not in params:
            assert r["joint_rates"]["proposed"] == 0


def test_empirical_pilot_matches_primary_adverse_means_and_failure_sensitivity():
    roster = synthetic_roster()
    data = paired_rows(roster, CASES["paired_correction"])
    data[0].update(state="failed", review=None)
    data[2].update(state="checked", review=None)
    data[5].update(state="timeout", review=None)
    data[7].update(state="checked", review=None)
    report = stress.evaluate(roster, data)
    blocked = feasibility.pilot_blocks(roster, data)
    matrix = np.concatenate(list(blocked.values()))
    assert matrix[:, :-1].mean(axis=0) == pytest.approx([report["v2_adverse_deltas"][k] for k in METRICS])
    matrix[:, 1:-1] -= matrix[:, [-1]]
    assert direction_check(matrix[:, :-1]) == pytest.approx(
        [report["stress_direction_p_upper"][k] for k in METRICS]
    )
    a = feasibility.pilot_simulation(blocked, 1, worlds=10, seed=1)
    assert a == feasibility.pilot_simulation(blocked, 1, worlds=10, seed=1)
    blocked["exact_boundary"] = []
    with pytest.raises(ValueError, match="absent"):
        feasibility.pilot_simulation(blocked, 1, worlds=1, seed=1)
    with pytest.raises(ValueError, match="roster"):
        feasibility.pilot_blocks(roster, data[:-1])


def test_mc_grid_requires_all_scenarios_and_resources_and_does_not_authorize():
    scenarios = ["complete", "loss"]
    grid = [
        {
            "N": n,
            "scenario": k,
            "worlds": 2000,
            "wins": 1620 if n == 60 and k == "loss" else 1800,
        }
        for n, k in product((60, 120, 180), scenarios)
    ]
    budget = {"minutes": {"fixed": 15, "per_family": 4, "limit": 500}}
    caps = stress.quotas(3)

    def plan(items):
        return feasibility.assess_grid([3, 1, 2], scenarios, items, capacity=caps, budget=budget)

    report = plan(grid)
    assert report["candidate_for_statistical_review_only"] == 120
    assert report["confirmed_N"] is None and not report["hidden_execution_allowed"]
    assert report["grid"][0]["conditional_MC_lower"]["loss"] < 0.8
    assert report["grid"][-1]["over_budget"] == ["minutes"]
    caps["version_scope"] = 7
    assert plan(grid)["candidate_for_statistical_review_only"] is None
    assert plan(grid)["grid"][1]["short_by_stratum"] == {"version_scope": 1}
    with pytest.raises(ValueError, match="grid"):
        plan(grid[:-1])
    bad = deepcopy(grid)
    bad[0]["wins"] = 2300
    with pytest.raises(ValueError, match="MC"):
        plan(bad)


def test_condition_index_requires_both_coverage_and_exact_values(tmp_path):
    from benchmark.pace_research.design_review.fidelity import check_index
    from prenatal_rag.evidence_store import EvidenceStore

    with EvidenceStore(tmp_path / "working") as store:
        store.ingest_document(
            "test",
            "## Page 1\n\nThe test covers 18-22 weeks of gestation.\n",
            family_id="test",
        )
        with pytest.raises(ValueError, match="condition index"):
            check_index(store)
        assert store.build_condition_index() > 0
        check_index(store)

        class Stale:
            iter_chunks = store.iter_chunks

            def iter_conditions(self):
                yield from store.iter_conditions()
                yield next(iter(store.iter_conditions()))

        with pytest.raises(ValueError, match="condition index"):
            check_index(Stale())


def test_unchanged_protocol_stays_unsigned_and_rejects_rule_drift():
    from benchmark.pace_research.design_review import verify_v3

    proposal = read(verify_v3.DRAFT)
    report = verify_v3.verify(proposal)
    assert report["confirmed_N"] is None and not any(
        report[k]
        for k in (
            "clinical_signoff",
            "statistical_signoff",
            "hidden_execution_allowed",
            "H2_supported",
        )
    )
    assert report["pending_adjudication"] == 27 and report["actual_hidden_questions"] == 0
    for field in (
        "clinical_signoff",
        "statistical_signoff",
        "registered",
        "hidden_execution_allowed",
        "automatic_acceptance",
        "H2_supported",
    ):
        with pytest.raises(ValueError, match="drift"):
            verify_v3.verify(dict(proposal, **{field: True}))
    for key, value in (
        ("min_product", 39.99),
        ("stake", 0.75),
        ("tail", 0.05),
        ("technical_failure_quality_stress", {"P": 0, "S": 0}),
    ):
        modified = deepcopy(proposal)
        modified["proposed_intersection"]["additional_all_six_direction"][key] = value
        with pytest.raises(ValueError, match="drift"):
            verify_v3.verify(modified)
    modified = deepcopy(proposal)
    modified["sampling"]["confirmed_N"] = 240
    with pytest.raises(ValueError, match="drift"):
        verify_v3.verify(modified)
    modified = deepcopy(proposal)
    modified["diagnostic_snapshot_sha256"].popitem()
    with pytest.raises(ValueError, match="drift"):
        verify_v3.verify(modified)


def test_simulation_counts_and_error_budget_bound_to_report():
    from benchmark.pace_research.design_review import verify_v3

    table = read(ARTIFACTS / "calibration.json")
    verify_v3.check_calibration(table)
    table["rows"][0]["counts"]["proposed"]["joint"] += 1
    with pytest.raises(ValueError, match="MC"):
        verify_v3.check_calibration(table)


def test_mechanism_switches_and_role_priority_do_not_imply_equivalent_evidence():
    archive = read(ARTIFACTS / "fidelity.json")
    controls = archive["synthetic_switch_controls"]
    tight, ample = controls["tight"], controls["ample"]
    assert tight["role_on"] == ["2"] and tight["role_off"] == ["1"]
    assert tight["comparison_on"] == ["1", "3"] and tight["comparison_off"] == [
        "1",
        "2",
    ]
    assert ample["role_on"] == ample["role_off"] and set(ample["comparison_on"]) == set(
        ample["comparison_off"]
    )
    assert ample["comparison_on"] != ample["comparison_off"]
    rebuilt = archive["isolated_condition_index_rebuild"]
    assert rebuilt["empty_input_per_item_sha256"] == archive["historical"]["empty_input_per_item_sha256"]
    assert rebuilt["overlay_index"]["rows"] == 0
    assert len(rebuilt["changed_verdict_pairs"]) == 15
    for panel, n in [("development50", 50), ("exposed_PRE12", 12)]:
        counts = rebuilt["service_replication"][panel]
        assert counts["checked_service_pools"] == n and counts["ordered_P_equals_direct_first"] == 0
        bits = counts["direct_bits_P_S_Sdirectfirst"]
        assert all(k[0] == k[2] for k in bits) and sum(bits.values()) == n and bits["101"] > 0


def test_raw_excerpt_and_syntax_diagnostics_cover_every_development_pair():
    from benchmark.pace_research.design_review.fidelity import _excerpt_checks
    from benchmark.pace_research.design_review.audit import load_bundle
    from prenatal_rag.conditions.extract import extract_conditions

    r = read(ARTIFACTS / "fidelity.json")["r2"]["excerpt_checks"]
    assert r["variant_span_comparisons"] == 42 and r["different_excerpt_vs_anchor"] == 0
    bundle = load_bundle(R2)
    evidence = {v["evidence_id"]: v for v in bundle["evidence"]["records"]}

    class Excerpts:
        # Synthetic index only. Actual full-anchor equality is checked by --full.
        def conditions_for(self, anchor):
            return [
                c
                for v in evidence.values()
                if int(v["evidence_store_anchor_id"]) == anchor
                for c in extract_conditions(v["excerpt"], anchor_id=anchor, source_id=v["source_id"])
            ]

    assert _excerpt_checks(Excerpts(), bundle, evidence)["probes"] == r["probes"]
    probes = r["probes"]
    pop = probes["R2-DEV-PM-01"]
    assert pop["sentence_2"] == pop["synthetic_sentence_2_without_negation"]
    assert pop["sentence_1"]["condition_change"] != "Applicable"
    assert probes["R2-DEV-GA-02"]["sentence_1"]["base"] == "Unknown"
    assert probes["R2-DEV-UN-01"]["second_bullet_population_only_varied"]["dichorionic"] == "Inapplicable"


def test_full_offline_path_balanced_null_with_different_reviewers_and_no_clinical_data():
    """Exercise every handoff on 60 artificial families. One disagreement per family."""
    frame, records = frame_and_gold()
    roster = bind(frame, records)
    assignments, forms = [], []
    for i, (f, variant, repeat, arm) in enumerate(product(frame, VARIANTS, range(3), "PS")):
        question = f["variants"][variant]["question"]
        assessed = variant == "condition_change" and repeat == 0
        arbitration = assessed and arm == "S"
        error = assessed and (i // 18) % 2 == 0
        packet = dict(
            reading(),
            question=question,
            required={"a": "color"},
            forbidden={"b": "shape"},
        )
        codes = {s: f"fixture-{i}-{s}" for s in "ABC"}
        assignments.append(
            dict(
                family=f["family"],
                variant=variant,
                repeat=repeat,
                arm=arm,
                state="checked",
                packet=packet,
                codes=codes,
            )
        )
        for s in "ABC" if arbitration else "AB":
            form = completed(
                codes[s],
                packet,
                error=(not error if arbitration and s == "B" else error),
            )
            form["required"]["a"] = form["required"].pop("o")
            forms.append(form)
    log = run_log(roster, assignments)
    assert len(log) == 1080 and len(forms) == 2220
    seal = ratings.audit_handoff(
        roster, log, sealed_execution=sampling.fingerprint(log), runtime_sha256="2" * 64
    )
    assignments.reverse()
    rows, summary = ratings.join_reviews(
        roster,
        assignments,
        forms[::-1],
        sealed_assignment=sampling.fingerprint(assignments),
        sealed_delivery=seal,
    )
    assert summary["arbitration_requested"] == 60 and summary["severe_alert_slots_any_reader"] == 0
    assert ratings.agreement(roster, rows)["both_yes_A_only_B_only_both_no"] == [
        30,
        30,
        30,
        990,
    ]
    result = stress.evaluate(roster, rows["adjudicated"])
    assert result["pairs"] == 540 and not result["proposed_numeric_intersection"]
    assert result["v2_adverse_deltas"] == dict.fromkeys(METRICS, 0.0)
    profiles = feasibility.pilot_blocks(roster, rows["adjudicated"])
    assert feasibility.pilot_simulation(profiles, 1, worlds=50, seed=1862)["wins"] == 0

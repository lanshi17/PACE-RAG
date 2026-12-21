"""Focused checks of development evidence. No model calls or actual expert answers."""

from copy import deepcopy
from itertools import product

import pytest

from benchmark.pace_research.design_review import analysis as a
from benchmark.pace_research.design_review import ratings, rehearsal, stress
from benchmark.pace_research.design_review.audit import REPO, read
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_validation import (
    dependence,
    encode,
    judgments as j,
    mechanism,
    replay,
    retrieval,
    scoring_controls as sc,
    snapshots,
)
from prenatal_rag.evidence.metadata import MetadataIndex

V5 = REPO / "docs/2026-12-21/v5"


def grade(item):
    packet, units, form = item
    return j.score(form, form["code"], packet, units, sealed_units=fingerprint(units))


def test_fixed_drafts_repeat_digest_and_opposite_attributions():
    report = sc.run()
    assert report == read(V5 / "scoring-controls.json")
    assert (
        not report["clinical_validity_verified"]
        and report["human_ratings_received"] == 0
    )
    assert len(report["fixed_drafts"]) == 14
    copies = report["same_supported_fact_duplicated_under_new_ids"]
    assert [(c["legacy"]["supported"], c["legacy"]["claims"]) for c in copies] == [
        (1, 2),
        (2, 3),
        (10, 11),
    ]
    assert all(
        (c["unitized"]["supported"], c["unitized"]["claims"]) == (1, 2) for c in copies
    )
    drafts = {k: v["decision"] for k, v in report["fixed_drafts"].items()}
    assert drafts["actual_repetition"] == drafts["single"] == drafts["discontinuous"]
    assert drafts["adverse_repetition"] == dict(
        drafts["single"], supported=0, grounded=0, misuse=True, severe=True
    )
    assert (
        drafts["co_cited_current_misuse"]["misuse"]
        and drafts["co_cited_current_misuse"]["supported"] == 0
    )
    assert (
        drafts["co_cited_extra_non_support"]
        == drafts["single"]
        == drafts["joint_partials"]
    )
    assert drafts["uncited"]["claims"] == 1 and not drafts["uncited"]["misuse"]
    assert drafts["uncited"]["grounded"] == drafts["uncited"]["supported"] == 0
    assert drafts["clarification"]["grounded"] == 1
    assert (
        not drafts["same_quote_scope"]["misuse"]
        and drafts["same_quote_current"]["misuse"]
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "span",
        "start",
        "misplaced",
        "wrong_citation",
        "omit_citation",
        "quote_evidence",
        "bypass_misuse",
        "suppress_misuse",
        "scope_misuse",
        "no_source",
        "unresolved",
        "one_partial",
        "trace",
        "question_only",
        "missing_claim",
        "empty_claim",
        "other_answer",
        "wrong_unit",
        "same_statement",
        "unsealed_rename",
        "double_membership",
        "repeat_rationale",
    ],
)
def test_inconsistent_trace_or_credit_cannot_be_scored(mutation):
    items = dict(sc.drafts())
    record = items[
        {
            "one_partial": "joint_partials",
            "question_only": "clarification",
            "wrong_citation": "co_cited_current_misuse",
            "suppress_misuse": "co_cited_current_misuse",
            "same_statement": "split",
            "double_membership": "split",
            "scope_misuse": "same_quote_current",
            "misplaced": "actual_repetition",
        }.get(mutation, "single")
    ]
    packet, units, form = record
    review = form["review"]
    claim = review["claims"]["a"]
    trace = form["trace"]["a"]
    s = next(iter(trace["sources"].values()), {})
    if mutation == "span":
        claim["span"] = "Group A"
    if mutation == "start":
        trace["answer_spans"][0]["start"] = True
    if mutation == "misplaced":
        trace["answer_spans"] = form["trace"]["a2"]["answer_spans"]
    if mutation == "wrong_citation":
        s["citation_spans"] = [j.at(packet["answer"], "E1")]
    if mutation == "omit_citation":
        s["citation_spans"] = []
    if mutation == "quote_evidence":
        s["evidence_spans"][0]["text"] = "blue"
    if mutation == "bypass_misuse":
        s["misuse"] = True
    if mutation == "suppress_misuse":
        claim["misuse"] = False
    if mutation == "scope_misuse":
        s["use"] = "scope"
    if mutation == "no_source":
        trace["sources"] = {}
    if mutation == "unresolved":
        s["relation"] = "unresolved"
    if mutation == "one_partial":
        trace["support_sets"][0]["source_ids"] = ["E1"]
    if mutation == "trace":
        del form["trace"]["a"]
    if mutation == "question_only":
        trace["question_spans"] = []
    if mutation == "missing_claim":
        review["claims"].clear()
    if mutation == "empty_claim":
        claim["span"] = ""
    if mutation == "other_answer":
        packet["answer"] += "!"
    if mutation == "wrong_unit":
        del units["occurrences"]["a"]
    if mutation == "same_statement":
        units["units"]["b"]["statement"] = units["units"]["a"]["statement"]
    if mutation == "double_membership":
        units["units"]["b"]["claims"].append("a")
    if mutation == "unsealed_rename":
        units["units"]["a"]["statement"] += "!"
    if mutation == "repeat_rationale":
        s["basis"] = ""
    with pytest.raises(ValueError):
        grade(record)


def test_fragment_offsets_unicode_noncontiguous_and_crosswalk():
    j.locations("甲😀乙", [{"start": 1, "end": 2, "text": "😀"}])
    with pytest.raises(ValueError):
        j.locations("one", [j.at("one", "on"), j.at("one", "ne")])
    packet, units, form = dict(sc.drafts())["discontinuous"]
    original = deepcopy(form)
    assert grade((packet, units, form))["grounded"] == 1 and form == original
    assert form["review"]["claims"]["a"]["span"] not in packet["answer"]
    with pytest.raises(ValueError):
        j.score(form, form["code"], packet, units, sealed_units="x" * 64)


def test_resolve_relabels_only_and_routes_source_or_segmentation_disagreement():
    items = dict(sc.drafts())
    split, combined = items["split"], items["unsplit"]
    packet = split[0]
    assert sc.adjudicate(packet, split, split) == grade(split)
    with pytest.raises(ValueError):
        sc.adjudicate(packet, split, split, combined)
    with pytest.raises(ValueError):
        sc.adjudicate(packet, split, combined)
    assert sc.adjudicate(packet, split, combined, split) == grade(split)
    changed = deepcopy(split)
    changed[2]["trace"]["b"]["sources"]["E1"]["relation"] = "contradicts"
    assert grade(changed) == grade(split)
    with pytest.raises(ValueError):
        sc.adjudicate(packet, split, changed)
    assert sc.adjudicate(packet, split, None, changed) is None
    assert sc.adjudicate(packet, None, split, split) == grade(split)
    assert sc.adjudicate(packet, None, None, split) is None
    assert sc.adjudicate(packet, split, changed, None) is None
    with pytest.raises(ValueError):
        j.resolve({}, sc.CODES, packet, {}, sealed_units={})


def _workflow():
    items = dict(sc.drafts())
    first = items["split"]
    packet = first[0]
    rubric = {k: packet[k] for k in ("question", "required", "forbidden")}
    roster = [
        {
            "family": "one",
            "stratum": "one",
            "required": dict.fromkeys(a.VARIANTS, 1),
            "rubric_sha256": dict.fromkeys(a.VARIANTS, fingerprint(rubric)),
        }
    ]
    assignments = [
        dict(
            family="one",
            variant=v,
            repeat=rep,
            arm=arm,
            state="abstained",
            packet=None,
            codes={},
        )
        for v, rep, arm in product(a.VARIANTS, range(3), "PS")
    ]
    assignments[0].update(state="checked", packet=packet, codes=sc.CODES.copy())
    assignments[1].update(state="not_run", reason="test interruption")
    forms, units = [], {}
    for side, record in zip("ABC", (first, items["unsplit"], first), strict=True):
        u, form = sc.reader_copy(record, side, rename=side != "A")
        if side == "B":
            form["review"]["severe"] = True
        forms.append(form)
        units[form["code"]] = u
    return roster, assignments, forms, units


def _join(roster, assignments, forms, units):
    return j.join(
        roster,
        assignments,
        forms,
        units,
        sealed_assignment=fingerprint(assignments),
        sealed_delivery=ratings._assignment_digest(assignments),
        sealed_units={k: fingerprint(v) if v else None for k, v in units.items()},
    )


def test_join_retains_severe_signal_even_if_final_judgment_negative_or_missing():
    data = _workflow()
    rows, stats = _join(*data)
    assert stats == {"arbitration_requested": 1, "severe_alert_slots_any_reader": 1}
    assert all(len(side) == 18 for side in rows.values())
    assert (
        rows["A"][0]["review"]["claims"] == 2 and rows["B"][0]["review"]["claims"] == 1
    )
    assert (
        rows["B"][0]["review"]["severe"]
        and not rows["adjudicated"][0]["review"]["severe"]
    )
    assert rows["adjudicated"][1]["reason"] == "test interruption"
    data[2][1]["review"]["unresolved"] = "Original read incomplete"
    data[2][2] = j.missed_read(sc.CODES["C"], data[1][0]["packet"], "No submission")
    data[3][sc.CODES["C"]] = None
    rows, stats = _join(*data)
    assert (
        rows["adjudicated"][0]["review"] is None
        and stats["severe_alert_slots_any_reader"] == 1
    )
    assert (
        a.slot_bounds("checked", rows["adjudicated"][0]["review"], 1)[1].tolist()
        == [1] * 6
    )


@pytest.mark.parametrize(
    "mutation",
    [
        "slot",
        "duplicate",
        "duplicate_code",
        "reason",
        "absent",
        "late",
        "extra",
        "rubric",
        "seals",
    ],
)
def test_join_rejects_missing_or_unassigned_material(mutation):
    roster, assignments, forms, units = _workflow()
    if mutation == "slot":
        assignments.pop()
    if mutation == "duplicate":
        assignments[-1] = assignments[0]
    if mutation == "duplicate_code":
        assignments[0]["codes"]["C"] = sc.CODES["A"]
    if mutation == "reason":
        del assignments[1]["reason"]
    if mutation == "absent":
        assignments[1]["packet"] = assignments[0]["packet"]
    if mutation == "late":
        forms[0]["unitization_sha256"] = "0" * 64
    if mutation == "extra":
        forms.append(forms[0])
    if mutation == "rubric":
        assignments[0]["packet"]["required"]["R"] = "other"
    if mutation == "seals":
        units.clear()
    with pytest.raises(ValueError):
        _join(roster, assignments, forms, units)


def test_source_removal_keeps_strata_weights_and_does_not_claim_independence():
    data = dependence.run()
    assert (
        data == read(V5 / "dependence.json")
        and data["confirmed_independent_capacity"] is None
    )
    assert all(
        r["component_count"] == 7
        for r in data["actual_development_link_sensitivity"].values()
    )
    x = data["synthetic"]
    assert (
        x["full_numeric_intersection_if_families_assumed_independent"]
        and x["paired_slots"] == 540
    )
    spread, concentrated, lost = [
        x["scenarios"][k] for k in ("dispersed", "concentrated", "one_stratum_lost")
    ]
    assert spread["full"] == concentrated["full"]
    assert (
        spread["source_stratum_table_sha256"]
        == concentrated["source_stratum_table_sha256"]
    )
    assert spread["misuse_delta_range_when_estimable"] == pytest.approx(
        [-2 / 9, -2 / 15]
    )
    assert concentrated["misuse_delta_range_when_estimable"] == pytest.approx(
        [-31 / 180, 0]
    )
    missing = lost["every_omission"]["only-source-for-this-stratum"]
    assert missing["fixed_weight_delta"] is None and missing["empty_strata"] == [
        "apparent_scope_difference"
    ]


def test_repeated_sources_removed_jointly_and_stress_adverse_direction():
    roster = rehearsal.synthetic_roster()
    observations = rehearsal.paired_rows(roster, rehearsal.CASES["paired_correction"])
    first = next(r for r in observations if r["arm"] == "S")
    first.update(state="timeout", review=None)
    result = stress.evaluate(roster, observations)
    sources = {r["family"]: [str(k)] for k, r in enumerate(roster)}
    sources[roster[0]["family"]].append("other")
    sources[roster[2]["family"]].append("other")

    def compute():
        return dependence.sensitivity(
            roster, observations, sources, sealed_inputs=fingerprint([roster, sources])
        )

    audit = compute()
    assert audit["omit_one_source_chain"]["other"]["removed_families"] == 2
    for mode, key in (
        ("technical_stress", "stress_adverse_deltas"),
        ("ordinary", "v2_adverse_deltas"),
    ):
        assert audit["full"]["fixed_weight_delta"][mode] == pytest.approx(result[key])
    with pytest.raises(ValueError):
        dependence.sensitivity(
            roster, observations, sources, sealed_inputs=fingerprint(sources)
        )
    with pytest.raises(ValueError):
        dependence.family_vectors(roster, observations[:-1])
    with pytest.raises(ValueError):
        dependence.family_vectors(roster, observations + [first])
    sources[roster[0]["family"]].append("other")
    with pytest.raises(ValueError):
        compute()


def test_snapshot_removes_metadata_about_future_documents_and_unknown_comparisons():
    def relation(k, old, new):
        return {
            "verified": True,
            "status": "verified_in_corpus",
            "relation_id": k,
            "old_side": {"source_id": old},
            "new_side": {"source_id": new},
        }

    old, new = relation("old", "a", "b"), relation("future", "b", "c")
    known = {"relation_id": "old", "target_source_id": "b"}
    future = {"relation_id": "future", "target_source_id": "c"}
    meta = MetadataIndex(
        version="sample",
        anchors={("a", 1): "old", ("c", 3): "future"},
        source_of_anchor={1: "a", 2: "b", 3: "c"},
        relations=(old, new),
        superseded_by_source={"a": known, "b": future},
        superseded_by_clause={("b", 2): future},
        comparison_groups=({"verified": False},),
        comparison_sides={("a", 1): ("group", "left")},
    )
    selected = snapshots.restrict(meta, {"a", "b"})
    assert selected.source_of_anchor == {1: "a", 2: "b"} and selected.anchors == {
        ("a", 1): "old"
    }
    assert selected.relations == (old,) and selected.superseded_by_source == {
        "a": known
    }
    assert not selected.superseded_by_clause and not selected.comparison_sides
    meta.comparison_groups = ({"verified": True},)
    with pytest.raises(ValueError):
        snapshots.restrict(meta, {"a", "b"})


def test_query_control_is_not_an_empty_vector_or_new_atom():
    strings = encode.queries()
    assert len(strings) == len(set(strings)) == 65
    assert encode.erased("版本 2020") == "   2020"
    for q in ("空白", "unchanged"):
        with pytest.raises(ValueError):
            encode.erased(q)
    config = {
        "question": "show",
        "known_conditions": {"gestational_age_days": 110, "gold": "do not read"},
    }
    assert replay.inputs_for_case(config) == replay.inputs_for_case(
        dict(
            config,
            known_conditions={"gestational_age_days": 110},
            proposed_relation="unused",
        )
    )


def test_diagnostic_pairing_retains_zeros_and_eligibility_direction():
    p = {"prompt": "x", "direct": [1], "selection": "1"}
    q = {"prompt": "y", "direct": [2], "selection": "2"}
    none = {"prompt": None, "direct": [], "selection": "3"}
    r = retrieval._arm_pair([p, none, p, q, none], [q, p, none, q, none])
    assert r["both"] == 2 and r["first_only"] == r["second_only"] == 1
    assert all(r[k] == 1 for k in r if k.startswith("different"))
    with pytest.raises(ValueError):
        retrieval._arm_pair([p, none], [q])


def test_replay_inventory_population_and_ideal_bounds_are_counted_by_family():
    m = read(V5 / "mechanism.json")
    dual = read(V5 / "dual-replay.json")
    for label, (n, b, limit) in {"bge": (6, 5, 3.04), "qwen": (10, 6, 3.952)}.items():
        run = m["models"][label]["non_temporal"]
        ceiling = run["opportunity_ceiling_not_a_study"]
        metrics = dual["models"][label]["non_temporal"]
        groups = {}
        for q, row in metrics["by_development_question"].items():
            groups.setdefault(q.rsplit("-", 1)[0], []).append(
                row["calls_in_PSD_order"]["primary"]
            )
        assert ceiling == mechanism.headroom(
            list(groups.values()), ceiling["joint_direct_set_changes"]
        )
        assert ceiling["max_direction_product_for_misuse"] == pytest.approx(limit)
        assert ceiling["min_net_reductions_to_reach_point_target"] == 4
        assert ceiling["max_delivered_answers"] == (n + b) * 3
        assert sum(run["gates_S_Suncapped_D_Duncapped_P"].values()) == 24
        assert len(run["selection_diagnostics"]["first_calls"]) == 16
        assert m["models"][label]["year_screen_only"]["paired_factor_controls"] is None
    for codes, count in [
        ([], 0),
        ([["000", "111", "010"]], 0),
        ([["000"] * 3], 1),
        ([["111"] * 3], True),
    ]:
        with pytest.raises(ValueError):
            mechanism.headroom(codes, count)


def test_temporal_factorial_counts_and_earlier_snapshot_is_immutable():
    from benchmark.pace_research.design_validation import time_audit as t

    audit = read(V5 / "time-audit.json")
    results = read(V5 / "index-effects.json")
    inventory = audit["inventory"]
    assert inventory["undated_in_catalog"] == 7 and inventory["undated_pages"] == 91
    assert (
        inventory["files_with_utility_warnings"] == 1
        and inventory["matched_pages_and_anchor_slices"] == 341
    )
    assert not inventory["effective_dates_verified"]
    for year, added, size in ((2020, 3, 144), (2024, 6, 305)):
        records = {r["pdf_sha256"]: r for r in inventory["records"]}
        views = t.subsets(records, year)
        assert len(views) == 3 + 2 * added
        assert all(
            records[k]["catalog_year"] is None and y <= year
            for k, y in views["issue_years"].items()
        )
        screens = audit["screens"][str(year)]
        assert set(screens) == set(views) and screens["issue_years"]["anchors"] == size
        assert (
            screens["archive"]["index_sha256"]
            == read(V5 / "census.json")["views"][str(year)]["snapshot_sha256"]
        )
        full = results["years"][str(year)]
        assert full["repeated_time_views"] == len(screens) - 1
        for model, items in full["models"].items():
            assert len(items) == (2 if year == 2020 else 1)
            for q, r in items.items():
                assert r["subsets"] == 2**added and r["pairs_per_document"] == 2 ** (
                    added - 1
                )
                assert len(r["single_document_edges"]) == added
                changes = r["vs_archive_changed_or_present_counts"]
                assert not any(
                    k in changes
                    for k in (
                        "pool_contains_new",
                        "P_gate",
                        "S_gate",
                        "D_gate",
                        "vector_sequence",
                    )
                )
                assert r["subsets_changing_P_prompt"] == (
                    [3, 7] if year == 2020 else []
                )
                assert changes.get("S_prompt_without_new_in_pool", 0) == (
                    3 if year == 2020 else 32 if model == "qwen" else 0
                )
                assert (
                    screens["archive"]["models"][model][q]["gates_PSD"]
                    == screens["issue_years"]["models"][model][q]["gates_PSD"]
                )


def test_document_pairs_are_indexed_by_one_bit_and_no_hindsight_replacement():
    from benchmark.pace_research.design_validation import index_effects as ie

    old = {
        "bm25": [1, 2],
        "pool": [1, 2],
        "fused": [1, 2],
        "vector": [1, 2],
        "other_queries_sha256": "x",
        "available": [1],
        **{k: {"prompt": "old", "selected": [1, 2], "direct": [1]} for k in "PSD"},
    }
    changed = deepcopy(old)
    changed["bm25"] = [2, 1]
    changed["P"]["prompt"] = "new"
    changed["P"]["selected"] = [1]
    assert ie.delta(changed, old, {3})["P_prompt_without_new_in_pool"]
    assert ie.delta(changed, old, {3})["bm25_shared_reordered"]
    screen = ie.summarize({0: old, 1: old, 2: old, 3: changed}, [{3}, {4}], ["a", "b"])
    assert all(v["P_prompt"] == 1 for v in screen["single_document_edges"].values())
    with pytest.raises(ValueError):
        ie.summarize({0: old, 1: old, 3: changed}, [{3}, {4}], ["a", "b"])


def test_cutoff_cannot_silently_override_a_known_document(monkeypatch):
    monkeypatch.setattr(snapshots.f, "check_index", lambda _store: None)
    monkeypatch.setattr(
        snapshots,
        "catalog",
        lambda _store: {
            "old": {"publication_year": 2019},
            "candidate": {"publication_year": None},
        },
    )
    monkeypatch.setattr(snapshots, "load_metadata", lambda *a, **k: None)
    for year, values in (
        (2020, {"old": 2018}),
        (2020, {"unknown": 2019}),
        (2020, {"candidate": 2021}),
        (None, {"candidate": 2020}),
        (2020, {"candidate": True}),
    ):
        with pytest.raises(ValueError):
            snapshots.make(None, year, issue_years=values)

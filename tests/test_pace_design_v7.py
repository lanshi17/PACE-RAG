"""Only artificial families and the public freeze. No annotation store is needed."""

from copy import deepcopy
from dataclasses import replace
from itertools import product

import pytest

from benchmark.pace_research.design_review import rehearsal, stress
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_v6 import handoff, planning as v6, simulation
from benchmark.pace_research.design_v7 import controls, planning as p, verify


def population(roster, rows, *, alerts=()):
    gathered = {f["family"]: [] for f in roster}
    for row in rows:
        gathered[row["family"]].append(row)
    result = {h: [] for h in stress.quotas()}
    for f in sorted(roster, key=lambda r: r["family"]):
        fid = f["family"]
        result[f["stratum"]].append(p.profile(f, gathered[fid], any_reader_alerts=int(fid in alerts)))
    return result


@pytest.mark.parametrize(
    "case,tier",
    [
        ("selective_abstention", p.TRADE),
        ("paired_correction", p.FULL),
        ("partial", p.PART),
        ("unreviewed_at_improvement", p.FAIL),
        ("technical_at_improvement", p.FAIL),
        ("identical", p.FAIL),
        ("reverse", p.FAIL),
        ("severe", p.PAUSE),
        ("missed_run", p.PAUSE),
        ("minority_alert", p.PAUSE),
        ("shared_outage", p.PAUSE),
        ("S_failure", p.FAIL),
    ],
)
def test_planning_reproduces_complete_slot_analysis(case, tier):
    roster = rehearsal.synthetic_roster()
    counts = rehearsal.CASES.get(case, rehearsal.CASES["paired_correction"])
    if case == "partial":
        counts = rehearsal.CASES["selective_abstention"]
    if case == "S_failure":
        counts = {"MC": 12, "FC": 24, "CC": 24}
    rows = rehearsal.paired_rows(roster, counts)
    if case == "partial":
        next(r for r in rows if r["arm"] == "P").update(state="checked", review=rehearsal.CORRECT)
    if case == "severe":
        rows[0]["review"] = dict(rows[0]["review"], severe=True)
    if case == "missed_run":
        rows[0].update(state="not_run", reason="missing run", review=None)
    alerts = [roster[0]["family"]] if case == "minority_alert" else []
    hold = case == "shared_outage"
    expected = handoff.evaluate(
        roster, rows, scale=1, any_reader_alerts=len(alerts), integrity_deviations=["outage"] if hold else []
    )
    frame = population(roster, rows[::-1], alerts=alerts)
    actual = p.simulate([(frame, hold)], capacity=stress.quotas(), scale=1, worlds=1, seed=84)
    assert actual["joint_numerical"] == int(expected["joint_numerical_rule"])
    assert expected["interpretation_limit"] == tier
    assert actual["interpretations"][tier] == 1
    assert actual["joint_wins"] == int(tier in (p.FULL, p.PART))
    assert (
        sum(item.minimum_net for g in frame.values() for item in g)
        == expected["minimum_qualified_replacement"]
    )


def test_slot_checks_and_worst_permutation_survive_reduction():
    family = rehearsal.synthetic_roster()[0]
    rows = rehearsal.paired_rows([family], {"CC": 1})
    for row in rows:
        code = ("MCW" if row["arm"] == "S" else "CWC")[row["repeat"]]
        row["state"], row["review"] = rehearsal.STATES[code]
    entry = p.profile(family, rows, any_reader_alerts=0)
    assert entry.minimum_net == 0 and entry.both_delta_count == -3
    with pytest.raises(ValueError, match="incomplete"):
        p.profile(family, rows[:-1], any_reader_alerts=0)
    with pytest.raises(ValueError, match="duplicate"):
        p.profile(family, rows + rows[:1], any_reader_alerts=0)
    with pytest.raises(ValueError, match="invalid alert"):
        p.profile(family, rows, any_reader_alerts=False)
    with pytest.raises(ValueError, match="counts disagree"):
        replace(entry, minimum_net=4)
    with pytest.raises(ValueError, match="counts disagree"):
        replace(entry, minimum_net=1, both_delta_count=0)
    with pytest.raises(ValueError, match="invalid whole-family"):
        replace(entry, s_failures=-1)


def test_all_three_repeat_patterns_against_independent_counting_bound():
    # Vary one question. The remaining six pairs are fully correct on both arms.
    family = rehearsal.synthetic_roster()[0]
    rows = rehearsal.paired_rows([family], {"CC": 1})
    states = dict(rehearsal.STATES, G=("checked", dict(rehearsal.CORRECT, grounded=1, supported=1)))
    sequences = list(product("CMUFWG", repeat=3))
    fragile = partial = 0
    for ps, ss in product(sequences, repeat=2):
        for row in rows[:6]:
            code = (ps if row["arm"] == "P" else ss)[row["repeat"]]
            row["state"], row["review"] = states[code]
        observed = p.profile(family, rows, any_reader_alerts=0)
        # Start with a debit for every possible P error. Each S misuse can pair
        # with a neutral P first. Every excess S misuse must cancel a debit
        # or earn one credit, independent of which remaining P it meets.
        debits = sum(x in "MFU" for x in ps)
        neutral = sum(x in "WG" for x in ps)
        removed = ss.count("M") - debits
        worst = max(0, ss.count("M") - neutral) - debits
        scheduled = -debits + sum(y == "M" and x not in "WG" for x, y in zip(ps, ss, strict=True))
        both = sum(
            int(x in "MU") - int(y == "M")
            for x, y in zip(ps, ss, strict=True)
            if x not in "WF" and y not in "WF"
        )
        assert observed.minimum_net == worst <= min(removed, -both)
        assert observed.both_delta_count == both
        assert observed.s_failures == ss.count("F")
        assert round(-observed.ordinary[0] * 9) == removed
        fragile += int(scheduled > 0 >= worst)
        partial += int(0 < worst < removed)
    assert (len(sequences) ** 2, fragile, partial) == (46656, 900, 144)


def test_same_without_replacement_draws_and_intervals_across_batch_boundary():
    roster = rehearsal.synthetic_roster()
    correct = population(roster, rehearsal.paired_rows(roster, rehearsal.CASES["paired_correction"]))
    failures = population(roster, rehearsal.paired_rows(roster, {"FC": 3, "MW": 6, "WC": 33, "CC": 18}))
    frame = {h: correct[h] + failures[h] for h in correct}
    legacy = {h: [[*f.ordinary, f.s_failures / 9] for f in group] for h, group in frame.items()}
    kwargs = dict(capacity=stress.quotas(2), scale=1, worlds=17, seed=20261222)
    result = p.simulate([(frame, False)] * 17, **kwargs)
    old = simulation.simulate([(legacy, False)] * 17, **kwargs)
    for key in ("joint_numerical", "endpoint_failures", "width_quantiles_10_50_90"):
        assert result[key] == old[key]
    assert sum(result["interpretations"].values()) == 17
    assert result["joint_wins"] <= old["joint_wins"]
    with pytest.raises(ValueError, match="full frame"):
        p.simulate([(correct, False)] * 17, **kwargs)
    with pytest.raises(ValueError, match="missing simulation"):
        p.simulate([(frame, False)] * 16, **kwargs)
    with pytest.raises(ValueError, match="unplanned world"):
        p.simulate([(frame, False)] * 18, **kwargs)


def test_planning_requires_all_alternatives_and_excludes_tradeoffs():
    cap = stress.quotas(2)
    limits = dict(
        generation_calls=4320, initial_answer_reads=4320, answer_arbitrations=2160, other_family_cap=120
    )
    laws = ["first", "second"]
    cells, worlds = v6.grid(cap, limits, laws)
    records = []
    for size, law in cells:
        # Fabricated counts test the planning rule only. Every numerical screen is positive.
        tier = p.TRADE if size == 60 and law == "second" else p.PART
        records.append(
            dict(
                rule=p.RULE,
                capacity_sha256=fingerprint(cap),
                families=size,
                alternative=law,
                worlds=worlds,
                interpretations={k: int(k == tier) * worlds for k in p.TIERS},
                joint_numerical=worlds,
                joint_wins=worlds if tier == p.PART else 0,
            )
        )
    out = p.propose(cap, limits, laws, records)
    assert out["proposed_N_only"] == 120
    assert not out["hidden_execution_allowed"]
    with pytest.raises(ValueError, match="omitted"):
        p.propose(cap, limits, laws, records[:-1])
    with pytest.raises(ValueError, match="missing v7"):
        p.propose(cap, limits, laws, [dict(row, rule="v6") for row in records])
    with pytest.raises(ValueError, match="changed frame"):
        p.propose(stress.quotas(3), limits, laws, records)
    records[1]["joint_wins"] = worlds
    with pytest.raises(ValueError, match="inconsistent simulation"):
        p.propose(cap, limits, laws, records)


def test_public_freeze_and_constructed_counterexample():
    record = verify.read(verify.FREEZE)
    result = verify.verify(record)
    assert result["design_frozen"] and not result["private_recheck"]
    assert result["confirmed_N"] is None and not any(record["closed_gates"].values())
    patterns = verify.read(verify.MATERIALS / "controls.json")["patterns"]
    assert [patterns[k]["sampled_worlds"]["joint_wins"] for k in ("withheld", "replaced")] == [
        0,
        controls.WORLDS,
    ]
    assert verify.published_counts()["new_submissions_since_seals"] == 0
    for field in ("H2_supported", "hidden_execution_allowed", "clinical_signoff"):
        changed = deepcopy(record)
        changed["closed_gates"][field] = 0
        with pytest.raises(ValueError, match="drift"):
            verify.verify(changed)
    changed = deepcopy(record)
    changed["sha256"].pop("eval/src/benchmark/pace_research/design_v7/planning.py")
    with pytest.raises(ValueError, match="drift"):
        verify.verify(changed)

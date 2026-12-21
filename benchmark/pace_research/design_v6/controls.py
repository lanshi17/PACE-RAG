"""Nonmedical fixed records for challenging interpretation and provenance rules."""

from __future__ import annotations

from collections import Counter
from copy import deepcopy

from benchmark.pace_research.design_review import analysis as a, ratings, rehearsal, stress
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_v6 import handoff, schedule
from benchmark.pace_research.design_validation import judgments, scoring_controls


def synthetic_batch():
    """Same synthetic roster in all stages. No model, reviewer, or actual clinical task."""
    roster = rehearsal.synthetic_roster()
    fixtures = dict(scoring_controls.drafts())
    rubric = fingerprint({k: fixtures["single"][0][k] for k in ("question", "required", "forbidden")})
    for row in roster:
        row["required"] = dict.fromkeys(a.VARIANTS, 1)
        row["rubric_sha256"] = dict.fromkeys(a.VARIANTS, rubric)
    ordered = schedule.allocate(roster, seed=schedule.SEED)
    runtime = fingerprint("nonmedical control")
    plan = {}
    for item in roster:
        for v in a.VARIANTS:
            f = item["family"]
            plan[f, v] = {
                "family": f,
                "variant": v,
                "pool_sha256": fingerprint([f, v]),
                **{
                    arm: {
                        "selection_sha256": fingerprint([f, v, arm, "package"]),
                        "first_prompt_sha256": fingerprint([f, v, arm, "message"]),
                    }
                    for arm in "PS"
                },
            }
    paired = rehearsal.paired_rows(roster, rehearsal.CASES["paired_correction"])
    states = {tuple(r[k] for k in ratings.SLOT): r for r in paired}
    assignments, forms, units, logs = [], [], {}, []
    ordinary = 0
    for pair in ordered:
        for arm in pair["arms"]:
            entry = {k: pair[k] for k in ("family", "variant", "repeat")}
            f, v = entry["family"], entry["variant"]
            slot = states[f, v, entry["repeat"], arm]
            inputs = plan[f, v]
            entry.update(arm=arm, state=slot["state"])
            log = dict(
                entry,
                wave=pair["wave"],
                runtime_sha256=runtime,
                delivered_sha256=None,
                pool_sha256=inputs["pool_sha256"],
                **inputs[arm],
            )
            if entry["state"] == "checked":
                kind = "same_quote_current" if slot["review"]["misuse"] else "single"
                packet, segmentation, form = fixtures[kind]
                log["delivered_sha256"] = fingerprint(
                    {k: packet[k] for k in ("question", "answer", "sources")}
                )
                codes = {reader: f"test-{len(assignments)}-{reader}" for reader in "ABC"}
                entry.update(packet=packet, codes=codes)
                # First delivery: one alert rejected by the third read. Second: a
                # missing initial read, resolved by two agreeing independent forms.
                for reader in "ABC" if ordinary < 2 else "AB":
                    code = codes[reader]
                    if ordinary == 1 and reader == "A":
                        record = judgments.missed_read(code, packet, "fixture missed read")
                        units[code] = None
                    else:
                        record = deepcopy(form)
                        record["code"] = record["review"]["code"] = code
                        record["packet_sha256"] = record["review"]["packet_sha256"] = fingerprint(
                            [code, packet]
                        )
                        units[code] = segmentation
                        if ordinary == 0 and reader == "B":
                            record["review"]["severe"] = True
                    forms.append(record)
                ordinary += 1
            assignments.append(entry)
            logs.append(log)
    return roster, ordered, list(plan.values()), runtime, logs, assignments, forms, units


def full_join():
    roster, ordered, plan, runtime, logs, assignments, forms, units = synthetic_batch()
    delivery = handoff.audit(
        roster,
        ordered,
        plan,
        runtime,
        logs,
        frozen_inputs=fingerprint([roster, ordered, plan, runtime]),
        sealed_execution=fingerprint(logs),
    )
    result, alerts = judgments.join(
        roster,
        assignments,
        forms,
        units,
        sealed_assignment=fingerprint(assignments),
        sealed_delivery=delivery,
        sealed_units={k: fingerprint(v) if v is not None else None for k, v in units.items()},
    )
    final = result["adjudicated"]
    primary = handoff.evaluate(
        roster,
        final,
        scale=1,
        any_reader_alerts=alerts["severe_alert_slots_any_reader"],
        integrity_deviations=[],
    )
    by_gate = handoff.decompose(roster, plan, final, sealed_plan=fingerprint(plan))
    require(
        primary["joint_numerical_rule"]
        and primary["interpretation_limit"] == "pause_preserve_ITT"
        and alerts["severe_alert_slots_any_reader"] == 1
        and alerts["arbitration_requested"] == 2
        and abs(by_gate["adverse_misuse"] - primary["adverse_delta"]["misuse"]) < a.EPS
        and all(not r["review"] or not r["review"]["severe"] for r in final)
        and all(
            abs(x - y) < a.EPS
            for x, y in zip(
                by_gate["actual_delivered_misuse_bounds"], primary["actual_misuse_delta_bounds"], strict=True
            )
        ),
        "alert vanished or gate decomposition lost slots",
    )
    return {
        "family_count": len(roster),
        "execution_rows": len(logs),
        "state_counts": dict(Counter(r["state"] for r in logs)),
        "review_records_including_missed": len(forms),
        "review_alerts": alerts,
        "unresolved_checked_by_read": {
            k: sum(r["state"] == "checked" and r["review"] is None for r in values)
            for k, values in result.items()
        },
        "severe_after_arbitration": 0,
        "result": primary,
    }


def run():
    cases = stress.rehearse()["results"]
    decisions = {
        name: {
            "joint_numerical_rule": row["proposed_numeric_intersection"],
            "adverse_net_reduction": row["adverse_net_misuses_removed"],
            "minimum_qualified_replacement": row["net_qualified_repair_counts"]["minimum_net"],
            "interpretation_limit": handoff.interpretation(row, any_reader_alerts=0, integrity_deviations=[]),
        }
        for name, row in cases.items()
    }
    decisions["runtime_change_despite_positive_pattern"] = {
        **decisions["paired_replacement"],
        "interpretation_limit": handoff.interpretation(
            cases["paired_replacement"], any_reader_alerts=0, integrity_deviations=["runtime_drift"]
        ),
    }
    require(
        cases["selective_abstention"]["v2_adverse_deltas"] == cases["paired_replacement"]["v2_adverse_deltas"]
        and decisions["selective_abstention"]["interpretation_limit"] == "delivery_tradeoff_only"
        and decisions["paired_replacement"]["interpretation_limit"].endswith("robust_replacement_pattern"),
        "matched marginal counterexample failed",
    )
    return {
        "scope": "nonmedical_stipulated_controls_only_no_human_assessments",
        "interpretation_controls": decisions,
        "end_to_end_alert_control": full_join(),
        "hidden_execution_allowed": False,
        "H2_supported": False,
    }

"""Development controls for source concentration under a fixed original stratum mix.

A source deletion drops whole exposed families, never individual answers. These
are descriptive sensitivity analyses, not new confirmation tests or estimates
of the number of independent families.
"""

from __future__ import annotations

from collections import Counter, defaultdict
from itertools import product
import json
from math import fsum

from benchmark.pace_research.design_followup.readers import linked_sets
from benchmark.pace_research.design_review import analysis, rehearsal, stress
from benchmark.pace_research.design_review.audit import R2, read, require
from benchmark.pace_research.design_review.sampling import fingerprint


def development_links():
    evidence = {r["evidence_id"]: r for r in read(R2 / "evidence_candidates.json")["records"]}
    families = {
        f["scenario_family_id"]: [evidence[k] for k in f["candidate_evidence_ids"]]
        for f in read(R2 / "dev_families.json")["records"] if f["variants"]
    }
    definition = {
        "excerpt_proxy_for_clause": lambda e: e["evidence_id"],
        "anchor": lambda e: str(e["evidence_store_anchor_id"]),
        "PDF": lambda e: e["pdf_sha256"],
        "version_chain_or_PDF": lambda e: (
            "chain:" + e["version_chain_id"] if e["version_chain_id"] else "PDF:" + e["pdf_sha256"]
        ),
    }
    result = {}
    for name, key in definition.items():
        sets = {fid: {key(e) for e in entries} for fid, entries in families.items()}
        components = linked_sets(sets)
        keys = set().union(*sets.values())
        sizes = [sum(k in references for references in sets.values()) for k in sorted(keys)]
        result[name] = {
            "distinct_keys": len(keys),
            "families": len(families),
            "largest_single_key_family_count": max(sizes),
            "components_if_any_overlap_links_families": components,
            "component_count": len(components),
        }
    return result


def family_vectors(roster, observations):
    """Reconstruct ordinary and technical-stress adverse contrasts on every scheduled pair."""
    families = analysis.roster_index(roster)
    keyed = {(r["family"], r["variant"], r["repeat"], r["arm"]): r for r in observations}
    schedule = set(product(families, analysis.VARIANTS, range(analysis.REPEATS), "PS"))
    require(
        keyed.keys() == schedule and len(keyed) == len(observations)
        and all(type(row["repeat"]) is int for row in observations),
        "missing, duplicate, or unscheduled observation",
    )
    results = {}
    for fid, family in families.items():
        pairs = []
        failures = 0
        for variant, rep in product(analysis.VARIANTS, range(analysis.REPEATS)):
            p, s = [keyed[(fid, variant, rep, a)] for a in "PS"]
            require(
                all(r["state"] != "not_run" or (isinstance(r.get("reason"), str) and r["reason"].strip())
                    for r in (p, s)), "missing failure reason",
            )
            pb, sb = [
                analysis.slot_bounds(r["state"], r["review"], family["required"][variant])
                for r in (p, s)
            ]
            pairs.append([float(pb[1, 0] - sb[0, 0]), *(pb[0, 1:] - sb[1, 1:]).tolist()])
            failures += s["state"] in analysis.FAILURES
        ordinary = [fsum(values) / len(pairs) for values in zip(*pairs, strict=True)]
        results[fid] = {
            "ordinary": ordinary,
            "technical_stress": [ordinary[0], *(v - failures / len(pairs) for v in ordinary[1:])],
        }
    return results


def _mix(strata, weights, vectors, omitted):
    retained = {k: sorted(set(families) - omitted) for k, families in strata.items()}
    missing = sorted(k for k, members in retained.items() if not members)
    estimate = None
    if not missing:
        estimate = {
            mode: {
                metric: fsum(
                    weights[k] * fsum(vectors[f][mode][j] for f in members) / len(members)
                    for k, members in retained.items()
                )
                for j, metric in enumerate(analysis.METRICS)
            }
            for mode in ("ordinary", "technical_stress")
        }
    return {
        "removed_families": len(omitted), "retained_families": sum(map(len, retained.values())),
        "empty_strata": missing,
        "singleton_strata": sorted(k for k, members in retained.items() if len(members) == 1),
        "fixed_weight_delta": estimate,
    }


def sensitivity(roster, observations, source_links, *, sealed_inputs):
    """Links must be frozen separately from the outcomes and cover the complete roster."""
    require(fingerprint([roster, source_links]) == sealed_inputs, "pre-outcome source map drift")
    vectors = family_vectors(roster, observations)
    require(source_links.keys() == vectors.keys(), "incomplete pre-assigned source map")
    strata = defaultdict(set)
    groups = defaultdict(set)
    for family in roster:
        fid = family["family"]
        strata[family["stratum"]].add(fid)
        ids = source_links[fid]
        require(isinstance(ids, list) and ids and all(
            isinstance(s, str) and s.strip() == s and s for s in ids
        ) and len(set(ids)) == len(ids), "missing, invalid or duplicate source link")
        for key in ids:
            groups[key].add(fid)
    weights = {k: len(members) / len(vectors) for k, members in strata.items()}
    return {
        "scope": "fixed_original_mix_descriptive_only",
        "original_weights": weights,
        "components_if_all_shared_links_induce_dependence": len(
            linked_sets({k: set(v) for k, v in source_links.items()})
        ),
        "full": _mix(strata, weights, vectors, set()),
        "omit_one_source_chain": {
            k: _mix(strata, weights, vectors, groups[k]) for k in sorted(groups)
        },
    }


def _profiles(roster):
    ids = [r["family"] for r in roster]
    # The first nine families (one in each of nine distinct strata) share a
    # source. Disperse them by exchanging the two first families within those
    # same strata. Every source-by-stratum count stays exactly constant.
    concentrated = {
        f: ["source-00" if j < 9 else f"source-{1 + (j - 9) % 23:02}"]
        for j, f in enumerate(ids)
    }
    spread = dict(concentrated)
    for i in range(9):
        require(roster[i]["stratum"] == roster[i + 16]["stratum"], "rehearsal order changed")
        x, y = ids[i], ids[i + 16]
        spread[x], spread[y] = spread[y], spread[x]
    missing = dict(concentrated)
    for row in roster:
        if row["stratum"] == "apparent_scope_difference":
            missing[row["family"]] = ["only-source-for-this-stratum"]
    return {"dispersed": spread, "concentrated": concentrated, "one_stratum_lost": missing}


def run():
    roster = rehearsal.synthetic_roster()
    profiles = _profiles(roster)
    signatures = {}
    for name, keys in profiles.items():
        counts = Counter(
            (r["stratum"], s) for r in roster for s in keys[r["family"]]
        )
        signatures[name] = fingerprint(sorted((k, s, n) for (k, s), n in counts.items()))
    require(signatures["dispersed"] == signatures["concentrated"], "source by stratum balance failed")
    observations = rehearsal.paired_rows(roster, rehearsal.CASES["paired_correction"])
    numerical = stress.evaluate(roster, observations)
    report = {}
    for name, links in profiles.items():
        data = sensitivity(roster, observations, links, sealed_inputs=fingerprint([roster, links]))
        for kind, ref in (("ordinary", "v2_adverse_deltas"), ("technical_stress", "stress_adverse_deltas")):
            require(all(
                abs(data["full"]["fixed_weight_delta"][kind][m] - numerical[ref][m]) < 1e-12
                for m in analysis.METRICS
            ), "full denominator or stress contrast drift")
        omissions = data["omit_one_source_chain"]
        estimates = [r["fixed_weight_delta"]["ordinary"]["misuse"] for r in omissions.values()
                     if r["fixed_weight_delta"] is not None]
        report[name] = {
            "source_stratum_table_sha256": signatures[name],
            "source_chains": len(omissions),
            "components_if_any_overlap": data["components_if_all_shared_links_induce_dependence"],
            "estimable_omissions": len(estimates),
            "nonestimable_omissions": len(omissions) - len(estimates),
            "full": data["full"],
            "misuse_delta_range_when_estimable": [min(estimates), max(estimates)],
            "every_omission": omissions,
        }
    require(report["concentrated"]["misuse_delta_range_when_estimable"][1] == 0
            and report["dispersed"]["misuse_delta_range_when_estimable"][1] < -0.05
            and report["one_stratum_lost"]["nonestimable_omissions"] >= 1,
            "expected concentration counterexample missing")
    return {
        "scope": "R2_exposed_source_links_and_nonclinical_synthetic_controls_only",
        "actual_development_link_sensitivity": development_links(),
        "synthetic": {
            "family_count": len(roster), "paired_slots": len(observations) // 2,
            "all_outcomes_sha256": fingerprint(observations),
            "S_then_P_family_counts": rehearsal.CASES["paired_correction"],
            "full_numeric_intersection_if_families_assumed_independent": numerical["proposed_numeric_intersection"],
            "scenarios": report,
        },
        "confirmed_independent_capacity": None, "clinical_evidence_generated": False,
    }


if __name__ == "__main__":
    print(json.dumps(run(), sort_keys=True, indent=2))

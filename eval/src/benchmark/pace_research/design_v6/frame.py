"""Pre-draw diagnostics for a fixed corpus and a source-disjoint sensitivity design."""

from __future__ import annotations

from collections import Counter
from itertools import combinations
from math import comb, expm1, fsum, log, log1p

from benchmark.pace_research.design_review import analysis, sampling
from benchmark.pace_research.design_review.audit import R2, REPO, digest, read, require
from benchmark.pace_research.design_review.stress import quotas
from benchmark.pace_research.design_validation import dependence, encode, verify_v5


def inventory():
    evidence = read(R2 / "evidence_candidates.json")
    path = REPO / evidence["manifest_path"]
    require(digest(path) == evidence["manifest_sha256"], "corpus inventory drift")
    documents = read(path)["documents"]
    pdfs = {row["pdf_sha256"] for row in documents if row["status"] == "ok"}
    require(
        pdfs
        == {r["pdf_sha256"] for r in read(verify_v5.MATERIALS / "time-audit.json")["inventory"]["records"]},
        "different corpus from the one audited in v5",
    )
    slots = read(R2 / "hidden_allocation.json")["slots"]
    quota = quotas()
    n = sum(quota.values())
    supported = n - quota["missing_source_behavior"]
    bilateral = supported + quota[sampling.CONFLICT]
    used = {e["pdf_sha256"] for e in evidence["records"]}
    require(used <= pdfs, "development locators outside audited corpus")
    authored = read(verify_v5.DRAFT)["sampling"]["authored_hidden_questions"]
    require(authored == 0, "initial archived hidden question count changed")
    return {
        "manifest_sha256": digest(path),
        "catalog_statuses": dict(Counter(d["status"] for d in documents)),
        "distinct_available_PDFs": len(pdfs),
        "PDFs_in_R2_development_locators": len(used),
        "development_source_components": dependence.development_links()["PDF"]["component_count"],
        "base_families": len(slots),
        "strata": len(quota),
        "under_v5_one_component_one_family": {
            "minimum_distinct_files_if_only_missing_source_is_exempt": supported,
            "deficit_despite_exemption": max(0, supported - len(pdfs)),
            "minimum_if_true_conflict_requires_two_distinct_files": bilateral,
            "deficit_with_bilateral_file_pairs": max(0, bilateral - len(pdfs)),
            "feasible_under_even_the_first_assumption": len(pdfs) >= supported,
        },
        "conditional_frame_capacity": None,
        "authored_hidden_families": authored // len(analysis.VARIANTS),
    }


def scenario_frame(rows):
    """Add curated rule/derivation links before dropping any ineligible bridges.

    A file name is not a derivation key. Human adjudication supplies the latter
    even for rejected bridge items. Machine checks cannot infer semantic novelty.
    """
    result = []
    for row in rows:
        require(sampling._ids(row["decision_keys"]), "missing decision-lineage codes")
        require(sampling._ids(row["links"]), "missing lineage links")
        require(not any(k.startswith("decision:") for k in row["links"]), "use explicit decision keys")
        if row["eligible"] and row["stratum"] == sampling.CONFLICT:
            require(
                sampling._ids(row.get("conflict_sides"))
                and len(row["conflict_sides"]) == 2
                and set(row["conflict_sides"]) <= set(row["sources"]),
                "both conflict sources must belong to the actual evidence record",
            )
        result.append({**row, "links": [*row["links"], *("decision:" + k for k in row["decision_keys"])]})
    return result


def screen(rows, additional_exposures):
    """Always include the public exposure set, even with no additional records."""
    keys, exposure = encode.exposure_keys()
    require(
        exposure == read(verify_v5.MATERIALS / "dual-replay.json")["exposure"]
        and sampling._ids(additional_exposures, empty=True),
        "missing or changed development exclusions",
    )
    keys.update(additional_exposures)
    frame = scenario_frame(rows)
    groups, removed = sampling.screen(frame, keys)
    return sampling.frame_digest(frame, keys), groups, removed


def capacity(rows, additional_exposures, *, scale=1):
    """Summaries only. One stratum per connected group is required before any draw."""
    seal, groups, removed = screen(rows, additional_exposures)
    target = quotas(scale)
    counts = {h: len(groups[h]) for h in target}
    return {
        "frame_sha256": seal,
        "components_per_stratum": counts,
        "removals": removed,
        "max_scale_from_capacity_only": min(counts[h] // n for h, n in quotas().items()),
        "deficits": {h: n - counts[h] for h, n in target.items() if counts[h] < n},
        "semantic_isolation_verified": False,
        "hidden_execution_allowed": False,
    }


def competition(components, target):
    """Exact bottleneck for a source-disjoint design, never a probability sample.

    Expand each stratum into demand slots. Every subset of slots has its largest
    deficiency when all slots of represented strata are included. Thus examining
    subsets of strata suffices for the bipartite matching criterion.
    """
    require(
        0 < len(target) <= 16
        and all(type(v) is int and v > 0 for v in target.values())
        and all(c and set(c) <= target.keys() for c in components),
        "unexpected assignment problem",
    )
    masks = {h: sum(1 << i for i, group in enumerate(components) if h in group) for h in target}
    best = {"shortfall": 0, "strata": [], "available": None, "needed": None}
    for k in range(1, len(target) + 1):
        for subset in combinations(sorted(target), k):
            mask = needed = 0
            for h in subset:
                mask |= masks[h]
                needed += target[h]
            gap = needed - mask.bit_count()
            if gap > best["shortfall"]:
                best = {
                    "shortfall": gap,
                    "strata": list(subset),
                    "available": mask.bit_count(),
                    "needed": needed,
                }
    return best


def direction_limits(lower, upper):
    """Marginal, conservative limits for the fixed-mix mean in the benefit direction.

    The input contains the worst and best permissible benefit for each whole
    family. Final decision thresholds stay exactly as in v5.
    """
    require(
        lower
        and len(lower) == len(upper)
        and all(-1 <= a <= b <= 1 for a, b in zip(lower, upper, strict=True)),
        "need ordered, bounded benefit contrasts",
    )

    def limit(values):
        total = fsum(log1p(analysis.STAKE * x) for x in values)
        return max(-1.0, expm1((total + log(analysis.TAIL)) / len(lower)) / analysis.STAKE)

    return [limit(lower), -limit([-v for v in upper])]


def finite_null():
    """Exact 16-stratum finite null. Every favorable or adverse family repeats its outcome nine times."""
    distribution = Counter({(0, 0): 1})
    denominator = 1
    for n in quotas().values():
        # 40*n eligible scenario groups: n positive, n negative, 38*n tied.
        cells = {
            (i, j): comb(n, i) * comb(n, j) * comb(38 * n, n - i - j)
            for i in range(n + 1)
            for j in range(n + 1 - i)
        }
        size = comb(n * 40, n)
        require(sum(cells.values()) == size, "incomplete finite support")
        denominator *= size
        out = Counter()
        for (x, y), multiplicity in distribution.items():
            for (i, j), ways in cells.items():
                out[x + i, y + j] += multiplicity * ways
        distribution = out
    require(sum(distribution.values()) == denominator, "incomplete stratum product")

    def tail(copies):
        # Exact integer inequality (19/10)^x (1/10)^y >= 40.
        return (
            sum(
                mass
                for (x, y), mass in distribution.items()
                if 19 ** (copies * x) >= 40 * 10 ** (copies * (x + y))
            )
            / denominator
        )

    return {
        "scope": "exact_finite_null_direction_only_not_joint_power",
        "strata": len(quotas()),
        "sample_families": sum(quotas().values()),
        "population_per_stratum_as_multiple_of_quota": 40,
        "unit_fractions_positive_negative_tied": [0.025, 0.025, 0.95],
        "family_direction_tail": tail(1),
        "incorrect_nine_independent_copies_tail": tail(9),
    }


def run():
    q = quotas()
    shared = ("exact_boundary", "straddling_interval")
    # Enough groups overall and each layer in isolation, but these layers share seven groups.
    components = [shared] * 7 + [("within_window_control",)]
    components += [(h,) for h, n in q.items() if h not in shared for _ in range(n)]
    witness = competition(components, q)
    require(len(components) == sum(q.values()) and witness["shortfall"] == 1, "competition control failed")
    null = finite_null()
    require(
        null["family_direction_tail"] <= analysis.TAIL < null["incorrect_nine_independent_copies_tail"],
        "direction control failed",
    )
    return {
        "scope": "exposed_inventory_and_constructed_design_checks_only",
        "inventory": inventory(),
        "synthetic_source_competition": {"components": len(components), **witness},
        "synthetic_direction": null,
        "hidden_execution_allowed": False,
        "observed_power": None,
        "confirmed_N": None,
    }

"""Two separate freezes for a finite frame. Inputs and outputs stay with the custodian."""

from __future__ import annotations

from collections import Counter
from random import Random

from benchmark.pace_research.design_review import analysis, sampling
from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_review.stress import quotas
from benchmark.pace_research.design_v6 import frame, schedule


def freeze_representatives(rows, additional_exposures, *, frozen_frame, representative_seed, schedule_seed):
    """Choose one family per eligible component and allocate orders before deciding which groups to run."""
    seal, groups, _ = frame.screen(rows, additional_exposures)
    require(seal == frozen_frame, "precommitted frame drift")
    require(
        type(representative_seed) is int
        and representative_seed >= 0
        and representative_seed != schedule_seed,
        "use distinct committed seeds",
    )
    rng = Random(representative_seed)
    roster = [
        {"family": rng.choice(group), "stratum": h, "component_sha256": fingerprint(group)}
        for h in sorted(groups)
        for group in groups[h]
    ]
    order = schedule.allocate(roster, seed=schedule_seed)
    return {
        "frame_sha256": seal,
        "representatives": roster,
        "order": order,
        "representative_seed": representative_seed,
        "schedule_seed": schedule_seed,
    }


def _bind(row, record):
    """Bind exact item text and obligations for every representative, including those never sampled."""
    fid, gold = record["family"], record["gold"]
    variants = row["variants"]
    ids = {v: item["id"] for v, item in variants.items()}
    require(
        row["family"] == fid
        and fingerprint(row) == record["frame_row_sha256"]
        and set(gold) == set(ids.values()),
        "changed question or family",
    )
    for qid, item in gold.items():
        require(
            item["id"] == qid
            and sampling._ids(item["required"])
            and sampling._ids(item["forbidden"], empty=True)
            and set(item["required"]).isdisjoint(item["forbidden"]),
            "invalid obligation or prohibition",
        )
    base, same = (gold[ids[v]] for v in ("base", "invariant_control"))
    require(
        base["definitions"] == same["definitions"]
        and all(set(base[k]) == set(same[k]) for k in ("required", "forbidden")),
        "obligation changed for a paraphrase",
    )
    return {
        "family": fid,
        "stratum": row["stratum"],
        "required": {v: len(gold[qid]["required"]) for v, qid in ids.items()},
        "rubric_sha256": {
            v: fingerprint(sampling.rubric_for(variants[v]["question"], gold[qid])) for v, qid in ids.items()
        },
    }


def commitment(frozen, records, scale, draw_seed):
    """Commitment retained independently before sampling. Use private, independent high-entropy seeds."""
    return fingerprint([frozen, records, quotas(scale), fingerprint(["draw", draw_seed])])


def draw(rows, additional_exposures, frozen, records, *, scale, draw_seed, seal):
    """Replay the frame, verify all rubrics, draw once per stratum and restrict the original order."""
    require(
        type(draw_seed) is int
        and draw_seed >= 0
        and draw_seed not in (frozen["representative_seed"], frozen["schedule_seed"])
        and commitment(frozen, records, scale, draw_seed) == seal,
        "changed draw inputs or reused seed",
    )
    expected = freeze_representatives(
        rows,
        additional_exposures,
        frozen_frame=frozen["frame_sha256"],
        representative_seed=frozen["representative_seed"],
        schedule_seed=frozen["schedule_seed"],
    )
    require(fingerprint(frozen) == fingerprint(expected), "representative or allocation drift")
    roster = frozen["representatives"]
    require(
        Counter(r["family"] for r in records) == Counter(r["family"] for r in roster),
        "rubrics must cover all representatives exactly once",
    )
    originals = {r["family"]: r for r in rows}
    by_id = {r["family"]: _bind(originals[r["family"]], r) for r in records}
    rng, selected, probabilities = Random(draw_seed), [], {}
    for h, n in quotas(scale).items():
        pool = sorted(r["family"] for r in roster if r["stratum"] == h)
        require(n <= len(pool), "insufficient groups in a stratum")
        probabilities[h] = [n, len(pool)]
        selected.extend(by_id[f] for f in rng.sample(pool, n))
    selected.sort(key=lambda r: r["family"])
    analysis.roster_index(selected)
    restricted = schedule.restrict(
        frozen["order"], roster, selected, seed=frozen["schedule_seed"], seal=fingerprint(expected["order"])
    )
    return {
        "roster": selected,
        "order": restricted,
        "probability_numerator_denominator": probabilities,
        "source_links": {
            r["family"]: [
                *(f"source:{s}" for s in originals[r["family"]]["sources"]),
                *(f"chain:{s}" for s in originals[r["family"]]["version_chains"]),
            ]
            for r in selected
        },
        "draw_commitment": seal,
        "hidden_execution_allowed": False,
    }

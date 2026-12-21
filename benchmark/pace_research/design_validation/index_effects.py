"""Complete subset sensitivity of the observed date-missing documents. Never pool into test N."""

from __future__ import annotations

from collections import Counter
import json

from benchmark.pace_research.design_followup import contract
from benchmark.pace_research.design_review.audit import BASE, digest, read, require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_validation import (
    encode,
    replay,
    snapshots,
    time_audit,
)
from prenatal_rag.evidence_store import EvidenceStore


def _relative(a, b):
    common = set(a) & set(b)
    return [x for x in a if x in common] != [x for x in b if x in common]


def delta(row, old, new_ids):
    changes = {}
    for stage in ("bm25", "vector", "fused", "pool"):
        x, y = row[stage], old[stage]
        changes[stage + "_set"] = set(x) != set(y)
        changes[stage + "_sequence"] = x != y
        changes[stage + "_shared_reordered"] = _relative(x, y)
        changes[stage + "_contains_new"] = bool(set(x) & new_ids)
    changes["other_queries"] = (
        row["other_queries_sha256"] != old["other_queries_sha256"]
    )
    changes["available_direct"] = row["available"] != old["available"]
    for arm in replay.ARMS:
        x, y = row[arm], old[arm]
        new = bool(new_ids & set(x["selected"]))
        prompt = x["prompt"] != y["prompt"]
        changes.update(
            {
                arm + "_" + k: v
                for k, v in {
                    "gate": bool(x["prompt"]) != bool(y["prompt"]),
                    "prompt": prompt,
                    "direct": set(x["direct"]) != set(y["direct"]),
                    "set": set(x["selected"]) != set(y["selected"]),
                    "ordered": x["selected"] != y["selected"],
                    "contains_new": new,
                    "prompt_without_new": prompt and not new,
                    "prompt_without_new_in_pool": prompt
                    and not changes["pool_contains_new"],
                }.items()
            }
        )
    return changes


def _count(rows):
    total = Counter()
    for r in rows:
        total.update({k: int(v) for k, v in r.items()})
    return {k: v for k, v in total.items() if v}


def summarize(data, ids, codes):
    n = len(ids)
    require(
        set(data) == set(range(2**n)) and len(codes) == n,
        "incomplete subset enumeration",
    )
    changes = {
        i: delta(
            data[i], data[0], set().union(*(s for j, s in enumerate(ids) if i & 1 << j))
        )
        for i in data
    }
    by_document = {}
    for j, code in enumerate(codes):
        bit = 1 << j
        pairs = [delta(data[i | bit], data[i], ids[j]) for i in data if not i & bit]
        require(len(pairs) == 2 ** (n - 1), "incomplete paired perturbations")
        by_document[code] = _count(pairs)
    return {
        "subsets": len(data),
        "subsets_sha256": fingerprint([data[i] for i in sorted(data)]),
        "vs_archive_changed_or_present_counts": _count(changes.values()),
        "all_added_vs_archive": sorted(k for k, v in changes[2**n - 1].items() if v),
        "subsets_changing_P_prompt": [i for i, r in changes.items() if r["P_prompt"]],
        "pairs_per_document": 2 ** (n - 1),
        "single_document_edges": by_document,
    }


def _year(store, source, inputs, year, first):
    scenarios = time_audit.subsets(source, year)
    added = scenarios["issue_years"]
    order = sorted(added, key=lambda s: source[s]["pdf_sha256"])
    codes = [source[s]["pdf_sha256"][:12] for s in order]
    ids = [
        {c.anchor_id for c in store.iter_chunks() if c.source_id == s} for s in order
    ]
    cases = {
        r["draft_question_id"]: replay.inputs_for_case(r)
        for _, r in contract._variants()
        if r["known_conditions"].get("knowledge_cutoff_year") == year
    }
    results = {m: {q: {} for q in cases} for m in inputs}
    compared = set()
    for mask in range(2 ** len(order)):
        extra = {sid: added[sid] for j, sid in enumerate(order) if mask & 1 << j}
        view, meta, stats = snapshots.make(store, year, issue_years=extra)
        matches = [k for k, v in scenarios.items() if v == extra]
        compared.update(matches)
        require(
            len(matches) <= 1
            and all(
                stats["snapshot_sha256"] == first[k]["index_sha256"] for k in matches
            ),
            "subset input mismatched time controls",
        )
        for name, (vectors, queries, _) in inputs.items():
            engine = snapshots.engine(view, meta, vectors)
            for q, req in cases.items():
                row = replay._run_condition(engine, queries, req, "primary")
                require(
                    all(
                        fingerprint(row) == first[k]["models"][name][q]["record_sha256"]
                        for k in matches
                    ),
                    "subset output mismatched time controls",
                )
                results[name][q][mask] = row
    require(
        compared == scenarios.keys() - {"all_years"}, "earlier controls not reproduced"
    )
    return {
        "added_PDF_prefixes_from_low_bit": codes,
        "repeated_time_views": len(compared),
        "models": {
            m: {q: summarize(data, ids, codes) for q, data in items.items()}
            for m, items in results.items()
        },
    }


def run(directory=encode.CACHE):
    source = encode.PLAN.parent / "time-audit.json"
    first = read(source)
    baseline = read(encode.PLAN.parent / "dual-replay.json")
    before = digest(BASE / "evidence.sqlite3")
    inputs = {m: encode.load(m, directory) for m in encode.MODELS}
    require(
        all(inputs[m][2] == baseline["models"][m]["encoder_manifest"] for m in inputs),
        "encoder changed",
    )
    with EvidenceStore(BASE, read_only=True) as store:
        data = time_audit.pdf_records(store)
        require(time_audit.summary(data) == first["inventory"], "PDF drift")
        sets = {
            str(y): _year(store, data, inputs, y, first["screens"][str(y)])
            for y in (2020, 2024)
        }
    require(digest(BASE / "evidence.sqlite3") == before, "store drift")
    return {
        "scope": "posthoc_full_document_subset_control_exposed_R2_only",
        "plan_sha256": digest(encode.PLAN.parent / "index-plan.md"),
        "baseline_sha256": digest(source),
        "years": sets,
        "answers_generated": 0,
        "clinical_evidence": False,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True, allow_nan=False))

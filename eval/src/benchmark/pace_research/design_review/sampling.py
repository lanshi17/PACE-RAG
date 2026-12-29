"""Offline custodian helpers. Exact matches and coded lineage cannot certify semantic isolation."""

from __future__ import annotations

import hashlib
import json
from collections import Counter, defaultdict
from random import Random

from benchmark.datasets import normalize_question_text
from benchmark.pace_research.design_review.analysis import VARIANTS
from benchmark.pace_research.design_review.audit import source_path, R2, REPO, digest, read, require
from benchmark.pace_research.design_review.stress import quotas

CACHE = REPO / "eval/src/benchmark/results/pace_research/facet_embeddings"
CASES = REPO / "eval/src/benchmark/results/pace_research/paired_framework"
PRE = CASES.parent / "holdout"
CONFLICT = "confirmed_same_scope_conflict"


def _string(v):
    return isinstance(v, str) and bool(v.strip()) and v == v.strip()


def _ids(seq, *, empty=False):
    return (
        isinstance(seq, list)
        and (empty or bool(seq))
        and all(_string(v) for v in seq)
        and len(seq) == len(set(seq))
    )


def fingerprint(data):
    return hashlib.sha256(
        json.dumps(
            data, sort_keys=True, ensure_ascii=False, separators=(",", ":"), allow_nan=False
        ).encode()
    ).hexdigest()


def text_key(text):
    require(isinstance(text, str) and bool(text.strip()), "missing question")
    return "text:" + fingerprint("".join(normalize_question_text(text).split()))


def exposure_inventory():
    """Return internal comparison keys and a publishable aggregate for this development snapshot."""
    paths = {}
    for item in (
        read(R2 / "legacy_exposure_inventory.json")["records"]
        + read(R2.parent / "manifest.json")["datasets"]
    ):
        path = source_path(item["path"])
        require(digest(path) == item["sha256"], "public question set drift")
        paths[path] = item["sha256"]
    ids = {}
    for path in paths:
        for q in read(path):
            qid, key = q["question_id"], text_key(q["question"])
            require(ids.setdefault(qid, key) == key, "historical ID collision")
    historical = set(ids.values())
    development = set()
    labels = set()
    for f in read(R2 / "dev_families.json")["records"]:
        labels.update(("template:" + f["clinical_template_id"], "family:" + f["scenario_family_id"]))
        for v in f["variants"]:
            labels.add("id:" + v["draft_question_id"])
            development.add(text_key(v["question"]))
    cached = set()
    cache_paths = sorted(CACHE.glob("*.json")) + [PRE / "pre_facet_embeddings.json"]
    for path in cache_paths:
        raw = read(path)
        require(len(raw["facets"]) == raw["facet_count"], "cache size drift")
        cached.update(text_key(t["text"]) for t in raw["facets"])
    case_files = sorted(CASES.glob("*/cases.jsonl")) + [PRE / "pre_cases.jsonl"]
    require(len(cache_paths) > 1 and len(case_files) > 1, "cannot verify archived development inputs")
    paired = set()
    for path in case_files:
        with path.open(encoding="utf-8") as stream:
            for line in stream:
                if not line.strip():
                    continue
                q = json.loads(line)
                key = text_key(q["question"])
                paired.add(key)
                labels.add("id:" + q["question_id"])
                require(ids.get(q["question_id"]) == key, "archived case does not match historical stem")
    labels.update("id:" + qid for qid in ids)
    distinct = historical | development | cached | paired
    keys = labels | distinct
    return keys, {
        "scope": "minimum_local_exclusion_list_never_an_independence_certificate",
        "source_sets": len(paths),
        "historical_stems": len(historical),
        "R2_stems": len(development),
        "cache_files": len(cache_paths),
        "unique_cached_queries": len(cached),
        "paired_case_files": len(case_files) - 1,
        "PRE_case_files": 1,
        "input_manifest_sha256": fingerprint(
            {
                str(p.relative_to(REPO)).removeprefix("eval/src/"): digest(p)
                for p in [*paths, *case_files, *cache_paths]
            }
        ),
        "unique_paired_stems": len(paired),
        "additional_cached_stems": len(cached - (historical | development | paired)),
        "distinct_normalized_strings": len(distinct),
        "sorted_exclusion_keys_sha256": fingerprint(sorted(keys)),
        "hidden_execution_allowed": False,
    }


def _frame_keys(row, strata):
    require(
        _string(row["family"]) and row["stratum"] in strata and _ids(row["links"]) and _ids(row["sources"]),
        "invalid coded frame",
    )
    require(row["isolation"] in ("clear", "exposed", "unresolved"), "invalid isolation state")
    require(
        all(
            any(s.startswith(prefix) and _string(s[len(prefix) :]) for s in row["links"])
            for prefix in ("template:", "scenario:")
        ),
        "missing template or scenario linkage",
    )
    require(
        type(row["eligible"]) is bool and (row["eligible"] or _string(row.get("exclusion_reason"))),
        "document frame exclusions",
    )
    # Include every known stem, even on a rejected bridge between a public and
    # a supposedly independent family. Require all three variants for sampling.
    variants = row["variants"]
    require(isinstance(variants, dict) and set(variants) <= set(VARIANTS), "invalid variants")
    keys = set(row["links"]) | {"family:" + row["family"]}
    unique = set()
    for v in variants.values():
        require(_string(v["id"]), "missing question ID")
        pair = {"id:" + v["id"], text_key(v["question"])}
        require(not unique & pair, "duplicate question or ID in family")
        unique.update(pair)
    if row["eligible"]:
        require(
            set(variants) == set(VARIANTS) and _string(row["axis"]) and _ids(row["version_chains"]),
            "incomplete eligible frame",
        )
        facts = [variants[name]["facts"] for name in VARIANTS]
        base, change, same = facts
        require(
            all(isinstance(v, dict) and all(_string(k) for k in v) for v in facts)
            and fingerprint(base) == fingerprint(same)
            and base.keys() == change.keys()
            and [k for k, v in base.items() if fingerprint(change[k]) != fingerprint(v)] == [row["axis"]],
            "variant does not isolate the planned fact",
        )
    if row["eligible"] and row["stratum"] == CONFLICT:
        require(
            _ids(row.get("conflict_sides"))
            and len(row["conflict_sides"]) == 2
            and row.get("same_scope_confirmed") is True
            and _string(row.get("conflict_record")),
            "unverified same-scope conflict",
        )
    return keys | unique


def screen(rows, exposed_keys):
    """Connect all aliases *before* exclusions. No sampling around unresolved or mixed strata."""
    strata = quotas()
    require(rows and exposed_keys, "missing frame or exposure registry")
    families, members, links = {}, defaultdict(set), {}
    for row in rows:
        related = _frame_keys(row, strata)
        f = row["family"]
        require(f not in families, "duplicate frame family")
        families[f] = row
        links[f] = related
        for key in links[f]:
            members[key].add(f)
    groups = defaultdict(list)
    removed = Counter()
    pending = set(families)
    while pending:
        stack = [pending.pop()]
        group, seen = set(), set()
        while stack:
            f = stack.pop()
            group.add(f)
            for key in links[f] - seen:
                seen.add(key)
                followers = pending & members[key]
                pending -= followers
                stack.extend(followers)
        states = {families[f]["isolation"] for f in group}
        if seen & exposed_keys or "exposed" in states:
            removed["development_connected"] += len(group)
            continue
        require("unresolved" not in states, "unresolved lineage before frame lock")
        candidates = sorted(f for f in group if families[f]["eligible"])
        removed["ineligible"] += len(group) - len(candidates)
        if not candidates:
            continue
        tiers = {families[f]["stratum"] for f in candidates}
        require(len(tiers) == 1, "adjudicate a unique stratum for a component before locking")
        groups[tiers.pop()].append(candidates)
        removed["linked_alternates"] += len(candidates) - 1
    return {k: sorted(groups[k]) for k in strata}, dict(removed)


def frame_digest(rows, exposed_keys):
    return fingerprint(
        {"frame": sorted(rows, key=lambda r: r["family"]), "exposures": sorted(exposed_keys)}
    )


def draw(rows, exposed_keys, *, frozen_digest, private_seed, scale):
    """One representative per component, then uniform sampling of components without replacement."""
    require(frame_digest(rows, exposed_keys) == frozen_digest, "precommitted frame drift")
    require(type(private_seed) is int and private_seed >= 0, "custodian draw seed required")
    groups, removed = screen(rows, exposed_keys)
    target = quotas(scale)
    require(all(len(groups[k]) >= target[k] for k in target), "insufficient independent components")
    rng = Random(private_seed)
    sample = {}
    for k, n in target.items():
        reps = [rng.choice(g) for g in groups[k]]
        sample[k] = rng.sample(reps, n)
    return sample, removed


def rubric_for(question, item):
    """Bind the actual wording too. Counts alone cannot detect a rubric from another item."""
    definitions = item["definitions"]
    require(
        _string(question)
        and isinstance(definitions, dict)
        and set(definitions) == set(item["required"]) | set(item["forbidden"])
        and all(_string(v) for v in definitions.values()),
        "missing or extra concept definition",
    )
    return {
        "question": question,
        **{k: {cid: definitions[cid] for cid in item[k]} for k in ("required", "forbidden")},
    }


def bind_roster(frame, exposed_keys, records, *, frozen_digest, private_seed, scale, frozen_records):
    """Replay the locked draw. Bind private gold by exact item ID to the unchanged frame."""
    require(fingerprint(records) == frozen_records, "gold roster differs from the sealed version")
    sample, _ = draw(
        frame, exposed_keys, frozen_digest=frozen_digest, private_seed=private_seed, scale=scale
    )
    expected = {f: k for k, group in sample.items() for f in group}
    require(
        len(expected) == sum(quotas(scale).values())
        and Counter(r["family"] for r in records) == Counter(expected.keys()),
        "roster differs from sampled families",
    )
    originals = {r["family"]: r for r in frame}
    reduced = []
    for row in records:
        f = row["family"]
        original = originals[f]
        ids = {k: v["id"] for k, v in original["variants"].items()}
        require(
            set(row) == {"family", "frame_row_sha256", "gold"}
            and row["frame_row_sha256"] == fingerprint(original)
            and set(row["gold"]) == set(ids.values()),
            "family or question binding changed",
        )
        for v in row["gold"].values():
            require(
                _string(v["id"])
                and _ids(v["required"])
                and _ids(v["forbidden"], empty=True)
                and set(v["required"]).isdisjoint(v["forbidden"]),
                "invalid obligation map",
            )
        require(all(k == v["id"] for k, v in row["gold"].items()), "misassigned question")
        base, same = (row["gold"][ids[v]] for v in ("base", "invariant_control"))
        for field in ("required", "forbidden"):
            require(set(base[field]) == set(same[field]), "paraphrase changed obligation identity")
        require(base["definitions"] == same["definitions"], "paraphrase changed obligation definition")
        hashes = {
            k: fingerprint(rubric_for(original["variants"][k]["question"], row["gold"][qid]))
            for k, qid in ids.items()
        }
        reduced.append(
            {
                "family": f,
                "stratum": expected[f],
                "rubric_sha256": hashes,
                "required": {k: len(row["gold"][qid]["required"]) for k, qid in ids.items()},
            }
        )
    return sorted(reduced, key=lambda r: r["family"])


if __name__ == "__main__":
    print(json.dumps(exposure_inventory()[1], indent=2, sort_keys=True))

"""Pair local E1/E3 baselines with historical E7 fallback decisions, top 5 only."""

from collections import defaultdict
import json

import numpy as np

from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.runner.harness import RESULTS, _reusable
from benchmark.medical.runner.replay_native_qa import replay_attempts
from prenatal_rag.application.decision import Fallback

BASE = ("bm25", "dense", "hybrid", "medrag", "lightrag", "ours")
NATIVE = (Fallback.SINGLE, Fallback.AGREE_TWO)


def metrics(items):
    n = len(items)
    answered = sum(not r["abstained"] for r in items)
    correct = sum(int(r["acc"]) for r in items)
    return dict(
        correct=correct,
        answered=answered,
        accuracy=correct / n,
        coverage=answered / n,
        conditional=correct / answered if answered else None,
    )


def compare(groups, arm, control):
    # Resample per-question deltas within each dataset, keeping all three repeats together.
    rng = np.random.default_rng(0)
    boot = np.zeros(10000)
    total = n = 0
    for group in groups:
        delta = np.array(
            [
                int(a["acc"]) - int(b["acc"])
                for a, b in zip(group[arm], group[control], strict=True)
            ]
        )
        scores = delta.reshape(-1, 3).sum(axis=1)
        bins, counts = np.unique(scores, return_counts=True)
        boot += (
            rng.multinomial(len(scores), counts / len(scores), size=len(boot)) @ bins
        )
        total += int(delta.sum())
        n += len(delta)
    return dict(delta=total / n, ci95=np.percentile(boot / n, [2.5, 97.5]).tolist())


def panel(groups):
    return dict(
        questions=sum(len(g["ours"]) // 3 for g in groups),
        systems={s: metrics([r for g in groups for r in g[s]]) for s in groups[0]},
        differences={
            a: {b: compare(groups, a, b) for b in (*BASE, "ours_no_m4")} for a in NATIVE
        },
    )


def run():
    ds = {**load_mirage(), "medhopqa": load_medhopqa()}
    rows = defaultdict(dict)
    for experiment in ("e1", "e3", "e7"):
        with (RESULTS / experiment / f"{experiment}_raw.jsonl").open() as stream:
            for r in map(json.loads, stream):
                if r["k"] != 5 or r["repeat"] not in range(3) or r["dataset"] not in ds:
                    continue
                key = r["dataset"], r["qid"]
                s = r.get("ablation") if experiment == "e7" else r["system"]
                if s not in (
                    ("ours_full", "ours_no_m4") if experiment == "e7" else BASE
                ):
                    continue
                if (s, r["repeat"]) in rows[key]:
                    raise ValueError(f"Duplicate {key} {s}")
                rows[key][s, r["repeat"]] = r
    groups = {}
    excluded = {}
    for name, pool in sorted(ds.items()):
        keep = []
        excluded[name] = []
        for q in pool:
            cell = rows[name, q.qid]
            if not all(_reusable(cell.get((s, i))) for s in BASE for i in range(3)):
                excluded[name].append(q.qid)
                continue
            if any(r["gold"] != q.answer for r in cell.values()):
                raise ValueError(f"Gold mismatch {q.qid}")
            keep.append(q)

        def collect(s):
            return [rows[name, q.qid][s, i] for q in keep for i in range(3)]

        g = {s: collect(s) for s in (*BASE, "ours_no_m4")}
        attempts = replay_attempts(keep, collect("ours_full") + g["ours_no_m4"])
        for r, t in zip(g["ours"], attempts[Fallback.OFF], strict=True):
            if (r["acc"], r["abstained"], r["choice"]) != (
                t["acc"],
                t["abstained"],
                t["choice"],
            ):
                raise ValueError(f"Different E1/E3 vs E7 Full {r['qid']}")
        g.update({s: attempts[s] for s in NATIVE})
        groups[name] = g
    return dict(
        scope="Historical local top-5. Question-weighted, three repeats. Paired question bootstrap within datasets, nominal 95%.",
        excluded=excluded,
        overall=panel(list(groups.values())),
        post_hoc_without_pubmedqa=panel(
            [g for name, g in groups.items() if name != "pubmedqa"]
        ),
        datasets={k: panel([g]) for k, g in groups.items()},
    )


if __name__ == "__main__":
    data = run()
    (RESULTS / "native_qa" / "matched_baselines.json").write_text(
        json.dumps(data, indent=2) + "\n"
    )

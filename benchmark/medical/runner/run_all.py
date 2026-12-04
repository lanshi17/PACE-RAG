"""Master orchestrator for the medical RAG benchmark.

Builds the corpus index, instantiates all baseline + Ours systems, and runs
E1-E7 under unified experimental controls. Supports --smoke for a small
end-to-end validation subset and --full for the paper-scale run.

Usage:
    python -m benchmark.medical.runner.run_all --smoke
    python -m benchmark.medical.runner.run_all --full --systems bm25 dense hybrid medrag ours
"""

from __future__ import annotations

import argparse
import json
import time

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_mirage, load_medhopqa, SAMPLE_SIZES
from benchmark.medical.retrievers.base import CorpusIndex
from benchmark.medical.runner.harness import RESULTS


def build_systems(index, names=None):
    from benchmark.medical.systems.baselines import build_baselines
    from benchmark.medical.systems.agentic import build_agentic
    from benchmark.medical.systems.ours import build_ours, build_ablations

    systems = {}
    systems.update(build_baselines(index))
    systems.update(build_agentic(index))
    systems["ours"] = build_ours(index)
    if names:
        systems = {n: s for n, s in systems.items() if n in names}
    return systems


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--smoke", action="store_true")
    ap.add_argument("--full", action="store_true")
    ap.add_argument("--evals", nargs="*", default=["e1"], help="which evals to run")
    ap.add_argument("--systems", nargs="*", default=None)
    ap.add_argument("--ks", nargs="*", type=int, default=[5])
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--concurrency", type=int, default=24)
    ap.add_argument("--smoke-n", type=int, default=20)
    args = ap.parse_args(argv)

    t0 = time.time()
    print("[run_all] building corpus index...", flush=True)
    index = CorpusIndex()
    print(f"[run_all] {len(index.chunks)} chunks", flush=True)

    systems = build_systems(index, args.systems)
    print(f"[run_all] systems: {list(systems)}", flush=True)

    n = args.smoke_n if args.smoke else None
    summary = {}

    if "e1" in args.evals:
        from benchmark.medical.evals.e1_qa import run_e1
        datasets = load_mirage()
        if args.smoke:
            datasets = {k: v[:n] for k, v in datasets.items()}
        print(f"[run_all] E1 over {sum(len(v) for v in datasets.values())} questions", flush=True)
        summary["e1"] = run_e1(systems, datasets=datasets, ks=tuple(args.ks),
                               repeats=args.repeats, concurrency=args.concurrency)
        print(f"[run_all] E1 done {time.time()-t0:.0f}s", flush=True)

    if "e3" in args.evals:
        from benchmark.medical.evals.e3_multihop import run_e3
        print("[run_all] E3 multihop", flush=True)
        summary["e3"] = run_e3(systems, index, ks=tuple(args.ks), repeats=args.repeats,
                               concurrency=args.concurrency, max_questions=n)
        print(f"[run_all] E3 done {time.time()-t0:.0f}s", flush=True)

    RESULTS.mkdir(parents=True, exist_ok=True)
    (RESULTS / "run_summary.json").write_text(json.dumps(
        {k: {"eval": v.get("eval")} for k, v in summary.items()}, indent=2), encoding="utf-8")
    print(f"[run_all] complete in {time.time()-t0:.0f}s", flush=True)
    return summary


if __name__ == "__main__":
    main()

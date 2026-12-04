"""Full paper-scale benchmark runner: E1-E7 under unified controls.

Runs the complete evaluation matrix once the corpus embedding index exists.
Sequences experiments to respect the rate-limited relay: retrieval-only evals
reuse precomputed embeddings; generation evals batch concurrently.

Usage:
    python -m benchmark.medical.runner.run_full --evals e1 e2 e3 e4 e5 e6 e7
    python -m benchmark.medical.runner.run_full --evals e1 --repeats 3 --concurrency 24
"""

from __future__ import annotations

import argparse
import json
import time
from pathlib import Path

from benchmark.medical.data_ops.datasets import load_mirage
from benchmark.medical.retrievers.base import CorpusIndex
from benchmark.medical.runner.harness import RESULTS


def build_all_systems(index):
    from benchmark.medical.systems.baselines import build_baselines
    from benchmark.medical.systems.agentic import build_agentic
    from benchmark.medical.systems.ours import build_ours
    systems = {}
    systems.update(build_baselines(index))
    systems.update(build_agentic(index))
    systems["ours"] = build_ours(index)
    return systems


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--evals", nargs="*", default=["e1", "e2", "e3", "e4", "e5", "e6", "e7"])
    ap.add_argument("--systems", nargs="*", default=None)
    ap.add_argument("--repeats", type=int, default=3)
    ap.add_argument("--concurrency", type=int, default=24)
    ap.add_argument("--ks", nargs="*", type=int, default=[5])
    ap.add_argument("--sample", type=int, default=None, help="per-dataset cap for a faster run")
    args = ap.parse_args(argv)

    t0 = time.time()
    print("[full] loading corpus index (embeddings required for dense/hybrid)...", flush=True)
    index = CorpusIndex()
    # Warm the embedding index up front so a failure is loud and early.
    try:
        emb = index.embeddings()
        print(f"[full] corpus embeddings ready {emb.shape}", flush=True)
    except Exception as exc:
        print(f"[full] WARNING embeddings unavailable: {exc}; dense/hybrid will fail", flush=True)

    systems = build_all_systems(index)
    if args.systems:
        systems = {n: s for n, s in systems.items() if n in args.systems}
    print(f"[full] systems: {list(systems)}", flush=True)

    datasets = load_mirage()
    if args.sample:
        datasets = {k: v[:args.sample] for k, v in datasets.items()}

    done = {}

    if "e1" in args.evals:
        from benchmark.medical.evals.e1_qa import run_e1
        print("[full] === E1 QA accuracy ===", flush=True)
        done["e1"] = run_e1(systems, datasets=datasets, ks=tuple(args.ks),
                            repeats=args.repeats, concurrency=args.concurrency)
        print(f"[full] E1 done {time.time()-t0:.0f}s", flush=True)

    if "e2" in args.evals:
        from benchmark.medical.evals.e2_retrieval import eval_retrieval
        print("[full] === E2 evidence retrieval ===", flush=True)
        try:
            done["e2"] = eval_retrieval(systems, ks=tuple(args.ks))
        except Exception as exc:
            print(f"[full] E2 error {exc}", flush=True)
        print(f"[full] E2 done {time.time()-t0:.0f}s", flush=True)

    if "e3" in args.evals:
        from benchmark.medical.evals.e3_multihop import run_e3
        print("[full] === E3 multi-hop ===", flush=True)
        done["e3"] = run_e3(systems, index, ks=tuple(args.ks), repeats=args.repeats,
                            concurrency=args.concurrency, max_questions=args.sample)
        print(f"[full] E3 done {time.time()-t0:.0f}s", flush=True)

    if "e4" in args.evals:
        from benchmark.medical.evals.e4_update import eval_update
        print("[full] === E4 incremental update ===", flush=True)
        done["e4"] = eval_update(systems, ratios=(0.01, 0.05, 0.10), concurrency=args.concurrency)
        print(f"[full] E4 done {time.time()-t0:.0f}s", flush=True)

    if "e5" in args.evals:
        from benchmark.medical.evals.e5_conflict import eval_conflict
        print("[full] === E5 conflict handling ===", flush=True)
        done["e5"] = eval_conflict(systems, concurrency=args.concurrency)
        print(f"[full] E5 done {time.time()-t0:.0f}s", flush=True)

    if "e7" in args.evals:
        from benchmark.medical.evals.e7_ablation import run_e7
        print("[full] === E7 ablation ===", flush=True)
        done["e7"] = run_e7(index, datasets=datasets, ks=tuple(args.ks),
                            repeats=args.repeats, concurrency=args.concurrency,
                            sample_per_dataset=args.sample)
        print(f"[full] E7 done {time.time()-t0:.0f}s", flush=True)

    # E6 reliability reuses E1/E3 generation rows.
    if "e6" in args.evals:
        from benchmark.medical.evals.e6_reliability import eval_reliability
        print("[full] === E6 reliability ===", flush=True)
        try:
            gen_rows = []
            for p in (RESULTS / "e1" / "e1_raw.jsonl", RESULTS / "e3" / "e3_raw.jsonl"):
                if p.exists():
                    gen_rows.extend(json.loads(line) for line in p.read_text().splitlines() if line.strip())
            all_records = [r for recs in datasets.values() for r in recs]
            resolve = lambda cid: (index.get(cid).text if index.get(cid) else None)
            done["e6"] = eval_reliability(systems, all_records, gen_rows,
                                          concurrency=args.concurrency, resolve_chunk_text=resolve)
        except Exception as exc:
            print(f"[full] E6 error {exc}", flush=True)
        print(f"[full] E6 done {time.time()-t0:.0f}s", flush=True)

    # Final report
    from benchmark.medical.report import generate_report
    report = generate_report()
    print(f"[full] ALL DONE in {time.time()-t0:.0f}s", flush=True)
    return done


if __name__ == "__main__":
    main()

"""Resume the generation-blocked benchmark cells once relay quota is restored.

Run manually or via the watcher:
    python -m benchmark.medical.runner.resume_when_quota
    python -m benchmark.medical.runner.resume_when_quota --loop   # poll until quota returns

Completes, incrementally (cached generations are reused):
  - E3 multihop for Ours, bgrag, hipporag2 (the quota-blocked systems)
  - E1 for all non-BM25 systems
  - E6 faithfulness judging, E7 ablation
"""
import argparse
import sys
import time

sys.path.insert(0, ".")


def quota_available() -> bool:
    import httpx
    from benchmark.medical.infra import API_BASE, API_KEY, COMPLETION_MODEL
    msgs = [{"role": "user", "content": "medical test " * 80 + "\nAnswer with the letter A"}]
    try:
        r = httpx.post(
            f"{API_BASE}/chat/completions",
            headers={"Authorization": f"Bearer {API_KEY}"},
            json={"model": COMPLETION_MODEL, "messages": msgs, "temperature": 0, "max_tokens": 1500},
            timeout=40,
        )
        return r.status_code == 200
    except Exception:
        return False


def run_blocked_cells() -> None:
    from benchmark.medical.retrievers.base import CorpusIndex
    idx = CorpusIndex()
    _ = idx.embeddings()

    print("[resume] E3 multihop: ours/bgrag/hipporag2", flush=True)
    from benchmark.medical.evals.e3_multihop import run_e3
    from benchmark.medical.systems.agentic import build_agentic
    from benchmark.medical.systems.ours import build_ours
    ag = build_agentic(idx)
    systems = {"ours": build_ours(idx), "bgrag": ag["bgrag"], "hipporag2": ag["hipporag2"]}
    run_e3(systems, idx, ks=(5,), repeats=3, concurrency=12)

    # merge into authoritative result set
    from benchmark.medical.evals.e3_merge import rebuild_e3
    rebuild_e3(idx)
    print("[resume] E3 merged", flush=True)

    print("[resume] E1 for all non-BM25 systems", flush=True)
    from benchmark.medical.evals.e1_qa import run_e1
    from benchmark.medical.systems.baselines import build_baselines
    systems = build_baselines(idx)
    systems.update(ag)
    systems["ours"] = build_ours(idx)
    systems.pop("bm25", None)  # bm25 E1 already complete
    run_e1(systems, ks=(5,), repeats=3, concurrency=16)
    print("[resume] E1 done", flush=True)

    print("[resume] E7 ablation", flush=True)
    from benchmark.medical.evals.e7_ablation import run_e7
    run_e7(idx, ks=(5,), repeats=3, concurrency=16)
    print("[resume] E7 done", flush=True)

    from benchmark.medical.report import generate_report
    generate_report()
    print("[resume] report regenerated", flush=True)


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--loop", action="store_true", help="poll until quota returns")
    ap.add_argument("--interval", type=int, default=180)
    args = ap.parse_args()

    if not args.loop:
        if quota_available():
            run_blocked_cells()
        else:
            print("[resume] quota still exhausted; rerun later or use --loop", flush=True)
        return

    print("[resume] watching for quota restoration...", flush=True)
    for attempt in range(480):  # up to 24h at 3min interval
        if quota_available():
            print(f"[resume] quota restored at attempt {attempt}", flush=True)
            run_blocked_cells()
            return
        time.sleep(args.interval)
    print("[resume] quota never restored in window", flush=True)


if __name__ == "__main__":
    main()

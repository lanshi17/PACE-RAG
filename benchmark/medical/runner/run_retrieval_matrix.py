"""Quota-free E4/E5 retrieval matrix and logged E6 citation/abstention scores.

Does not call the chat completion API. ``medrag`` is omitted because its
``retrieve()`` is ``HybridRAG.retrieve``. ``imedrag`` is omitted because its
extra rounds call the generator. ``ours_no_m4`` is omitted because M4 does
not change ``retrieve()``. ``hipporag2`` is omitted for the same PageRank
cost excluded from the E3 scan. ``--hybrid`` scores only the cross-encoder
hybrid and writes a sidecar, because that forward pass dominates runtime.
"""
from __future__ import annotations

import os

os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")
os.environ.setdefault("TOKENIZERS_PARALLELISM", "false")


def build_systems() -> dict:
    from benchmark.medical.retrievers.base import CorpusIndex, get_reranker
    from benchmark.medical.systems.agentic import build_agentic
    from benchmark.medical.systems.baselines import build_baselines
    from benchmark.medical.systems.ours import build_ablations

    proto = CorpusIndex([], cache_tag="matrix-proto")
    systems = build_baselines(proto)
    systems.pop("medrag")
    agentic = build_agentic(proto)
    agentic.pop("imedrag")
    # Personalized PageRank is the same cost class excluded from the E3 scan.
    agentic.pop("hipporag2")
    systems.update(agentic)
    ablations = build_ablations(proto)
    systems["ours"] = ablations["ours_full"]
    for name in ("ours_no_m1", "ours_no_m2", "ours_no_m3"):
        systems[name] = ablations[name]
    print(
        f"[matrix] reranker_loaded={get_reranker() is not None} systems={list(systems)}",
        flush=True,
    )
    return systems


def main() -> None:
    import sys
    from benchmark.medical.evals.e4_update import eval_update_retrieval
    from benchmark.medical.evals.e5_conflict import eval_conflict_retrieval
    from benchmark.medical.evals.e6_reliability import score_logged_outputs

    hybrid_only = "--hybrid" in sys.argv
    systems = build_systems()
    if hybrid_only:
        selected = {"hybrid": systems["hybrid"]}
        eval_update_retrieval(selected, artifact="hybrid_rerank", check_alignment=False)
        eval_conflict_retrieval(selected, artifact="hybrid_rerank", check_alignment=False)
    else:
        score_logged_outputs()
        systems.pop("hybrid")
        eval_update_retrieval(systems)
        eval_conflict_retrieval(systems)
    print("[matrix] done", flush=True)


if __name__ == "__main__":
    main()

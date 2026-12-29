"""Measure which shared E5 ablations can reuse exact Full completions offline."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

from benchmark.medical.evals.e5_conflict import _answer, build_conflict_corpus
from benchmark.medical.infra import API_BASE, COMPLETION_MODEL, TOP_KS
from benchmark.medical.retrievers.shared_api import DIMENSIONS, MODEL, SharedAPIIndex
from benchmark.medical.runner.replay_controlled_ablation import _CacheMiss, _cell, _contrast, _Replay
from benchmark.medical.runner.run_shared_qa import REPEATS, _hash
from benchmark.medical.systems.ours import build_ablations

_FULL = "ours_full"


def _missing_embedding(texts: list[str]) -> list[list[float]]:
    raise RuntimeError(f"Offline replay requires a cached embedding batch ({len(texts)} texts)")


def replay_shared_e5(root: Path) -> dict:
    protocol = json.loads((root / "protocol.json").read_text(encoding="utf-8"))
    corpus = build_conflict_corpus()
    index = SharedAPIIndex(corpus["chunks"], cache_tag="medical-e5", embedder=_missing_embedding)
    expected_protocol = {
        "scope": "bounded_e5", "controlled_snapshot": index.corpus_fingerprint,
        "generator_model": COMPLETION_MODEL, "embedding_model": MODEL, "embedding_dimensions": DIMENSIONS,
        "top_k": list(TOP_KS), "repeats": REPEATS,
        "relay_endpoint_hash": sha256(API_BASE.encode()).hexdigest(),
    }
    if _hash(protocol) != root.name or any(protocol.get(key) != value for key, value in expected_protocol.items()):
        raise ValueError("Replay requires the original shared E5 protocol and cache endpoint")
    source = root / "e5/generation/e5_raw.jsonl"
    with source.open(encoding="utf-8") as stream:
        full_rows = [row for row in map(json.loads, stream) if row["system"] == "ours"]
    questions = {q["qid"]: q for q in corpus["questions"]}
    expected = {(qid, k, repeat) for qid in questions for k in TOP_KS for repeat in range(REPEATS)}
    schedule = {(r["qid"], r["k"], r["repeat"]) for r in full_rows}
    if len(full_rows) != len(expected) or schedule != expected:
        raise ValueError("Incomplete or duplicate shared E5 Full schedule")

    snapshot = f"{root.name}:{index.corpus_fingerprint}"
    variants = build_ablations(index)
    cells, paired = {}, {}
    for k in TOP_KS:
        scheduled = [row for row in full_rows if row["k"] == k]
        estimates = {}
        for name, system in variants.items():
            attempts = []
            for original in scheduled:
                qid, repeat = original["qid"], original["repeat"]
                wrapper = _Replay(system, "e5_gen", (COMPLETION_MODEL, snapshot, "ours", qid, k, repeat))
                try:
                    row = _answer("ours", wrapper, questions[qid], k=k, repeat=repeat, snapshot=snapshot)
                except _CacheMiss:
                    if name == _FULL:
                        raise ValueError(f"Missing exact Full completion: {qid}/k{k}/r{repeat}") from None
                    continue
                if name == _FULL and json.loads(json.dumps(row)) != original:
                    raise ValueError(f"Shared E5 Full replay differs from raw output: {qid}/k{k}/r{repeat}")
                attempts.append((row, "cache" if wrapper.used_completion else "gate"))
            key = f"{name}|k{k}"
            cells[key], estimates[name] = _cell(attempts, scheduled, ("resolution_correct", "version_score"),
                                                 conflict=True, positives_only=True)
            if name != _FULL and estimates[name]:
                paired[key] = _contrast(estimates[_FULL], estimates[name], len(questions))
    return {
        "protocol": root.name, "source": "e5/generation/e5_raw.jsonl", "embedding_model": MODEL,
        "scope": "Exact Full prompt at the same snapshot, question, cutoff and repeat, or a pre-generation gate; no new API calls",
        "limitations": "Partial cells have no metrics; exact-prompt reuse is not independent generation",
        "cells": cells, "paired_full_minus_ablation": paired,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("protocol_root", type=Path)
    args = parser.parse_args()
    print(json.dumps(replay_shared_e5(args.protocol_root), indent=2))


if __name__ == "__main__":
    main()

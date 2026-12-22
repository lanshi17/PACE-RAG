"""Build and evaluate a P1 baseline on MedQA top-5 and MedHopQA top-5."""

from __future__ import annotations

import argparse
import fcntl
import json
import os
from pathlib import Path

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.evals.e1_qa import run_e1
from benchmark.medical.evals.e3_multihop import run_e3
from benchmark.medical.retrievers.shared_api import SharedAPIIndex
from benchmark.medical.runner.harness import RESULTS, GenerationRun
from benchmark.medical.runner.run_shared_qa import _hash, _settings
from benchmark.medical.systems.graphrag_native import native_graphrag
from benchmark.medical.systems.pathrag_native import native_pathrag


def protocol_root(index: SharedAPIIndex, repeats: int = 3) -> tuple[dict, Path]:
    if repeats < 1:
        raise ValueError("repeats must be positive")
    questions = {**load_mirage(), "medhopqa": load_medhopqa()}
    protocol = _settings(index, questions)
    protocol["repeats"] = repeats
    # Use the same JSON-normalized representation stored in protocol.json.
    normalized = json.loads(json.dumps(protocol))
    return normalized, RESULTS / "shared_api_qa" / _hash(normalized)


def run_engine(engine: str, *, repeats: int = 3, build_only: bool = False) -> None:
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    index = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    protocol, root = protocol_root(index, repeats)
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".generation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        manifest = root / "protocol.json"
        if manifest.exists() and json.loads(manifest.read_text()) != protocol:
            raise RuntimeError("Existing protocol manifest differs")
        if not manifest.exists():
            manifest.write_text(json.dumps(protocol, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        generation = GenerationRun(root)
        status = {"engine": engine, "status": "building_index", "protocol": str(root),
                  "corpus_fingerprint": index.corpus_fingerprint,
                  "evaluation": f"MedQA top-5 and MedHopQA top-5; {repeats} repeat(s); concurrency 1"}
        (root / f"p1_{engine}_status.json").write_text(json.dumps(status, indent=2) + "\n")
        print(f"[p1] {engine} root={root} building index", flush=True)
        if build_only:
            if engine == "pathrag":
                with native_pathrag(index, root):
                    pass
            elif engine == "microsoft_graphrag":
                native_graphrag(index, root)
            else:
                raise ValueError(f"Unknown engine: {engine}")
            (root / f"p1_{engine}_status.json").write_text(json.dumps({**status, "status": "index_built"}, indent=2) + "\n")
            print(f"[p1] {engine} index built", flush=True)
            return
        if engine == "pathrag":
            with native_pathrag(index, root) as system:
                (root / f"p1_{engine}_status.json").write_text(json.dumps({**status, "status": "evaluating"}, indent=2) + "\n")
                _evaluate(system, index, generation, repeats=repeats)
        elif engine == "microsoft_graphrag":
            system = native_graphrag(index, root)
            (root / f"p1_{engine}_status.json").write_text(json.dumps({**status, "status": "evaluating"}, indent=2) + "\n")
            _evaluate(system, index, generation, repeats=repeats)
        else:
            raise ValueError(f"Unknown engine: {engine}")
        (root / f"p1_{engine}_status.json").write_text(json.dumps({**status, "status": "complete"}, indent=2) + "\n")
        print(f"[p1] {engine} complete", flush=True)


def _evaluate(system, index, generation: GenerationRun, *, repeats: int = 3) -> None:
    from benchmark.medical.data_ops.datasets import load_mirage
    questions = {"medqa": load_mirage()["medqa"]}
    print(f"[p1] {system.NAME} E1 MedQA top-5", flush=True)
    run_e1({system.NAME: system}, datasets=questions, ks=(5,), repeats=repeats, concurrency=1, run=generation)
    print(f"[p1] {system.NAME} E3 MedHopQA top-5", flush=True)
    run_e3({system.NAME: system}, index, ks=(5,), repeats=repeats, concurrency=1, run=generation)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine", choices=("pathrag", "microsoft_graphrag"), required=True)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--build-only", action="store_true")
    args = parser.parse_args()
    run_engine(args.engine, repeats=args.repeats, build_only=args.build_only)

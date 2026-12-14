"""Run QA, updates, conflicts and module ablations with isolated shared API embeddings."""

from __future__ import annotations

import argparse
import fcntl
from hashlib import sha256
import json
import os
from pathlib import Path

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.data_ops.multihop_dataset import load_multihop_custom
from benchmark.medical.evals.e1_qa import run_e1
from benchmark.medical.evals.e3_multihop import run_e3, run_e3_custom
from benchmark.medical.evals.e4_update import eval_update
from benchmark.medical.evals.e5_conflict import eval_conflict
from benchmark.medical.evals.e7_ablation import run_e7
from benchmark.medical.infra import API_BASE, COMPLETION_MODEL, CONTEXT_BUDGET_TOKENS, TEMPERATURE, TOP_KS
from benchmark.medical.retrievers.base import get_reranker
from benchmark.medical.retrievers.shared_api import DIMENSIONS, MODEL, SharedAPIIndex
from benchmark.medical.runner.harness import RESULTS, GenerationRun
from benchmark.medical.runner.run_full import build_all_systems
from benchmark.medical.systems.context import EVIDENCE_ENCODING, evidence_encoder
from benchmark.medical.systems.ours import build_ablations

STAGES = ("e1", "e3", "e3_custom", "e4", "e5", "e7", "e7_controlled")
OPTIONAL_STAGES = ("p1_pathrag",)
_E4_SYSTEMS = ("bm25", "dense", "hybrid", "lightrag", "hipporag2", "bgrag", "ours")
_E5_SYSTEMS = ("bm25", "medrag", "lightrag", "bgrag", "ours")
REPEATS = 3


def _hash(value) -> str:
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def _settings(index, questions) -> dict:
    code = Path(__file__).resolve().parents[1]
    files = sorted((*code.glob("systems/*.py"), *code.glob("retrievers/*.py"),
                    code / "infra.py", code / "runner" / "harness.py",
                    code / "evals" / "e4_update.py", code / "evals" / "e5_conflict.py"))
    version = _hash([(str(path.relative_to(code)), sha256(path.read_bytes()).hexdigest()) for path in files])
    vendor = code.parent / "baseline" / "libs" / "path_rag" / "PathRAG"
    pathrag_code = _hash([(str(path.relative_to(vendor)), sha256(path.read_bytes()).hexdigest())
                          for path in sorted(vendor.rglob("*.py"))])
    qa = [(r.dataset, r.qid, r.question, tuple(r.choices.items()), r.answer, r.answer_text, r.context)
          for records in questions.values() for r in records]
    return {"corpus_fingerprint": index.corpus_fingerprint,
            "question_fingerprint": _hash([qa, load_multihop_custom()]), "generation_code": version,
            "native_pathrag_code": pathrag_code,
            "relay_endpoint_hash": sha256(API_BASE.encode()).hexdigest(), "generator_model": COMPLETION_MODEL,
            "embedding_model": MODEL, "embedding_dimensions": DIMENSIONS,
            "medcpt_comparator": "local article/query encoders, mean pooling, L2 normalization",
            "reranker": "BAAI/bge-reranker-v2-m3", "evidence_token_budget": CONTEXT_BUDGET_TOKENS,
            "evidence_encoding": EVIDENCE_ENCODING, "completion_max_tokens": 8192,
            "temperature": TEMPERATURE, "top_k": TOP_KS, "repeats": REPEATS}


def run(stages: tuple[str, ...] = STAGES, *, concurrency: int = 6) -> None:
    if not stages or set(stages) - set(STAGES + OPTIONAL_STAGES) or concurrency < 1:
        raise ValueError("Select valid QA stages and positive concurrency")
    os.environ.setdefault("HF_HUB_OFFLINE", "1")
    evidence_encoder()
    index = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    questions = load_mirage()
    protocol = _settings(index, {**questions, "medhopqa": load_medhopqa()})
    root = RESULTS / "shared_api_qa" / _hash(protocol)
    root.mkdir(parents=True, exist_ok=True)
    with (root / ".generation.lock").open("a") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        manifest = root / "protocol.json"
        tmp = manifest.with_suffix(".tmp")
        tmp.write_text(json.dumps(protocol, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        tmp.replace(manifest)
        generation = GenerationRun(root)
        print(f"[shared-qa] {root}", flush=True)
        qa = {"e1", "e3", "e3_custom"}.intersection(stages)
        if qa or "e4" in stages or "e5" in stages:
            systems = build_all_systems(index)
            if qa and not systems["medcpt"].available:
                raise RuntimeError("Shared-API QA requires a separate MedCPT article/query comparator")
            if get_reranker() is None:
                raise RuntimeError("Shared-API QA requires the fixed cross-encoder; no RRF fallback")
            systems["hybrid"].REQUIRE_RERANKER = True
            systems["medrag"].REQUIRE_RERANKER = True
            if "e1" in stages:
                run_e1(systems, datasets=questions, ks=TOP_KS, repeats=REPEATS, concurrency=concurrency, run=generation)
            if "e3" in stages:
                run_e3(systems, index, ks=TOP_KS, repeats=REPEATS, concurrency=concurrency, run=generation)
            if "e3_custom" in stages:
                run_e3_custom(systems, index, ks=TOP_KS, repeats=REPEATS, concurrency=concurrency, run=generation)
            if "e4" in stages:
                eval_update({name: systems[name] for name in _E4_SYSTEMS},
                            ks=TOP_KS, repeats=REPEATS, concurrency=concurrency, run=generation)
            if "e5" in stages:
                eval_conflict({name: systems[name] for name in _E5_SYSTEMS},
                              ks=TOP_KS, repeats=REPEATS, concurrency=concurrency, run=generation)
        if "e7" in stages:
            run_e7(index, ks=TOP_KS, repeats=REPEATS, concurrency=concurrency, run=generation)
        if "e7_controlled" in stages:
            variants = {"ours" if name == "ours_full" else name: system
                        for name, system in build_ablations(index).items()}
            eval_update(variants, ks=TOP_KS, repeats=REPEATS, concurrency=concurrency, run=generation,
                        output_dir=root / "e7" / "controlled_e4")
            eval_conflict(variants, ks=TOP_KS, repeats=REPEATS, concurrency=concurrency, run=generation,
                          output_dir=root / "e7" / "controlled_e5")
        if "p1_pathrag" in stages:
            from benchmark.medical.systems.pathrag_native import native_pathrag

            with native_pathrag(index, root) as pathrag:
                panel = {pathrag.NAME: pathrag}
                run_e1(panel, datasets=questions, ks=TOP_KS, repeats=REPEATS, concurrency=1, run=generation)
                run_e3(panel, index, ks=TOP_KS, repeats=REPEATS, concurrency=1, run=generation)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--stages", nargs="+", choices=STAGES + OPTIONAL_STAGES, default=STAGES)
    parser.add_argument("--concurrency", type=int, default=6)
    args = parser.parse_args()
    run(tuple(args.stages), concurrency=args.concurrency)

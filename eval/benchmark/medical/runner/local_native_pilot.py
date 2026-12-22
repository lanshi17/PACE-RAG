"""Offline CPU pilot. Keep prompts and retrieval fixed when varying decision gates."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import asdict, replace
from hashlib import file_digest, sha256
import json
from pathlib import Path

import numpy as np

from benchmark.medical.data_ops.corpus import qa_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.infra import CACHE_ROOT
from benchmark.medical.retrievers.base import CorpusIndex, RetrievalHit, _rrf_fuse
from benchmark.medical.retrievers.shared_api import SharedAPIIndex
from benchmark.medical.runner.harness import RESULTS, _record
from benchmark.medical.runner.replay_native_qa import summarize
from benchmark.medical.systems.baselines import MedCPTRAG
from benchmark.medical.systems.ours import NativeQA, OursPACE
from prenatal_rag.application.decision import ChoicePolicy, Fallback, Instruction


def _digest(value) -> str:
    return sha256(json.dumps(value, ensure_ascii=False).encode()).hexdigest()


def _retrieve(records, textbooks: bool, encoder):
    chunks = qa_corpus(textbooks=textbooks)
    # Use the shared corpus identity only. All retrieval here is local.
    index = SharedAPIIndex(chunks, cache_tag="native-pilot")
    manifest = {"corpus_sha256": index.corpus_fingerprint, "chunks": len(chunks)}
    ranked = {}
    for rec in records:
        key = _digest([manifest, rec.question, "bm25_16_medcpt_mean_rrf60_v1"])
        path = CACHE_ROOT / "native_pilot" / f"{key}.json"
        if path.exists():
            ranked[rec.qid] = [RetrievalHit(**h) for h in json.loads(path.read_text())]
            continue
        bm = index.bm25_retrieve(rec.question, 16)
        query = encoder._encode([rec.question], encoder._query_encoder)[0]
        sims = encoder._encode([h.text for h in bm], encoder._article_encoder) @ query
        dense = [replace(bm[i], score=float(sims[i]), rank=rank)
                 for rank, i in enumerate(np.argsort(-sims, kind="stable"))]
        hits = OursPACE.apply_version_filter(_rrf_fuse([bm, dense], rrf_k=60))[:5]
        path.parent.mkdir(exist_ok=True)
        path.write_text(json.dumps([asdict(h) for h in hits]))
        ranked[rec.qid] = hits
        print("retrieved", textbooks, rec.qid, flush=True)
    return manifest, ranked


class _Fixed(NativeQA):
    def __init__(self, hits, policy):
        super().__init__(None, policy)
        self.hits = hits

    def retrieve(self, query, k):
        hits = self.hits[:k]
        self.detect_conflicts(hits)
        return hits


def run(model_dir: Path, n: int):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch.set_num_threads(8)
    datasets = {**load_mirage(), "medhopqa": load_medhopqa()}
    records = [q for ds in datasets.values() for q in sorted(ds, key=lambda q: _digest(q.qid))[:n]]
    encoder = MedCPTRAG(CorpusIndex([]))
    if not encoder.available:
        raise RuntimeError("Local MedCPT required")
    panels = {name: _retrieve(records, name == "expanded", encoder) for name in ("base", "expanded")}
    del encoder
    tokenizer = AutoTokenizer.from_pretrained(model_dir, local_files_only=True)
    model = AutoModelForCausalLM.from_pretrained(model_dir, local_files_only=True, dtype=torch.float32).eval()
    with (model_dir / "model.safetensors").open("rb") as weights:
        fingerprint = file_digest(weights, "sha256").hexdigest()
    report = {
        "generator": model_dir.name, "weights_sha256": fingerprint,
        "selection": "first n by sha256(json(qid)) per dataset", "n_per_dataset": n,
        "retrieval": "BM25 top 16, local MedCPT within pool, RRF60 top 5",
        "generation": "CPU float32 greedy, 128 new tokens, reuse identical messages across gates",
        "external_requests": 0, "production_ready": False, "panels": {},
    }
    calls = 0

    def generate(messages):
        nonlocal calls
        key = _digest([fingerprint, tokenizer.chat_template, messages, report["generation"]])
        path = CACHE_ROOT / "native_pilot" / f"gen-{key}.json"
        if path.exists():
            return json.loads(path.read_text())
        inputs = tokenizer.apply_chat_template(messages, tokenize=True, add_generation_prompt=True,
                                               return_dict=True, return_tensors="pt")
        with torch.inference_mode():
            output = model.generate(**inputs, max_new_tokens=128, do_sample=False)
        calls += 1
        new = output[0, inputs["input_ids"].shape[1]:]
        raw = tokenizer.decode(new, skip_special_tokens=True) if len(new) < 128 or int(new[-1]) == tokenizer.eos_token_id else ""
        path.write_text(json.dumps(raw))
        return raw

    for name, (manifest, ranked) in panels.items():
        items = defaultdict(list)
        for rec in records:
            for instruction in (Instruction.EVIDENCE_ONLY, Instruction.CITE_IF_RELEVANT, Instruction.QUOTE):
                for require in (True, False):
                    policy = ChoicePolicy(instruction, require_citations=require)
                    system = _Fixed(ranked[rec.qid], policy)
                    out = system.answer_question(rec, 5, generate)
                    items[system.NAME].append(_record(system.NAME, rec, 5, 0, out, None))
            # A deterministic generator gives identical repeat votes. Use only one.
            system = _Fixed(ranked[rec.qid], ChoicePolicy(fallback=Fallback.SINGLE))
            out = system.answer_question(rec, 5, generate)
            items[system.NAME].append(_record(system.NAME, rec, 5, 0, out, None))
            print("generated", name, rec.qid, calls, flush=True)
        report["panels"][name] = {
            **manifest, "questions_with_textbooks": sum(any(h.source == "textbook" for h in hits)
                                                       for hits in ranked.values()),
            "questions": list(ranked),
            "cells": {k: summarize(v) for k, v in items.items()},
        }
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--model-dir", type=Path, required=True)
    parser.add_argument("--n", type=int, default=3)
    args = parser.parse_args()
    if args.n < 1:
        parser.error("--n must be positive")
    result = run(args.model_dir, args.n)
    output = RESULTS / "native_qa"
    output.mkdir(exist_ok=True)
    (output / f"pilot-{args.n}.json").write_text(json.dumps(result, indent=2) + "\n")

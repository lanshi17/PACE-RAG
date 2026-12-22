"""Score externally annotated MedHop proof chains against historical E3 context IDs."""

from __future__ import annotations

import argparse
from collections import defaultdict
from dataclasses import asdict
from hashlib import sha256
import json
from pathlib import Path
from statistics import mean
from tempfile import NamedTemporaryFile

from benchmark.medical.data_ops.corpus import Chunk, build_base_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa
from benchmark.medical.infra import TOP_KS
from benchmark.medical.runner.harness import RESULTS, _reusable
from benchmark.medical.stats import mean_ci, paired_bootstrap

OUT = RESULTS / "e3"
REPEATS = range(3)
METRICS = ("evidence_recall", "complete_evidence_recall")


def _load_chains(payload: dict, chunks: list[Chunk], qids: set[str]) -> dict[str, list[set[str]]]:
    digest = sha256()
    for chunk in chunks:
        digest.update(json.dumps((chunk.chunk_id, chunk.doc_id, chunk.text), ensure_ascii=False,
                                 separators=(",", ":")).encode() + b"\n")
    if payload["ordered_chunk_doc_text_sha256"] != digest.hexdigest():
        raise ValueError("Proof-chain annotations do not match the frozen corpus fingerprint")
    if not isinstance(payload.get("source"), str) or not payload["source"].strip():
        raise ValueError("Proof-chain annotations must identify their source")
    chunk_ids = {chunk.chunk_id for chunk in chunks}
    by_qid: dict[str, list[set[str]]] = {}
    for row in payload["annotations"]:
        qid = row["qid"]
        if qid not in qids or qid in by_qid:
            raise ValueError(f"Unknown or duplicate MedHop validation qid: {qid}")
        alternatives = row["chains"]
        if not isinstance(alternatives, list) or not alternatives:
            raise ValueError(f"Expected at least one proof chain for {qid}")
        chains = []
        for chain in alternatives:
            if not isinstance(chain, list) or not chain or any(not isinstance(cid, str) for cid in chain):
                raise ValueError(f"Expected a nonempty list of chunk IDs for {qid}")
            evidence = set(chain)
            if len(evidence) != len(chain) or evidence - chunk_ids:
                raise ValueError(f"Duplicate or unknown chunk in proof chain for {qid}")
            chains.append(evidence)
        by_qid[qid] = chains
    if not by_qid:
        raise ValueError("No proof-chain annotations supplied")
    return by_qid


def score_medhop_chains(annotation_path: Path, *, output: Path | None = None) -> dict:
    """Report coverage and chain recall without generating answers or rewriting E3."""
    if output is None:
        output = OUT / "proof_chain_sensitivity.json"
    source = OUT / "e3_raw.jsonl"
    if output.exists() or output.resolve() in {source.resolve(), annotation_path.resolve()}:
        raise FileExistsError(f"Refusing to overwrite {output}")
    data = annotation_path.read_bytes()
    payload = json.loads(data)
    chunks = build_base_corpus()
    qids = {rec.qid for rec in load_medhopqa()}
    chains = _load_chains(payload, chunks, qids)
    chunk_ids = {chunk.chunk_id for chunk in chunks}

    systems = set()
    seen = set()
    valid = defaultdict(dict)
    failures = defaultdict(int)
    with source.open(encoding="utf-8") as stream:
        for row in map(json.loads, stream):
            qid, system, k, repeat = (row[field] for field in ("qid", "system", "k", "repeat"))
            if row["dataset"] != "medhopqa" or qid not in qids or k not in TOP_KS or repeat not in REPEATS:
                continue
            systems.add(system)
            if qid not in chains:
                continue
            key = system, k, qid, repeat
            if key in seen:
                raise ValueError(f"Duplicate MedHop attempt: {key}")
            seen.add(key)
            if not _reusable(row):
                failures[system, k] += 1
                continue
            ids = row["context_ids"]
            retrieved = set(ids)
            if len(ids) > k or retrieved - chunk_ids:
                raise ValueError(f"Invalid or out-of-corpus context IDs: {key}")
            recall = max(len(retrieved & chain) / len(chain) for chain in chains[qid])
            valid[system, k][qid, repeat] = (recall, float(recall == 1))
    if not valid:
        raise ValueError("No valid scheduled attempts matched the supplied annotations")

    ordered = sorted(chains)
    target = len(chains) * len(REPEATS)
    cells = {}
    complete = {}
    for system in sorted(systems):
        for k in TOP_KS:
            attempts = valid[system, k]
            matched = [q for q in ordered if all((q, r) in attempts for r in REPEATS)]
            values = {metric: [mean(attempts[q, r][i] for r in REPEATS) for q in matched]
                      for i, metric in enumerate(METRICS)}
            failed = failures[system, k]
            cells[f"{system}|k{k}"] = {
                "valid_attempts": len(attempts), "failed_attempts": failed,
                "missing_attempts": target - len(attempts) - failed,
                "complete_questions": len(matched), "complete_on_annotated_subset": len(matched) == len(chains),
                **{metric: asdict(mean_ci(scores)) if scores else None for metric, scores in values.items()},
            }
            if len(matched) == len(chains):
                complete[system, k] = values

    paired = {f"{system}|k{k}": {metric: paired_bootstrap(complete["ours", k][metric], scores)
                               for metric, scores in values.items()}
              for (system, k), values in complete.items() if system != "ours" and ("ours", k) in complete}
    result = {
        "eval": "e3_medhop_annotated_proof_chain_sensitivity", "dataset": "medhopqa", "split": "validation",
        "annotation_source": payload["source"], "annotation_sha256": sha256(data).hexdigest(),
        "ordered_chunk_doc_text_sha256": payload["ordered_chunk_doc_text_sha256"],
        "annotated_questions": len(chains), "validation_questions": len(qids),
        "top_ks": TOP_KS, "repeats": len(REPEATS), "bootstrap_unit": "question",
        "scoring": "max recall across acceptable chains; complete if any chain is covered; uses logged context IDs",
        "cells": cells, "paired_ours_minus_baseline": paired,
    }
    output.parent.mkdir(parents=True, exist_ok=True)
    with NamedTemporaryFile(dir=output.parent, delete=False) as stream:
        tmp = Path(stream.name)
        try:
            stream.write((json.dumps(result, indent=2) + "\n").encode())
            stream.flush()
            output.hardlink_to(tmp)
        finally:
            tmp.unlink(missing_ok=True)
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--annotations", required=True, type=Path)
    parser.add_argument("--output", type=Path)
    args = parser.parse_args()
    result = score_medhop_chains(args.annotations, output=args.output)
    print(f"Scored logged evidence for {result['annotated_questions']}/{result['validation_questions']} annotated questions.")

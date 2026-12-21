"""Encode exposed R2 development texts on CPU. No service calls, answer generation, or model downloads."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import sys

import numpy as np

from benchmark.pace_research.design_followup import contract
from benchmark.pace_research.design_review.audit import (
    BASE,
    REPO,
    digest,
    read,
    require,
)
from benchmark.pace_research.design_review.sampling import fingerprint, text_key
from benchmark.qa.label_studio_review import _private_write
from prenatal_rag.evidence_store import EvidenceStore
from reme_pace_adapter.facets import plan_search_facets

PLAN = REPO / "docs/2026-12-21/v5/development-plan.md"
CACHE = REPO / "tmp/pace-r2-vector-local"
HUB = Path.home() / ".cache/huggingface/hub"
MODELS = {
    "bge": ("BAAI--bge-m3", "cls"),
    "qwen": ("Qwen--Qwen3-Embedding-0.6B", "lasttoken"),
}


def erased(question):
    value = re.sub(r"[一-鿿]", " ", question)
    require(value != question and value.strip(), "unsupported deletion control")
    return value


def queries():
    stems = [v["question"] for _, v in contract._variants()]
    originals = {q for s in stems for q in plan_search_facets(s)}
    controls = {erased(s) for s in stems}
    require(len(stems) == 27 and len(originals) == 41, "R2 search plan changed")
    return sorted(originals | controls)


def exposure_keys():
    keys, summary = contract.exposure_keys()
    added = {text_key(t) for t in queries()} - keys
    keys.update(added)
    return keys, {
        "prior_distinct_texts": summary["distinct_normalized_strings"],
        "additional_controls": len(added),
        "distinct_texts": summary["distinct_normalized_strings"] + len(added),
        "sorted_exclusion_keys_sha256": fingerprint(sorted(keys)),
        "semantic_independence_verified": False,
    }


def _file_digest(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def inputs():
    with EvidenceStore(BASE, read_only=True) as store:
        chunks = sorted(store.iter_chunks(), key=lambda c: c.anchor_id)
    anchors = [c.anchor_id for c in chunks]
    require(len(anchors) == len(set(anchors)) == 341, "index drift")
    search = queries()
    texts = [c.text for c in chunks] + search
    binding = {
        "plan_sha256": digest(PLAN),
        "store_sha256": digest(BASE / "evidence.sqlite3"),
        "texts_sha256": fingerprint([anchors, texts]),
        "anchors": len(anchors),
        "unique_query_texts_including_controls": len(search),
        "scope": "exposed_R2_input_only_no_generation_no_hidden_execution",
    }
    return anchors, search, texts, binding


def model_binding(directory, name):
    model, pooling = MODELS[name]
    files = [
        "config.json",
        "1_Pooling/config.json",
        "tokenizer.json",
        "tokenizer_config.json",
        "model.safetensors",
    ]
    files.extend(
        p
        for p in (
            "sentencepiece.bpe.model",
            "special_tokens_map.json",
            "merges.txt",
            "vocab.json",
        )
        if (directory / p).is_file()
    )
    config = read(directory / "1_Pooling/config.json")
    require(
        config["pooling_mode_" + ("cls_token" if pooling == "cls" else pooling)] is True
        and config["word_embedding_dimension"] == 1024,
        "unexpected pooling",
    )
    return {
        "encoder": model,
        "pooling": pooling,
        "model_files": {p: _file_digest(directory / p) for p in files},
    }


def _check(matrix, count):
    require(
        matrix.shape == (count, 1024)
        and matrix.dtype == np.float32
        and np.isfinite(matrix).all()
        and np.all(abs((matrix**2).sum(axis=1) - 1) < 1e-5),
        "incomplete, nonfinite, or unnormalized embedding rows",
    )


def build(name, directory=CACHE, hub=HUB):
    require(os.environ.get("HF_HUB_OFFLINE") == "1", "enable offline loading")
    import torch
    import transformers
    import huggingface_hub
    from transformers import AutoModel, AutoTokenizer

    anchors, _, texts, binding = inputs()
    target = directory / name
    target.mkdir(mode=0o700, parents=True, exist_ok=False)
    path = hub / ("models--" + MODELS[name][0])
    binding.update(model_binding(path, name))
    tokenizer = AutoTokenizer.from_pretrained(path, local_files_only=True)
    lengths = [len(x) for x in tokenizer(texts, truncation=False)["input_ids"]]
    require(
        min(lengths) > 0 and max(lengths) <= 8192 and tokenizer.padding_side == "right",
        "check length and padding policy",
    )
    model = AutoModel.from_pretrained(
        path, local_files_only=True, dtype=torch.float32
    ).eval()
    features = np.empty((len(texts), 1024), dtype=np.float32)
    # Sort by length to minimize right padding. No task prefixes or truncation.
    order = sorted(range(len(texts)), key=lengths.__getitem__)
    with torch.inference_mode():
        for start in range(0, len(order), 2):
            batch = order[start : start + 2]
            data = tokenizer(
                [texts[i] for i in batch],
                padding=True,
                truncation=False,
                return_tensors="pt",
            )
            require(
                data["attention_mask"].sum(dim=1).tolist()
                == [lengths[i] for i in batch],
                "tokenizer truncated or reordered a row",
            )
            hidden = model(**data).last_hidden_state
            positions = [
                0 if MODELS[name][1] == "cls" else lengths[i] - 1 for i in batch
            ]
            pooled = hidden[list(range(len(batch))), positions]
            features[batch] = (
                torch.nn.functional.normalize(pooled, dim=1).float().cpu().numpy()
            )
            if start % 50 == 0:
                print(name, start, len(order), file=sys.stderr, flush=True)
        # Verify that padding cannot move our readout onto a pad token.
        cosines = []
        for i in (order[0], order[len(order) // 2], order[-1]):
            row = model(
                **tokenizer([texts[i]], truncation=False, return_tensors="pt")
            ).last_hidden_state
            end = 0 if name == "bge" else -1
            vector = (
                torch.nn.functional.normalize(row[:, end], dim=1)
                .float()
                .cpu()
                .numpy()[0]
            )
            cosines.append(float(vector @ features[i]))
        require(min(cosines) > 0.9999, "batch sensitivity in encoder")
    _check(features, len(texts))
    require(inputs()[-1].items() <= binding.items(), "input drift during encoding")
    out = target / "vectors.npy"
    with out.open("xb") as f:
        np.save(f, features, allow_pickle=False)
    binding.update(
        {
            "versions": {
                "transformers": transformers.__version__,
                "torch": torch.__version__,
                "numpy": np.__version__,
                "huggingface_hub": huggingface_hub.__version__,
            },
            "cpu_threads": torch.get_num_threads(),
            "batch_size": 2,
            "dtype": "float32",
            "truncated": 0,
            "task_prefix": None,
            "single_row_checks_min_cosine": round(min(cosines), 7),
            "longest_anchor_tokens": max(lengths[: len(anchors)]),
            "longest_query_tokens": max(lengths[len(anchors) :]),
            "array_sha256": _file_digest(out),
        }
    )
    _private_write(
        target / "manifest.json",
        (json.dumps(binding, indent=2, sort_keys=True) + "\n").encode(),
    )
    return binding


def load(name, directory=CACHE):
    anchors, search, items, binding = inputs()
    target = directory / name
    meta = read(target / "manifest.json")
    path = target / "vectors.npy"
    require(
        binding.items() <= meta.items()
        and (meta["encoder"], meta["pooling"]) == MODELS[name]
        and meta["array_sha256"] == _file_digest(path)
        and meta["truncated"] == 0
        and meta["task_prefix"] is None
        and meta["single_row_checks_min_cosine"] > 0.9999,
        "wrong index, inputs or encoder",
    )
    with path.open("rb") as f:
        matrix = np.load(f, allow_pickle=False)
    _check(matrix, len(items))
    return (
        dict(zip(anchors, matrix[: len(anchors)], strict=True)),
        dict(zip(search, matrix[len(anchors) :], strict=True)),
        meta,
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("--output", type=Path, default=CACHE)
    parser.add_argument("--hub", type=Path, default=HUB)
    args = parser.parse_args()
    print(json.dumps(build(args.model, args.output, args.hub), indent=2))

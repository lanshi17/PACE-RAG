"""Validate the MedHopper system description against the concrete shipped implementation."""

from __future__ import annotations

import argparse
import ast
import csv
from hashlib import sha1, sha256
from io import StringIO
import json
import re
import unicodedata
from urllib.request import urlopen

from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.data_ops.multihop_dataset import load_multihop_custom

REVISION = "0f984c31a7caee77617b7a04cf51d4a2a68c1cd5"
RAW = f"https://raw.githubusercontent.com/RustT883/MedHopper/{REVISION}/"
ZENODO_URL = "https://doi.org/10.5281/zenodo.18825836"
_FILES = {
    "source": ("MedHop_ablate.py", "8e9a8080d3166d98acf556ed9c5ddff5bceac933"),
    "questions": ("MedHopQA_Test_Dataset_matched.csv", "3c2e083fd732cb37e0965cf80da611152e7253a3"),
    "full_seed42": ("ablations_test/MedHopQA_Test_Dataset_matched__full_pipeline__seed42.csv",
                    "5124e7d8f016794c216d5005c23ae10d97b25f15"),
}
EXPECTED = {
    "generator": ("OLLAMA_MODEL", "myaniu/qwen2.5-1m:7b"),
    "embedding": ("EMBED_MODEL", "abhinand/MedEmbed-small-v0.1"),
    "chroma": ("CHROMA_DIR", "./medrag_chroma_2"),
    "max_hops": ("MAX_HOPS", "3"),
    "loop_bound": ("MAX_REPAIR_STEPS", "3"),
}


def _fetch(label: str) -> tuple[bytes, dict]:
    path, expected_blob = _FILES[label]
    with urlopen(RAW + path, timeout=15) as response:
        body = response.read(2_000_000)
    blob = sha1(f"blob {len(body)}\0".encode() + body).hexdigest()
    if blob != expected_blob:
        raise ValueError(f"Unexpected Git blob for pinned MedHopper file {path}")
    return body, {"path": path, "git_blob_sha1": blob, "sha256": sha256(body).hexdigest()}


def _stem(text: str) -> str:
    return re.sub(r"[^\w]+", " ", unicodedata.normalize("NFKC", text).casefold()).strip()


def _questions(body: bytes, info: dict) -> dict[str, str]:
    reader = csv.DictReader(StringIO(body.decode("utf-8-sig")))
    rows = {}
    for row in reader:
        qid, stem = row["QIDX"], _stem(row["Question"])
        if not qid or not stem or qid in rows:
            raise ValueError(f"Missing or duplicate question key in {info['path']}: {qid}")
        rows[qid] = stem
    info.update(rows=len(rows), columns=reader.fieldnames, unique_normalized_stems=len(set(rows.values())))
    return rows


def audit_medhopper() -> dict:
    script, script_info = _fetch("source")
    constants = {target.id: str(node.value.value) for node in ast.parse(script).body
                 if isinstance(node, ast.Assign) and isinstance(node.value, ast.Constant)
                 for target in node.targets if isinstance(target, ast.Name)}
    checks = [{"control": name, "constant": constant, "upstream_value": constants.get(constant),
               "expected": expected, "matches_published_default": constants.get(constant) == expected}
              for name, (constant, expected) in EXPECTED.items()]
    inputs, input_info = _fetch("questions")
    outputs, output_info = _fetch("full_seed42")
    source = _questions(inputs, input_info)
    full = _questions(outputs, output_info)
    matched_ids = sum(full.get(qid) == stem for qid, stem in source.items())
    published_stems = {"matched_input": set(source.values()), "full_seed42_output": set(full.values())}
    local_stems = {name: [_stem(r.question) for r in records]
                   for name, records in {**load_mirage(), "qangaroo_medhop_validation": load_medhopqa()}.items()}
    local_stems["custom_multihop"] = [_stem(row["question"]) for row in load_multihop_custom()]
    overlap = {name: {"local_rows": len(stems), **{scope: sum(stem in other for stem in stems)
                                                  for scope, other in published_stems.items()}}
               for name, stems in local_stems.items()}
    return {"system": "MedHopper", "paper": "https://pubmed.ncbi.nlm.nih.gov/42594270/",
            "code": "https://github.com/RustT883/MedHopper", "release": ZENODO_URL,
            "revision": REVISION, "artifact": RAW + script_info["path"], "source_blob": script_info,
            "checks": checks, "published_defaults_verified": all(check["matches_published_default"] for check in checks),
            "matches_benchmark_uniform_controls": False,
            "integration_status": "upstream_incompatible_without_adaptation", "not_run_in_medical_matrix": True,
            "published_result_alignment": {"matched_questions": input_info, "full_seed42": output_info,
                                           "matched_input_ids_with_same_output_stem": matched_ids,
                                           "match_rule": "exact question stem after NFKC, case folding, and punctuation/whitespace normalization",
                                           "local_overlap": overlap}}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    print(json.dumps(audit_medhopper(), indent=2))


if __name__ == "__main__":
    main()

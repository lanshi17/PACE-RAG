"""Validate the MedHopper system description against the concrete shipped implementation."""

from __future__ import annotations

import argparse
import json
import urllib.request

from benchmark.medical.runner.harness import RESULTS

SOURCE = "https://api.github.com/repos/RustT883/MedHopper/contents/MedHop_ablate.py"
ZENODO_URL = "https://doi.org/10.5281/zenodo.18825836"
EXPECTED = {
    "generator": ("OLLAMA_MODEL", "myaniu/qwen2.5-1m:7b"),
    "embedding": ("EMBED_MODEL", "abhinand/MedEmbed-small-v0.1"),
    "chroma": ("CHROMA_DIR", "./medrag_chroma_2"),
    "max_hops": ("MAX_HOPS", "3"),
    "loop_bound": ("MAX_REPAIR_STEPS", "3"),
}
OUT = RESULTS / "p1_systems"


def audit_medhopper() -> dict:
    OUT.mkdir(parents=True, exist_ok=True)
    script_url = json.loads(urllib.request.urlopen(SOURCE, timeout=8).read())["download_url"]
    script = urllib.request.urlopen(script_url, timeout=10).read().decode("utf-8")
    checks = []
    for name, (constant, expected) in EXPECTED.items():
        value = next((line.split("=", 1)[1].strip().strip("'\"") for line in script.splitlines()
                      if line.strip().startswith(f"{constant} =")), None)
        checks.append({"control": name, "constant": constant, "upstream_value": value,
                       "expected": expected, "matches_published_default": value == expected})
    result = {"system": "MedHopper", "paper": "https://pubmed.ncbi.nlm.nih.gov/42594270/",
              "code": "https://github.com/RustT883/MedHopper", "release": ZENODO_URL,
              "artifact": script_url, "checks": checks,
              "uniform_controls_match": all(check["matches_published_default"] for check in checks),
              "integration_status": "upstream_incompatible_without_adaptation",
              "not_run_in_medical_matrix": True}
    (OUT / "medhopper_upstream.json").write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args()
    result = audit_medhopper()
    print(f"MedHopper upstream controls verified: {result['uniform_controls_match']}")


if __name__ == "__main__":
    main()

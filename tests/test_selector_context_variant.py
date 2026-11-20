from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from benchmark.pace_research.evidence_budget import evidence_cost
from benchmark.pace_research.selector_context_variant import (
    derive_fragment_grouped_comparison,
    derive_no_diversity_comparison,
)


def _write_json(path: Path, value) -> None:
    path.write_text(json.dumps(value, ensure_ascii=False), encoding="utf-8")


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _fixture(tmp_path: Path) -> dict[str, Path]:
    texts = {"10": "direct evidence alpha", "11": "direct evidence beta", "12": "direct evidence gamma"}
    pool = {"key": "test-pool", "anchor_text": texts}
    pool_path = tmp_path / "pool.json"
    _write_json(pool_path, pool)
    manifest = [
        {"anchor_id": int(anchor_id), "source_id": f"S{anchor_id}", "text_sha256": hashlib.sha256(text.encode()).hexdigest()}
        for anchor_id, text in texts.items()
    ]
    manifest_path = tmp_path / "manifest.json"
    _write_json(manifest_path, manifest)
    base_path = tmp_path / "base-comparison.json"
    _write_json(
        base_path,
        {
            "materials": {"dataset_sha256": "dataset-sha"},
            "records": [
                {"question_id": "Q1", "systems": {"ReMe_expanded_ordered_pack": {"selected_anchor_ids": [1, 2]}}},
                {"question_id": "Q2", "systems": {"ReMe_expanded_ordered_pack": {"selected_anchor_ids": [3]}}},
            ],
        },
    )
    common_path = tmp_path / "common-budget.json"
    common_rows = []
    for qid, ids in (("Q1", [10, 11]), ("Q2", [12])):
        selected = [
            {"anchor_id": anchor_id, "source_id": f"S{anchor_id}", "text": texts[str(anchor_id)]}
            for anchor_id in ids
        ]
        common_rows.append(
            {
                "question_id": qid,
                "systems": {
                    "PACE_v5_no_diversity": {
                        "selected_anchor_ids": ids,
                        "selected_sources": [item["source_id"] for item in selected],
                        "used_tokens": sum(evidence_cost(item["text"], item["source_id"]) for item in selected),
                        "within_budget": True,
                    }
                },
            }
        )
    _write_json(
        common_path,
        {
            "materials": {
                "dataset_sha256": "dataset-sha",
                "v5_pool_sha256": _sha(pool_path),
                "reme_anchor_manifest_sha256": _sha(manifest_path),
            },
            "summary": {"PACE_v5_no_diversity": {"mean_selected": 1.5}},
            "records": common_rows,
        },
    )
    baseline_cases_path = tmp_path / "baseline-cases.jsonl"
    baseline_cases_path.write_text(
        "".join(
            json.dumps(row) + "\n"
            for row in (
                {"question_id": "Q1", "systems": {"ReMe": [{"anchor_id": 1}, {"anchor_id": 2}]}},
                {"question_id": "Q2", "systems": {"ReMe": [{"anchor_id": 3}]}},
            )
        ),
        encoding="utf-8",
    )
    return {
        "base": base_path,
        "common": common_path,
        "pool": pool_path,
        "manifest": manifest_path,
        "baseline_cases": baseline_cases_path,
    }


def _derive(paths: dict[str, Path], out_path: Path | None = None):
    return derive_no_diversity_comparison(
        base_comparison_path=paths["base"],
        common_budget_path=paths["common"],
        pool_path=paths["pool"],
        anchor_manifest_path=paths["manifest"],
        baseline_cases_path=paths["baseline_cases"],
        out_path=out_path,
    )


def test_derivation_uses_frozen_baseline_reme_and_no_diversity_pace_context(tmp_path):
    paths = _fixture(tmp_path)
    output_path = tmp_path / "derived.json"

    payload = _derive(paths, output_path)

    assert payload["status"] == "validated"
    assert payload["records"][0]["systems"]["ReMe_expanded_ordered_pack"]["selected_anchor_ids"] == [1, 2]
    fragments = payload["records"][0]["pace_selector"]["selected_fragments"]
    assert [item["anchor_id"] for item in fragments] == [10, 11]
    assert [item["text"] for item in fragments] == ["direct evidence alpha", "direct evidence beta"]
    assert json.loads(output_path.read_text())["materials"]["dataset_sha256"] == "dataset-sha"


def test_derivation_rejects_baseline_reme_context_drift(tmp_path):
    paths = _fixture(tmp_path)
    cases = [json.loads(line) for line in paths["baseline_cases"].read_text().splitlines()]
    cases[0]["systems"]["ReMe"] = [{"anchor_id": 99}]
    paths["baseline_cases"].write_text("".join(json.dumps(row) + "\n" for row in cases))

    with pytest.raises(ValueError, match="ReMe context differs"):
        _derive(paths)


def test_derivation_rejects_stale_pool_hash(tmp_path):
    paths = _fixture(tmp_path)
    common = json.loads(paths["common"].read_text())
    common["materials"]["v5_pool_sha256"] = "stale"
    _write_json(paths["common"], common)

    with pytest.raises(ValueError, match="pool hash"):
        _derive(paths)


def test_derivation_rejects_anchor_source_mismatch(tmp_path):
    paths = _fixture(tmp_path)
    common = json.loads(paths["common"].read_text())
    common["records"][0]["systems"]["PACE_v5_no_diversity"]["selected_sources"][0] = "wrong-source"
    _write_json(paths["common"], common)

    with pytest.raises(ValueError, match="selected source IDs"):
        _derive(paths)


def test_derivation_rejects_context_over_token_budget(tmp_path):
    paths = _fixture(tmp_path)
    pool = json.loads(paths["pool"].read_text())
    long_text = "word " * 10000
    pool["anchor_text"]["10"] = long_text
    _write_json(paths["pool"], pool)
    manifest = json.loads(paths["manifest"].read_text())
    manifest[0]["text_sha256"] = hashlib.sha256(long_text.encode()).hexdigest()
    _write_json(paths["manifest"], manifest)
    common = json.loads(paths["common"].read_text())
    common["materials"]["v5_pool_sha256"] = _sha(paths["pool"])
    common["materials"]["reme_anchor_manifest_sha256"] = _sha(paths["manifest"])
    common["records"][0]["systems"]["PACE_v5_no_diversity"]["used_tokens"] = (
        evidence_cost(long_text, "S10") + evidence_cost("direct evidence beta", "S11")
    )
    _write_json(paths["common"], common)

    with pytest.raises(ValueError, match="token budget"):
        _derive(paths)


def test_fragment_grouped_derivation_preserves_selection_and_hash(tmp_path):
    paths = _fixture(tmp_path)
    base = json.loads(paths["base"].read_text())
    for row in base["records"]:
        row["pace_selector"] = {
            "selected_fragments": [
                {"anchor_id": 10, "fragment_id": "10:1", "source_id": "S10", "text": "part two"},
                {"anchor_id": 10, "fragment_id": "10:0", "source_id": "S10", "text": "part one"},
            ]
        }
    _write_json(paths["base"], {**base, "records": base["records"] + [{"question_id": "Q3"}]})
    with pytest.raises(ValueError, match="50 questions"):
        derive_fragment_grouped_comparison(base_comparison_path=paths["base"])

    template = base["records"][0]
    base["records"] = [{**template, "question_id": f"Q{i:02d}"} for i in range(50)]
    _write_json(paths["base"], base)
    payload = derive_fragment_grouped_comparison(base_comparison_path=paths["base"])
    assert payload["selection_unchanged"] is True
    assert payload["selected_fragment_count"] == 100


def test_fragment_grouped_derivation_rejects_malformed_fragment_id(tmp_path):
    paths = _fixture(tmp_path)
    base = json.loads(paths["base"].read_text())
    base["records"] = base["records"] * 25
    for row in base["records"]:
        row["pace_selector"] = {"selected_fragments": [{"anchor_id": 10, "fragment_id": "bad", "source_id": "S10", "text": "x"}]}
    _write_json(paths["base"], base)
    with pytest.raises(ValueError, match="fragment ID is malformed"):
        derive_fragment_grouped_comparison(base_comparison_path=paths["base"])

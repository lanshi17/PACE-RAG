from __future__ import annotations

import json

import pytest

from benchmark.pace_research import pace_eval
from benchmark.pace_research.snapshot_wide_candidates import (
    DEFAULT_EVIDENCE_STORE,
    DEFAULT_LIGHT_RAG,
)
from benchmark.pace_research.vector_policy import (
    SOURCE_COORD_IMPL_VERSION,
    SOURCE_COORD_POLICY_VERSION,
)


def _key() -> dict[str, str]:
    return {
        "vdb_chunks.json": pace_eval._sha256(DEFAULT_LIGHT_RAG / "vdb_chunks.json"),
        "evidence.sqlite3": pace_eval._sha256(DEFAULT_EVIDENCE_STORE / "evidence.sqlite3"),
        "policy": SOURCE_COORD_POLICY_VERSION,
        "impl": SOURCE_COORD_IMPL_VERSION,
    }


def test_pool_override_loads_only_hash_bound_material(tmp_path) -> None:
    path = tmp_path / "pool.json"
    path.write_text(
        json.dumps(
            {
                "key": _key(),
                "anchor_text": {"1": "source evidence"},
                "vectors": {"1": [1.0, 0.0]},
                "legacy_vectors": {},
                "pool_report": {"policy_version": SOURCE_COORD_POLICY_VERSION},
            }
        ),
        encoding="utf-8",
    )
    inputs, status = pace_eval._load_pool_override(path)
    assert inputs.vectors == {1: [1.0, 0.0]}
    assert inputs.anchor_text == {1: "source evidence"}
    assert status["status"] == "experimental_override"
    assert status["sha256"] == pace_eval._sha256(path)


def test_pool_override_rejects_stale_policy_or_missing_anchor_text(tmp_path) -> None:
    path = tmp_path / "pool.json"
    payload = {
        "key": {**_key(), "impl": "stale-impl"},
        "anchor_text": {"1": "source evidence"},
        "vectors": {"1": [1.0, 0.0]},
        "legacy_vectors": {},
        "pool_report": {},
    }
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="key"):
        pace_eval._load_pool_override(path)

    payload["key"] = _key()
    payload["anchor_text"] = {}
    path.write_text(json.dumps(payload), encoding="utf-8")
    with pytest.raises(ValueError, match="锚点文本"):
        pace_eval._load_pool_override(path)

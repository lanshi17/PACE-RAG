from __future__ import annotations

import hashlib
import json

import pytest

from benchmark.pace_research.facet_embedding_cache import _load_base_vectors


def test_load_base_vectors_requires_matching_cases_model_and_complete_vectors(tmp_path) -> None:
    cases = tmp_path / "cases.jsonl"
    cases.write_text('{"question_id":"Q1","question":"What is measured?"}\n')
    cache = tmp_path / "base.json"
    cases_sha = hashlib.sha256(cases.read_bytes()).hexdigest()
    cache.write_text(json.dumps({
        "cases_sha256": cases_sha,
        "model": "text-embedding-3-large",
        "dimensions": 3,
        "facets": [{"facet_id": "a", "text": "What is measured?"}],
        "vectors": {"a": "encoded"},
    }))

    assert _load_base_vectors(cache, cases_path=cases, model="text-embedding-3-large", dimensions=3) == {"a": "encoded"}

    bad = json.loads(cache.read_text())
    bad["vectors"] = {}
    cache.write_text(json.dumps(bad))
    with pytest.raises(ValueError, match="without vectors"):
        _load_base_vectors(cache, cases_path=cases, model="text-embedding-3-large", dimensions=3)


def test_load_base_vectors_rejects_different_frozen_cases(tmp_path) -> None:
    cases = tmp_path / "cases.jsonl"
    cases.write_text('{"question_id":"Q1","question":"Changed"}\n')
    cache = tmp_path / "base.json"
    cache.write_text(json.dumps({
        "cases_sha256": "wrong",
        "model": "text-embedding-3-large",
        "dimensions": 3,
        "facets": [],
        "vectors": {},
    }))
    with pytest.raises(ValueError, match="different frozen cases"):
        _load_base_vectors(cache, cases_path=cases, model="text-embedding-3-large", dimensions=3)

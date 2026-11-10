"""离线重跑的轻量部件测试（不触发 50 题全量）。"""

from __future__ import annotations

import json

import pytest

from benchmark.pace_research import pool_cache


def _fake_pool_inputs():
    from benchmark.pace_research.pool_inputs import PoolInputs

    return PoolInputs(
        anchor_text={1: "文本一", 2: "文本二"},
        vectors={1: [1.0, 0.0], 2: [0.0, 1.0]},
        legacy_vectors={1: [0.5, 0.5]},
        pool_report={"n_verified": 2},
    )


def test_pool_cache_roundtrip_and_stale_detection(tmp_path, monkeypatch) -> None:
    calls = []

    def fake_load():
        calls.append(1)
        return _fake_pool_inputs()

    monkeypatch.setattr(pool_cache, "load_pool_inputs", fake_load)
    cache = tmp_path / "cache.json"

    payload, status = pool_cache.load_pool_inputs_cached(cache)
    assert status == "cache_created"
    assert len(calls) == 1
    assert payload.anchor_text == {1: "文本一", 2: "文本二"}

    payload2, status2 = pool_cache.load_pool_inputs_cached(cache)
    assert status2 == "cache_hit"
    assert len(calls) == 1
    assert payload2.vectors == payload.vectors

    raw = json.loads(cache.read_text(encoding="utf-8"))
    raw["key"]["impl"] = "stale"
    cache.write_text(json.dumps(raw), encoding="utf-8")
    _, status3 = pool_cache.load_pool_inputs_cached(cache)
    assert status3 == "cache_stale"
    assert len(calls) == 2

    _, status4 = pool_cache.load_pool_inputs_cached(cache, refresh=True)
    assert status4 == "cache_created"
    assert len(calls) == 3


def test_cache_key_includes_material_and_policy() -> None:
    key = pool_cache.cache_key()
    assert set(key) == {"vdb_chunks.json", "evidence.sqlite3", "policy", "impl"}
    assert key["policy"] == "mfv-policy-20261016-v1"


def test_small_pool_gap_report_uses_fused_order() -> None:
    from benchmark.pace_research.pace_core02_offline import (
        DEFAULT_SNAPSHOT,
        _small_pool_gap,
    )
    from benchmark.pace_research.snapshot_wide_candidates import DEFAULT_DATASET
    from benchmark.pace_research.pool_inputs import load_pool_inputs

    # 复用已缓存的池文本，避免再次计算向量政策。
    from benchmark.pace_research.pool_cache import load_pool_inputs_cached
    from benchmark.pace_research.pace_core02_offline import DEFAULT_CACHE

    inputs, _ = load_pool_inputs_cached(DEFAULT_CACHE)
    rows = [
        json.loads(line)
        for line in (DEFAULT_SNAPSHOT / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    questions = {
        q["question_id"]: q for q in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))
    }
    reports = _small_pool_gap(rows, inputs.anchor_text, questions)
    assert len(reports) == 4
    assert {report["regime"] for report in reports} == {"loose", "tight"}
    for report in reports:
        assert report["n_candidates"] > 0
        assert report["gap"] >= -1e-9
        assert report["n_feasible"] >= 2  # 含空集
        assert report["exact_objective"] >= report["greedy_objective"] - 1e-9

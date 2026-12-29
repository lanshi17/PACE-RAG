"""DATA-02：严格加载、关系索引、真实版本家族与运行绑定。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from prenatal_rag.evidence.metadata import MetadataError, load_metadata
from prenatal_rag.evidence_store import EvidenceStore

DATA = Path("eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata")


@pytest.fixture(scope="module")
def store():
    handle = EvidenceStore("eval/src/benchmark/data/evidence_store", read_only=True)
    yield handle
    handle.close()


def _copy_sidecar(tmp_path: Path) -> Path:
    for name in (
        "schema.json",
        "anchor-metadata.jsonl",
        "relations.jsonl",
        "comparison-config.json",
    ):
        (tmp_path / name).write_bytes((DATA / name).read_bytes())
    return tmp_path


def test_family_identity_and_relation_index(store) -> None:
    index = load_metadata(DATA, store=store)
    assert index.version_for("ISUOG_2005_basic-cardiac-screening", 420)["target_source_id"] == (
        "ISUOG-Practice-Guidelines-sonographic-screening-fetal-heart"
    )
    assert index.version_for(
        "ISUOG-Practice-Guidelines-sonographic-screening-fetal-heart", 291
    )["target_source_id"] == "ISUOG-fetal-cardiac-screening-2023"
    assert index.version_for("ISUOG-cns-2020", 515) is None
    groups = index.comparison_requirements()
    assert groups["pu-l3-026"][0] == frozenset({"isuog", "china"})
    assert groups["pu-l3-026"][1] is False


def test_relation_only_index_affects_old_source_without_anchor_field(store) -> None:
    index = load_metadata(DATA, store=store)
    relation = index.version_for("ISUOG_2005_basic-cardiac-screening", 420)
    assert relation and relation["scope"] == "whole_source"
    # 未在锚点记录里重复声明 version，也能从关系索引命中
    raw = next(
        json.loads(line)
        for line in (DATA / "anchor-metadata.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip() and json.loads(line)["source_id"] == "ISUOG_2005_basic-cardiac-screening"
    )
    assert "version" not in raw or raw.get("version") is None


def test_reviewed_unknown_stays_unknown(store) -> None:
    index = load_metadata(DATA, store=store)
    unknown = [a for a in index.anchors.values() if a.role_status == "reviewed_unknown"]
    assert unknown
    for item in unknown:
        roles, status = index.role_for(item.source_id, item.anchor_id)
        assert roles == ()
        assert status == "reviewed_unknown"


def test_explicit_bool_and_unknown_field_rejected(tmp_path, store) -> None:
    _copy_sidecar(tmp_path)
    lines = [
        json.loads(line)
        for line in (tmp_path / "anchor-metadata.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    lines[0]["annotation"]["expert_reviewed"] = "false"
    (tmp_path / "anchor-metadata.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in lines) + "\n", encoding="utf-8"
    )
    with pytest.raises(MetadataError, match="bool"):
        load_metadata(tmp_path, store=store)

    lines[0]["annotation"]["expert_reviewed"] = False
    lines[0]["extra_field"] = 1
    (tmp_path / "anchor-metadata.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in lines) + "\n", encoding="utf-8"
    )
    with pytest.raises(MetadataError, match="未知字段"):
        load_metadata(tmp_path, store=store)


def test_invalid_role_and_verified_without_basis_rejected(tmp_path, store) -> None:
    _copy_sidecar(tmp_path)
    anchors = [
        json.loads(line)
        for line in (tmp_path / "anchor-metadata.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    anchors[0]["roles"] = ["unsupported-role"]
    (tmp_path / "anchor-metadata.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in anchors) + "\n", encoding="utf-8"
    )
    with pytest.raises(MetadataError, match="roles"):
        load_metadata(tmp_path, store=store)

    _copy_sidecar(tmp_path)
    rels = [
        json.loads(line)
        for line in (tmp_path / "relations.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    target = next(r for r in rels if r["relation_id"] == "isuog-cardiac-2013-superseded-by-2023")
    target["basis"] = None
    (tmp_path / "relations.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rels) + "\n", encoding="utf-8"
    )
    with pytest.raises(MetadataError, match="依据"):
        load_metadata(tmp_path, store=store)


def test_verified_in_corpus_with_missing_source_rejected(tmp_path, store) -> None:
    _copy_sidecar(tmp_path)
    rels = [
        json.loads(line)
        for line in (tmp_path / "relations.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    target = next(r for r in rels if r["relation_id"] == "isuog-cardiac-2013-superseded-by-2023")
    target["old_side"] = {"source_id": "NOT-IN-CORPUS", "in_corpus": True}
    (tmp_path / "relations.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rels) + "\n", encoding="utf-8"
    )
    with pytest.raises(MetadataError, match="不在语料|不匹配"):
        load_metadata(tmp_path, store=store)


def test_duplicate_relation_id_rejected(tmp_path, store) -> None:
    _copy_sidecar(tmp_path)
    lines = (tmp_path / "relations.jsonl").read_text(encoding="utf-8").splitlines()
    rels = [json.loads(line) for line in lines if line.strip()]
    rels.append(copy.deepcopy(rels[0]))
    (tmp_path / "relations.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in rels) + "\n", encoding="utf-8"
    )
    with pytest.raises(MetadataError, match="重复关系"):
        load_metadata(tmp_path, store=store)


def test_version_family_e2e_statuses() -> None:
    payload = json.loads((DATA.parent / "version-family-e2e.json").read_text(encoding="utf-8"))
    cases = payload["cases"]
    assert cases["head_291_533"]["version"]["status"] == "stale_only"
    assert cases["body_291_534"]["version"]["status"] == "stale_only"
    assert cases["head_420_292"]["version"]["status"] == "stale_only"
    assert cases["mixed_291_534"]["version"]["status"] == "mixed_comparison"
    assert cases["mixed_420_292"]["version"]["status"] == "mixed_comparison"
    roles = cases["reviewed_unknown"]["roles"]
    assert roles and all(not value for value in roles.values())


def test_offline_replay_budget_and_unknown_ratio() -> None:
    summary = json.loads((DATA.parent / "offline" / "summary.json").read_text(encoding="utf-8"))
    assert summary["all_within_budget"] is True
    assert summary["max_evidence_tokens"] <= 8192
    assert summary["role_status_counts"]["reviewed_verified"] > 0
    assert summary["role_status_counts"]["unreviewed"] > 0
    assert summary["comparison_status_counts"]["incomplete"] == 3


def test_gate_rejects_metadata_drift_and_override(tmp_path, store) -> None:
    from benchmark.pace_research.run_gate import GateError, build_record, verify_run_gate

    report = Path("eval/src/benchmark/results/pace_research/metering/pytest-report-20261029-data02.txt")
    if not report.exists():
        pytest.skip("需要先生成测试报告")
    import hashlib

    import hashlib as _hash

    binding = {
        "version": "pace-metadata-20261030-v3",
        "dir": str(DATA),
        "files": {
            name: _hash.sha256((DATA / name).read_bytes()).hexdigest()
            for name in (
                "schema.json",
                "anchor-metadata.jsonl",
                "relations.jsonl",
                "comparison-config.json",
                "source-family-review.json",
                "source-catalog.jsonl",
                "role-review-corrections.jsonl",
                "coverage.json",
            )
        },
        "source_text_sha256": {},
        "family_review_sha256": _hash.sha256(
            (DATA / "source-family-review.json").read_bytes()
        ).hexdigest(),
    }
    spec = {
        "batch_id": "gate-data02",
        "question_ids": ["PU-L4-001"],
        "safety_question_ids": ["PU-L4-001"],
        "arms": ["P", "A11", "S_mmr"],
        "k": 16,
        "token_budget": 8192,
        "max_per_source": 2,
        "mmr_lambda": 0.7,
        "repeats": 1,
        "gen_model": "gpt-5",
        "judge_model": "gpt-5",
        "provider": "openai",
        "api_base": "http://127.0.0.1:1/v1",
        "endpoints": {
            "generate": {"method": "POST", "path": "/v1/responses"},
            "judge": {"method": "POST", "path": "/v1/responses"},
        },
        "gen_max_output_tokens": 4096,
        "judge_max_output_tokens": 4096,
        "message_overhead_tokens": 16,
        "planned_requests": 9,
        "cost_cap_usd": 1.0,
        "prices": {"input": 1.25, "cached_input": 0.125, "output": 10.0, "tier": "Standard"},
        "safety_judge": True,
        "local_fixture": True,
        "metadata": binding,
    }
    local = {
        "report_path": str(report.resolve()),
        "report_sha256": hashlib.sha256(report.read_bytes()).hexdigest(),
        "exit_code": 0,
        "completed_at": "2026-10-30T12:00:00+08:00",
    }
    record = build_record(
        spec=spec,
        local_acceptance=local,
        pool_cache=Path("eval/src/benchmark/results/pace_research/core/pace-core02-20261029-v1/pool-cache.json"),
        policy={"policy": "mfv-policy-20261016-v1", "impl": "mfv-impl-20261019-v1"},
    )
    path = tmp_path / "acc.json"
    path.write_text(json.dumps(record), encoding="utf-8")
    verify_run_gate(
        acceptance_path=path,
        spec=spec,
        pool_cache=Path("eval/src/benchmark/results/pace_research/core/pace-core02-20261029-v1/pool-cache.json"),
    )
    with pytest.raises(GateError, match="metadata_dir"):
        verify_run_gate(
            acceptance_path=path,
            spec=spec,
            pool_cache=Path("eval/src/benchmark/results/pace_research/core/pace-core02-20261029-v1/pool-cache.json"),
            metadata_dir=tmp_path,
        )
    bad = copy.deepcopy(spec)
    bad["metadata"]["files"]["anchor-metadata.jsonl"] = "0" * 64
    with pytest.raises(GateError, match="spec"):
        verify_run_gate(
            acceptance_path=path,
            spec=bad,
            pool_cache=Path("eval/src/benchmark/results/pace_research/core/pace-core02-20261029-v1/pool-cache.json"),
        )

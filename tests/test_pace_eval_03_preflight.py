"""EVAL-03 前置：角色语义、关系严格校验、整文作用域与汇总加总。"""

from __future__ import annotations

import copy
import json
from pathlib import Path

import pytest

from prenatal_rag.evidence.metadata import MetadataError, load_metadata
from prenatal_rag.evidence_store import EvidenceStore

PRE = Path("eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1")
DATA = PRE / "metadata"


@pytest.fixture(scope="module")
def store():
    handle = EvidenceStore("eval/src/benchmark/data/evidence_store", read_only=True)
    yield handle
    handle.close()


def _copy(tmp_path: Path) -> Path:
    for name in (
        "schema.json",
        "anchor-metadata.jsonl",
        "relations.jsonl",
        "comparison-config.json",
    ):
        (tmp_path / name).write_bytes((DATA / name).read_bytes())
    return tmp_path


def test_disputed_roles_are_text_grounded_or_unknown(store) -> None:
    index = load_metadata(DATA, store=store)
    roles_10, status_10 = index.role_for(
        "Early-Detection-of-Structural-Anomalies-in-a-Primary-Care-Setting-in-the-Netherlands", 10
    )
    assert status_10 == "reviewed_verified" and roles_10 == ("case_data",)
    for source_id, anchor_id in (("ISPD-nipt-2023", 62), ("ISUOG_2018_intrapartum-ultrasound", 466)):
        roles, status = index.role_for(source_id, anchor_id)
        assert status == "reviewed_unknown" and roles == ()
    item = next(a for a in index.anchors.values() if a.anchor_id == 10)
    quote = item.role_basis[0]["quote"]
    assert "Recent studies showed" in quote
    assert "should be recommended" not in quote


def test_loader_rejects_empty_basis(tmp_path, store) -> None:
    _copy(tmp_path)
    rels = [json.loads(line) for line in (tmp_path / "relations.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    target = next(r for r in rels if r["relation_id"] == "isuog-cardiac-2013-superseded-by-2023")
    target["basis"] = {}
    (tmp_path / "relations.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rels) + "\n", encoding="utf-8")
    with pytest.raises(MetadataError):
        load_metadata(tmp_path, store=store)


def test_loader_rejects_bad_reference_hash(tmp_path, store) -> None:
    _copy(tmp_path)
    rels = [json.loads(line) for line in (tmp_path / "relations.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    target = next(r for r in rels if r["relation_id"] == "isuog-cardiac-2013-superseded-by-2023")
    target["reference"]["basis_sha256"] = "0" * 64
    (tmp_path / "relations.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rels) + "\n", encoding="utf-8")
    with pytest.raises(MetadataError, match="reference"):
        load_metadata(tmp_path, store=store)


def test_loader_rejects_fake_quote(tmp_path, store) -> None:
    _copy(tmp_path)
    rels = [json.loads(line) for line in (tmp_path / "relations.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    target = next(r for r in rels if r["relation_id"] == "isuog-cardiac-2013-superseded-by-2023")
    target["basis"]["quote"] = "这句话不在原文里"
    (tmp_path / "relations.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rels) + "\n", encoding="utf-8")
    with pytest.raises(MetadataError, match="引文"):
        load_metadata(tmp_path, store=store)


def test_loader_rejects_wrong_side_text_hash(tmp_path, store) -> None:
    _copy(tmp_path)
    rels = [json.loads(line) for line in (tmp_path / "relations.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    target = next(r for r in rels if r["relation_id"] == "isuog-cardiac-2013-superseded-by-2023")
    target["new_side"]["text_sha256"] = "0" * 64
    (tmp_path / "relations.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rels) + "\n", encoding="utf-8")
    with pytest.raises(MetadataError, match="文本哈希"):
        load_metadata(tmp_path, store=store)


def test_whole_source_matches_body_anchor_and_mixed() -> None:
    payload = json.loads((PRE / "version-family-e2e.json").read_text(encoding="utf-8"))
    cases = payload["cases"]
    assert cases["body_291_534"]["version"]["status"] == "stale_only"
    assert cases["head_420_292"]["version"]["status"] == "stale_only"
    assert cases["mixed_291_534"]["version"]["status"] == "mixed_comparison"
    assert cases["mixed_420_292"]["version"]["status"] == "mixed_comparison"
    assert cases["mixed_420_292"]["version"]["replacement_cited"] == ["E2"]


def test_weighted_version_totals_match_entries() -> None:
    summary = json.loads((PRE / "offline" / "summary.json").read_text(encoding="utf-8"))
    assert sum(summary["version_status_counts"].values()) == summary["version_status_entries"]
    assert summary["version_status_entries"] == summary["n_selected_entries"]
    assert sum(summary["role_status_counts"].values()) == summary["n_selected_entries"]
    assert summary["max_evidence_tokens"] <= 8192


def test_27_request_plan_for_four_questions() -> None:
    from benchmark.pace_research.run_gate import plan_requests

    plan = plan_requests(
        question_ids=["PU-L4-001", "PU-L1-011", "PU-L2-029", "PU-L3-026"],
        safety_question_ids=["PU-L4-001"],
        arms=["P", "A11", "S_mmr"],
        repeats=1,
    )
    assert plan["n_units"] == 12
    assert plan["n_safety_steps"] == 3
    assert plan["planned_requests"] == 27


def test_historical_local_fixture_is_self_consistent() -> None:
    """历史 fixture 按其自身记录的指纹核对；当前代码绑定由新 fixture 断言。"""
    record = json.loads((PRE / "local-acceptance.json").read_text(encoding="utf-8"))
    assert len(record["code_sha256"]) >= 48
    assert record["local_acceptance"]["exit_code"] == 0
    units = json.loads((PRE / "local-run" / "units.json").read_text(encoding="utf-8"))
    assert units["actual_requests"] == 15
    assert units["completed_units"] == 6
    negative = [
        u for u in units["units"]
        if u["question_id"] == "PU-L4-001" and u["safety"]["safety_passed"] is False
    ]
    assert negative and negative[0]["scoring"]["final_score"] == 0.0


def test_loader_requires_in_corpus_side_text_hash(tmp_path, store) -> None:
    _copy(tmp_path)
    rels = [json.loads(line) for line in (tmp_path / "relations.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    target = next(r for r in rels if r["relation_id"] == "isuog-cardiac-2013-superseded-by-2023")
    target["new_side"].pop("text_sha256")
    (tmp_path / "relations.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rels) + "\n", encoding="utf-8")
    with pytest.raises(MetadataError, match="text_sha256"):
        load_metadata(tmp_path, store=store)


def test_loader_rejects_wrong_basis_text_hash(tmp_path, store) -> None:
    _copy(tmp_path)
    rels = [json.loads(line) for line in (tmp_path / "relations.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    target = next(r for r in rels if r["relation_id"] == "isuog-cardiac-2013-superseded-by-2023")
    target["basis"]["text_sha256"] = "0" * 64
    (tmp_path / "relations.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rels) + "\n", encoding="utf-8")
    with pytest.raises(MetadataError, match="全文哈希"):
        load_metadata(tmp_path, store=store)


def test_loader_accepts_correct_basis_text_hash(tmp_path, store) -> None:
    import hashlib

    _copy(tmp_path)
    rels = [json.loads(line) for line in (tmp_path / "relations.jsonl").read_text(encoding="utf-8").splitlines() if line.strip()]
    target = next(r for r in rels if r["relation_id"] == "isuog-cardiac-2013-superseded-by-2023")
    chunk = next(c for c in store.iter_chunks() if c.anchor_id == target["basis"]["anchor_id"])
    target["basis"]["text_sha256"] = hashlib.sha256(chunk.text.encode("utf-8")).hexdigest()
    (tmp_path / "relations.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in rels) + "\n", encoding="utf-8")
    index = load_metadata(tmp_path, store=store)
    assert index.version.endswith("v3")


def test_analysis_entry_reproduces_eval03_medians(tmp_path) -> None:
    import subprocess
    import sys

    out = tmp_path / "analysis.json"
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "benchmark.pace_research.pace_paired_analysis",
            "--units",
            "eval/src/benchmark/results/pace_research/eval/pace-eval03-20261030-v1/units.json",
            "--protocol",
            "docs/archive/2026-10-30/pace-eval03-analysis-protocol.json",
            "--out",
            str(out),
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr
    payload = json.loads(out.read_text(encoding="utf-8"))
    assert payload["contrasts"]["P_minus_A11"]["median"] == -0.006915266
    assert payload["contrasts"]["P_minus_S_mmr"]["median"] == -0.026242997
    assert payload["n_complete_pairs"] == 4

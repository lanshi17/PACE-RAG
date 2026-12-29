"""DATA-01：原文依据元数据加载、接线与影响。"""

from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path

import pytest

from benchmark.pace_research import pace_eval
from benchmark.pace_research.run_gate import build_record
from prenatal_rag.evidence.metadata import MetadataError, load_metadata
from prenatal_rag.evidence_store import EvidenceStore

DATA = Path("eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata")
REPORT = Path("eval/src/benchmark/results/pace_research/metering/pytest-report-20261029-live02.txt")


@pytest.fixture(scope="module")
def store():
    handle = EvidenceStore("eval/src/benchmark/data/evidence_store", read_only=True)
    yield handle
    handle.close()


def test_sidecar_loads_and_is_hash_bound(store) -> None:
    index = load_metadata(DATA, store=store)
    assert index.version == "pace-metadata-20261030-v3"
    assert len(index.anchors) == 30
    verified = [a for a in index.anchors.values() if a.role_status == "reviewed_verified"]
    assert len(verified) == 24
    assert all(not a.expert_reviewed for a in index.anchors.values())
    assert all(a.agent_authored for a in index.anchors.values())
    relations = {rel["relation_id"]: rel for rel in index.relations}
    assert relations["isuog-cardiac-2013-superseded-by-2023"]["status"] == "verified_in_corpus"
    assert relations["pu-l3-026-conflict-unverified"]["status"] == "unknown"


def test_tampered_text_hash_is_rejected(tmp_path, store) -> None:
    src = DATA / "anchor-metadata.jsonl"
    lines = src.read_text(encoding="utf-8").splitlines()
    first = json.loads(lines[0])
    first["text_sha256"] = "0" * 64
    lines[0] = json.dumps(first, ensure_ascii=False)
    (tmp_path / "anchor-metadata.jsonl").write_text("\n".join(lines) + "\n", encoding="utf-8")
    (tmp_path / "relations.jsonl").write_bytes((DATA / "relations.jsonl").read_bytes())
    (tmp_path / "schema.json").write_bytes((DATA / "schema.json").read_bytes())
    with pytest.raises(MetadataError, match="哈希"):
        load_metadata(tmp_path, store=store)


def test_tampered_basis_span_is_rejected(tmp_path, store) -> None:
    lines = (DATA / "anchor-metadata.jsonl").read_text(encoding="utf-8").splitlines()
    records = [json.loads(line) for line in lines]
    target = next(r for r in records if r.get("role_basis"))
    target["role_basis"][0]["char_end"] = int(target["role_basis"][0]["char_start"]) + 1
    (tmp_path / "anchor-metadata.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False) for r in records) + "\n", encoding="utf-8"
    )
    (tmp_path / "relations.jsonl").write_bytes((DATA / "relations.jsonl").read_bytes())
    (tmp_path / "schema.json").write_bytes((DATA / "schema.json").read_bytes())
    with pytest.raises(MetadataError, match="依据"):
        load_metadata(tmp_path, store=store)


def test_metadata_changes_only_p_arm_and_keeps_budget(store) -> None:
    summary = json.loads((DATA.parent / "offline" / "summary.json").read_text(encoding="utf-8"))
    assert summary["n_changed"] >= 1
    assert summary["changed_by_arm"]["P"] >= 1
    assert summary["all_within_budget"] is True
    assert summary["max_evidence_tokens"] <= 8192


def test_gold_perturbation_does_not_change_selection(store) -> None:
    from benchmark.pace_research.pace_eval import build_candidates
    from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row
    from benchmark.pace_research.pace_offline import required_roles_for
    from benchmark.pace_research.pool_cache import load_pool_inputs_cached
    from benchmark.pace_research.pace_eval import DEFAULT_POOL_CACHE, DEFAULT_SNAPSHOT

    index = load_metadata(DATA, store=store)
    inputs, _ = load_pool_inputs_cached(DEFAULT_POOL_CACHE)
    rows = [
        json.loads(line)
        for line in (DEFAULT_SNAPSHOT / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    row = next(r for r in rows if r["vector"]["ranking"])
    question = json.loads(
        (Path("eval/src/benchmark/qa/dataset/unified_62_seed42.json")).read_text(encoding="utf-8")
    )
    q = next(x for x in question if x["question_id"] == row["question_id"])
    fused, sources = fuse_row(row)
    pool = eligible_pool(fused, inputs.vectors, sources)
    base = build_candidates(q, pool=pool, anchor_text=inputs.anchor_text, metadata=index)
    mutated = copy.deepcopy(q)
    mutated["gold_answer"] = "CHANGED"
    mutated["must_have_statements"] = ["CHANGED"]
    mutated["gold_sources"] = [{"guide": "CHANGED"}]
    alt = build_candidates(mutated, pool=pool, anchor_text=inputs.anchor_text, metadata=index)
    assert [(c.id, c.roles, c.version) for c in base] == [(c.id, c.roles, c.version) for c in alt]


def test_local_http_unit_with_metadata(store) -> None:
    from benchmark.pace_research.judge_adapter import answer_judge_callback
    from benchmark.pace_research.qa_unit import UnitPlan, run_unit
    from benchmark.pace_research.pool_cache import load_pool_inputs_cached
    from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row
    from benchmark.pace_research.pace_eval import DEFAULT_POOL_CACHE, DEFAULT_SNAPSHOT
    from benchmark.pace_research.pace_offline import required_roles_for
    from prenatal_rag.evidence.pace_package import build_package_from_selection

    from benchmark.pace_research.pace_eval import build_candidates

    stub = pace_eval._Stub()
    stub.safety_script = []
    url = stub.start()
    try:
        index = load_metadata(DATA, store=store)
        inputs, _ = load_pool_inputs_cached(DEFAULT_POOL_CACHE)
        rows = [
            json.loads(line)
            for line in (DEFAULT_SNAPSHOT / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        row = next(r for r in rows if r["vector"]["ranking"])
        qs = json.loads(Path("eval/src/benchmark/qa/dataset/unified_62_seed42.json").read_text(encoding="utf-8"))
        q = next(x for x in qs if x["question_id"] == row["question_id"])
        fused, sources = fuse_row(row)
        pool = eligible_pool(fused, inputs.vectors, sources)
        candidates = build_candidates(q, pool=pool, anchor_text=inputs.anchor_text, metadata=index)
        selection, _ = pace_eval.select_for_arm(
            "P", candidates,
            required_roles=required_roles_for(q),
            vectors=inputs.vectors,
            comparison_requested_flag=False,
        )
        package = build_package_from_selection(question=q["question"], selection=selection)
        assert any("角色:" in item.line for item in package.items)
        plan = UnitPlan(
            question=q["question"], package=package, gen_model="gpt-5",
            gen_max_output_tokens=4096,
            gen_endpoint={"method": "POST", "path": "/v1/responses"},
            question_id=q["question_id"], arm="P", repeat=0,
        )
        ledger = []

        def reserve(reservation):
            ledger.append(reservation)
            return len(ledger) - 1

        from benchmark.pace_research.qa_unit import Settlement

        def settle(reservation, **kwargs):
            return Settlement(ok=True, persisted=True, sent_status=kwargs.get("sent_status", "sent"))

        outcome = run_unit(
            plan,
            generate=pace_eval._generate_callback(url, api_key="metadata-fixture-key"),
            judge_answer=answer_judge_callback(
                question_id=q["question_id"], model="gpt-5", api_base=url,
                api_key="metadata-fixture-key",
            ),
            reserve=reserve,
            settle=settle,
            store=store,
        )
    finally:
        stub.stop()
    assert outcome.status == "completed"
    assert outcome.answer
    assert outcome.citation is not None
    assert outcome.answer_judge["payload"]["scores"]

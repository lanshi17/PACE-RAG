"""三臂 CLI stub 验收测试(零 API):材料加载 → 三臂选择 → 渲染 → stub 生成/评分 → 写出。"""

from __future__ import annotations

import json
from types import SimpleNamespace

import pytest

import benchmark.pace_research.three_arm_cli as cli
from prenatal_rag.applicability import Applicability

LONG = "长证据 " * 1500
SHORT = "短证据"

QUESTION = {
    "question_id": "q1",
    "question": "测试问题",
    "gold_answer": "测试答案",
    "gold_sources": [],
    "must_have_statements": [],
}


@pytest.fixture()
def stub_env(tmp_path, monkeypatch):
    snapshot = tmp_path / "snapshot"
    snapshot.mkdir()
    retrieval = {
        "question_id": "q1",
        "bm25": {"ranking": [1, 2], "scored": [{"anchor_id": 1, "source_id": "S1"}, {"anchor_id": 2, "source_id": "S2"}]},
        "graph": {"ranking": [2, 3], "scored": [{"anchor_id": 2, "source_id": "S2"}, {"anchor_id": 3, "source_id": "S3"}]},
        "vector": {"ranking": [1, 3], "scored": [{"anchor_id": 1, "source_id": "S1"}, {"anchor_id": 3, "source_id": "S3"}]},
    }
    (snapshot / "retrieval.jsonl").write_text(json.dumps(retrieval) + "\n", encoding="utf-8")
    (tmp_path / "vdb_chunks.json").write_text("{}", encoding="utf-8")
    (tmp_path / "evidence.sqlite3").write_text("", encoding="utf-8")
    dataset = tmp_path / "dataset.json"
    dataset.write_text(json.dumps([QUESTION]), encoding="utf-8")

    pool = SimpleNamespace(
        anchor_text={1: LONG, 2: SHORT, 3: SHORT},
        vectors={1: [1.0, 0.0], 2: [0.0, 1.0], 3: [0.7, 0.7]},
        legacy_vectors={},
        pool_report={},
    )
    monkeypatch.setattr(cli, "load_pool_inputs", lambda: pool)
    monkeypatch.setattr(cli, "DEFAULT_DATASET", dataset)
    monkeypatch.setattr(cli, "DEFAULT_LIGHT_RAG", tmp_path)
    monkeypatch.setattr(cli, "DEFAULT_EVIDENCE_STORE", tmp_path)
    return snapshot


def _run(env, tmp_path, *extra):
    out = tmp_path / "stub_report.json"
    rc = cli.main(["--snapshot", str(env), "--out", str(out), "--repeats", "2", *extra])
    return rc, json.loads(out.read_text(encoding="utf-8"))


def test_stub_pipeline_end_to_end_with_injected_failures(stub_env, tmp_path):
    rc, report = _run(
        stub_env,
        tmp_path,
        "--stub-fail",
        "q1|A00|0",
        "--stub-judge-fail",
        "q1|S_mmr|1",
    )
    assert rc == 0
    assert report["protocol"]["arms"] == ["A00", "A11", "S_mmr"]
    runs = report["per_question"][0]["runs"]
    assert runs["A00"]["repeat_0"]["status"] == "generation_failed"
    assert runs["A00"]["repeat_1"]["status"] == "ok"
    assert runs["S_mmr"]["repeat_1"]["status"] == "judge_failed"
    assert runs["S_mmr"]["repeat_0"]["status"] == "ok"
    assert runs["A11"]["repeat_0"]["status"] == "ok"
    assert runs["A11"]["repeat_1"]["status"] == "ok"

    ok = runs["A11"]["repeat_1"]
    assert ok["final_score"] == 0.0
    assert ok["answer"].startswith("[stub:q1|A11|1]")
    assert set(ok["context_anchor_ids"]) <= {1, 2, 3}
    # Judge 失败单元保留答案与上下文引用(审计要求)。
    jf = runs["S_mmr"]["repeat_1"]
    assert jf["status"] == "judge_failed"
    assert jf["answer"].startswith("[stub:q1|S_mmr|1]")
    assert set(jf["context_anchor_ids"]) <= {1, 2, 3}
    assert report["summary"]["A00"]["generation_failed"] == 1
    assert report["summary"]["S_mmr"]["judge_failed"] == 1
    assert report["summary"]["A11"]["generation_failed"] == 0


def test_fingerprint_binds_snapshot_and_code(stub_env, tmp_path):
    rc, report = _run(stub_env, tmp_path)
    assert rc == 0
    fp = report["fingerprint_sha256"]
    assert "retrieval.jsonl" in fp and "dataset" in fp
    assert "eval/src/benchmark/pace_research/s_variants.py" in fp
    assert "eval/src/benchmark/baseline/prenatal_rag_client/prompting.py" in fp


def test_expect_fingerprint_mismatch_aborts_without_output(stub_env, tmp_path):
    # 验收反例:材料变化后非零退出,已有输出不被覆盖。清单格式合法但哈希与当前材料不符。
    out = tmp_path / "stub_report.json"
    out.write_text("SENTINEL", encoding="utf-8")
    manifest = _material_manifest(stub_env, tmp_path, mutate={"retrieval.jsonl": "0" * 64})
    with pytest.raises(SystemExit, match="材料指纹漂移"):
        cli.main(
            [
                "--snapshot",
                str(stub_env),
                "--out",
                str(out),
                "--repeats",
                "1",
                "--expect-fingerprint",
                str(manifest),
            ]
        )
    assert out.read_text(encoding="utf-8") == "SENTINEL"


def _material_manifest(env, tmp_path, *, mutate=None) -> Path:
    fp = cli._fingerprint(env)
    manifest = {k: fp[k] for k in cli.MATERIAL_KEYS}
    if mutate:
        manifest.update(mutate)
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest), encoding="utf-8")
    return path


def test_full_manifest_passes(stub_env, tmp_path):
    out = tmp_path / "ok.json"
    rc = cli.main(
        [
            "--snapshot",
            str(stub_env),
            "--out",
            str(out),
            "--repeats",
            "1",
            "--expect-fingerprint",
            str(_material_manifest(stub_env, tmp_path)),
        ]
    )
    assert rc == 0
    assert out.exists()


@pytest.mark.parametrize("manifest_obj", [{}, {"retrieval.jsonl": "0" * 64}])
def test_incomplete_manifest_rejected_and_output_untouched(stub_env, tmp_path, manifest_obj):
    # 空清单 / 缺项均拒绝;已有输出不被覆盖。
    out = tmp_path / "stub_report.json"
    out.write_text("SENTINEL", encoding="utf-8")
    path = tmp_path / "manifest.json"
    path.write_text(json.dumps(manifest_obj), encoding="utf-8")
    with pytest.raises(SystemExit, match="清单不合法"):
        cli.main(
            [
                "--snapshot",
                str(stub_env),
                "--out",
                str(out),
                "--repeats",
                "1",
                "--expect-fingerprint",
                str(path),
            ]
        )
    assert out.read_text(encoding="utf-8") == "SENTINEL"


def test_bad_hash_format_rejected(stub_env, tmp_path):
    out = tmp_path / "stub_report.json"
    out.write_text("SENTINEL", encoding="utf-8")
    manifest = _material_manifest(stub_env, tmp_path, mutate={"dataset": "XYZ" * 21 + "a"})
    with pytest.raises(SystemExit, match="清单不合法"):
        cli.main(
            [
                "--snapshot",
                str(stub_env),
                "--out",
                str(out),
                "--repeats",
                "1",
                "--expect-fingerprint",
                str(manifest),
            ]
        )
    assert out.read_text(encoding="utf-8") == "SENTINEL"


def test_verdict_filter_applies_in_runtime(stub_env, tmp_path, monkeypatch):
    # 补丁必须打在 CLI 实际引用的名字上(cli.classify_text),否则运行时仍用原实现。
    from prenatal_rag.applicability import Applicability

    monkeypatch.setattr(cli, "classify_text", lambda *a, **k: Applicability.INAPPLICABLE)
    rc, report = _run(stub_env, tmp_path)
    assert rc == 0
    runs = report["per_question"][0]["runs"]
    assert all(v["status"] == "ok" for arm in runs.values() for v in arm.values())
    # A00/A11:候选全部被判 INAPPLICABLE,后置过滤剔除且不补位 → 上下文为空;
    # S_mmr:无适用性过滤,证据保留。
    assert report["per_question"][0]["render"]["A00"]["n_context"] == 0
    assert report["per_question"][0]["render"]["A11"]["n_context"] == 0
    assert report["per_question"][0]["render"]["S_mmr"]["n_context"] > 0
    assert all(runs["S_mmr"][r]["context_anchor_ids"] for r in runs["S_mmr"])

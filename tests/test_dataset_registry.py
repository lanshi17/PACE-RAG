from __future__ import annotations

import json
from pathlib import Path

import pytest

from benchmark.datasets import (
    SCHEMA_VERSION,
    DatasetRegistry,
    DatasetRegistryError,
    dataset_path,
    default_registry,
    load_dataset,
    read_manifest,
)


ROOT = Path(__file__).resolve().parents[1]


def test_default_manifest_verifies_all_registered_datasets() -> None:
    registry = default_registry(ROOT)
    report = registry.verify_all()
    assert report["status"] == "verified"
    assert report["errors"] == []
    ids = {item["dataset_id"] for item in report["datasets"]}
    assert {"prenatal-qa-dev50", "prenatal-qa-l4-safety6", "prenatal-qa-unified62-seed42"} <= ids


def test_dataset_path_and_records_resolve_by_id() -> None:
    path = dataset_path("prenatal-qa-unified62-seed42", root=ROOT)
    assert path == ROOT / "eval/src/benchmark/qa/dataset/unified_62_seed42.json"
    loaded = load_dataset("prenatal-qa-unified62-seed42", root=ROOT)
    assert loaded.spec.question_count == 62
    assert len(loaded.records) == 62
    assert loaded.spec.holdout_status == "development_reuse"
    assert loaded.spec.reused_for_tuning is True


def test_unknown_dataset_id_fails_closed() -> None:
    with pytest.raises(DatasetRegistryError, match="unknown dataset_id"):
        dataset_path("does-not-exist", root=ROOT)


def test_manifest_tampering_and_byte_drift_are_rejected(tmp_path: Path) -> None:
    source = ROOT / "eval/src/benchmark/qa/dataset/manifest.json"
    manifest = json.loads(source.read_text(encoding="utf-8"))
    assert manifest["schema_version"] == SCHEMA_VERSION

    dataset_dir = tmp_path / "eval/src/benchmark/qa/dataset"
    dataset_dir.mkdir(parents=True)
    dataset_file = dataset_dir / "tiny.json"
    dataset_file.write_text(
        json.dumps(
            [
                {"question_id": "Q1", "question": "first question", "gold_answer": "a"},
                {"question_id": "Q2", "question": "second question", "gold_answer": "b"},
            ]
        ),
        encoding="utf-8",
    )
    from benchmark.datasets import build_manifest_entry

    entry = build_manifest_entry(
        "tiny",
        path="eval/src/benchmark/qa/dataset/tiny.json",
        version="v1",
        split="development",
        holdout_status="development_reuse",
        reused_for_tuning=True,
        root=tmp_path,
    )
    (dataset_dir / "manifest.json").write_text(
        json.dumps({"schema_version": SCHEMA_VERSION, "datasets": [entry]}),
        encoding="utf-8",
    )
    registry = DatasetRegistry(root=tmp_path)
    assert len(registry.load("tiny").records) == 2

    dataset_file.write_text(
        json.dumps([{"question_id": "Q1", "question": "changed", "gold_answer": "a"}]),
        encoding="utf-8",
    )
    with pytest.raises(DatasetRegistryError, match="sha256 drift"):
        registry.load("tiny")


def test_manifest_rejects_duplicate_ids_and_path_traversal(tmp_path: Path) -> None:
    manifest_dir = tmp_path / "eval/src/benchmark/qa/dataset"
    manifest_dir.mkdir(parents=True)
    base_entry = {
        "dataset_id": "dup",
        "version": "v1",
        "path": "eval/src/benchmark/qa/dataset/x.json",
        "sha256": "0" * 64,
        "question_count": 1,
        "question_ids_sha256": "0" * 64,
        "question_texts_sha256": "0" * 64,
        "split": "development",
        "holdout_status": "development_reuse",
        "reused_for_tuning": True,
    }
    manifest_path = manifest_dir / "manifest.json"
    manifest_path.write_text(
        json.dumps({"schema_version": SCHEMA_VERSION, "datasets": [base_entry, base_entry]}),
        encoding="utf-8",
    )
    with pytest.raises(DatasetRegistryError, match="duplicate dataset_id"):
        read_manifest(manifest_path, root=tmp_path)

    traversal = dict(base_entry, path="../outside.json")
    manifest_path.write_text(
        json.dumps({"schema_version": SCHEMA_VERSION, "datasets": [traversal]}),
        encoding="utf-8",
    )
    with pytest.raises(DatasetRegistryError, match="repository-relative"):
        read_manifest(manifest_path, root=tmp_path)

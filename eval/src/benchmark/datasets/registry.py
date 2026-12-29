"""Immutable dataset registry for benchmark question sets.

This module owns dataset identity only: it does not import the evaluation
engine, experiment protocol code, PACE runtime, or LLM clients.  Evaluation and
experiment layers refer to datasets by ``dataset_id``; paths and hashes live in
``eval/src/benchmark/qa/dataset/manifest.json`` so data products can move between
revisions without editing code.

CLI::

    python -m benchmark.datasets.registry --list
    python -m benchmark.datasets.registry --verify
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import unicodedata
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Mapping, Sequence

SCHEMA_VERSION = "pace-dataset-manifest-v1"
DEFAULT_MANIFEST = Path("eval/src/benchmark/qa/dataset/manifest.json")
REPO_ROOT = Path(__file__).resolve().parents[4]
_SHA256_RE = re.compile(r"^[0-9a-f]{64}$")


class DatasetRegistryError(ValueError):
    """Raised when a dataset manifest entry is invalid or its bytes drifted."""


@dataclass(frozen=True)
class DatasetSpec:
    dataset_id: str
    version: str
    path: str
    sha256: str
    question_count: int
    question_ids_sha256: str
    question_texts_sha256: str
    split: str
    holdout_status: str
    reused_for_tuning: bool
    description: str = ""

    def path_for(self, root: Path | None = None) -> Path:
        base = (Path(root) if root is not None else REPO_ROOT).resolve()
        return (base / self.path).resolve()

    def to_dict(self) -> dict[str, Any]:
        return {
            "dataset_id": self.dataset_id,
            "version": self.version,
            "path": self.path,
            "sha256": self.sha256,
            "question_count": self.question_count,
            "question_ids_sha256": self.question_ids_sha256,
            "question_texts_sha256": self.question_texts_sha256,
            "split": self.split,
            "holdout_status": self.holdout_status,
            "reused_for_tuning": self.reused_for_tuning,
            "description": self.description,
        }


@dataclass(frozen=True)
class LoadedDataset:
    spec: DatasetSpec
    records: tuple[dict[str, Any], ...]

    @property
    def dataset_id(self) -> str:
        return self.spec.dataset_id

    @property
    def question_ids(self) -> tuple[str, ...]:
        return tuple(str(record.get("question_id") or "") for record in self.records)

    def by_id(self) -> dict[str, dict[str, Any]]:
        return {str(record.get("question_id")): record for record in self.records}


def normalize_question_text(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", str(value)).casefold().split())


def question_id_digest(question_ids: Iterable[str]) -> str:
    canonical = "\n".join(str(item) for item in question_ids) + "\n"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def question_text_digest(questions: Iterable[str]) -> str:
    canonical = (
        "\n".join(normalize_question_text(item) for item in questions) + "\n"
    )
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def sha256_file(path: Path) -> str:
    digest = hashlib.sha256()
    with Path(path).open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            digest.update(block)
    return digest.hexdigest()


def _records_from_payload(payload: Any) -> list[dict[str, Any]]:
    if isinstance(payload, list):
        records = payload
    elif isinstance(payload, dict) and isinstance(payload.get("questions"), list):
        records = payload["questions"]
    else:
        raise DatasetRegistryError(
            "dataset payload must be a JSON list or an object with questions"
        )
    if any(not isinstance(record, dict) for record in records):
        raise DatasetRegistryError("dataset records must be JSON objects")
    return records


def _validate_rel_path(value: Any) -> str:
    if not isinstance(value, str) or not value.strip():
        raise DatasetRegistryError("dataset path must be a non-empty string")
    path = Path(value)
    if path.is_absolute() or ".." in path.parts:
        raise DatasetRegistryError(f"dataset path must be repository-relative: {value}")
    return path.as_posix()


def _validate_spec(item: Mapping[str, Any]) -> DatasetSpec:
    required_text = ("dataset_id", "version", "path", "split", "holdout_status")
    missing = [key for key in required_text if not isinstance(item.get(key), str) or not item[key].strip()]
    if missing:
        raise DatasetRegistryError(f"dataset manifest entry missing fields: {missing}")
    sha = item.get("sha256")
    if not isinstance(sha, str) or _SHA256_RE.fullmatch(sha) is None:
        raise DatasetRegistryError(f"invalid dataset sha256 for {item.get('dataset_id')}")
    for key in ("question_ids_sha256", "question_texts_sha256"):
        value = item.get(key)
        if not isinstance(value, str) or _SHA256_RE.fullmatch(value) is None:
            raise DatasetRegistryError(f"invalid {key} for {item.get('dataset_id')}")
    count = item.get("question_count")
    if type(count) is not int or count <= 0:
        raise DatasetRegistryError(f"invalid question_count for {item.get('dataset_id')}")
    reused = item.get("reused_for_tuning")
    if not isinstance(reused, bool):
        raise DatasetRegistryError(f"reused_for_tuning must be boolean for {item.get('dataset_id')}")
    description = item.get("description") or ""
    if not isinstance(description, str):
        raise DatasetRegistryError(f"invalid description for {item.get('dataset_id')}")
    return DatasetSpec(
        dataset_id=item["dataset_id"].strip(),
        version=item["version"].strip(),
        path=_validate_rel_path(item["path"]),
        sha256=sha,
        question_count=count,
        question_ids_sha256=item["question_ids_sha256"],
        question_texts_sha256=item["question_texts_sha256"],
        split=item["split"].strip(),
        holdout_status=item["holdout_status"].strip(),
        reused_for_tuning=reused,
        description=description,
    )


def read_manifest(
    path: Path | None = None, *, root: Path | None = None
) -> list[DatasetSpec]:
    base = (Path(root) if root is not None else REPO_ROOT).resolve()
    manifest_path = Path(path) if path is not None else base / DEFAULT_MANIFEST
    if not manifest_path.is_file():
        raise DatasetRegistryError(f"dataset manifest unavailable: {manifest_path}")
    try:
        payload = json.loads(manifest_path.read_text(encoding="utf-8"))
    except (OSError, UnicodeError, json.JSONDecodeError) as exc:
        raise DatasetRegistryError(f"dataset manifest unreadable: {exc}") from exc
    if not isinstance(payload, dict):
        raise DatasetRegistryError("dataset manifest must be a JSON object")
    if payload.get("schema_version") != SCHEMA_VERSION:
        raise DatasetRegistryError(
            f"dataset manifest schema_version must be {SCHEMA_VERSION!r}"
        )
    items = payload.get("datasets")
    if not isinstance(items, list) or not items:
        raise DatasetRegistryError("dataset manifest must contain a non-empty datasets list")
    specs = [_validate_spec(item) for item in items]
    ids = [spec.dataset_id for spec in specs]
    if len(ids) != len(set(ids)):
        raise DatasetRegistryError("dataset manifest contains duplicate dataset_id values")
    return specs


class DatasetRegistry:
    """Read-only view over one dataset manifest."""

    def __init__(
        self,
        *,
        root: Path | None = None,
        manifest_path: Path | None = None,
    ) -> None:
        self.root = (Path(root) if root is not None else REPO_ROOT).resolve()
        self.manifest_path = (
            Path(manifest_path)
            if manifest_path is not None
            else self.root / DEFAULT_MANIFEST
        )
        self._specs = {spec.dataset_id: spec for spec in read_manifest(self.manifest_path, root=self.root)}

    def list_datasets(self) -> tuple[DatasetSpec, ...]:
        return tuple(self._specs.values())

    def has(self, dataset_id: str) -> bool:
        return dataset_id in self._specs

    def spec(self, dataset_id: str) -> DatasetSpec:
        try:
            return self._specs[dataset_id]
        except KeyError as exc:
            raise DatasetRegistryError(f"unknown dataset_id: {dataset_id!r}") from exc

    def path(self, dataset_id: str) -> Path:
        spec = self.spec(dataset_id)
        path = spec.path_for(self.root)
        if not path.is_relative_to(self.root):
            raise DatasetRegistryError(f"dataset path escapes root: {spec.dataset_id}")
        return path

    def load(self, dataset_id: str, *, verify: bool = True) -> LoadedDataset:
        spec = self.spec(dataset_id)
        path = self.path(dataset_id)
        if not path.is_file():
            raise DatasetRegistryError(f"dataset file unavailable: {spec.path}")
        if verify:
            actual_sha = sha256_file(path)
            if actual_sha != spec.sha256:
                raise DatasetRegistryError(
                    f"dataset sha256 drift for {dataset_id}: {actual_sha} != {spec.sha256}"
                )
        try:
            payload = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeError, json.JSONDecodeError) as exc:
            raise DatasetRegistryError(f"dataset unreadable: {dataset_id}: {exc}") from exc
        records = _records_from_payload(payload)
        if verify:
            ids: list[str] = []
            questions: list[str] = []
            for index, record in enumerate(records):
                question_id = record.get("question_id")
                question = record.get("question")
                if not isinstance(question_id, str) or not question_id.strip():
                    raise DatasetRegistryError(
                        f"dataset {dataset_id} record {index} missing question_id"
                    )
                if not isinstance(question, str) or not question.strip():
                    raise DatasetRegistryError(
                        f"dataset {dataset_id} record {index} missing question"
                    )
                ids.append(question_id.strip())
                questions.append(question.strip())
            if len(ids) != len(set(ids)):
                raise DatasetRegistryError(f"dataset {dataset_id} contains duplicate question_id")
            if len(records) != spec.question_count:
                raise DatasetRegistryError(
                    f"dataset {dataset_id} question_count drift: {len(records)} != {spec.question_count}"
                )
            if question_id_digest(ids) != spec.question_ids_sha256:
                raise DatasetRegistryError(f"dataset {dataset_id} question_ids digest drift")
            if question_text_digest(questions) != spec.question_texts_sha256:
                raise DatasetRegistryError(f"dataset {dataset_id} question_texts digest drift")
        return LoadedDataset(spec=spec, records=tuple(records))

    def records(self, dataset_id: str, *, verify: bool = True) -> list[dict[str, Any]]:
        return list(self.load(dataset_id, verify=verify).records)

    def verify_all(self) -> dict[str, Any]:
        results: list[dict[str, Any]] = []
        errors: list[str] = []
        for spec in self.list_datasets():
            try:
                loaded = self.load(spec.dataset_id)
                results.append(
                    {
                        "dataset_id": spec.dataset_id,
                        "version": spec.version,
                        "path": spec.path,
                        "question_count": len(loaded.records),
                        "status": "verified",
                    }
                )
            except DatasetRegistryError as exc:
                errors.append(f"{spec.dataset_id}: {exc}")
                results.append(
                    {
                        "dataset_id": spec.dataset_id,
                        "version": spec.version,
                        "path": spec.path,
                        "status": "failed",
                        "error": str(exc),
                    }
                )
        return {
            "schema_version": SCHEMA_VERSION,
            "manifest": self.manifest_path.resolve().as_posix(),
            "status": "verified" if not errors else "failed",
            "datasets": results,
            "errors": errors,
        }


def default_registry(root: Path | None = None) -> DatasetRegistry:
    return DatasetRegistry(root=root)


def dataset_path(dataset_id: str, *, root: Path | None = None) -> Path:
    return default_registry(root).path(dataset_id)


def load_dataset(dataset_id: str, *, root: Path | None = None, verify: bool = True) -> LoadedDataset:
    return default_registry(root).load(dataset_id, verify=verify)


def build_manifest_entry(
    dataset_id: str,
    *,
    path: str,
    version: str,
    split: str,
    holdout_status: str,
    reused_for_tuning: bool,
    description: str = "",
    root: Path | None = None,
) -> dict[str, Any]:
    """Build one manifest entry from the current bytes of a dataset file."""
    base = (Path(root) if root is not None else REPO_ROOT).resolve()
    dataset_file = (base / _validate_rel_path(path)).resolve()
    if not dataset_file.is_file():
        raise DatasetRegistryError(f"dataset file unavailable: {path}")
    payload = json.loads(dataset_file.read_text(encoding="utf-8"))
    records = _records_from_payload(payload)
    ids = [str(record["question_id"]).strip() for record in records]
    questions = [str(record["question"]).strip() for record in records]
    return {
        "dataset_id": dataset_id,
        "version": version,
        "path": _validate_rel_path(path),
        "sha256": sha256_file(dataset_file),
        "question_count": len(records),
        "question_ids_sha256": question_id_digest(ids),
        "question_texts_sha256": question_text_digest(questions),
        "split": split,
        "holdout_status": holdout_status,
        "reused_for_tuning": reused_for_tuning,
        "description": description,
    }


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--list", action="store_true", help="list registered datasets")
    parser.add_argument("--verify", action="store_true", help="verify every manifest entry")
    parser.add_argument("--dataset-id", help="print the resolved path for one dataset")
    args = parser.parse_args(argv)
    registry = default_registry()
    if args.dataset_id:
        print(registry.path(args.dataset_id))
        return 0
    if args.verify or not args.list:
        report = registry.verify_all()
        print(json.dumps(report, ensure_ascii=False, indent=2))
        return 0 if report["status"] == "verified" else 1
    print(
        json.dumps(
            [spec.to_dict() for spec in registry.list_datasets()],
            ensure_ascii=False,
            indent=2,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

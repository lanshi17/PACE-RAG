"""Preflight a local candidate before it can become an independent holdout.

This is deliberately a read-only, offline gate.  It does not score answers,
contact a model, or turn a candidate into an executable experiment.  It only
proves that a local question file is structurally suitable for a later frozen
registration and records why a reused or incomplete candidate is rejected.
"""

from __future__ import annotations

import hashlib
import argparse
import json
import unicodedata
from pathlib import Path
from typing import Any, Iterable


MIN_SAMPLE_SIZE = 50
ALLOWED_STATUSES = {"passed_local_offline", "blocked_local_offline"}


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _relative(root: Path, path: Path) -> str:
    return path.resolve().relative_to(root.resolve()).as_posix()


def _question_id_digest(question_ids: Iterable[str]) -> str:
    canonical = "\n".join(question_ids) + "\n"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _normalize_question(value: str) -> str:
    return " ".join(unicodedata.normalize("NFKC", value).casefold().split())


def _question_text_digest(questions: Iterable[str]) -> str:
    canonical = "\n".join(_normalize_question(question) for question in questions) + "\n"
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _collect_strings(value: Any) -> set[str]:
    found: set[str] = set()
    if isinstance(value, str):
        found.add(value)
    elif isinstance(value, dict):
        for item in value.values():
            found.update(_collect_strings(item))
    elif isinstance(value, list):
        for item in value:
            found.update(_collect_strings(item))
    return found


def _load_records(path: Path) -> list[dict[str, Any]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    if isinstance(payload, list):
        records = payload
    elif isinstance(payload, dict) and isinstance(payload.get("questions"), list):
        records = payload["questions"]
    else:
        raise ValueError("candidate must be a JSON list or an object with questions")
    if any(not isinstance(record, dict) for record in records):
        raise ValueError("candidate questions must be JSON objects")
    return records


def audit_candidate(
    candidate_path: Path,
    *,
    root: Path,
    current_index_path: Path | None = None,
    historical_dataset_paths: Iterable[Path] = (),
) -> dict[str, Any]:
    """Audit a candidate question file without changing it."""

    candidate_path = Path(candidate_path).resolve()
    root = Path(root).resolve()
    errors: list[str] = []
    if not candidate_path.is_relative_to(root) or not candidate_path.is_file():
        return {
            "artifact": "pace-independent-holdout-preflight-v1",
            "status": "blocked_local_offline",
            "external_requests": 0,
            "execution_ready": False,
            "candidate": {"path": str(candidate_path)},
            "errors": ["candidate_unavailable"],
        }

    candidate_rel = _relative(root, candidate_path)
    records: list[dict[str, Any]] = []
    try:
        records = _load_records(candidate_path)
    except (OSError, UnicodeError, json.JSONDecodeError, ValueError) as exc:
        errors.append(f"candidate_schema_invalid:{type(exc).__name__}")

    ids: list[str] = []
    questions: list[str] = []
    if records:
        for index, record in enumerate(records):
            question_id = record.get("question_id")
            question = record.get("question")
            if not isinstance(question_id, str) or not question_id.strip():
                errors.append(f"question_id_missing:{index}")
            else:
                ids.append(question_id.strip())
            if not isinstance(question, str) or not question.strip():
                errors.append(f"question_missing:{index}")
            else:
                questions.append(question.strip())
            if record.get("split") != "independent_holdout":
                errors.append(f"split_not_independent:{index}")
    if len(ids) != len(set(ids)):
        errors.append("question_ids_duplicate")
    if len(records) < MIN_SAMPLE_SIZE:
        errors.append("sample_size_below_minimum")

    historical_paths: set[str] = set()
    historical_inputs: list[Path] = []
    for value in historical_dataset_paths:
        path = Path(value).resolve()
        try:
            historical_paths.add(_relative(root, path))
            historical_inputs.append(path)
        except ValueError:
            errors.append(f"historical_dataset_outside_root:{path}")
    indexed_paths: set[str] = set()
    if current_index_path is not None:
        index_path = Path(current_index_path).resolve()
        if not index_path.is_relative_to(root) or not index_path.is_file():
            errors.append("current_index_unavailable")
        else:
            try:
                indexed_paths = _collect_strings(json.loads(index_path.read_text(encoding="utf-8")))
            except (OSError, UnicodeError, json.JSONDecodeError):
                errors.append("current_index_invalid")
    if candidate_rel in historical_paths or candidate_rel in indexed_paths:
        errors.append("candidate_path_reused")

    historical_ids: set[str] = set()
    historical_questions: set[str] = set()
    for path in historical_inputs:
        if not path.is_file():
            errors.append(f"historical_dataset_missing:{_relative(root, path)}")
            continue
        try:
            historical_ids.update(
                str(record["question_id"])
                for record in _load_records(path)
                if isinstance(record.get("question_id"), str)
            )
            historical_questions.update(
                _normalize_question(str(record["question"]))
                for record in _load_records(path)
                if isinstance(record.get("question"), str) and record["question"].strip()
            )
        except (OSError, UnicodeError, json.JSONDecodeError, ValueError):
            errors.append(f"historical_dataset_invalid:{_relative(root, path)}")
    if historical_ids.intersection(ids):
        errors.append("question_ids_reused")
    if set(_normalize_question(question) for question in questions).intersection(historical_questions):
        errors.append("question_texts_reused")

    candidate = {
        "path": candidate_rel,
        "sha256": _sha(candidate_path),
        "question_count": len(records),
        "question_ids_sha256": _question_id_digest(ids),
        "question_texts_sha256": _question_text_digest(questions),
    }
    return {
        "artifact": "pace-independent-holdout-preflight-v1",
        "status": "passed_local_offline" if not errors else "blocked_local_offline",
        "external_requests": 0,
        "execution_ready": False,
        "candidate_ready_for_protocol_binding": not errors,
        "candidate": candidate,
        "historical_dataset_paths": sorted(historical_paths),
        "errors": errors,
        "checks": {
            "schema": not any("schema" in error or "missing" in error or "unavailable" in error for error in errors),
            "minimum_sample_size": "sample_size_below_minimum" not in errors,
            "independent_split": not any("split_not_independent" in error for error in errors),
            "unique_question_ids": "question_ids_duplicate" not in errors,
            "no_historical_reuse": not any("reused" in error or "candidate_path_reused" in error for error in errors),
            "content_hash": True,
        },
        "limitations": [
            "This gate checks candidate identity and provenance only; it does not establish semantic or safety quality.",
            "A passed candidate still requires a locked protocol, frozen scoring rubrics, independent safety review, and result binding.",
        ],
    }


def audit_path(
    candidate_path: Path,
    *,
    root: Path,
    current_index_path: Path | None = None,
    historical_dataset_paths: Iterable[Path] = (),
) -> dict[str, Any]:
    return audit_candidate(
        candidate_path,
        root=root,
        current_index_path=current_index_path,
        historical_dataset_paths=historical_dataset_paths,
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--candidate", type=Path, required=True)
    parser.add_argument("--root", type=Path, default=Path.cwd())
    parser.add_argument("--current-index", type=Path)
    parser.add_argument("--historical-dataset", type=Path, action="append", default=[])
    parser.add_argument("--out", type=Path)
    args = parser.parse_args()
    result = audit_path(
        args.candidate,
        root=args.root,
        current_index_path=args.current_index,
        historical_dataset_paths=args.historical_dataset,
    )
    if args.out is not None:
        output = args.out.resolve()
        root = args.root.resolve()
        if not output.is_relative_to(root):
            raise SystemExit("output path must remain inside repository root")
        if output.exists():
            raise FileExistsError(output)
        output.parent.mkdir(parents=True, exist_ok=True)
        output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "passed_local_offline" else 1


if __name__ == "__main__":
    raise SystemExit(main())


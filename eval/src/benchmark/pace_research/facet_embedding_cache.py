"""Build a resumable, gold-blind embedding cache for planned retrieval facets.

The cache is separate from the whole-question query cache.  It is used only
to replay the online ReMe->PACE facet path; no gold fields are read.
"""
from __future__ import annotations

import argparse
import base64
import hashlib
import json
import math
import os
import time
from array import array
from pathlib import Path
from typing import Any

from benchmark.config.environment import load_environment
from pace_runtime.facets import plan_search_facets

REPO = Path(__file__).resolve().parents[4]
DEFAULT_CASES = REPO / "eval/src/benchmark/results/pace_research/paired_framework/20261127-v32-obligation-rrf8-preflight-r2/cases.jsonl"
DEFAULT_OUT = REPO / "eval/src/benchmark/results/pace_research/facet_embeddings/20261127-v32-planned-facets.json"
DEFAULT_STATE = DEFAULT_OUT.with_suffix(".state.json")
BATCH_SIZE = 8
MIN_INTERVAL_SECONDS = 60.0


def _encode(values: list[float]) -> str:
    return base64.b64encode(array("f", values).tobytes()).decode("ascii")


def _read_cases(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _write_state(path: Path, state: dict[str, Any]) -> None:
    """Atomically persist the request state before and after a relay call."""
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("w", encoding="utf-8") as handle:
        json.dump(state, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
        handle.flush()
        os.fsync(handle.fileno())
    os.replace(temporary, path)


def planned_facets(cases_path: Path) -> list[dict[str, str]]:
    rows: list[dict[str, str]] = []
    seen: set[str] = set()
    for case in _read_cases(cases_path):
        qid = str(case["question_id"])
        for facet in plan_search_facets(str(case["question"])):
            key = hashlib.sha256(facet.encode("utf-8")).hexdigest()
            if key in seen:
                continue
            seen.add(key)
            rows.append({"facet_id": key, "question_id": qid, "text": facet})
    return rows


def _load_base_vectors(
    base_path: Path,
    *,
    cases_path: Path,
    model: str,
    dimensions: int,
    allow_case_set_mismatch: bool = False,
) -> dict[str, str]:
    """Load a compatible cache so a planner revision embeds only new facets."""
    payload = json.loads(base_path.read_text(encoding="utf-8"))
    expected_cases_sha = hashlib.sha256(cases_path.read_bytes()).hexdigest()
    if not allow_case_set_mismatch and payload.get("cases_sha256") != expected_cases_sha:
        raise ValueError("base cache was built from different frozen cases")
    if payload.get("model") != model or int(payload.get("dimensions", -1)) != int(dimensions):
        raise ValueError("base cache model or dimensions do not match the configured embedding model")
    facets = {str(row["facet_id"]): str(row["text"]) for row in payload.get("facets", [])}
    if any(hashlib.sha256(text.encode("utf-8")).hexdigest() != key for key, text in facets.items()):
        raise ValueError("base cache facet ID does not match its text")
    vectors = {str(key): str(value) for key, value in (payload.get("vectors") or {}).items()}
    missing = sorted(set(facets) - set(vectors))
    if missing:
        raise ValueError(f"base cache has facets without vectors: {missing[:3]}")
    for key in facets:
        try:
            raw = base64.b64decode(vectors[key], validate=True)
            values = array("f")
            values.frombytes(raw)
        except (ValueError, TypeError) as exc:
            raise ValueError(f"invalid base cache vector: {key}") from exc
        if len(values) != dimensions or not all(math.isfinite(value) for value in values):
            raise ValueError(f"invalid base cache vector dimensions or values: {key}")
    return {key: vectors[key] for key in facets}


def run(*, cases_path: Path, out_path: Path, state_path: Path, interval_seconds: float = 120.0,
        base_cache_path: Path | None = None, allow_base_case_set_mismatch: bool = False) -> dict[str, Any]:
    if interval_seconds < MIN_INTERVAL_SECONDS:
        raise ValueError(f"interval must be at least {MIN_INTERVAL_SECONDS} seconds")
    if out_path.exists() and not state_path.exists():
        raise FileExistsError(f"refusing to overwrite completed cache: {out_path}")
    env = load_environment()
    if not env.api_key or not env.api_base:
        raise RuntimeError("RAG_API_KEY and RAG_API_BASE are required")
    from openai import OpenAI

    facets = planned_facets(cases_path)
    binding = {
        "cases_sha256": hashlib.sha256(cases_path.read_bytes()).hexdigest(),
        "model": env.embedding_model,
        "dimensions": env.embedding_dimension,
        "facets_sha256": hashlib.sha256(json.dumps(facets, ensure_ascii=False, sort_keys=True).encode("utf-8")).hexdigest(),
        "base_cache_sha256": hashlib.sha256(base_cache_path.read_bytes()).hexdigest() if base_cache_path else None,
    }
    state: dict[str, Any] = {"completed": {}, "requests": 0, "last_start": None, "binding": binding}
    if state_path.exists():
        persisted = json.loads(state_path.read_text(encoding="utf-8"))
        if persisted.get("binding") != binding:
            raise ValueError("resumable cache state does not match current inputs and model")
        state.update(persisted)
        if state.get("in_flight"):
            raise RuntimeError("previous embedding batch has unknown send or completion state; reconcile before retry")
    completed: dict[str, str] = dict(state.get("completed") or {})
    reused_vector_count = int(state.get("reused_vector_count", 0))
    if base_cache_path is not None and not state_path.exists():
        inherited = _load_base_vectors(
            Path(base_cache_path),
            cases_path=cases_path,
            model=env.embedding_model,
            dimensions=env.embedding_dimension,
            allow_case_set_mismatch=allow_base_case_set_mismatch,
        )
        completed.update(inherited)
        reused_vector_count = len(inherited)
        state["reused_vector_count"] = reused_vector_count
    client = OpenAI(api_key=env.api_key, base_url=env.api_base)
    pending = [row for row in facets if row["facet_id"] not in completed]
    for start in range(0, len(pending), BATCH_SIZE):
        batch = pending[start : start + BATCH_SIZE]
        last = state.get("last_start")
        if last is not None:
            time.sleep(max(0.0, interval_seconds - (time.time() - float(last))))
        state["last_start"] = time.time()
        state["completed"] = completed
        state["in_flight"] = [row["facet_id"] for row in batch]
        _write_state(state_path, state)
        response = client.embeddings.create(model=env.embedding_model, input=[row["text"] for row in batch])
        data = sorted(response.data, key=lambda item: int(item.index))
        if len(data) != len(batch) or [int(item.index) for item in data] != list(range(len(batch))):
            raise RuntimeError("embedding response indices do not match request batch")
        for row, item in zip(batch, data, strict=True):
            vector = [float(value) for value in item.embedding]
            if len(vector) != env.embedding_dimension or not all(math.isfinite(value) for value in vector):
                raise ValueError("embedding vector has invalid dimensions or non-finite values")
            completed[row["facet_id"]] = _encode(vector)
        state["requests"] = int(state.get("requests") or 0) + 1
        state["completed"] = completed
        state["in_flight"] = None
        _write_state(state_path, state)
        print(f"embedded {len(completed)}/{len(facets)} facets; requests={state['requests']}", flush=True)
    payload = {
        "artifact": "pace-planned-facet-embedding-cache",
        "status": "completed",
        "cases_path": str(cases_path.resolve()),
        "cases_sha256": hashlib.sha256(cases_path.read_bytes()).hexdigest(),
        "model": env.embedding_model,
        "dimensions": env.embedding_dimension,
        "batch_size": BATCH_SIZE,
        "interval_seconds": interval_seconds,
        "facet_count": len(facets),
        "external_requests": int(state.get("requests") or 0),
        "base_cache_path": str(base_cache_path.resolve()) if base_cache_path else None,
        "reused_vector_count": reused_vector_count,
        "gold_read": False,
        "facets": facets,
        "vectors": completed,
        "limitations": ["Vectors are for planned retrieval facets only; they do not establish semantic support.", "Relay billing is not independently observable here."],
    }
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    state_path.unlink(missing_ok=True)
    return {key: payload[key] for key in ("status", "facet_count", "external_requests", "model", "dimensions")}


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--cases", type=Path, default=DEFAULT_CASES)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument("--state", type=Path, default=DEFAULT_STATE)
    parser.add_argument("--base-cache", type=Path,
                        help="compatible completed cache; reuse matching vectors and embed only new planned facets")
    parser.add_argument("--allow-base-case-set-mismatch", action="store_true",
                        help="reuse vectors by facet identity across a deliberately separate frozen case set")
    parser.add_argument("--interval-seconds", type=float, default=120.0)
    args = parser.parse_args()
    print(json.dumps(run(cases_path=args.cases, out_path=args.out, state_path=args.state,
                         interval_seconds=args.interval_seconds, base_cache_path=args.base_cache,
                         allow_base_case_set_mismatch=args.allow_base_case_set_mismatch), ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

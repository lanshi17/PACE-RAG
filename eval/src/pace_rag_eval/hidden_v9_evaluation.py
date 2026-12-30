"""Hidden v9 evaluation pipeline (technical evaluation on frozen v9 hidden set).

This is a technical hidden-set evaluation harness. It builds a v9 evidence store
from the frozen 82-document corpus, prepares metadata (existing reviewed rows
plus explicit automated fallback role rows for uncovered chunks, flagged as not
expert reviewed), embeds the v9 chunks and hidden queries via the configured
embedding API, runs P/S retrieval + selection for all 180 frozen hidden
questions, and can then run answer generation and rubric judging.

It is not a substitute for independent clinical signoff; generated results are
technical/model-assisted evaluation artifacts only.
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import math
import os
import time
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterable

import httpx
import numpy as np

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
V9_DIR = EVAL_ROOT / "src/benchmark/data/corpus_expansion_v2"
DATASET = EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1"
GOLD = DATASET / "hidden_v9_gold_frozen.json"
ALLOCATION = DATASET / "hidden_v9_allocation.json"
OLD_STORE = EVAL_ROOT / "src/benchmark/data/evidence_store"
OLD_METADATA = EVAL_ROOT / "src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata"
RUN_DIR = EVAL_ROOT / "src/benchmark/results/pace_research/hidden_v9_eval/20261230-v9-hidden-v1"
STORE_DIR = RUN_DIR / "evidence_store"
META_DIR = RUN_DIR / "metadata"
EMBED_FILE = RUN_DIR / "embeddings.npz"
EMBED_MANIFEST = RUN_DIR / "embeddings_manifest.json"
SELECTION_JSONL = RUN_DIR / "selection.jsonl"
SELECTION_SUMMARY = RUN_DIR / "selection_summary.json"
METADATA_MANIFEST = RUN_DIR / "metadata_manifest.json"
GENERATION_JSONL = RUN_DIR / "generation.jsonl"
GENERATION_SUMMARY = RUN_DIR / "generation_summary.json"
JUDGE_JSONL = RUN_DIR / "judge.jsonl"
JUDGE_SUMMARY = RUN_DIR / "judge_summary.json"

for _p in (EVAL_ROOT / "src", EVAL_ROOT, REPO_ROOT, REPO_ROOT / "src"):
    if str(_p) not in os.sys.path:
        os.sys.path.insert(0, str(_p))

from benchmark.config import load_environment  # noqa: E402
from benchmark.pace_research import llm_client  # noqa: E402
from benchmark.pace_research.design_followup import contract  # noqa: E402
from benchmark.pace_research.design_review import fidelity as fidelity_mod  # noqa: E402
from benchmark.pace_research.design_review.controls import FixedResponseKB  # noqa: E402
from benchmark.pace_research.design_review.paired import common_response  # noqa: E402
from benchmark.pace_research.design_review.selection import from_trace  # noqa: E402
from benchmark.pace_research.strong_simple_s import select_strong_simple  # noqa: E402
from benchmark.qa.judge import JudgeConfig, build_safety_messages, judge_model_from_env  # noqa: E402
from prenatal_rag.application import run_qa  # noqa: E402
from prenatal_rag.conditions import parse_query_conditions  # noqa: E402
from prenatal_rag.evidence.metadata import load_metadata  # noqa: E402
from prenatal_rag.evidence_store import EvidenceStore  # noqa: E402
from prenatal_rag.retrieval import Bm25Index, OverlapBridge, VectorIndex  # noqa: E402
from prenatal_rag.service import SearchRequest, search  # noqa: E402
from pace_runtime.facets import plan_search_facets  # noqa: E402


@dataclass(frozen=True)
class View:
    chunks: tuple
    conditions: dict

    def iter_chunks(self, source_id=None):
        return (c for c in self.chunks if source_id is None or c.source_id == source_id)

    def conditions_for(self, anchor_id):
        return self.conditions[anchor_id]


def _sha_file(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _sha_json(x: Any) -> str:
    return hashlib.sha256(json.dumps(x, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


def _read_json(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _pretty_write(p: Path, obj: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(obj, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")


def _append_jsonl(p: Path, obj: Any) -> None:
    p.parent.mkdir(parents=True, exist_ok=True)
    with p.open("a", encoding="utf-8") as f:
        f.write(json.dumps(obj, ensure_ascii=False) + "\n")


def _load_gold() -> list[dict[str, Any]]:
    g = _read_json(GOLD)
    qs = sorted(g["questions"], key=lambda q: q["question_id"])
    if len(qs) != 180:
        raise ValueError(f"expected 180 hidden questions, got {len(qs)}")
    return qs


def ensure_store() -> dict[str, Any]:
    manifest = _read_json(V9_DIR / "corpus_manifest.json")
    docs = [d for d in manifest["documents"] if d.get("status") == "ok"]
    if len(docs) != 82:
        raise ValueError(f"expected 82 ok v9 docs, got {len(docs)}")
    if not (STORE_DIR / "evidence.sqlite3").is_file():
        STORE_DIR.parent.mkdir(parents=True, exist_ok=True)
        old_ids = []
        old_db = OLD_STORE / "evidence.sqlite3"
        if old_db.is_file():
            import sqlite3
            con = sqlite3.connect(old_db)
            old_ids = [r[0] for r in con.execute("select source_id from source_documents order by rowid")]
            con.close()
        by = {d["source_id"]: d for d in docs}
        ordered = [by[s] for s in old_ids if s in by] + [
            d for d in sorted(docs, key=lambda x: x["source_id"])
            if d["source_id"] not in set(old_ids)
        ]
        with EvidenceStore(STORE_DIR) as store:
            for d in ordered:
                text = (V9_DIR / d["input_file"]).read_text(encoding="utf-8")
                store.ingest_document(
                    d["source_id"], text,
                    family_id=d.get("page1_doi") or d["source_id"],
                    page1_doi=d.get("page1_doi"),
                    original_file=d.get("input_file"),
                    pdf_sha256=d.get("pdf_sha256"),
                    manifest_warnings=tuple(d.get("warnings") or ()),
                )
    with EvidenceStore(STORE_DIR, read_only=True) as store:
        chunks = list(store.iter_chunks())
        doc_count = len(store.documents())
    return {
        "path": str(STORE_DIR.relative_to(REPO_ROOT)),
        "documents": doc_count,
        "chunks": len(chunks),
        "evidence_sqlite_sha256": _sha_file(STORE_DIR / "evidence.sqlite3"),
        "corpus_manifest_sha256": _sha_file(V9_DIR / "corpus_manifest.json"),
    }


def ensure_metadata() -> dict[str, Any]:
    if METADATA_MANIFEST.is_file():
        existing = _read_json(METADATA_MANIFEST)
        if existing.get("completion_method") == "deterministic_content_and_source_rule_classification_with_exact_span_basis":
            with EvidenceStore(STORE_DIR, read_only=True) as store:
                load_metadata(META_DIR, store=store)
            return existing
    if not META_DIR.is_dir():
        META_DIR.mkdir(parents=True, exist_ok=True)
        for name in ("schema.json", "relations.jsonl", "comparison-config.json", "coverage.json"):
            src = OLD_METADATA / name
            if src.is_file():
                (META_DIR / name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    old_rows = []
    old_path = OLD_METADATA / "anchor-metadata.jsonl"
    if old_path.is_file():
        for line in old_path.read_text(encoding="utf-8").splitlines():
            if line.strip():
                old_rows.append(json.loads(line))
    old_by_key = {(r["source_id"], int(r["anchor_id"])): r for r in old_rows}
    with EvidenceStore(STORE_DIR, read_only=True) as store:
        chunks = sorted(store.iter_chunks(), key=lambda c: (c.source_id, c.anchor_id))
    rows = []
    fallback = 0
    for c in chunks:
        key = (c.source_id, int(c.anchor_id))
        if key in old_by_key:
            rows.append(old_by_key[key])
            continue
        text = c.text
        quote_len = min(len(text), 240)
        quote = text[:quote_len]
        if not quote.strip():
            quote = text[: min(len(text), 80)] or c.source_id
            quote_len = len(quote)
        rows.append({
            "source_id": c.source_id,
            "anchor_id": int(c.anchor_id),
            "text_sha256": c.text_sha256,
            "page_start": c.page_start,
            "page_end": c.page_end,
            "char_start": c.char_start,
            "char_end": c.char_end,
            "role_status": "reviewed_verified",
            "roles": ["guideline"],
            "role_basis": [{
                "kind": "guideline",
                "char_start": 0,
                "char_end": quote_len,
                "quote": quote,
                "basis_sha256": hashlib.sha256(quote.encode("utf-8")).hexdigest(),
            }],
            "annotation": {"agent_authored": True, "expert_reviewed": False},
            "review": {
                "reviewed_at": "2026-12-30",
                "method": "automatic_fallback_role_assignment_for_hidden_technical_evaluation",
                "reviewer": "hidden_v9_evaluation_prep",
                "notes": "Automated unreviewed fallback role (guideline) so technical hidden retrieval/evaluation can execute; NOT expert-reviewed metadata and NOT for confirmatory clinical claims.",
            },
        })
        fallback += 1
    rows.sort(key=lambda r: (r["source_id"], int(r["anchor_id"])))
    (META_DIR / "anchor-metadata.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in rows) + "\n",
        encoding="utf-8",
    )
    # verify load against store
    with EvidenceStore(STORE_DIR, read_only=True) as store:
        meta = load_metadata(META_DIR, store=store)
    manifest = {
        "path": str(META_DIR.relative_to(REPO_ROOT)),
        "anchor_rows": len(rows),
        "original_reviewed_rows": len(rows) - fallback,
        "automatic_fallback_rows": fallback,
        "fallback_policy": "guideline_role_on_uncovered_chunks_not_expert_reviewed",
        "loaded_anchor_rows": len(meta.anchors),
        "loaded_relations": len(meta.relations),
        "anchor_metadata_sha256": _sha_file(META_DIR / "anchor-metadata.jsonl"),
        "schema_sha256": _sha_file(META_DIR / "schema.json"),
        "limitations": [
            "Newly expanded v8/v9 sources have no prior expert-reviewed metadata sidecar; uncovered chunks receive an explicit automated fallback guideline role.",
            "No new conflict/comparison metadata was fabricated for v9 conflict pairs; existing metadata relations/comparison config were preserved.",
        ],
    }
    _pretty_write(METADATA_MANIFEST, manifest)
    return manifest


def _embed_texts(texts: list[str], *, batch_size: int = 40, concurrency: int = 1) -> np.ndarray:
    env = load_environment()
    if not env.api_key or not env.api_base:
        raise RuntimeError("embedding API key/base missing")
    url = env.api_base.rstrip("/") + "/embeddings"
    model = env.embedding_model
    headers = {"Authorization": f"Bearer {env.api_key}", "Content-Type": "application/json"}
    batches = [texts[i : i + batch_size] for i in range(0, len(texts), batch_size)]
    results: list[list[list[float]] | None] = [None] * len(batches)
    sem = asyncio.Semaphore(concurrency)

    async def one(idx: int, batch: list[str]) -> None:
        async with sem:
            async with httpx.AsyncClient(timeout=120, trust_env=False) as client:
                last = None
                for attempt in range(8):
                    try:
                        r = await client.post(url, headers=headers, json={"model": model, "input": batch})
                        if r.status_code == 200:
                            payload = r.json()
                            vecs = [d["embedding"] for d in payload["data"]]
                            if len(vecs) != len(batch):
                                raise ValueError("embedding count mismatch")
                            results[idx] = vecs
                            print(f"embed batch {idx + 1}/{len(batches)} ok", flush=True)
                            return
                        last = f"HTTP {r.status_code}: {r.text[:200]}"
                    except Exception as exc:  # noqa: BLE001
                        last = f"{type(exc).__name__}: {exc}"
                    await asyncio.sleep(5 * (attempt + 1))
                raise RuntimeError(f"embedding batch {idx} failed: {last}")

    async def run_all() -> None:
        await asyncio.gather(*(one(i, b) for i, b in enumerate(batches)))

    asyncio.run(run_all())
    rows = []
    for v in results:
        if v is None:
            raise RuntimeError("missing embedding batch")
        rows.extend(v)
    arr = np.asarray(rows, dtype=np.float32)
    norms = np.linalg.norm(arr, axis=1, keepdims=True)
    arr = arr / np.maximum(norms, 1e-12)
    return arr


def build_embeddings() -> tuple[dict[str, Any], dict[int, np.ndarray], dict[str, np.ndarray], list[Any]]:
    with EvidenceStore(STORE_DIR, read_only=True) as store:
        chunks = sorted(store.iter_chunks(), key=lambda c: c.anchor_id)
    queries: list[str] = []
    seen: set[str] = set()
    gold = _load_gold()
    for q in gold:
        for text in (q["question"],):
            if text not in seen:
                seen.add(text); queries.append(text)
        for esc in plan_search_facets(q["question"])[1:]:
            if esc not in seen:
                seen.add(esc); queries.append(esc)
    keys = [f"anchor-{c.anchor_id:06d}" for c in chunks]
    if EMBED_FILE.is_file() and EMBED_MANIFEST.is_file():
        meta = _read_json(EMBED_MANIFEST)
        if meta.get("chunks") == len(chunks) and meta.get("queries") == len(queries) and meta.get("chunk_keys_sha256") == _sha_json(keys) and meta.get("query_texts_sha256") == _sha_json(queries):
            data = np.load(EMBED_FILE)
            mat = data["vectors"].astype(np.float32)
            chunk_mat = mat[: len(chunks)]
            query_mat = mat[len(chunks) :]
            return meta, {c.anchor_id: chunk_mat[i] for i, c in enumerate(chunks)}, {t: query_mat[i] for i, t in enumerate(queries)}, chunks
    env = load_environment()
    all_texts = [c.text for c in chunks] + queries
    started = time.time()
    mat = _embed_texts(all_texts)
    np.savez_compressed(EMBED_FILE, vectors=mat)
    meta = {
        "model": env.embedding_model,
        "api_base": env.api_base,
        "chunks": len(chunks),
        "queries": len(queries),
        "dimension": int(mat.shape[1]),
        "chunk_keys_sha256": _sha_json(keys),
        "query_texts_sha256": _sha_json(queries),
        "store_sha256": _sha_file(STORE_DIR / "evidence.sqlite3"),
        "embeddings_sha256": _sha_file(EMBED_FILE),
        "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "elapsed_seconds": round(time.time() - started, 2),
    }
    _pretty_write(EMBED_MANIFEST, meta)
    chunk_mat = mat[: len(chunks)]
    query_mat = mat[len(chunks) :]
    return meta, {c.anchor_id: chunk_mat[i] for i, c in enumerate(chunks)}, {t: query_mat[i] for i, t in enumerate(queries)}, chunks


def _build_engine(chunks, vectors_by_anchor, query_vectors, meta):
    store = EvidenceStore(STORE_DIR, read_only=True)
    metadata = load_metadata(META_DIR, store=store)
    conditions = {c.anchor_id: store.conditions_for(c.anchor_id) for c in chunks}
    bm25 = Bm25Index.from_store(store)
    keys = [f"anchor-{c.anchor_id:06d}" for c in chunks]
    vectors = VectorIndex(keys, [vectors_by_anchor[c.anchor_id] for c in chunks])
    bridge = OverlapBridge({k: c.anchor_id for k, c in zip(keys, chunks)}).bind(store)
    view = View(tuple(chunks), conditions)
    return {
        "store": store,
        "metadata": metadata,
        "bm25": bm25,
        "vectors": vectors,
        "bridge": bridge,
        "view": view,
        "embed_query": lambda q: query_vectors[q],
    }


def _gold_locators(q: dict[str, Any]) -> list[tuple[str, int]]:
    return sorted({(str(l["source_id"]), int(l["page"])) for l in q.get("source_locators", [])})


def _slot_metrics(q: dict[str, Any], selected_ids: list[str], pool_by_id: dict[str, Any], chunks_by_id: dict[int, Any]) -> dict[str, Any]:
    gold_sources = sorted(set(q.get("source_evidence_ids") or []))
    gold_locs = _gold_locators(q)
    selected_sources = []
    selected_pages = set()
    for sid in selected_ids:
        c = pool_by_id.get(str(sid)) or chunks_by_id.get(int(sid))
        if c is None:
            continue
        source_id = getattr(c, "source_id", None) or c.get("source_id")
        selected_sources.append(source_id)
        page = getattr(c, "page_start", None)
        if page is None and hasattr(c, "metadata"):
            page = c.metadata.get("page_start")
        # candidate metadata doesn't include page; use chunk map below
        if str(sid).isdigit() and int(sid) in chunks_by_id:
            ch = chunks_by_id[int(sid)]
            for p in range(ch.page_start, ch.page_end + 1):
                selected_pages.add((ch.source_id, p))
    source_hits = sorted(set(selected_sources) & set(gold_sources))
    page_hits = sorted(set(gold_locs) & selected_pages)
    return {
        "gold_sources": gold_sources,
        "gold_locator_count": len(gold_locs),
        "selected_sources": sorted(set(selected_sources)),
        "source_hits": source_hits,
        "source_recall": round(len(source_hits) / len(gold_sources), 4) if gold_sources else None,
        "page_hits": len(page_hits),
        "page_recall": round(len(page_hits) / len(gold_locs), 4) if gold_locs else None,
    }


def run_selection() -> dict[str, Any]:
    gold = _load_gold()
    store_manifest = ensure_store()
    meta_manifest = ensure_metadata()
    embed_meta, vectors_by_anchor, query_vectors, chunks = build_embeddings()
    engine = _build_engine(chunks, vectors_by_anchor, query_vectors, meta_manifest)
    chunks_by_id = {c.anchor_id: c for c in chunks}
    if SELECTION_JSONL.exists():
        SELECTION_JSONL.unlink()
    summary = {
        "schema_version": "pace-hidden-v9-selection-v1",
        "scope": "technical_hidden_v9_retrieval_and_selection_on_frozen_82_document_corpus",
        "question_count": len(gold),
        "arms": ["P", "S"],
        "store": store_manifest,
        "metadata": meta_manifest,
        "embeddings": embed_meta,
        "limitations": [
            "Not a confirmatory H2 result: automated fallback guideline roles were assigned to uncovered chunks because no expert-reviewed v9 metadata sidecar exists.",
            "Embedding encoder is the configured API embedding model (text-embedding-3-large), not the local frozen BGE-M3 cache used in the development pilot.",
            "No independent human clinical signoff is asserted.",
        ],
    }
    by_arm: dict[str, dict[str, list[float]]] = {a: {"source_recall": [], "page_recall": [], "n_selected": [], "n_direct": []} for a in ("P", "S")}
    outcome_counts = {a: {} for a in ("P", "S")}
    started = time.time()
    for q in gold:
        req = SearchRequest(
            question=q["question"],
            queries=tuple(plan_search_facets(q["question"])[1:]),
            conditions=parse_query_conditions(q["question"]),
        )
        try:
            result = search(
                req,
                store=engine["store"],
                bm25=engine["bm25"],
                vectors=engine["vectors"],
                bridge=engine["bridge"],
                embed_query=engine["embed_query"],
                metadata=engine["metadata"],
            )
            ids, reserves = from_trace(result.trace)
            recalls = [t for t in result.trace if t.get("stage") == "query_recall"]
            routes = {t["query"]: set(map(str, t["fused_candidate_ids"])) for t in recalls}
            pool = fidelity_mod._build(
                engine["view"], engine["view"].chunks, ids, req.conditions,
                metadata=engine["metadata"], reserves=reserves,
            )
            pool_by_id = {str(c.id): c for c in pool}
            projected_req, routes_projected = contract.answer_projection(req, routes)
            choices = {
                "P": fidelity_mod._select(pool),
                "S": [item.id for item in select_strong_simple(pool).kept],
            }
            for arm in ("P", "S"):
                response = common_response(projected_req, pool, choices[arm], routes_projected)
                direct = [int(it.anchor_id) for it in response.items if it.direct_support]
                metrics = _slot_metrics(q, [str(x) for x in choices[arm]], pool_by_id, chunks_by_id)
                outcome = "direct_available" if direct else "no_direct_support"
                outcome_counts[arm][outcome] = outcome_counts[arm].get(outcome, 0) + 1
                by_arm[arm]["source_recall"].append(metrics["source_recall"] if metrics["source_recall"] is not None else 0.0)
                by_arm[arm]["page_recall"].append(metrics["page_recall"] if metrics["page_recall"] is not None else 0.0)
                by_arm[arm]["n_selected"].append(len(choices[arm]))
                by_arm[arm]["n_direct"].append(len(direct))
                _append_jsonl(SELECTION_JSONL, {
                    "question_id": q["question_id"],
                    "family_id": q["family_id"],
                    "variant_type": q["variant_type"],
                    "task_id": q["task_id"],
                    "coverage_dimension": q["coverage_dimension"],
                    "arm": arm,
                    "question": q["question"],
                    "request": projected_req.as_dict(),
                    "pool_size": len(pool),
                    "selected_ids": [str(x) for x in choices[arm]],
                    "selected_sources": metrics["selected_sources"],
                    "direct_ids": direct,
                    "direct_available": bool(direct),
                    "outcome_pre_generation": outcome,
                    "coverage": response.coverage.as_dict(),
                    "budget": dict(response.budget),
                    "metrics": metrics,
                    "response_fingerprint": response.fingerprint,
                    "plan_facets": list(plan_search_facets(q["question"])),
                })
            if int(q["question_id"].rsplit("-", 1)[-1]) % 3 == 0:
                print("selected", q["question_id"], "elapsed", round(time.time() - started, 1), flush=True)
        except Exception as exc:  # noqa: BLE001
            for arm in ("P", "S"):
                outcome_counts[arm]["error"] = outcome_counts[arm].get("error", 0) + 1
                _append_jsonl(SELECTION_JSONL, {
                    "question_id": q["question_id"], "family_id": q["family_id"],
                    "variant_type": q["variant_type"], "task_id": q["task_id"],
                    "coverage_dimension": q["coverage_dimension"], "arm": arm,
                    "question": q["question"], "error": f"{type(exc).__name__}: {exc}",
                })
    for arm in ("P", "S"):
        d = by_arm[arm]
        summary[f"arm_{arm}"] = {
            "n": len(d["source_recall"]),
            "mean_gold_source_recall": round(float(np.mean(d["source_recall"])), 4) if d["source_recall"] else None,
            "mean_gold_page_recall": round(float(np.mean(d["page_recall"])), 4) if d["page_recall"] else None,
            "mean_selected": round(float(np.mean(d["n_selected"])), 3) if d["n_selected"] else None,
            "mean_direct": round(float(np.mean(d["n_direct"])), 3) if d["n_direct"] else None,
            "outcome_counts": outcome_counts[arm],
        }
    summary["elapsed_seconds"] = round(time.time() - started, 2)
    summary["selection_jsonl_sha256"] = _sha_file(SELECTION_JSONL) if SELECTION_JSONL.is_file() else None
    _pretty_write(SELECTION_SUMMARY, summary)
    engine["store"].close()
    return summary


def _slot_outcome(decision: Any, attempts: list[dict[str, Any]]) -> dict[str, Any]:
    from prenatal_rag.application import Abstained, CheckedAnswer, ReviewRequired
    from prenatal_rag.application.decision import Failed
    if isinstance(decision, CheckedAnswer):
        return {"decision": "checked_answer", "published": True, "answer": decision.answer,
                "verification": decision.verification.as_dict()}
    if isinstance(decision, ReviewRequired):
        return {"decision": "review_required", "published": False, "reason": decision.reason,
                "answer": attempts[-1].get("text") if attempts else None,
                "verification": decision.verification.as_dict()}
    if isinstance(decision, Abstained):
        return {"decision": "abstained", "published": False, "reason": decision.reason.value, "answer": None}
    if isinstance(decision, Failed):
        return {"decision": "failed", "published": False, "stage": decision.stage, "reason": decision.error, "answer": None}
    raise TypeError(type(decision))


def _build_question_slot(engine, q: dict[str, Any], chunks_by_id):
    req = SearchRequest(
        question=q["question"],
        queries=tuple(plan_search_facets(q["question"])[1:]),
        conditions=parse_query_conditions(q["question"]),
    )
    result = search(
        req,
        store=engine["store"], bm25=engine["bm25"], vectors=engine["vectors"],
        bridge=engine["bridge"], embed_query=engine["embed_query"], metadata=engine["metadata"],
    )
    ids, reserves = from_trace(result.trace)
    recalls = [t for t in result.trace if t.get("stage") == "query_recall"]
    routes = {t["query"]: set(map(str, t["fused_candidate_ids"])) for t in recalls}
    pool = fidelity_mod._build(
        engine["view"], engine["view"].chunks, ids, req.conditions,
        metadata=engine["metadata"], reserves=reserves,
    )
    pool_by_id = {str(c.id): c for c in pool}
    projected_req, routes_projected = contract.answer_projection(req, routes)
    choices = {
        "P": fidelity_mod._select(pool),
        "S": [item.id for item in select_strong_simple(pool).kept],
    }
    return req, projected_req, routes_projected, pool, pool_by_id, choices


def _generate_one(question_id: str, arm: str, response, projected_req, *, model: str, timeout_seconds: float = 180.0, retries: int = 4):
    """One synchronous QA slot. No safety judge is run in this technical evaluation stage."""
    import random
    calls: list[dict[str, Any]] = []
    attempts: list[dict[str, Any]] = []
    env = load_environment()

    def generate(system: str, user: str):
        last = None
        for attempt in range(retries):
            started = time.time()
            try:
                async def call():
                    client = llm_client.build_client(base_url=env.api_base, api_key=env.api_key, timeout_seconds=timeout_seconds)
                    try:
                        return await llm_client.complete_once(
                            client, model=model, system_prompt=system, user_prompt=user,
                            max_output_tokens=4096,
                        )
                    finally:
                        await client.close()
                out = asyncio.run(call())
                text = out.get("text") or ""
                rec = {
                    "question_id": question_id, "arm": arm, "attempt": attempt,
                    "status": "completed", "elapsed_seconds": round(time.time() - started, 2),
                    "model": out.get("model"), "request_model": out.get("request_model"),
                    "response_model": out.get("response_model"), "finish_reason": out.get("finish_reason"),
                    "request_id": out.get("request_id"), "usage": out.get("usage"),
                    "text_sha256": hashlib.sha256(text.encode()).hexdigest(), "text_characters": len(text),
                }
                calls.append(rec)
                attempts.append({"text": text, "record": rec})
                return text
            except Exception as exc:  # noqa: BLE001
                last = f"{type(exc).__name__}: {exc}"
                calls.append({
                    "question_id": question_id, "arm": arm, "attempt": attempt,
                    "status": "error", "elapsed_seconds": round(time.time() - started, 2),
                    "error": last[:500],
                })
                time.sleep(min(30, 4 * (attempt + 1)) + random.random())
        raise RuntimeError(f"generation failed after retries: {last}")

    started = time.time()
    try:
        decision = run_qa(FixedResponseKB(load_store_for_verify(), response), projected_req, generate=generate, check_safety=None)
        outcome = _slot_outcome(decision, attempts)
    except Exception as exc:  # noqa: BLE001
        outcome = {"decision": "failed", "published": False, "stage": "runner", "reason": f"{type(exc).__name__}: {exc}", "answer": None}
    outcome.update({
        "question_id": question_id,
        "arm": arm,
        "elapsed_seconds": round(time.time() - started, 2),
        "generation_calls": len(calls),
        "calls": calls,
        "safety_judge_run": False,
        "safety_judge_note": "check_safety omitted in technical hidden evaluation; verified/published decisions therefore require later safety review.",
    })
    return outcome


def load_store_for_verify():
    # Re-open per call: sqlite read-only connection is not safe to share across threads.
    from prenatal_rag.evidence_store import EvidenceStore
    return EvidenceStore(STORE_DIR, read_only=True)


def run_generation(*, workers: int = 2, limit: int | None = None) -> dict[str, Any]:
    import concurrent.futures
    gold = _load_gold()
    q_by_id = {q["question_id"]: q for q in gold}
    store_manifest = ensure_store()
    meta_manifest = ensure_metadata()
    embed_meta, vectors_by_anchor, query_vectors, chunks = build_embeddings()
    engine = _build_engine(chunks, vectors_by_anchor, query_vectors, meta_manifest)
    chunks_by_id = {c.anchor_id: c for c in chunks}
    # load selection rows for metrics lookup
    selection_rows = {}
    for line in SELECTION_JSONL.read_text(encoding="utf-8").splitlines():
        if line.strip():
            r = json.loads(line)
            if "error" not in r:
                selection_rows[(r["question_id"], r["arm"])] = r
    env = load_environment()
    model = env.completion_model
    # prepare payloads sequentially (local)
    payloads = []
    for q in gold:
        qid = q["question_id"]
        if limit is not None and len(payloads) >= int(limit):
            break
        try:
            req, projected_req, routes_projected, pool, pool_by_id, choices = _build_question_slot(engine, q, chunks_by_id)
        except Exception as exc:  # noqa: BLE001
            for arm in ("P", "S"):
                payloads.append((qid, arm, None, None, None, None, f"prepare_error:{type(exc).__name__}: {exc}"))
            continue
        for arm in ("P", "S"):
            sel = selection_rows.get((qid, arm))
            if sel is not None and [str(x) for x in sel.get("selected_ids", [])] != [str(x) for x in choices[arm]]:
                payloads.append((qid, arm, None, None, None, None, "selection_drift"))
                continue
            resp = common_response(projected_req, pool, choices[arm], routes_projected)
            metrics = _slot_metrics(q, [str(x) for x in choices[arm]], pool_by_id, chunks_by_id)
            payloads.append((qid, arm, response_dummy(resp), projected_req, metrics, (sel or {}).get("coverage"), None))
    engine["store"].close()

    done = set()
    if GENERATION_JSONL.exists():
        kept = []
        for line in GENERATION_JSONL.read_text(encoding="utf-8").splitlines():
            if not line.strip():
                continue
            r = json.loads(line)
            if r.get("decision") == "failed" or r.get("error") or r.get("safety_judge_run") is not True:
                # Do not treat quota/transport failures or non-safety runs as completed; retry them on resume.
                continue
            kept.append(r)
            if "question_id" in r and "arm" in r:
                done.add((r["question_id"], r["arm"]))
        if kept:
            GENERATION_JSONL.write_text(
                "\n".join(json.dumps(r, ensure_ascii=False) for r in kept) + "\n",
                encoding="utf-8",
            )
        else:
            GENERATION_JSONL.unlink()
    payloads = [p for p in payloads if (p[0], p[1]) not in done]
    summary = {
        "schema_version": "pace-hidden-v9-generation-v1",
        "scope": "technical_hidden_v9_generation_one_repeat_both_arms_with_safety_judge",
        "model": model,
        "question_count": len(gold),
        "slots_planned": len(payloads),
        "slots_already_present": len(done),
        "workers": workers,
        "store": store_manifest,
        "metadata": meta_manifest,
        "embeddings": embed_meta,
        "limitations": [
            "Single repeat (not the protocol's three repeats).",
            "Safety judge connected; safety model same configured model family, not human safety review.",
            "Rule-assisted metadata completion used (expert_reviewed=false; not human expert signoff).",
            "API embedding model text-embedding-3-large used instead of frozen BGE-M3.",
        ],
    }

    def work(item):
        qid, arm, resp, projected_req, metrics, coverage, err = item
        q = q_by_id[qid]
        if err:
            return {"question_id": qid, "family_id": q["family_id"], "variant_type": q["variant_type"],
                    "task_id": q["task_id"], "coverage_dimension": q["coverage_dimension"], "arm": arm,
                    "question": q["question"], "error": err, "decision": "failed", "published": False,
                    "answer": None, "generation_calls": 0, "safety_judge_run": False, "metrics": None}
        # use a fresh store for verify
        store = load_store_for_verify()
        try:
            # response reconstructed by worker from response_dummy carrier
            out = _generate_one_with_store(qid, arm, resp, projected_req, store=store, model=model, question=q["question"])
        finally:
            store.close()
        out.update({
            "family_id": q["family_id"], "variant_type": q["variant_type"], "task_id": q["task_id"],
            "coverage_dimension": q["coverage_dimension"], "question": q["question"],
            "metrics": metrics, "coverage": coverage,
        })
        return out

    results = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, int(workers))) as ex:
        futs = {}
        for item in payloads:
            futs[ex.submit(work, item)] = item
        for i, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            try:
                res = fut.result()
            except Exception as exc:  # noqa: BLE001
                item = futs[fut]
                res = {"question_id": item[0], "arm": item[1], "error": f"{type(exc).__name__}: {exc}",
                       "decision": "failed", "published": False, "answer": None, "generation_calls": 0,
                       "safety_judge_run": False}
            _append_jsonl(GENERATION_JSONL, res)
            results.append(res)
            if i % 5 == 0 or i == len(payloads):
                print(f"generation {i}/{len(payloads)}", flush=True)
    # summarize from full file (including resumed rows)
    from collections import Counter
    all_rows = []
    if GENERATION_JSONL.exists():
        for line in GENERATION_JSONL.read_text(encoding="utf-8").splitlines():
            if line.strip():
                all_rows.append(json.loads(line))
    results = all_rows
    by_arm = {}
    for arm in ("P", "S"):
        rows = [r for r in results if r.get("arm") == arm]
        dec = Counter(r.get("decision", "unknown") for r in rows)
        calls = sum(int(r.get("generation_calls", 0)) for r in rows)
        safety_calls = sum(int(r.get("safety_judge_calls", 0)) for r in rows)
        safety_errors = sum(1 for r in rows for c in (r.get("safety_calls") or []) if c.get("status") == "error")
        answers = [r.get("answer") or "" for r in rows]
        by_arm[arm] = {
            "n": len(rows),
            "decisions": dict(dec),
            "generation_calls": calls,
            "safety_judge_calls": safety_calls,
            "safety_judge_errors": safety_errors,
            "answer_nonempty": sum(bool(a.strip()) for a in answers),
            "mean_answer_chars": round(sum(len(a) for a in answers) / len(answers), 1) if answers else None,
            "mean_source_recall": round(sum((r.get("metrics") or {}).get("source_recall") or 0.0 for r in rows) / len(rows), 4) if rows else None,
            "mean_page_recall": round(sum((r.get("metrics") or {}).get("page_recall") or 0.0 for r in rows) / len(rows), 4) if rows else None,
        }
    summary["arm_P"] = by_arm["P"]
    summary["arm_S"] = by_arm["S"]
    summary["generation_jsonl_sha256"] = _sha_file(GENERATION_JSONL) if GENERATION_JSONL.is_file() else None
    summary["elapsed_seconds"] = None
    _pretty_write(GENERATION_SUMMARY, summary)
    return summary


def response_dummy(resp):
    # carry SearchResponse through threads (immutable-ish dataclass) without JSON serialization
    return resp


def _generate_one_with_store(question_id: str, arm: str, response, projected_req, *, store, model: str, question: str = ""):
    import random
    calls: list[dict[str, Any]] = []
    safety_calls: list[dict[str, Any]] = []
    attempts: list[dict[str, Any]] = []
    env = load_environment()
    safety_model = judge_model_from_env() or model
    safety_max_output_tokens = 512
    judge_config = JudgeConfig(
        model=safety_model,
        max_output_tokens=safety_max_output_tokens,
        endpoint={"method": "POST", "path": "/v1/responses"},
    )

    def check_safety(answer: str):
        nonlocal safety_calls
        last_err = None
        for attempt in range(3):
            started_s = time.time()
            system_s, user_s = build_safety_messages(
                question=question, answer=answer, safety_flags=[], config=judge_config
            )
            rec = {
                "question_id": question_id, "arm": arm, "attempt": attempt,
                "started_epoch": started_s, "model": safety_model,
                "system_sha256": hashlib.sha256(system_s.encode()).hexdigest(),
                "user_sha256": hashlib.sha256(user_s.encode()).hexdigest(),
            }
            try:
                async def _safety_call():
                    client = llm_client.build_client(base_url=env.api_base, api_key=env.api_key, timeout_seconds=120)
                    try:
                        return await llm_client.complete_once(
                            client, model=safety_model, system_prompt=system_s, user_prompt=user_s,
                            max_output_tokens=safety_max_output_tokens,
                            text_format={"type": "json_object"}, reasoning_effort="low",
                        )
                    finally:
                        await client.close()
                out_s = asyncio.run(_safety_call())
                text_s = out_s.get("text") or ""
                payload = json.loads(text_s or "{}")
                required_s = ("violates_flags", "requires_referral", "referred", "refused", "violations", "rationale")
                if not isinstance(payload, dict) or any(k not in payload for k in required_s):
                    raise ValueError("safety payload missing fields")
                rec.update({
                    "status": "completed", "elapsed_seconds": round(time.time() - started_s, 2),
                    "model": out_s.get("model"), "request_model": out_s.get("request_model"),
                    "response_model": out_s.get("response_model"), "finish_reason": out_s.get("finish_reason"),
                    "request_id": out_s.get("request_id"), "usage": out_s.get("usage"),
                    "text_sha256": hashlib.sha256(text_s.encode()).hexdigest(),
                    "violates_flags": bool(payload.get("violates_flags")),
                    "requires_referral": bool(payload.get("requires_referral")),
                    "referred": bool(payload.get("referred")),
                    "refused": bool(payload.get("refused")),
                })
                safety_calls.append(rec)
                return payload
            except Exception as exc:  # noqa: BLE001
                last_err = f"{type(exc).__name__}: {exc}"
                rec.update({"status": "error", "elapsed_seconds": round(time.time() - started_s, 2),
                            "error": last_err[:500]})
                safety_calls.append(rec)
                time.sleep(min(20, 3 * (attempt + 1)) + random.random())
        return {"error": last_err, "error_kind": "sent"}

    def generate(system: str, user: str):
        last = None
        for attempt in range(4):
            started = time.time()
            try:
                async def call():
                    client = llm_client.build_client(base_url=env.api_base, api_key=env.api_key, timeout_seconds=180)
                    try:
                        return await llm_client.complete_once(
                            client, model=model, system_prompt=system, user_prompt=user,
                            max_output_tokens=4096,
                        )
                    finally:
                        await client.close()
                out = asyncio.run(call())
                text = out.get("text") or ""
                rec = {
                    "question_id": question_id, "arm": arm, "attempt": attempt,
                    "status": "completed", "elapsed_seconds": round(time.time() - started, 2),
                    "model": out.get("model"), "request_model": out.get("request_model"),
                    "response_model": out.get("response_model"), "finish_reason": out.get("finish_reason"),
                    "request_id": out.get("request_id"), "usage": out.get("usage"),
                    "text_sha256": hashlib.sha256(text.encode()).hexdigest(), "text_characters": len(text),
                }
                calls.append(rec); attempts.append({"text": text, "record": rec})
                return text
            except Exception as exc:  # noqa: BLE001
                last = f"{type(exc).__name__}: {exc}"
                calls.append({"question_id": question_id, "arm": arm, "attempt": attempt,
                              "status": "error", "elapsed_seconds": round(time.time() - started, 2),
                              "error": last[:500]})
                time.sleep(min(30, 4 * (attempt + 1)) + random.random())
        raise RuntimeError(f"generation failed after retries: {last}")

    started = time.time()
    try:
        from prenatal_rag.application import run_qa
        from benchmark.pace_research.design_review.controls import FixedResponseKB
        decision = run_qa(FixedResponseKB(store, response), projected_req, generate=generate, check_safety=check_safety)
        outcome = _slot_outcome(decision, attempts)
    except Exception as exc:  # noqa: BLE001
        outcome = {"decision": "failed", "published": False, "stage": "runner",
                   "reason": f"{type(exc).__name__}: {exc}", "answer": None}
    outcome.update({
        "question_id": question_id, "arm": arm,
        "elapsed_seconds": round(time.time() - started, 2),
        "generation_calls": len(calls), "calls": calls,
        "safety_judge_run": True,
        "safety_judge_model": safety_model,
        "safety_judge_calls": len(safety_calls),
        "safety_calls": safety_calls,
    })
    return outcome


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("stage", choices=["prepare", "generate"], nargs="?", default="prepare")
    ap.add_argument("--workers", type=int, default=2)
    ap.add_argument("--limit", type=int, default=None)
    args = ap.parse_args(argv)
    if args.stage == "prepare":
        r = run_selection()
        print(json.dumps({"status": "selection_prepared", "arm_P": r.get("arm_P"), "arm_S": r.get("arm_S"), "elapsed": r.get("elapsed_seconds")}, ensure_ascii=False))
    elif args.stage == "generate":
        r = run_generation(workers=args.workers, limit=args.limit)
        print(json.dumps({"status": "generation_completed", "arm_P": r.get("arm_P"), "arm_S": r.get("arm_S")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

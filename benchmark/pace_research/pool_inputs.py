"""三臂共用的候选池输入(零 LLM、零 embedding API)。

- ``load_pool_inputs``:证据库锚点文本 + 按 ``vector_policy`` 构造的锚点向量(新池)与旧池对照。
- ``fuse_row``:快照三路排名的 RRF 融合序与 anchor→source 映射。
- ``eligible_pool``:融合序中仅保留具备向量的候选(三臂共用候选池,``retrieval_rank`` 为池内序号)。
"""

from __future__ import annotations

import json
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from typing import Any

from benchmark.pace_research.snapshot_wide_candidates import (
    DEFAULT_EVIDENCE_STORE,
    DEFAULT_LIGHT_RAG,
    build_vdb_bridge_detail,
)
from benchmark.pace_research.vector_policy import build_anchor_vectors
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval import reciprocal_rank_fusion
from prenatal_rag.retrieval.vectors import VectorIndex


@dataclass(frozen=True)
class PoolInputs:
    anchor_text: dict[int, str]
    vectors: dict[int, list[float]]
    legacy_vectors: dict[int, list[float]]
    pool_report: dict[str, Any]


def load_pool_inputs(*, use_source_coordinates: bool = False) -> PoolInputs:
    store = EvidenceStore(DEFAULT_EVIDENCE_STORE, read_only=True)
    try:
        chunks = list(store.iter_chunks())
        anchor_text = {c.anchor_id: c.text for c in chunks}
        anchor_spans = {c.anchor_id: (c.char_start, c.char_end) for c in chunks}
        source_ids = {c.source_id for c in chunks}
        source_texts = (
            {source_id: store.load_text(source_id) for source_id in source_ids}
            if use_source_coordinates else None
        )
        vdb_path = DEFAULT_LIGHT_RAG / "vdb_chunks.json"
        payload = json.loads(vdb_path.read_text(encoding="utf-8"))
        index = VectorIndex.from_vdb_json(vdb_path)
        key_to_anchor, meta = build_vdb_bridge_detail(store, payload)
    finally:
        store.close()
    vectors, legacy_vectors, pool_report = build_anchor_vectors(
        key_to_anchor=key_to_anchor,
        meta=meta,
        records={r["__id__"]: r for r in payload["data"]},
        vector_of=lambda key: list(index.vector(key)),
        anchors=[(c.anchor_id, c.source_id, c.text) for c in chunks],
        sids=source_ids,
        source_texts=source_texts,
        anchor_spans=anchor_spans,
        use_source_coordinates=use_source_coordinates,
    )
    return PoolInputs(
        anchor_text=anchor_text,
        vectors=vectors,
        legacy_vectors=legacy_vectors,
        pool_report=pool_report,
    )


def fuse_row(row: dict[str, Any]) -> tuple[list[int], dict[int, str | None]]:
    fused = [
        int(a)
        for a in reciprocal_rank_fusion(
            [row["bm25"]["ranking"], row["graph"]["ranking"], row["vector"]["ranking"]]
        )
    ]
    sources: dict[int, str | None] = {}
    for channel in ("bm25", "graph", "vector"):
        for s in row[channel]["scored"]:
            sources.setdefault(s["anchor_id"], s.get("source_id"))
    return fused, sources


def eligible_pool(
    fused: Sequence[Any],
    vectors: Mapping[int, Sequence[float]],
    sources: Mapping[int, str | None],
) -> list[dict[str, Any]]:
    """融合序中具备向量的候选(三臂共用候选池);``retrieval_rank`` 为池内序号。"""
    eligible = [int(a) for a in fused if int(a) in vectors]
    return [
        {"anchor_id": a, "source_id": sources.get(a), "retrieval_rank": i}
        for i, a in enumerate(eligible, start=1)
    ]

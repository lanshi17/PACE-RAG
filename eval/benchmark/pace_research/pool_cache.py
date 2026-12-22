"""候选池向量缓存：把 8–11 分钟的 ``build_anchor_vectors`` 变成可复现的一次性计算。

缓存只保存 ``PoolInputs`` 的三份产物（新池向量、旧池向量、政策报告），并以
**材料指纹 + 政策版本 + 实现版本** 作为键；指纹不符即作废重建，不静默复用。
不改变 ``vector_policy`` 的任何语义，也不参与选择目标。
"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any

from benchmark.pace_research.pool_inputs import PoolInputs, load_pool_inputs
from benchmark.pace_research.snapshot_wide_candidates import (
    DEFAULT_EVIDENCE_STORE,
    DEFAULT_LIGHT_RAG,
)
from benchmark.pace_research.vector_policy import IMPL_VERSION, POLICY_VERSION

__all__ = ["cache_key", "load_pool_inputs_cached"]


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def cache_key() -> dict[str, str]:
    return {
        "vdb_chunks.json": _sha256(DEFAULT_LIGHT_RAG / "vdb_chunks.json"),
        "evidence.sqlite3": _sha256(DEFAULT_EVIDENCE_STORE / "evidence.sqlite3"),
        "policy": POLICY_VERSION,
        "impl": IMPL_VERSION,
    }


def _dump(payload: PoolInputs) -> dict[str, Any]:
    return {
        "key": cache_key(),
        "anchor_text": {str(k): v for k, v in payload.anchor_text.items()},
        "vectors": {str(k): list(v) for k, v in payload.vectors.items()},
        "legacy_vectors": {str(k): list(v) for k, v in payload.legacy_vectors.items()},
        "pool_report": payload.pool_report,
    }


def _load(raw: MappingLike) -> PoolInputs:
    return PoolInputs(
        anchor_text={int(k): v for k, v in raw["anchor_text"].items()},
        vectors={int(k): list(v) for k, v in raw["vectors"].items()},
        legacy_vectors={int(k): list(v) for k, v in raw["legacy_vectors"].items()},
        pool_report=raw["pool_report"],
    )


MappingLike = dict[str, Any]


def load_pool_inputs_cached(cache_path: Path, *, refresh: bool = False) -> tuple[PoolInputs, str]:
    """返回 ``(PoolInputs, status)``；status ∈ cache_hit / cache_created / cache_stale。"""
    cache_path = Path(cache_path)
    key = cache_key()
    status = "cache_created"
    if cache_path.exists() and not refresh:
        raw = json.loads(cache_path.read_text(encoding="utf-8"))
        if raw.get("key") == key:
            return _load(raw), "cache_hit"
        status = "cache_stale"
    payload = load_pool_inputs()
    cache_path.parent.mkdir(parents=True, exist_ok=True)
    cache_path.write_text(
        json.dumps(_dump(payload), ensure_ascii=False) + "\n", encoding="utf-8"
    )
    return payload, status

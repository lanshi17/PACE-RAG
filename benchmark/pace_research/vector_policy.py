"""多片段向量处理政策（零 API）。

政策版本 ``mfv-policy-20261016-v1``;实现版本 ``mfv-impl-20261017-v2``。
依据 ``docs/2026-10-16/multi-fragment-vector-policy.md``。

1. 映射核验(``verify_mapping``):桥接给出的锚点必须与 ``meta.anchor`` 一致,行所属 source 与锚点
   source 一致,且在该 source 内**唯一**合格:完整包含(``anchor ⊂ row``、``row ⊂ anchor`` 或相等),
   或部分重叠且最长公共块 > ``PREFIX_ONLY_CHARS``。公共块不超过该值(仅前缀命中)不合格;
   归属不唯一或命中文本在行内多次出现,记为 unresolved。
2. 去重：核验通过的行中，归一化正文完全相同者保留键序最小者，其余记入 ``dedup_of``。
3. 聚合（``aggregate_units``）：去重后的单位向量等权平均再单位化。非有限、维度不一致、零向量、
   聚合后零范数均抛 ``ValueError``（携带锚点 ID），不以零向量替代。
4. 新池不因两两余弦排除锚点；``diagnostic_min_pairwise_cos`` 仅作诊断字段。旧规则
   （两两最小余弦 < ``LEGACY_AMBIGUITY_MIN_COS`` 则整锚点剔出）只用于 ``legacy`` 对照池。

坐标基准 ``COORD_BASIS``：行正文先去 SOURCE_ID 三行头，再把 ``## Page 1`` / ``## Page 2`` 替换为空格；
锚点与行正文均做 ``\\s+`` -> 单空格并 strip。无大小写或 Unicode 归一化。
区间 ``[start, end)`` 为该归一化串中的字符下标。
"""

from __future__ import annotations

import math
import re
from collections.abc import Callable, Iterable
from difflib import SequenceMatcher
from itertools import combinations
from typing import Any

POLICY_VERSION = "mfv-policy-20261016-v1"
IMPL_VERSION = "mfv-impl-20261019-v1"
COORD_BASIS = (
    "row: drop SOURCE_ID 3-line header, '## Page 1'/'## Page 2' -> space; "
    "both: \\s+ -> ' ' then strip; index = char offset, half-open [start,end)"
)
# 仅用于历史对照的旧池阈值，不参与新池构造。
LEGACY_AMBIGUITY_MIN_COS = 0.9

# 部分重叠的最长公共块字符数下限：不超过该值视为仅前缀命中，不合格。政策未给数值，沿用归因脚本既有常量，待用户确认。
PREFIX_ONLY_CHARS = 200

_WS = re.compile(r"\s+")


def coord_norm(text: str) -> str:
    return _WS.sub(" ", text).strip()


def row_body(content: str) -> str:
    if content.startswith("SOURCE_ID:"):
        content = "\n".join(content.split("\n")[3:])
    return coord_norm(content.replace("## Page 1", " ").replace("## Page 2", " "))


def row_source(record: dict[str, Any], sids: set[str]) -> str | None:
    """行所属 source：优先 SOURCE_ID 头，否则 full_doc_id；前缀相容且取最长。空标识返回 None。"""
    content = str(record.get("content", ""))
    if content.startswith("SOURCE_ID:"):
        ident = content[len("SOURCE_ID:") : content.find("\n")].strip()
    else:
        ident = str(record.get("full_doc_id", ""))
    if not ident:
        return None
    cands = [s for s in sids if ident.startswith(s) or s.startswith(ident)]
    return max(cands, key=len) if cands else None


def unit(vec: list[float] | tuple[float, ...]) -> list[float]:
    if not all(math.isfinite(x) for x in vec):
        raise ValueError("向量含非有限值")
    norm = math.sqrt(math.fsum(x * x for x in vec))
    if norm == 0.0:
        raise ValueError("零向量无法归一化")
    return [x / norm for x in vec]


def dot(a: list[float], b: list[float]) -> float:
    return math.fsum(x * y for x, y in zip(a, b, strict=True))


def _count_occurrences(hay: str, needle: str) -> int:
    count, start = 0, 0
    while (idx := hay.find(needle, start)) >= 0:
        count += 1
        start = idx + 1
    return count


def _longest_block(text: str, body: str) -> tuple[int, int, int, int]:
    """归一化锚点与行正文的最长公共连续块，返回 (a_start, a_end, r_start, r_end)；无公共字符时长度为 0。"""
    m = SequenceMatcher(None, text, body, autojunk=False).find_longest_match(0, len(text), 0, len(body))
    return m.a, m.a + m.size, m.b, m.b + m.size


def verify_mapping(
    *,
    row_key: str,
    row_sid: str | None,
    body: str,
    mapped_anchor: int,
    meta: dict[str, Any] | None,
    anchor_sid: str,
    same_source: list[tuple[int, str]],
) -> dict[str, Any]:
    """单行映射核验。``same_source`` 为该 source 内全部 ``(anchor_id, 归一化锚点文本)``。

    返回可序列化记录；``status`` ∈ {``verified``, ``unresolved``}，unresolved 时 ``reason`` 给出原因。
    """
    rec: dict[str, Any] = {
        "row": row_key,
        "mapped_anchor": mapped_anchor,
        "meta_anchor": None if meta is None else meta.get("anchor"),
        "bridge": None if meta is None else meta.get("bridge"),
        "bridge_match_chars": None if meta is None else meta.get("match_chars"),
        "status": "unresolved",
        "reason": None,
        "match": None,
        "candidates": [],
    }
    if meta is None or meta.get("bridge") != "ok":
        rec["reason"] = "no_bridge_meta"
        return rec
    if meta.get("anchor") != mapped_anchor:
        rec["reason"] = "meta_anchor_mismatch"
        return rec
    if row_sid != anchor_sid:
        rec["reason"] = "source_mismatch"
        return rec
    if not body:
        rec["reason"] = "empty_body"
        return rec

    short_seen = False
    for aid, text in same_source:
        if not text:
            continue
        a0, a1, r0, r1 = _longest_block(text, body)
        size = a1 - a0
        if size == 0:
            continue
        full_anchor = size == len(text)
        full_row = size == len(body)
        if full_anchor and full_row:
            mtype = "equal"
        elif full_anchor:
            mtype = "anchor_in_row"
        elif full_row:
            mtype = "row_in_anchor"
        elif size > PREFIX_ONLY_CHARS:
            mtype = "partial_overlap"
        else:
            short_seen = True
            continue
        block = text[a0:a1]
        rec["candidates"].append(
            {
                "anchor_id": aid,
                "match_type": mtype,
                "match_chars": size,
                "anchor_span": [a0, a1],
                "row_span": [r0, r1],
                "anchor_coverage": round(size / len(text), 4),
                "row_coverage": round(size / len(body), 4),
                "occurrences": max(_count_occurrences(body, block), _count_occurrences(text, block)),
            }
        )

    cands = rec["candidates"]
    # 政策:仅部分匹配(两侧均未完整覆盖)只能是候选命中,须独立来源坐标证据才能核实;
    # 无该证据时保持 unresolved。PREFIX_ONLY_CHARS 仅用于候选发现,不是验收门槛。
    full_cands = [c for c in cands if c["match_type"] != "partial_overlap"]
    if not cands:
        rec["reason"] = "short_partial_overlap" if short_seen else "no_overlap"
    elif not full_cands:
        rec["reason"] = "partial_overlap_unverified"
    elif mapped_anchor not in [c["anchor_id"] for c in full_cands]:
        rec["reason"] = "mapped_not_qualified"
    elif len(full_cands) > 1:
        rec["reason"] = "ambiguous_candidates"
    elif full_cands[0]["occurrences"] > 1:
        rec["reason"] = "ambiguous_position"
    else:
        rec["status"] = "verified"
        rec["match"] = full_cands[0]
    return rec


def aggregate_units(units: list[list[float]], *, anchor_id: int) -> list[float]:
    """等权平均后单位化。输入须为单位向量；失败时携带锚点 ID 抛出 ``ValueError``。"""
    if not units:
        raise ValueError(f"anchor {anchor_id}: 无可聚合向量")
    dim = len(units[0])
    if any(len(u) != dim for u in units):
        raise ValueError(f"anchor {anchor_id}: 维度不一致")
    mean = [math.fsum(col) / len(units) for col in zip(*units, strict=True)]
    try:
        return unit(mean)
    except ValueError as exc:
        raise ValueError(f"anchor {anchor_id}: 聚合后{exc}") from exc


def build_anchor_vectors(
    *,
    key_to_anchor: dict[str, int],
    meta: dict[str, dict[str, Any]],
    records: dict[str, dict[str, Any]],
    vector_of: Callable[[str], list[float]],
    anchors: Iterable[tuple[int, str, str]],
    sids: set[str],
) -> tuple[dict[int, list[float]], dict[int, list[float]], dict[str, Any]]:
    """返回 (新池 anchor→向量, 旧池 anchor→向量, 报告)。

    ``anchors`` 为 ``(anchor_id, source_id, 原始文本)``。报告对**所有已映射锚点**输出逐行核验、
    成员、去重与覆盖信息，不只输出多成员锚点。
    """
    anchor_list = list(anchors)
    anchor_sid = {aid: sid for aid, sid, _ in anchor_list}
    norm_by_aid = {aid: coord_norm(text) for aid, _, text in anchor_list}
    texts_by_source: dict[str, list[tuple[int, str]]] = {}
    for aid, sid, text in anchor_list:
        texts_by_source.setdefault(sid, []).append((aid, coord_norm(text)))

    by_anchor: dict[int, list[str]] = {}
    for key, aid in key_to_anchor.items():
        by_anchor.setdefault(aid, []).append(key)

    vectors: dict[int, list[float]] = {}
    legacy: dict[int, list[float]] = {}
    entries: dict[str, Any] = {}
    row_reasons: dict[str, int] = {}
    match_types: dict[str, int] = {}
    n_verified = 0
    n_dedup = 0

    for aid in sorted(by_anchor):
        keys = sorted(by_anchor[aid])
        raw = {k: unit(vector_of(k)) for k in keys}

        # 旧池（历史对照）：全部行，两两最小余弦 < 阈值则整锚点剔出。
        diag_min_cos: float | None = None
        if len(keys) == 1:
            legacy[aid] = raw[keys[0]]
        else:
            diag_min_cos = round(min(dot(raw[a], raw[b]) for a, b in combinations(keys, 2)), 4)
            if diag_min_cos >= LEGACY_AMBIGUITY_MIN_COS:
                legacy[aid] = aggregate_units([raw[k] for k in keys], anchor_id=aid)

        # 新池：映射核验 → 去重 → 聚合。
        same_source = texts_by_source.get(anchor_sid[aid], [])
        rows: list[dict[str, Any]] = []
        bodies: dict[str, str] = {}
        for k in keys:
            record = records[k]
            body = row_body(str(record.get("content", "")))
            bodies[k] = body
            rec = verify_mapping(
                row_key=k,
                row_sid=row_source(record, sids),
                body=body,
                mapped_anchor=aid,
                meta=meta.get(k),
                anchor_sid=anchor_sid[aid],
                same_source=same_source,
            )
            rows.append(rec)
            if rec["status"] == "verified":
                n_verified += 1
                mt = rec["match"]["match_type"]
                match_types[mt] = match_types.get(mt, 0) + 1
            else:
                row_reasons[rec["reason"]] = row_reasons.get(rec["reason"], 0) + 1

        kept_by_body: dict[str, str] = {}
        dedup_of: dict[str, str] = {}
        for r in rows:
            if r["status"] != "verified":
                continue
            k = r["row"]
            if bodies[k] in kept_by_body:
                dedup_of[k] = kept_by_body[bodies[k]]
            else:
                kept_by_body[bodies[k]] = k
        n_dedup += len(dedup_of)
        members = sorted(kept_by_body.values())
        if members:
            vectors[aid] = aggregate_units([raw[k] for k in members], anchor_id=aid)

        match_by_row = {r["row"]: r["match"] for r in rows if r["status"] == "verified"}
        covered = [False] * len(norm_by_aid[aid])
        for k in members:
            s, e = match_by_row[k]["anchor_span"]
            covered[s:e] = [True] * (e - s)

        entries[str(aid)] = {
            "source_id": anchor_sid[aid],
            "n_rows": len(keys),
            "rows": rows,
            "members": members,
            "dedup_of": dedup_of,
            "n_unresolved": sum(1 for r in rows if r["status"] != "verified"),
            "anchor_covered_chars": sum(covered),
            "anchor_len_chars": len(covered),
            "anchor_coverage": round(sum(covered) / len(covered), 4) if covered else 0.0,
            "diagnostic_min_pairwise_cos": diag_min_cos,
            "in_new_pool": aid in vectors,
            "in_legacy_pool": aid in legacy,
            "pool_reason": None if members else "no_verified_row",
        }

    report = {
        "policy_version": POLICY_VERSION,
        "impl_version": IMPL_VERSION,
        "coord_basis": COORD_BASIS,
        "legacy_ambiguity_min_cos": LEGACY_AMBIGUITY_MIN_COS,
        "n_rows_mapped": len(key_to_anchor),
        "n_anchors_mapped": len(by_anchor),
        "n_rows_verified": n_verified,
        "n_rows_unresolved": sum(row_reasons.values()),
        "unresolved_reason_counts": dict(sorted(row_reasons.items())),
        "match_type_counts": dict(sorted(match_types.items())),
        "n_rows_dedup_dropped": n_dedup,
        "pool_change": {
            "legacy_size": len(legacy),
            "new_size": len(vectors),
            "added": sorted(set(vectors) - set(legacy)),
            "removed": sorted(set(legacy) - set(vectors)),
        },
        "anchors": entries,
    }
    return vectors, legacy, report

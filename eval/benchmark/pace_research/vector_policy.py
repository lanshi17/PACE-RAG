"""多片段向量处理政策（零 API）。

默认保留政策 ``mfv-policy-20261016-v1`` / 实现 ``mfv-impl-20261019-v1``；
实验性 ``mfv-policy-20261113-v4`` 加入跨页行的来源坐标复核，必须显式启用。

1. 映射核验(``verify_mapping``):桥接给出的锚点必须与 ``meta.anchor`` 一致,行所属 source 与锚点
   source 一致,且在该 source 内**唯一**合格:完整包含(``anchor ⊂ row``、``row ⊂ anchor`` 或相等),
   或部分重叠通过独立来源坐标复核。坐标复核要求整行在来源全文唯一出现、锚点字符 span 还原原文、
   公共片段的来源坐标一致、桥接命中仅出现一次、映射锚点在通常情形下为唯一最长者；跨页行
   通常要求两侧覆盖均至少 50%。只有锚点覆盖≥90%、行覆盖≥40%、来源窗口相似度
   ≥90% 的唯一坐标情况可走窄例外。
   公共块不超过 ``PREFIX_ONLY_CHARS`` 不形成候选;归属不唯一记为 unresolved。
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
from hashlib import sha256
from typing import Any

POLICY_VERSION = "mfv-policy-20261016-v1"
IMPL_VERSION = "mfv-impl-20261019-v1"
SOURCE_COORD_POLICY_VERSION = "mfv-policy-20261113-v5"
SOURCE_COORD_IMPL_VERSION = "mfv-impl-20261113-v6"
COORD_BASIS = (
    "row: drop SOURCE_ID 3-line header, '## Page 1'/'## Page 2' -> space; "
    "both: \\s+ -> ' ' then strip; index = char offset, half-open [start,end)"
)
# 仅用于历史对照的旧池阈值，不参与新池构造。
LEGACY_AMBIGUITY_MIN_COS = 0.9

# 部分重叠的最长公共块字符数下限：仅决定候选发现；source-coordinate policy v4 仍需精确跨度与覆盖核验。
PREFIX_ONLY_CHARS = 200
_OVERLAP_GRAM_CHARS = 32
_OVERLAP_INDEX_STRIDE = 16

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
    """最长公共连续块，线性时间并保持 SequenceMatcher 的并列顺序。

    后缀自动机在 ``text`` 上构建，再扫描 ``body``。同长度命中按最小
    ``(text_start, body_start)`` 选择，与 ``find_longest_match(autojunk=False)``
    的稳定规则一致。来源池构建有数千组字符串比较，避免纯 Python 的
    O(n*m) 最长公共子串匹配。
    """

    if not text or not body:
        return (0, 0, 0, 0)

    lengths = [0]
    links = [-1]
    transitions: list[dict[str, int]] = [{}]
    first_pos = [-1]
    min_end = [10**18]
    last = 0

    for position, char in enumerate(text):
        current = len(lengths)
        lengths.append(lengths[last] + 1)
        links.append(0)
        transitions.append({})
        first_pos.append(position)
        min_end.append(position)

        parent = last
        while parent >= 0 and char not in transitions[parent]:
            transitions[parent][char] = current
            parent = links[parent]

        if parent < 0:
            links[current] = 0
        else:
            target = transitions[parent][char]
            if lengths[parent] + 1 == lengths[target]:
                links[current] = target
            else:
                clone = len(lengths)
                lengths.append(lengths[parent] + 1)
                links.append(links[target])
                transitions.append(transitions[target].copy())
                first_pos.append(first_pos[target])
                min_end.append(first_pos[target])
                while parent >= 0 and transitions[parent].get(char) == target:
                    transitions[parent][char] = clone
                    parent = links[parent]
                links[target] = clone
                links[current] = clone
        last = current

    # Propagate each state's earliest end position through suffix links. A
    # state represents all substrings ending at those positions, so this also
    # resolves equal-length matches to the earliest anchor offset.
    by_length = sorted(range(1, len(lengths)), key=lengths.__getitem__, reverse=True)
    for state in by_length:
        parent = links[state]
        if parent >= 0 and min_end[state] < min_end[parent]:
            min_end[parent] = min_end[state]

    state = 0
    matched = 0
    best_length = 0
    best_a = 0
    best_b = 0
    for body_end, char in enumerate(body):
        while state and char not in transitions[state]:
            state = links[state]
            matched = lengths[state]
        if char in transitions[state]:
            state = transitions[state][char]
            matched += 1
        else:
            state = 0
            matched = 0

        if not matched:
            continue
        a_start = min_end[state] - matched + 1
        b_start = body_end - matched + 1
        if matched > best_length or (
            matched == best_length and (a_start, b_start) < (best_a, best_b)
        ):
            best_length = matched
            best_a = a_start
            best_b = b_start

    return (best_a, best_a + best_length, best_b, best_b + best_length)


def _build_overlap_index(same_source: list[tuple[int, str]]) -> dict[int, set[int]]:
    """Index sparse anchor 32-grams for complete discovery of >200-char overlaps.

    Anchor gram starts are sampled every 16 chars. Any shared block longer than
    ``PREFIX_ONLY_CHARS`` necessarily contains one sampled 32-gram, so querying
    every row position cannot omit a candidate eligible under the established
    partial-overlap threshold. Hash collisions can only add candidates; the
    exact longest-block check below remains authoritative.
    """

    index: dict[int, set[int]] = {}
    gram = _OVERLAP_GRAM_CHARS
    for anchor_id, text in same_source:
        last_start = len(text) - gram
        for start in range(0, last_start + 1, _OVERLAP_INDEX_STRIDE):
            index.setdefault(hash(text[start : start + gram]), set()).add(anchor_id)
    return index


def _indexed_overlap_ids(body: str, index: dict[int, set[int]]) -> set[int]:
    gram = _OVERLAP_GRAM_CHARS
    ids: set[int] = set()
    for start in range(0, len(body) - gram + 1):
        ids.update(index.get(hash(body[start : start + gram]), ()))
    return ids


def _normalized_with_offsets(text: str) -> tuple[str, list[int]]:
    """Match ``coord_norm`` while retaining normalized-char -> raw-char offsets."""
    chars: list[str] = []
    offsets: list[int] = []
    pending_space: int | None = None
    for index, char in enumerate(text):
        if char.isspace():
            if chars and pending_space is None:
                pending_space = index
            continue
        if pending_space is not None:
            chars.append(" ")
            offsets.append(pending_space)
            pending_space = None
        chars.append(char)
        offsets.append(index)
    return "".join(chars), offsets


def verify_mapping(
    *,
    row_key: str,
    row_sid: str | None,
    body: str,
    mapped_anchor: int,
    meta: dict[str, Any] | None,
    anchor_sid: str,
    same_source: list[tuple[int, str]],
    source_text: str | None = None,
    anchor_spans: dict[int, tuple[int, int]] | None = None,
    overlap_index: dict[int, set[int]] | None = None,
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

    # Exact containment can be decided with native string search. Besides
    # being much cheaper than SequenceMatcher, preserve its precedence rule:
    # if any complete candidate exists, partial candidates cannot change the
    # mapping decision.
    full_cands: list[dict[str, Any]] = []
    for aid, text in same_source:
        if not text:
            continue
        if text == body:
            mtype, a0, a1, r0, r1 = "equal", 0, len(text), 0, len(body)
        elif text in body:
            mtype, a0, a1 = "anchor_in_row", 0, len(text)
            r0 = body.find(text)
            r1 = r0 + len(text)
        elif body in text:
            mtype, r0, r1 = "row_in_anchor", 0, len(body)
            a0 = text.find(body)
            a1 = a0 + len(body)
        else:
            continue
        block = text[a0:a1]
        full_cands.append(
            {
                "anchor_id": aid,
                "match_type": mtype,
                "match_chars": len(block),
                "anchor_span": [a0, a1],
                "row_span": [r0, r1],
                "anchor_coverage": round(len(block) / len(text), 4),
                "row_coverage": round(len(block) / len(body), 4),
                "occurrences": max(
                    _count_occurrences(body, block), _count_occurrences(text, block)
                ),
            }
        )

    if full_cands:
        rec["candidates"] = full_cands
        if mapped_anchor not in [candidate["anchor_id"] for candidate in full_cands]:
            rec["reason"] = "mapped_not_qualified"
        elif len(full_cands) > 1:
            rec["reason"] = "ambiguous_candidates"
        elif full_cands[0]["occurrences"] > 1:
            rec["reason"] = "ambiguous_position"
        else:
            rec["status"] = "verified"
            rec["match"] = full_cands[0]
        return rec

    short_seen = False
    candidate_ids = (
        _indexed_overlap_ids(body, overlap_index)
        if overlap_index is not None
        else {aid for aid, _ in same_source}
    )
    for aid, text in same_source:
        if aid not in candidate_ids or not text:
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
        if source_text is None or anchor_spans is None:
            rec["reason"] = "partial_overlap_unverified"
            return rec
        normalized_source = coord_norm(source_text)
        row_source_start = normalized_source.find(body)
        row_is_unique = row_source_start >= 0 and _count_occurrences(normalized_source, body) == 1
        # PDF extraction can split a row at a page boundary and insert/remove
        # page-header whitespace. In that case the complete row is not a
        # literal source substring, but the mapped anchor's common quote can
        # still be checked independently against the source coordinates.
        if not row_is_unique:
            row_source_start = -1
        candidate_text = {aid: text for aid, text in same_source}
        coordinate_candidates: list[dict[str, Any]] = []
        for candidate in cands:
            candidate_id = int(candidate["anchor_id"])
            anchor_text = candidate_text.get(candidate_id)
            raw_span = anchor_spans.get(candidate_id)
            if anchor_text is None or raw_span is None or candidate["occurrences"] != 1:
                continue
            raw_start, raw_end = raw_span
            if type(raw_start) is not int or type(raw_end) is not int:
                continue
            if not 0 <= raw_start < raw_end <= len(source_text):
                continue
            raw_anchor = source_text[raw_start:raw_end]
            normalized_anchor, offsets = _normalized_with_offsets(raw_anchor)
            if normalized_anchor != anchor_text or len(offsets) != len(anchor_text):
                continue
            source_anchor_start = len(coord_norm(source_text[:raw_start]))
            if source_anchor_start and source_text[raw_start - 1].isspace():
                source_anchor_start += 1
            a0, a1 = candidate["anchor_span"]
            r0, r1 = candidate["row_span"]
            quote = anchor_text[a0:a1]
            if not quote or body[r0:r1] != quote:
                continue
            if row_is_unique and source_anchor_start + a0 != row_source_start + r0:
                continue
            source_start = raw_start + offsets[a0]
            source_end = raw_start + offsets[a1 - 1] + 1
            if coord_norm(source_text[source_start:source_end]) != coord_norm(quote):
                continue
            source_quote_start = normalized_source.find(quote)
            if source_quote_start < 0 or _count_occurrences(normalized_source, quote) != 1:
                continue
            estimated_row_start = source_quote_start - r0
            source_row_window = normalized_source[
                estimated_row_start : estimated_row_start + len(body)
            ]
            # Validate the unmatched part of a cross-page row as well. This
            # rejects a long matching prefix followed by rewritten text while
            # tolerating page-header extraction differences.
            row_similarity = SequenceMatcher(
                None, body, source_row_window, autojunk=False
            ).ratio()
            if row_similarity < 0.75:
                continue
            coordinate_candidates.append({
                **candidate,
                "source_span": [source_start, source_end],
                "source_row_similarity": round(row_similarity, 4),
                "source_coordinate": {
                    "char_start": source_start,
                    "char_end": source_end,
                    "source_span": [source_start, source_end],
                    "anchor_id": candidate_id,
                    "quote_sha256": sha256(quote.encode("utf-8")).hexdigest(),
                },
            })
        mapped = [c for c in coordinate_candidates if c["anchor_id"] == mapped_anchor]
        if not mapped:
            rec["reason"] = "source_coordinates_unverified"
            return rec
        eligible = []
        cross_anchor_ids = {
            candidate["anchor_id"]
            for candidate in coordinate_candidates
            if candidate["source_row_similarity"] >= 0.9
        }
        cross_anchor_coverage = [False] * len(body)
        for candidate in coordinate_candidates:
            if candidate["anchor_id"] not in cross_anchor_ids:
                continue
            start, end = candidate["row_span"]
            cross_anchor_coverage[start:end] = [True] * (end - start)
        verified_cross_anchor_merge = (
            mapped_anchor in cross_anchor_ids
            and len(cross_anchor_ids) >= 2
            and sum(cross_anchor_coverage) / len(body) >= 0.85
        )
        for candidate in coordinate_candidates:
            # A standalone cross-page fragment must touch a row boundary. The normal path
            # requires half coverage on both sides. A merged-chunk exception
            # allows coverage down to 40% on both sides only when the mapped
            # quote and reconstructed full-row source window are unique and
            # at least 90% similar. This permits an extracted row spanning
            # two adjacent anchors without admitting a rewritten suffix.
            touches_row_boundary = (
                candidate["row_span"][0] == 0
                or candidate["row_span"][1] == len(body)
            )
            normal_coverage = (
                candidate["anchor_coverage"] >= 0.5
                and candidate["row_coverage"] >= 0.5
            )
            cross_anchor_source_correlated = (
                verified_cross_anchor_merge
                and candidate["anchor_id"] in cross_anchor_ids
                and candidate["anchor_coverage"] >= 0.4
                and candidate["row_coverage"] >= 0.4
                and candidate["source_row_similarity"] >= 0.9
            )
            if (touches_row_boundary and normal_coverage) or cross_anchor_source_correlated:
                eligible.append(candidate)
        if not eligible:
            rec["reason"] = "source_overlap_below_half"
            return rec
        if verified_cross_anchor_merge:
            # A merged vector row can contain adjacent source anchors. The
            # best assignment is the unique anchor with the largest fraction
            # represented in the row, rather than the longest absolute span.
            best_size = max(c["anchor_coverage"] for c in eligible)
            winners = [c for c in eligible if c["anchor_coverage"] == best_size]
        else:
            best_size = max(c["match_chars"] for c in eligible)
            winners = [c for c in eligible if c["match_chars"] == best_size]
        if len(winners) != 1 or winners[0]["anchor_id"] != mapped_anchor:
            rec["reason"] = "source_coordinate_ambiguous"
            return rec
        winner = winners[0]
        winner["match_type"] = "partial_overlap_source_coordinate"
        rec["status"] = "verified"
        rec["reason"] = "source_coordinates_verified"
        rec["match"] = winner
        return rec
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
    source_texts: dict[str, str] | None = None,
    anchor_spans: dict[int, tuple[int, int]] | None = None,
    use_source_coordinates: bool = False,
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
    # Build once per source instead of running a quadratic string matcher for
    # every vector row against every anchor in that source.
    overlap_indexes = {
        sid: _build_overlap_index(source_anchors)
        for sid, source_anchors in texts_by_source.items()
    } if use_source_coordinates else {}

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
                source_text=(source_texts or {}).get(anchor_sid[aid]) if use_source_coordinates else None,
                anchor_spans=anchor_spans if use_source_coordinates else None,
                overlap_index=overlap_indexes.get(anchor_sid[aid]),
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
        "policy_version": SOURCE_COORD_POLICY_VERSION if use_source_coordinates else POLICY_VERSION,
        "impl_version": SOURCE_COORD_IMPL_VERSION if use_source_coordinates else IMPL_VERSION,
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

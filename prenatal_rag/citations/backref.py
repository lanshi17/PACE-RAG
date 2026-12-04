"""引用回指：``[E编号] → anchor → source → page/span → 原文哈希``。

回指链的每一跳都从**证据存储**读取，不用标题、VDB chunk ID 或模型回显充当
span 锚点：

- ``anchor_id`` 必须是数字锚点，且属于证据包里的 ``source_id``；
- 锚点区间 ``[char_start, char_end)`` 落在加载的规范化文本内，且完整锚点哈希与数据库一致；
- 可选片段区间必须位于锚点内，证据包文本必须是该精确来源切片。

任何不一致都显式抛 :class:`CitationMappingError`（fail-closed），不静默降级。
答案侧状态明确区分：无引用、越界编号、映射失败、映射成功；语义支持一律
``unverified``——编号可解析不等于陈述得到支持。
"""

from __future__ import annotations

import hashlib
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

from prenatal_rag.citation_syntax import extract_citations

from prenatal_rag.evidence.pace_package import EvidencePackageItem, PaceEvidencePackage

__all__ = [
    "CitationMappingError",
    "CitationTarget",
    "CitationReport",
    "build_citation_map",
    "validate_answer_citations",
    "CITATION_STATUSES",
]

CITATION_STATUSES = (
    "no_citations",
    "out_of_range",
    "mapping_failed",
    "mapped",
)


class CitationMappingError(RuntimeError):
    """锚点、来源或原文哈希与证据存储不一致。"""


@dataclass(frozen=True)
class CitationTarget:
    """一条证据的完整回指链。"""

    index: int
    anchor_id: int
    source_id: str
    page_start: int
    page_end: int
    char_start: int
    char_end: int
    text_sha256: str
    source_text_sha256: str
    span_text_sha256: str
    source_file: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "index": self.index,
            "anchor_id": self.anchor_id,
            "source_id": self.source_id,
            "page_start": self.page_start,
            "page_end": self.page_end,
            "char_start": self.char_start,
            "char_end": self.char_end,
            "text_sha256": self.text_sha256,
            "source_text_sha256": self.source_text_sha256,
            "span_text_sha256": self.span_text_sha256,
            "source_file": self.source_file,
        }


@dataclass(frozen=True)
class CitationReport:
    """答案引用检查结果；``semantic_support`` 恒为 unverified。"""

    status: str
    cited_indices: tuple[int, ...]
    invalid_indices: tuple[int, ...]
    mapped_indices: tuple[int, ...]
    unmapped_indices: tuple[int, ...]
    mapping_errors: tuple[str, ...]
    semantic_support: str = "unverified"

    @property
    def ok(self) -> bool:
        return self.status == "mapped"

    def as_dict(self) -> dict[str, Any]:
        return {
            "status": self.status,
            "cited_indices": list(self.cited_indices),
            "invalid_indices": list(self.invalid_indices),
            "mapped_indices": list(self.mapped_indices),
            "unmapped_indices": list(self.unmapped_indices),
            "mapping_errors": list(self.mapping_errors),
            "semantic_support": self.semantic_support,
        }


def _anchor_row(store: Any, anchor_id: int) -> Mapping[str, Any] | None:
    row = store._conn.execute(  # noqa: SLF001 - 证据存储无公开按 ID 取锚点接口
        "SELECT anchor_id, source_id, kind, page_start, page_end,"
        " char_start, char_end, text_sha256 FROM evidence_anchors WHERE anchor_id = ?",
        (anchor_id,),
    ).fetchone()
    return dict(row) if row is not None else None


def build_citation_map(
    package: PaceEvidencePackage,
    store: Any,
) -> dict[int, CitationTarget]:
    """按证据包顺序建立 ``index -> CitationTarget``；不一致即抛错。"""
    cited: dict[int, CitationTarget] = {}
    source_cache: dict[str, str] = {}
    for item in package.items:
        try:
            anchor_id = int(item.anchor_id)
        except (TypeError, ValueError) as exc:
            raise CitationMappingError(f"[E{item.index}] anchor_id 非整数: {item.anchor_id!r}") from exc
        row = _anchor_row(store, anchor_id)
        if row is None:
            raise CitationMappingError(f"[E{item.index}] 证据库不存在锚点 {anchor_id}")
        if row["kind"] != "chunk":
            raise CitationMappingError(
                f"[E{item.index}] 锚点 {anchor_id} 类型为 {row['kind']!r}，需为 chunk"
            )
        if row["source_id"] != item.source_id:
            raise CitationMappingError(
                f"[E{item.index}] 锚点 {anchor_id} 属于 {row['source_id']!r}，证据包记为 {item.source_id!r}"
            )
        text = source_cache.setdefault(item.source_id, store.load_text(item.source_id))
        anchor_start, anchor_end = int(row["char_start"]), int(row["char_end"])
        if not (0 <= anchor_start < anchor_end <= len(text)):
            raise CitationMappingError(
                f"[E{item.index}] 锚点区间 [{anchor_start},{anchor_end}) 超出规范化文本长度 {len(text)}"
            )
        anchor_text = text[anchor_start:anchor_end]
        anchor_sha = hashlib.sha256(anchor_text.encode("utf-8")).hexdigest()
        if anchor_sha != row["text_sha256"]:
            raise CitationMappingError(
                f"[E{item.index}] 锚点 {anchor_id} 的完整切片哈希与数据库记录不一致"
            )
        fragment_start = item.fragment_char_start
        fragment_end = item.fragment_char_end
        if (fragment_start is None) != (fragment_end is None):
            raise CitationMappingError(
                f"[E{item.index}] 片段起止偏移必须同时提供"
            )
        if fragment_start is None:
            char_start, char_end = anchor_start, anchor_end
        else:
            assert fragment_end is not None
            char_start, char_end = int(fragment_start), int(fragment_end)
            if not (anchor_start <= char_start < char_end <= anchor_end):
                raise CitationMappingError(
                    f"[E{item.index}] 片段区间 [{char_start},{char_end}) 超出锚点 "
                    f"[{anchor_start},{anchor_end})"
                )
        span_text = text[char_start:char_end]
        if span_text != item.text:
            raise CitationMappingError(
                f"[E{item.index}] 锚点 {anchor_id} 的原文片段与证据包文本不一致"
                f"（span={hashlib.sha256(span_text.encode()).hexdigest()[:12]},"
                f" item={hashlib.sha256(item.text.encode()).hexdigest()[:12]}）"
            )
        span_sha = hashlib.sha256(span_text.encode("utf-8")).hexdigest()
        if span_sha != item.text_sha256:
            raise CitationMappingError(
                f"[E{item.index}] 锚点 {anchor_id} 的片段哈希与证据包记录不一致"
            )
        document = None
        try:
            document = store.document(item.source_id)
        except Exception:  # noqa: BLE001 - 来源文件缺失不阻断文本级回指
            document = None
        cited[item.index] = CitationTarget(
            index=item.index,
            anchor_id=anchor_id,
            source_id=item.source_id,
            page_start=int(row["page_start"]),
            page_end=int(row["page_end"]),
            char_start=char_start,
            char_end=char_end,
            text_sha256=item.text_sha256,
            source_text_sha256=hashlib.sha256(text.encode("utf-8")).hexdigest(),
            span_text_sha256=span_sha,
            source_file=getattr(document, "original_file", None) if document else None,
        )
    return cited


def validate_answer_citations(
    answer: str,
    *,
    package: PaceEvidencePackage,
    citation_map: Mapping[int, CitationTarget] | None = None,
) -> CitationReport:
    """解析答案 ``[E#]`` 并核验编号范围与映射可用性。"""
    indices = list(extract_citations(answer))
    valid_range = {item.index for item in package.items}
    invalid = tuple(sorted(set(indices) - valid_range))
    mapped = tuple(sorted(set(indices) & valid_range))
    if not indices:
        return CitationReport(
            status="no_citations",
            cited_indices=(),
            invalid_indices=(),
            mapped_indices=(),
            unmapped_indices=(),
            mapping_errors=(),
        )
    if invalid:
        return CitationReport(
            status="out_of_range",
            cited_indices=tuple(indices),
            invalid_indices=invalid,
            mapped_indices=mapped,
            unmapped_indices=(),
            mapping_errors=(),
        )
    target = citation_map if citation_map is not None else {}
    unmapped = tuple(index for index in mapped if index not in target)
    if unmapped:
        return CitationReport(
            status="mapping_failed",
            cited_indices=tuple(indices),
            invalid_indices=(),
            mapped_indices=tuple(i for i in mapped if i in target),
            unmapped_indices=unmapped,
            mapping_errors=tuple(f"[E{index}] 缺少回指链" for index in unmapped),
        )
    return CitationReport(
        status="mapped",
        cited_indices=tuple(indices),
        invalid_indices=(),
        mapped_indices=mapped,
        unmapped_indices=(),
        mapping_errors=(),
    )


def item_by_index(package: PaceEvidencePackage) -> dict[int, EvidencePackageItem]:
    return {item.index: item for item in package.items}

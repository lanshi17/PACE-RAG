"""引用回指：编号到锚点/页/span/原文哈希的映射与校验。"""

from __future__ import annotations

from prenatal_rag.citations.backref import (
    CITATION_STATUSES,
    CitationMappingError,
    CitationReport,
    CitationTarget,
    build_citation_map,
    item_by_index,
    validate_answer_citations,
)

__all__ = [
    "CITATION_STATUSES",
    "CitationMappingError",
    "CitationReport",
    "CitationTarget",
    "build_citation_map",
    "item_by_index",
    "validate_answer_citations",
]

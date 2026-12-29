"""证据装包的 token 口径（零 LLM、零 embedding API，仅本地 tokenizer）。

B 只计证据块：每条证据渲染为 ``[E{i}] (来源:{source_id}) {text}``（与
``eval/src/benchmark/baseline/prenatal_rag_client/prompting.py`` 一致），不计系统提示词与问题。
单条代价为保守上界：编号按 ``E1`` 计，证据行之间的分隔符计 2 token。
实际整段提示词 token 数另行精确计算并报告。
"""

from __future__ import annotations

from collections.abc import Callable, Mapping
from functools import lru_cache
from typing import Any

import tiktoken

TOKENIZER = "o200k_base"

# R0 初始候选（docs/archive/2026-10-10/pace-research-plan.md §4.1 第 3 条）；开发阶段可行性检查后冻结。
EVIDENCE_TOKEN_BUDGET = 8192

_SEPARATOR_TOKENS = 2


@lru_cache(maxsize=1)
def _encoder() -> tiktoken.Encoding:
    return tiktoken.get_encoding(TOKENIZER)


def evidence_cost(text: str, source_id: str | None) -> int:
    """单条证据在证据块中的 token 代价（保守上界）。"""
    line = f"[E1] (来源:{source_id or '?'}) {text.strip()}"
    return len(_encoder().encode(line)) + _SEPARATOR_TOKENS


def row_cost_fn(anchor_text: Mapping[int, str]) -> Callable[[dict[str, Any]], int]:
    """按锚点全文构造 select_arm / mmr_select 的 cost_of。"""
    return lambda row: evidence_cost(anchor_text.get(row["anchor_id"], ""), row.get("source_id"))


def count_tokens(text: str) -> int:
    return len(_encoder().encode(text))

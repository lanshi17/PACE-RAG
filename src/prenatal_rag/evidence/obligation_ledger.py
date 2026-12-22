"""Gold-blind evidence-obligation ledger for answer-time prompting.

The ledger is a writing aid, not a semantic verdict.  It derives a small
mapping from question facets to evidence labels using only the question and
the already selected context.  The generator must still verify the quoted
passage before asserting a claim.  Keeping this operation deterministic makes
it safe to include in frozen generation messages and useful for diagnosing
whether an omission came from retrieval or from answer planning.
"""

from __future__ import annotations

import re
from collections.abc import Mapping, Sequence

_TOKEN = re.compile(r"[a-z0-9]+|[\u4e00-\u9fff]", re.IGNORECASE)
_CJK_RUN = re.compile(r"[\u4e00-\u9fff]+")
_STOP = frozenset(
    {
        "the", "a", "an", "and", "or", "for", "of", "to", "in", "on", "at",
        "from", "with", "how", "what", "which", "when", "where", "why", "who",
        "can", "could", "should", "does", "do", "is", "are", "be", "being", "been",
        "this", "that", "these", "those", "其", "该", "哪些", "什么", "如何", "何时",
    }
)
_FACET_SPLIT = re.compile(
    r"\s+(?:and|but|whereas|while)\s+(?="
    r"how|what|which|when|where|whether|why|who|should|can|could|does|do|is|are|must|may\b)"
    r"|\s*(?:以及|并且|而且|但是|但)\s*(?="
    r"如何|怎样|什么|哪些|是否|何时|为何|为什么|能否|应该|临床)"
    r"|\s*[,，；;]\s*(?="
    r"如何|怎样|什么|哪些|是否|何时|为何|为什么|能否|应该|临床)",
    flags=re.IGNORECASE,
)


def _terms(text: str) -> set[str]:
    value = str(text).casefold()
    terms = {token for token in _TOKEN.findall(value) if len(token) > 1 and token not in _STOP}
    for run in _CJK_RUN.findall(value):
        if len(run) > 1:
            terms.add(run)
            terms.update(run[index : index + 2] for index in range(len(run) - 1))
    return terms


def _facets(question: str) -> tuple[str, ...]:
    full = re.sub(r"\s+", " ", str(question)).strip()
    if not full:
        return ()
    parts = [part.strip(" ,;:?!。！？；，") for part in _FACET_SPLIT.split(full)]
    output = [full]
    seen = {full.casefold().rstrip("?？！。.! ")}
    for part in parts:
        key = part.casefold().rstrip("?？！。.! ")
        if len(_terms(part)) >= 3 and key not in seen:
            output.append(part)
            seen.add(key)
    return tuple(output)


def _evidence_text(item: Mapping[str, object]) -> str:
    return str(item.get("text") or "")


def _rank_candidates(facet: str, contexts: Sequence[Mapping[str, object]]) -> list[tuple[int, float]]:
    facet_terms = _terms(facet)
    if not facet_terms:
        return []
    rows: list[tuple[int, float]] = []
    for index, item in enumerate(contexts, 1):
        evidence_terms = _terms(_evidence_text(item))
        overlap = len(facet_terms & evidence_terms) / len(facet_terms)
        # Numeric and boundary questions need passages that contain the
        # literal as well as topic terms; this is only a routing hint.
        numeric_bonus = 0.12 if re.search(r"\d|mm|weeks?|周|毫米|阈值|范围", facet.casefold()) and re.search(r"\d|mm|weeks?|周|毫米|阈值|范围", _evidence_text(item).casefold()) else 0.0
        if overlap > 0.0:
            rows.append((index, round(overlap + numeric_bonus, 4)))
    return sorted(rows, key=lambda row: (-row[1], row[0]))


def _boundary_checks(question: str) -> tuple[str, ...]:
    lowered = str(question).casefold()
    checks: list[str] = []
    if "transventricular" in lowered:
        checks.append("切面归属：不得把 transthalamic 或其他切面的结构移入本题")
    if "minimum" in lowered or "stored planes" in lowered:
        checks.append("最低集合边界：把 minimum/basic 与 detailed/optional 内容分开")
    if "third-trimester" in lowered and "follow" in lowered:
        checks.append("触发条件边界：只列直接触发随访的阈值/关系，不把风险因素当成触发条件")
    if "cerebell" in lowered and "cisterna magna" in lowered and "spine" in lowered:
        checks.append("反事实边界：脊柱初看正常不能单独排除颅内间接征象提示的异常")
    if any(marker in lowered for marker in ("range", "threshold", "measurement", "measure", "mm", "weeks", "周", "阈值")):
        checks.append("数值边界：数字、单位和比较符号必须在紧邻引用的原文中逐字核对")
    return tuple(checks)


def build_obligation_ledger(
    question: str,
    contexts: Sequence[Mapping[str, object]],
    *,
    max_candidates_per_facet: int = 3,
) -> str:
    """Render a compact, gold-blind answer-obligation ledger.

    Candidate labels are lexical routing hints only.  The text explicitly
    tells the model that a candidate is not semantic support, preventing the
    ledger from becoming a hidden answer key.
    """
    if max_candidates_per_facet <= 0:
        raise ValueError("max_candidates_per_facet must be positive")
    facets = _facets(question)
    if not facets:
        return ""
    lines = [
        "\n\n【证据义务账本（仅作写作路由，不是语义支持）】",
        "逐个回答问题分面；候选 E 编号只是词面召回提示，必须回看原文，不能把候选本身当作支持。",
    ]
    for index, facet in enumerate(facets, 1):
        ranked = _rank_candidates(facet, contexts)[:max_candidates_per_facet]
        labels = ", ".join(f"E{item[0]}" for item in ranked) or "无"
        short = re.sub(r"\s+", " ", facet).strip()
        if len(short) > 150:
            short = short[:147] + "..."
        lines.append(f"- 分面 {index}：{short}；候选证据：[{labels}]。")
    checks = _boundary_checks(question)
    if checks:
        lines.append("边界检查：")
        lines.extend(f"- {check}。" for check in checks)
    lines.append("若某分面没有能直接支持其具体要求的原文，明确写‘当前证据不足：<该分面>’，不要用相邻主题补齐。")
    return "\n".join(lines)


__all__ = ["build_obligation_ledger"]

"""可审计的锚点文本质量启发式（不读取题目 gold）。

该模块只提供开发实验策略。证据库当前没有逐锚点的章节类型元数据，因而
不能把启发式结果当作专家标注；调用方必须显式选择是否将疑似纯参考文献
片段降为 background。
"""

from __future__ import annotations

import re

REFERENCE_ONLY_POLICY_VERSION = "pace-anchor-quality-20261113-v1"

_CITATION_LINE = re.compile(r"(?:^|\s)\d+\.\s+[A-ZÀ-ÖØ-Þ][^\n]{8,}")


def is_reference_only_anchor(text: str) -> bool:
    """判断片段是否呈现为纯参考文献页/片段。

    规则要求：
    - 首部（跳过 ``# Evidence`` 和页眉）很快出现编号参考文献；
    - 至少有 20 个编号条目，且编号条目占非空行的 22% 以上。

    这样不会把含少量文献引用的正文页误判为参考文献片段；它也不会尝试
    判断正文是否医学上支持问题。返回 ``True`` 只表示适合做 background
    实验，不能表示内容错误或来源无效。
    """

    lines = [line.strip() for line in str(text or "").splitlines() if line.strip()]
    if not lines:
        return False
    body = lines[1:] if lines[0].startswith("# Evidence") else lines
    first_window = " ".join(body[:8])
    first_marker = bool(_CITATION_LINE.search(first_window))
    citation_lines = sum(1 for line in lines if re.match(r"^\d+\.\s+", line))
    if not first_marker or citation_lines < 20:
        return False
    return citation_lines / max(1, len(lines)) >= 0.22


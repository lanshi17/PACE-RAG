"""可复现的配对分析入口（零网络、无硬编码结果）。

命令：
    .venv/bin/python -m benchmark.pace_research.pace_paired_analysis \
        --units <units.json> --protocol <protocol.json> --out <output.json>

规则完全来自协议：
- 主比较 P−A11、P−S_mmr，指标为完整 final_score；
- 逐题等权配对，只纳入三臂都 completed 的题；
- 中位数为标准样本中位数（偶数取中央两项平均），使用保存的高精度分数；
- bootstrap：Python random.Random(seed)，每个对比独立重置，取排序均值指定下标；
- 检验：n_nonzero>=10 用双侧 Wilcoxon（zero_method=wilcox、无连续性修正、method=auto），
  否则精确符号检验；全平局 p=1；n=0 时效果/中位数/区间/p 为 null 并给原因；
- Holm 跨两个预登记对比，缺失 p 保持 null 不缩小族大小。
"""

from __future__ import annotations

import argparse
import json
import math
import random
import sys
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

__all__ = ["analyse", "median_of", "bootstrap_interval", "sign_test", "wilcoxon_test", "holm"]


def median_of(values: Sequence[float]) -> float | None:
    if not values:
        return None
    ordered = sorted(values)
    n = len(ordered)
    if n % 2:
        return round(ordered[n // 2], 12)
    return round((ordered[n // 2 - 1] + ordered[n // 2]) / 2, 12)


def bootstrap_interval(
    diffs: Sequence[float], *, n_resamples: int, seed: int, lower_index: int, upper_index: int
) -> list[float] | None:
    if not diffs:
        return None
    rng = random.Random(seed)
    means: list[float] = []
    k = len(diffs)
    for _ in range(n_resamples):
        means.append(sum(diffs[rng.randrange(k)] for _ in range(k)) / k)
    means.sort()
    return [round(means[lower_index], 9), round(means[upper_index], 9)]


def sign_test(diffs: Sequence[float]) -> tuple[float, int, int, int]:
    positive = sum(1 for d in diffs if d > 0)
    negative = sum(1 for d in diffs if d < 0)
    n = positive + negative
    if n == 0:
        return 1.0, positive, negative, 0
    k = min(positive, negative)
    p = 2 * sum(math.comb(n, i) for i in range(k + 1)) / (2**n)
    return min(1.0, p), positive, negative, n


def wilcoxon_test(diffs: Sequence[float]) -> float | None:
    try:
        from scipy.stats import wilcoxon
    except Exception:  # noqa: BLE001 - 未安装时由调用方报错，不静默换方法
        raise RuntimeError("协议要求 Wilcoxon，但 scipy 不可用")
    result = wilcoxon(
        list(diffs), zero_method="wilcox", correction=False, alternative="two-sided", method="auto"
    )
    return float(result.pvalue)


def holm(pvalues: Mapping[str, float | None]) -> dict[str, float | None]:
    """Holm：按原始 p 升序，累计最大值；缺失 p 保持 null，族大小不缩小。"""
    present = {k: float(v) for k, v in pvalues.items() if v is not None}
    m = len(pvalues)
    ordered = sorted(present, key=lambda key: present[key])
    out: dict[str, float | None] = {k: None for k in pvalues}
    running = 0.0
    for index, key in enumerate(ordered):
        adjusted = min(1.0, (m - index) * present[key])
        running = max(running, adjusted)
        out[key] = round(running, 9)
    return out


from benchmark.pace_research.qa_unit import INCOMPLETE_STATUSES, UNIT_STATUSES

# 状态契约直接取自运行时登记表，不再另抄一份；两边漂移时分析入口立即失败。
RUNTIME_FAILURE_STATUSES = frozenset(INCOMPLETE_STATUSES)
_STATUSES = frozenset(UNIT_STATUSES)


def status_contract() -> dict[str, Any]:
    """当前运行时状态与分析契约的一致性（每次 analyse 前调用）。"""
    if _STATUSES != frozenset(UNIT_STATUSES):
        raise RuntimeError("分析状态表与运行时 UNIT_STATUSES 不一致")
    if RUNTIME_FAILURE_STATUSES != frozenset(INCOMPLETE_STATUSES):
        raise RuntimeError("失败状态表与运行时 INCOMPLETE_STATUSES 不一致")
    overlap = RUNTIME_FAILURE_STATUSES & {"completed", "not_started"}
    if overlap:
        raise RuntimeError(f"失败状态表混入非失败状态: {sorted(overlap)}")
    return {
        "statuses": sorted(_STATUSES),
        "runtime_failure_statuses": sorted(RUNTIME_FAILURE_STATUSES),
        "count": len(_STATUSES),
    }
_LEGACY_TESTS = {
    "two-sided paired test (Wilcoxon signed-rank where n>=10, otherwise exact sign test)",
    "two-sided Wilcoxon signed-rank when n_nonzero>=10; otherwise exact two-sided sign test",
    "two-sided Wilcoxon when n>=10; otherwise exact two-sided sign test",
}


def _validate_unit(unit: Mapping[str, Any], arms: Sequence[str]) -> tuple[str, str, int]:
    """在任何配对筛选之前校验单个单元。"""
    qid = unit.get("question_id")
    arm = unit.get("arm")
    repeat = unit.get("repeat", 0)
    if not isinstance(qid, str) or not qid:
        raise ValueError(f"单元缺少合法 question_id: {unit!r}")
    if arm not in arms:
        raise ValueError(f"未授权 arm: {qid}|{arm!r}")
    if type(repeat) is not int or repeat != 0:
        raise ValueError(f"未授权 repeat: {qid}|{arm}|{repeat!r}")
    status = unit.get("status")
    if status not in _STATUSES:
        raise ValueError(f"未声明的 status: {qid}|{arm}|{status!r}")
    if status == "completed":
        _score_of(unit)
    return qid, str(arm), repeat


def _unit_index(units_payload: Mapping[str, Any], arms: Sequence[str]) -> tuple[dict[str, dict[str, Any]], list[str]]:
    """索引单元；重复 (question_id, arm, repeat) 直接拒绝，不任取一条。"""
    by_question: dict[str, dict[str, Any]] = {}
    seen: set[tuple[str, str, int]] = set()
    for unit in units_payload.get("units", []):
        qid, arm, repeat = _validate_unit(unit, arms)
        key = (qid, arm, repeat)
        if key in seen:
            raise ValueError(f"重复单元: {qid}|{arm}|{repeat}")
        seen.add(key)
        by_question.setdefault(qid, {})[arm] = unit
    return by_question, []


def _score_of(unit: Mapping[str, Any]) -> float:
    scoring = unit.get("scoring") or {}
    value = scoring.get("final_score") if isinstance(scoring, Mapping) else None
    if not isinstance(value, (int, float)) or isinstance(value, bool) or not math.isfinite(value):
        raise ValueError(f"completed 单元缺合法 final_score: {unit.get('question_id')}|{unit.get('arm')}")
    if not (0.0 <= float(value) <= 1.0):
        raise ValueError(f"final_score 越界: {unit.get('question_id')}|{unit.get('arm')}={value}")
    return float(value)


def analyse(units_payload: Mapping[str, Any], protocol: Mapping[str, Any]) -> dict[str, Any]:
    status_contract()
    arms = list(protocol.get("arms") or ["P", "A11", "S_mmr"])
    if arms != ["P", "A11", "S_mmr"]:
        raise ValueError(f"未授权的 arms: {arms!r}")
    comparisons = list(protocol.get("comparisons") or ["P_minus_A11", "P_minus_S_mmr"])
    if comparisons != ["P_minus_A11", "P_minus_S_mmr"]:
        raise ValueError(f"未授权的 comparisons: {comparisons!r}")
    if "repeats" in protocol:
        repeats = protocol["repeats"]
        if type(repeats) is not int or repeats != 1:
            raise ValueError(f"未授权的 repeats: {repeats!r}")
    test_rule = str((protocol.get("significance") or {}).get("test") or "").strip()
    if test_rule not in _LEGACY_TESTS:
        raise ValueError(f"未支持的统计方法: {test_rule!r}")
    boot = protocol.get("bootstrap") or {}
    sig = protocol.get("significance") or {}
    by_question, problems = _unit_index(units_payload, arms)

    paired: list[dict[str, Any]] = []
    excluded: list[dict[str, Any]] = []
    for qid in sorted(by_question):
        slot = by_question[qid]
        missing = [arm for arm in arms if arm not in slot]
        failed = [arm for arm in arms if slot.get(arm, {}).get("status") != "completed"]
        if missing or failed:
            excluded.append({"question_id": qid, "missing_arms": missing, "non_completed_arms": failed})
            continue
        scores = {arm: _score_of(slot[arm]) for arm in arms}
        paired.append({"question_id": qid, **scores})

    result: dict[str, Any] = {
        "artifact": "pace_paired_analysis",
        "protocol_version": protocol.get("version"),
        "batch_id": units_payload.get("batch_id"),
        "n_complete_pairs": len(paired),
        "n_excluded": len(excluded),
        "excluded": excluded,
        "input_problems": problems,
        "per_question": [],
        "contrasts": {},
    }
    diffs_by: dict[str, list[float]] = {}
    for row in paired:
        enriched = dict(row)
        for name, other in (("P_minus_A11", "A11"), ("P_minus_S_mmr", "S_mmr")):
            if name in comparisons:
                enriched[name] = round(row["P"] - row[other], 9)
        result["per_question"].append(enriched)
    for name in comparisons:
        other = "A11" if name.endswith("A11") else "S_mmr"
        diffs = [round(row["P"] - row[other], 9) for row in paired]
        diffs_by[name] = diffs
        if not diffs:
            result["contrasts"][name] = {
                "n_complete": 0,
                "mean": None,
                "median": None,
                "bootstrap_95": None,
                "p_value": None,
                "test": None,
                "reason": "no complete pairs",
                "improved": 0,
                "worse": 0,
                "ties": 0,
                "n_nonzero": 0,
            }
            continue
        nonzero = [d for d in diffs if d != 0]
        if len(nonzero) >= 10 and sig.get("test", "").startswith("two-sided Wilcoxon"):
            p_value = wilcoxon_test(nonzero)
            test = "wilcoxon"
        else:
            p_value, positive, negative, n_nonzero = sign_test(diffs)
            test = "exact_sign"
        if not nonzero:
            p_value = 1.0
            test = "all_ties"
        result["contrasts"][name] = {
            "n_complete": len(diffs),
            "mean": round(sum(diffs) / len(diffs), 9),
            "median": median_of(diffs),
            "bootstrap_95": bootstrap_interval(
                diffs,
                n_resamples=int(boot.get("n_resamples", 10000)),
                seed=int(boot.get("seed", 42)),
                lower_index=int(boot.get("lower_index", 250)),
                upper_index=int(boot.get("upper_index", 9749)),
            ),
            "p_value": round(p_value, 9) if p_value is not None else None,
            "test": test,
            "n_nonzero": len(nonzero),
            "improved": sum(1 for d in diffs if d > 0),
            "worse": sum(1 for d in diffs if d < 0),
            "ties": sum(1 for d in diffs if d == 0),
        }
    result["holm"] = holm({k: v["p_value"] for k, v in result["contrasts"].items()})
    result["note"] = "无网络、无硬编码结果；失败单元不填 0。"
    return result


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="配对分析（零网络）")
    parser.add_argument("--units", type=Path, required=True)
    parser.add_argument("--protocol", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    try:
        payload = analyse(
            json.loads(args.units.read_text(encoding="utf-8")),
            json.loads(args.protocol.read_text(encoding="utf-8")),
        )
    except (ValueError, RuntimeError) as exc:
        print(f"analysis refused: {exc}", file=sys.stderr)
        return 2
    rendered = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if args.out.exists() and args.out.read_text(encoding="utf-8") != rendered:
        print(f"拒绝覆盖已有不同结果: {args.out}", file=sys.stderr)
        return 3
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(rendered, encoding="utf-8")
    print(json.dumps({k: v["median"] for k, v in payload["contrasts"].items()}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

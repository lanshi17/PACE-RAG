"""配对对比报告：来源限额扫描产物的逐题召回配对差（零 LLM、零 embedding API）。

输入：``offline_compare/source_cap_mps{c}-{IN_TAG}-B{B}.json`` 的 ``per_question[*].arms[arm].gold_source_recall``。
分层：全部题 / 有查询向量的 50 题（主分析） / 无查询向量的 12 题（单列）。
对比：A11-A00（次要）、S_mmr-A11（主要）、S_mmr-A00（次要）。
单位：题。扫描为确定性检索，题内无重复，每题计 1 个配对单元。
区间：逐题重抽样 10000 次，seed=42，百分位 95%。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
from pathlib import Path
from typing import Any

CANDIDATES = (1, 2, 3)
BUDGETS = (8192, 24000)
CONTRASTS = (("A11", "A00"), ("S_mmr", "A11"), ("S_mmr", "A00"))
STRATA = ("all", "with_query_vector", "without_query_vector")
BOOT_N = 10000
BOOT_SEED = 42
DEFAULT_DIR = Path("eval/src/benchmark/results/pace_research/offline_compare")
CODE_FILE = Path("eval/src/benchmark/pace_research/paired_report.py")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _bootstrap_ci(diffs: list[float]) -> tuple[float, float]:
    rng = random.Random(BOOT_SEED)
    n = len(diffs)
    means = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(BOOT_N))
    return means[int(0.025 * BOOT_N)], means[int(0.975 * BOOT_N) - 1]


def _select(per_question: list[dict[str, Any]], stratum: str) -> list[dict[str, Any]]:
    if stratum == "all":
        return per_question
    want = stratum == "with_query_vector"
    return [q for q in per_question if bool(q["has_query_vector"]) is want]


def _contrast(rows: list[dict[str, Any]], hi: str, lo: str) -> dict[str, Any]:
    pairs = [(q["arms"][hi]["gold_source_recall"], q["arms"][lo]["gold_source_recall"]) for q in rows]
    usable = [(a, b) for a, b in pairs if a is not None and b is not None]
    diffs = [a - b for a, b in usable]
    n = len(diffs)
    if n == 0:
        return {"n": 0, "n_missing_recall": len(rows)}
    ci_lo, ci_hi = _bootstrap_ci(diffs)
    return {
        "n": n,
        "n_missing_recall": len(rows) - n,
        "mean_diff": round(sum(diffs) / n, 4),
        "ci95": [round(ci_lo, 4), round(ci_hi, 4)],
        "ci_excludes_zero": ci_lo > 0 or ci_hi < 0,
        "n_better": sum(d > 0 for d in diffs),
        "n_worse": sum(d < 0 for d in diffs),
        "n_tie": sum(d == 0 for d in diffs),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="来源限额扫描的配对对比报告")
    parser.add_argument("--in-tag", default="20261016-v1")
    parser.add_argument("--out-tag", default="20261017-v1")
    parser.add_argument("--dir", type=Path, default=DEFAULT_DIR)
    args = parser.parse_args(argv)

    inputs: dict[str, str] = {}
    results: dict[str, Any] = {}
    for budget in BUDGETS:
        for c in CANDIDATES:
            path = args.dir / f"source_cap_mps{c}-{args.in_tag}-B{budget}.json"
            inputs[path.name] = _sha256(path)
            per_question = json.loads(path.read_text(encoding="utf-8"))["per_question"]
            cell: dict[str, Any] = {}
            for stratum in STRATA:
                rows = _select(per_question, stratum)
                cell[stratum] = {f"{hi}-{lo}": _contrast(rows, hi, lo) for hi, lo in CONTRASTS}
            results[f"B{budget}_c{c}"] = cell

    report = {
        "tag": args.out_tag,
        "source_tag": args.in_tag,
        "metric": "gold_source_recall（逐题）",
        "unit": "题；扫描为确定性检索，题内无重复",
        "bootstrap": {"n": BOOT_N, "seed": BOOT_SEED, "method": "percentile 95%"},
        "rule_status": "exploratory",
        "inputs_sha256": inputs,
        "code_sha256": {str(CODE_FILE): _sha256(CODE_FILE)},
        "results": results,
    }
    out = args.dir / f"paired-{args.out_tag}.json"
    body = json.dumps(report, ensure_ascii=False, indent=2) + "\n"
    if out.exists():
        if out.read_text(encoding="utf-8") != body:
            raise SystemExit(f"产物已存在且内容不同,拒绝静默覆盖: {out}(请使用新的 out-tag)")
        print(f"unchanged, skip write: {out}")
        return 0
    out.write_text(body, encoding="utf-8")
    print(out)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

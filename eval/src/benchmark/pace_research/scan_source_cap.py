"""来源限额扫描：max_per_source ∈ {1,2,3}（零 LLM、零 embedding API）。

规则身份：**探索性**。本文件给出的选择规则无法证明其先于扫描运行形成，
因此产物以 ``rule_status = "exploratory"`` 标注，不称预注册。
规则不得依据已观察到的结果修改；若需修改，必须作为新版本另行记录。

选择规则（当前版本）：
1. 选择集：62 题中有查询向量的 50 题。12 题无查询向量，单列报告，不参与选择。
2. 指标：A11 逐题 gold_source_recall 的均值（相对同一候选池的 A00 参照）。
3. 候选 c ∈ {1,2,3}，k=16，token 预算 B 由命令行给定（证据块口径，见 evidence_budget.py）。
4. 护栏：A11 mean_selected ≥ 15.0（不得通过大量不补位来"选"低限额）。不满足护栏者不参选。
5. 选择：在通过护栏的候选中取 A11 recall 最大者；并列时取 mean_selected 更大者；仍并列取较小的 c。
6. 全部候选都不满足护栏：写出 status="no_freeze" 并停止，由人工决定。
7. 每个候选均输出 A11 - A00 逐题配对差及 bootstrap 95% CI（10000 次，seed=42）。
   CI 包含 0 则报告为"检索层无可检测优势"，不得据此声称检索改善。
8. 任何候选某题某臂 n_selected > k 或实际 token > B，扫描断言失败终止。

输出（TAG = 版本日期，B = token 预算）：
- ``offline_compare/source_cap_mps{c}-{TAG}-B{B}.json``：各候选完整 run() 产物；
- ``offline_compare/source_cap_selection-{TAG}-B{B}.json``：扫描表、规则判定、所选配置、CI、代码指纹。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import random
import sys
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmark.pace_research.evidence_budget import EVIDENCE_TOKEN_BUDGET, TOKENIZER  # noqa: E402
from benchmark.pace_research.run_offline_compare import DEFAULT_SNAPSHOT, run  # noqa: E402
from benchmark.pace_research.vector_policy import POLICY_VERSION  # noqa: E402

TAG = "20261019-v2"
OUT_DIR = REPO / "eval" / "src" / "benchmark" / "results" / "pace_research" / "offline_compare"
CANDIDATES = (1, 2, 3)
K = 16
GUARD_MIN_SELECTED = 15.0
SUBSET = "with_query_vector"
BOOT_N = 10000
BOOT_SEED = 42
CODE_FILES = (
    "eval/src/benchmark/pace_research/scan_source_cap.py",
    "eval/src/benchmark/pace_research/run_offline_compare.py",
    "eval/src/benchmark/pace_research/vector_policy.py",
    "eval/src/benchmark/pace_research/pool_inputs.py",
    "eval/src/benchmark/pace_research/snapshot_wide_candidates.py",
    "eval/src/benchmark/pace_research/arm_selection.py",
    "eval/src/benchmark/pace_research/arm_contexts.py",
    "eval/src/benchmark/pace_research/s_variants.py",
    "eval/src/benchmark/pace_research/evidence_budget.py",
)
RULE_TEXT = (
    "探索性规则（见 scan_source_cap.py 模块 docstring 第 1-8 条）："
    "50 题有向量子集；A11 recall 最大者；护栏 mean_selected≥15；并列取更大 mean_selected 再取较小 c"
)

RULE_HISTORY = (
    "规划记录中的原设计：召回不降的最小限额（取满足 A11 recall ≥ A00 recall 的最小 c）。",
    "当前规则：护栏 mean_selected ≥ 15 后取 A11 recall 最大者；并列取较大 mean_selected，再取较小 c。",
    "两者在 20261014 数据上结论不同：原设计得 c=1（A11 recall 0.92 ≥ A00 0.89）；"
    "当前规则因 c=1 的 mean_selected 14.56 未过护栏而选 c=2。",
    "当前规则形成时间无法证明先于 20261014 扫描运行，故 rule_status=exploratory，不称预注册。",
    "20261014 扫描未统一 token 预算；20261016-v1 统一为 B 约束，选择规则本身未改。",
)


def _per_question(report: dict[str, Any], arm: str, subset_qids: set[str]) -> dict[str, dict[str, Any]]:
    return {
        q["question_id"]: q["arms"][arm]
        for q in report["per_question"]
        if q["question_id"] in subset_qids
    }


def _bootstrap_ci(diffs: list[float]) -> tuple[float, float]:
    rng = random.Random(BOOT_SEED)
    n = len(diffs)
    means = sorted(sum(diffs[rng.randrange(n)] for _ in range(n)) / n for _ in range(BOOT_N))
    return means[int(0.025 * BOOT_N)], means[int(0.975 * BOOT_N) - 1]


def _code_sha256() -> dict[str, str]:
    return {p: hashlib.sha256((REPO / p).read_bytes()).hexdigest() for p in CODE_FILES}


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    """产物写出守卫:同路径已有**不同**内容时拒绝静默覆盖;内容相同则幂等跳过。"""
    body = json.dumps(payload, ensure_ascii=False, indent=2) + "\n"
    if path.exists():
        existing = path.read_text(encoding="utf-8")
        if existing != body:
            raise SystemExit(f"产物已存在且内容不同,拒绝静默覆盖: {path}(请使用新版本后缀)")
        print(f"unchanged, skip write: {path}")
        return
    path.write_text(body, encoding="utf-8")


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--token-budget", type=int, default=EVIDENCE_TOKEN_BUDGET)
    args = parser.parse_args(argv)
    budget = args.token_budget

    reports: dict[int, dict[str, Any]] = {}
    for c in CANDIDATES:
        out = OUT_DIR / f"source_cap_mps{c}-{TAG}-B{budget}.json"
        reports[c] = run(DEFAULT_SNAPSHOT, out, K, c, budget)
        for q in reports[c]["per_question"]:
            for arm, v in q["arms"].items():
                if v["n_selected"] > K:
                    raise AssertionError(f"c={c} {q['question_id']} {arm}: n_selected={v['n_selected']} > k={K}")
                if v["tokens"] > budget:
                    raise AssertionError(f"c={c} {q['question_id']} {arm}: tokens={v['tokens']} > B={budget}")

    fingerprints = {c: reports[c]["fingerprint_sha256"] for c in CANDIDATES}
    if len({json.dumps(f, sort_keys=True) for f in fingerprints.values()}) != 1:
        raise AssertionError("候选间数据指纹不一致")
    if len({json.dumps(reports[c]["pool"], sort_keys=True) for c in CANDIDATES}) != 1:
        raise AssertionError("候选间候选池报告不一致")

    qids = {q["question_id"] for q in reports[CANDIDATES[0]]["per_question"] if q["has_query_vector"]}
    n_subset = reports[CANDIDATES[0]]["aggregate"][SUBSET]["n_questions"]
    assert len(qids) == n_subset, (len(qids), n_subset)

    table: dict[str, Any] = {}
    for c in CANDIDATES:
        agg = reports[c]["aggregate"][SUBSET]
        a00 = _per_question(reports[c], "A00", qids)
        a11 = _per_question(reports[c], "A11", qids)
        diffs = [a11[q]["gold_source_recall"] - a00[q]["gold_source_recall"] for q in sorted(qids)]
        lo, hi = _bootstrap_ci(diffs)
        table[str(c)] = {
            "A00_recall": agg["A00"]["mean_gold_source_recall"],
            "A11_recall": agg["A11"]["mean_gold_source_recall"],
            "A00_mean_selected": agg["A00"]["mean_selected"],
            "A11_mean_selected": agg["A11"]["mean_selected"],
            "A11_mean_tokens": agg["A11"]["mean_tokens"],
            "guard_ok": agg["A11"]["mean_selected"] >= GUARD_MIN_SELECTED,
            "A11_minus_A00_recall": sum(diffs) / len(diffs),
            "ci95": [lo, hi],
            "ci_excludes_zero": not (lo <= 0.0 <= hi),
        }

    selection: dict[str, Any]
    eligible = [c for c in CANDIDATES if table[str(c)]["guard_ok"]]
    if not eligible:
        selection = {"status": "no_freeze", "reason": "所有候选均未通过 mean_selected 护栏"}
    else:
        best = max(
            eligible,
            key=lambda c: (table[str(c)]["A11_recall"], table[str(c)]["A11_mean_selected"], -c),
        )
        selection = {
            "status": "exploratory_selected",
            "max_per_source": best,
            **{k: table[str(best)][k] for k in ("A11_minus_A00_recall", "ci95", "ci_excludes_zero")},
            "n_paired": len(qids),
        }

    twelve_by_c: dict[str, Any] = {}
    for c in CANDIDATES:
        agg = reports[c]["aggregate"]["without_query_vector"]
        twelve_by_c[str(c)] = {k: agg[k] for k in ("A00", "A11")}

    result = {
        "rule_status": "exploratory",
        "rule_note": "规则形成时间无法证明先于扫描运行；不称预注册；不得据已见结果修改。",
        "rule": RULE_TEXT,
        "rule_history": list(RULE_HISTORY),
        "k": K,
        "token_budget": budget,
        "vector_policy": POLICY_VERSION,
        "pool_sha256": hashlib.sha256(json.dumps(reports[CANDIDATES[0]]["pool"], sort_keys=True).encode("utf-8")).hexdigest(),
        "tokenizer": TOKENIZER,
        "guard_min_selected": GUARD_MIN_SELECTED,
        "fingerprint_sha256": fingerprints[CANDIDATES[0]],
        "code_sha256": _code_sha256(),
        "table_with_query_vector_50": table,
        "selection": selection,
        "reported_separately_without_query_vector_12": twelve_by_c,
    }
    out = OUT_DIR / f"source_cap_selection-{TAG}-B{budget}.json"
    _write_json(out, result)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

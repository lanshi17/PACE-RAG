"""Descriptive pilot statistics after locked answer review (no efficacy inference)."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

DEFAULT_RUN_DIR = (
    EVAL_ROOT
    / "src/benchmark/results/pace_research/development_pilot/20261225-v7-21q-pilot-v1"
)
DEFAULT_STAGE2_LOCK = REPO_ROOT / "tmp/pace-r2-answer-review-stage2-locked.json"
DEFAULT_FINAL_LOCK = REPO_ROOT / "tmp/pace-r2-answer-review-final-locked.json"
DEFAULT_JSON = EVAL_ROOT / "reports/development-pilot-statistics.json"
DEFAULT_MD = EVAL_ROOT / "reports/development-pilot-statistics.md"
SCHEMA_VERSION = "pace-development-pilot-statistics-v1"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _stage2_summary(form: dict[str, Any], required: int) -> dict[str, Any]:
    sources: dict[str, list[dict[str, Any]]] = defaultdict(list)
    for item in form["claim_source_judgments"]:
        sources[item["claim_id"]].append(item)
    claims = {}
    for cid, items in sources.items():
        misuse = any(item["misuse"] for item in items)
        supported = (not misuse) and any(item["relation"] == "supports" for item in items)
        claims[cid] = {"supported": supported, "misuse": misuse}
    supported = sum(int(item["supported"]) for item in claims.values())
    misuse = any(item["misuse"] for item in claims.values())
    correct = sum(int(item["result"] in {"correct", "grounded"}) for item in form["required_results"])
    grounded = sum(int(item["result"] == "grounded") for item in form["required_results"])
    major = bool(form["major_error"]) or any(item["violated"] for item in form["forbidden_results"])
    severe = bool(form["severe"])
    return {
        "claims": len(claims),
        "supported": supported,
        "misuse": misuse,
        "correct": correct,
        "grounded": grounded,
        "major_error": major,
        "severe": severe,
        "final": correct == required and not (misuse or major or severe),
        "faithfulness": supported / len(claims) if claims else 0.0,
        "completeness": correct / required,
        "required_statement_coverage": grounded / required,
        "valid_answer_coverage": correct > 0,
    }


def _agreement(a: list[int], b: list[int]) -> dict[str, Any]:
    counts = Counter((x, y) for x, y in zip(a, b, strict=True))
    both_yes = counts[(1, 1)]
    a_only = counts[(1, 0)]
    b_only = counts[(0, 1)]
    both_no = counts[(0, 0)]
    total = len(a)
    agreement = (both_yes + both_no) / total if total else None
    pe = ((both_yes + a_only) * (both_yes + b_only) + (both_no + a_only) * (both_no + b_only)) / (total * total) if total else None
    kappa = ((agreement - pe) / (1 - pe)) if total and pe is not None and abs(1 - pe) > 1e-12 else None
    positive = 2 * both_yes / (2 * both_yes + a_only + b_only) if (2 * both_yes + a_only + b_only) else None
    negative = 2 * both_no / (2 * both_no + a_only + b_only) if (2 * both_no + a_only + b_only) else None
    return {
        "n": total,
        "both_yes": both_yes,
        "a_only": a_only,
        "b_only": b_only,
        "both_no": both_no,
        "agreement": agreement,
        "positive_agreement": positive,
        "negative_agreement": negative,
        "kappa": kappa,
    }


def _pair_2x2(pairs: list[tuple[int, int]]) -> dict[str, int]:
    counts = Counter(pairs)
    return {
        "both_yes": counts[(1, 1)],
        "p_only": counts[(1, 0)],
        "s_only": counts[(0, 1)],
        "both_no": counts[(0, 0)],
    }


def build_statistics(
    *,
    run_dir: Path = DEFAULT_RUN_DIR,
    stage2_lock_path: Path = DEFAULT_STAGE2_LOCK,
    final_lock_path: Path = DEFAULT_FINAL_LOCK,
) -> dict[str, Any]:
    run_slots = [
        json.loads(line)
        for line in (run_dir / "slots.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    run_by_slot = {row["slot_id"]: row for row in run_slots}
    if len(run_by_slot) != 126:
        raise ValueError("pilot run must contain 126 slots")
    stage2 = _read(stage2_lock_path)
    final = _read(final_lock_path)
    slot_rows = sorted(final["slots"].values(), key=lambda item: item["slot_id"])
    if len(slot_rows) != 42:
        raise ValueError("final answer review must contain 42 body slots")

    # Per-slot A/B and final summaries (including raw draft metrics).
    summaries = []
    for slot in slot_rows:
        sid = slot["slot_id"]
        s2 = stage2["slots"][sid]
        required = len(s2["gold_row"]["required_obligations"])
        a = _stage2_summary(s2["reviews"]["A"], required)
        b = _stage2_summary(s2["reviews"]["B"], required)
        fin = slot["review"]
        summaries.append(
            {
                "slot_id": sid,
                "question_id": slot["question_id"],
                "family": slot["family"],
                "variant": slot["variant"],
                "repeat": slot["repeat"],
                "arm": slot["arm"],
                "execution_decision": slot["execution_decision"],
                "A": a,
                "B": b,
                "final": {
                    "claims": fin["claims_count"],
                    "supported": fin["supported"],
                    "misuse": fin["misuse"],
                    "correct": fin["correct"],
                    "grounded": fin["grounded"],
                    "major_error": fin["major_error"],
                    "severe": fin["severe"],
                    "final": fin["final"],
                    "faithfulness": fin["faithfulness"],
                    "completeness": fin["completeness"],
                    "required_statement_coverage": fin["required_statement_coverage"],
                    "valid_answer_coverage": fin["valid_answer_coverage"],
                },
            }
        )
    fields = ("misuse", "major_error", "severe", "final")
    agreement: dict[str, Any] = {}
    for field in fields:
        a = [int(item["A"][field]) for item in summaries]
        b = [int(item["B"][field]) for item in summaries]
        f = [int(item["final"][field]) for item in summaries]
        agreement[field] = {
            "A_vs_B": _agreement(a, b),
            "A_vs_final": _agreement(a, f),
            "B_vs_final": _agreement(b, f),
        }

    # Paired views by (question_id, repeat), 21 pairs over the 7 answer-body questions.
    grouped: dict[tuple[str, int], dict[str, dict[str, Any]]] = defaultdict(dict)
    for item in summaries:
        grouped[(item["question_id"], item["repeat"])][item["arm"]] = item
    if len(grouped) != 21:
        raise ValueError("expected 21 answer-body P/S pairs")
    raw_pairs = []
    for key in sorted(grouped):
        pair = grouped[key]
        if set(pair) != {"P", "S"}:
            raise ValueError(f"incomplete answer-body pair {key}")
        raw_pairs.append(
            {
                "question_id": key[0],
                "repeat": key[1],
                "family": pair["P"]["family"],
                "variant": pair["P"]["variant"],
                "execution_decisions": [pair["P"]["execution_decision"], pair["S"]["execution_decision"]],
                "final": {
                    "P": int(pair["P"]["final"]["final"]),
                    "S": int(pair["S"]["final"]["final"]),
                },
                "misuse": {
                    "P": int(pair["P"]["final"]["misuse"]),
                    "S": int(pair["S"]["final"]["misuse"]),
                },
                "major_error": {
                    "P": int(pair["P"]["final"]["major_error"]),
                    "S": int(pair["S"]["final"]["major_error"]),
                },
                "metrics": {
                    metric: float(pair["P"]["final"][metric] - pair["S"]["final"][metric])
                    for metric in (
                        "faithfulness",
                        "completeness",
                        "required_statement_coverage",
                    )
                },
            }
        )
    paired = {
        "pairs": len(raw_pairs),
        "execution_decision_pairs": dict(
            Counter(
                f"P={item['execution_decisions'][0]}|S={item['execution_decisions'][1]}"
                for item in raw_pairs
            )
        ),
        "raw_body_final_2x2": _pair_2x2(
            [(item["final"]["P"], item["final"]["S"]) for item in raw_pairs]
        ),
        "raw_body_misuse_2x2": _pair_2x2(
            [(item["misuse"]["P"], item["misuse"]["S"]) for item in raw_pairs]
        ),
        "raw_body_major_error_2x2": _pair_2x2(
            [(item["major_error"]["P"], item["major_error"]["S"]) for item in raw_pairs]
        ),
        "raw_body_metric_mean_delta_P_minus_S": {
            metric: sum(item["metrics"][metric] for item in raw_pairs) / len(raw_pairs)
            for metric in ("faithfulness", "completeness", "required_statement_coverage")
        },
    }

    # All 126 scheduled slots paired by (question, variant, repeat) = 63 pairs.
    all_grouped: dict[tuple[str, str, int], dict[str, dict[str, Any]]] = defaultdict(dict)
    for row in run_slots:
        all_grouped[(row["question_id"], row["variant"], row["repeat"])][row["arm"]] = row
    if len(all_grouped) != 63:
        raise ValueError("expected 63 scheduled P/S pairs")
    delivery_pairs = Counter()
    for key in sorted(all_grouped):
        pair = all_grouped[key]
        pstate = (
            "checked"
            if pair["P"]["decision"] == "checked_answer"
            else "review_required"
            if pair["P"]["decision"] == "review_required"
            else pair["P"]["decision"]
        )
        sstate = (
            "checked"
            if pair["S"]["decision"] == "checked_answer"
            else "review_required"
            if pair["S"]["decision"] == "review_required"
            else pair["S"]["decision"]
        )
        delivery_pairs[f"P={pstate}|S={sstate}"] += 1

    family_rows = {}
    for family in sorted({item["family"] for item in summaries}):
        rows = [item for item in summaries if item["family"] == family]
        family_rows[family] = {
            "body_slots": len(rows),
            "P_body_slots": sum(1 for item in rows if item["arm"] == "P"),
            "S_body_slots": sum(1 for item in rows if item["arm"] == "S"),
            "execution_checked_slots": sum(1 for item in rows if item["execution_decision"] == "checked_answer"),
            "misuse_slots": sum(int(item["final"]["misuse"]) for item in rows),
            "final_slots": sum(int(item["final"]["final"]) for item in rows),
            "major_error_slots": sum(int(item["final"]["major_error"]) for item in rows),
            "mean_completeness": sum(item["final"]["completeness"] for item in rows) / len(rows),
            "mean_faithfulness": sum(item["final"]["faithfulness"] for item in rows) / len(rows),
        }

    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_pilot_descriptive_statistics_no_effect_or_N_claim",
        "status": "descriptive_only_insufficient_for_confirmed_N",
        "confirmed_N": None,
        "hidden_execution_allowed": False,
        "counts": {
            "scheduled_slots": 126,
            "answer_body_slots": 42,
            "pairs_with_body": 21,
            "all_pairs": 63,
            "families_with_body": sorted({item["family"] for item in summaries}),
            "questions_with_body": sorted({item["question_id"] for item in summaries}),
        },
        "agreement_A_B_final": agreement,
        "paired_raw_answer_body": paired,
        "paired_all_126_slots": {
            "pairs": 63,
            "execution_decision_pairs": dict(delivery_pairs),
        },
        "by_family_body": family_rows,
        "pilot_blocks_eligibility": {
            "eligible": False,
            "reason": "observed panel covers only 7 families / 5 task strata / 3 families with body; 16 quota strata and >=2 families per stratum are not available; predeclared resource limits and alternatives are absent",
            "quota_strata": 16,
            "observed_families": 7,
            "body_families": 3,
        },
        "provenance": {
            "run_slots_sha256": _sha256(run_dir / "slots.jsonl"),
            "stage2_lock_sha256": _sha256(stage2_lock_path),
            "final_lock_sha256": _sha256(final_lock_path),
        },
    }


def render_markdown(stats: dict[str, Any]) -> str:
    lines = [
        "# 开发试标描述性统计（开发面板，不作效果/N 推断）",
        "",
        "- 126 槽中心化/配对台账与 42 个有正文槽位最终裁定已锁定；本页只作描述性统计。",
        "- `confirmed_N=null`，`hidden_execution_allowed=false`；7 族/5 任务层/3 个有正文家族不足以拟合 16 层整族分布。",
        "",
        "## 1. A/B 与终裁一致性",
        "",
        "| 字段 | A vs B 一致率/κ | A vs 终裁 一致率/κ | B vs 终裁 一致率/κ |",
        "|---|---:|---:|---:|",
    ]
    def fmt(entry: dict[str, Any]) -> str:
        def val(metric: str) -> str:
            x = entry.get(metric)
            return "不可估" if x is None else f"{x:.4f}"
        return f"{val('agreement')} / {val('kappa')} (n={entry['n']})"
    for field in ("misuse", "major_error", "severe", "final"):
        a = stats["agreement_A_B_final"][field]
        lines.append(
            f"| {field} | {fmt(a['A_vs_B'])} | {fmt(a['A_vs_final'])} | {fmt(a['B_vs_final'])} |"
        )
    pair = stats["paired_raw_answer_body"]
    lines += [
        "",
        "## 2. 21 个有正文 P/S 配对（原始草稿描述）",
        "",
        f"- final 二分类配对计数：{pair['raw_body_final_2x2']}",
        f"- misuse 二分类配对计数：{pair['raw_body_misuse_2x2']}",
        f"- major_error 二分类配对计数：{pair['raw_body_major_error_2x2']}",
        f"- 配对均值 P−S：{pair['raw_body_metric_mean_delta_P_minus_S']}",
        f"- 执行判定配对计数：{pair['execution_decision_pairs']}",
        "",
        "## 3. 126 槽执行状态配对",
        "",
        f"- {stats['paired_all_126_slots']['execution_decision_pairs']}",
        "",
        "## 4. 有正文家族描述",
        "",
        "| 家族 | 有正文槽 | checked | final | misuse | major_error | mean faithfulness | mean completeness |",
        "|---|---:|---:|---:|---:|---:|---:|---:|",
    ]
    for family, row in stats["by_family_body"].items():
        lines.append(
            f"| {family} | {row['body_slots']} | {row['execution_checked_slots']} | "
            f"{row['final_slots']} | {row['misuse_slots']} | {row['major_error_slots']} | "
            f"{row['mean_faithfulness']:.4f} | {row['mean_completeness']:.4f} |"
        )
    lines += [
        "",
        "## 边界",
        "",
        "- 样本仅为开发面板中 7 个问题产生的 42 个有正文槽位，且其中 33 槽为 `review_required` 草稿；不得作 H2 效果、临床或总体优越性结论。",
        "- 未做独立隐藏题集，未完成 4 组同范围真冲突与 ≥58/62 份 PDF 容量要求；确认性隐藏框保持停止。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, default=DEFAULT_RUN_DIR)
    parser.add_argument("--stage2-lock", type=Path, default=DEFAULT_STAGE2_LOCK)
    parser.add_argument("--final-lock", type=Path, default=DEFAULT_FINAL_LOCK)
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--md-out", type=Path, default=DEFAULT_MD)
    args = parser.parse_args(argv)
    stats = build_statistics(
        run_dir=args.run_dir,
        stage2_lock_path=args.stage2_lock,
        final_lock_path=args.final_lock,
    )
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_bytes(_pretty(stats))
    args.md_out.write_text(render_markdown(stats), encoding="utf-8")
    print(
        json.dumps(
            {
                "json": str(args.json_out),
                "md": str(args.md_out),
                "counts": stats["counts"],
                "paired": stats["paired_raw_answer_body"]["raw_body_final_2x2"],
                "agreement_major_A_B": stats["agreement_A_B_final"]["major_error"]["A_vs_B"],
            },
            ensure_ascii=False,
        )
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""预算两档对比：用统一渲染入口核对 B=8192 / B=24000 下三臂的实际证据块与完整提示 token。

零 LLM、零 embedding API：只读取来源限额扫描产物 ``source_cap_mps{c}-{TAG}-B{B}.json``、
快照 ``retrieval.jsonl`` 与证据库锚点文本。每题每臂的锚点序取自扫描产物（即装包结果），
渲染使用 ``arm_contexts.render_arm_report``，与生成时的 ``build_generation_messages`` 为同一函数。

- ``budget_binding`` 取自扫描产物的**逐臂**标记 ``budget_binding_by_arm``：该臂 dropped 中出现 ``reason=token_budget`` 即绑定。A00 中被预算跳过但判为不适用者记为 ``inapplicable``、不计入，故 A00 的绑定率可能偏低；S_mmr 同样逐臂记录。
- 装包代价与实际证据块不一致、或实际证据块超过 B 时直接报错，不计入统计。
- 旧产物 ``prompt_budget-20261014.json`` 保留不改；本脚本输出 ``prompt_budget-{TAG}.json``。
"""

from __future__ import annotations

import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmark.pace_research.arm_contexts import ARMS_THREE, render_arm_report, validate_render_report  # noqa: E402
from benchmark.pace_research.evidence_budget import TOKENIZER  # noqa: E402
from benchmark.pace_research.pool_inputs import fuse_row  # noqa: E402
from benchmark.pace_research.run_offline_compare import (  # noqa: E402
    DEFAULT_SNAPSHOT,
    current_material_fingerprint,
)
from benchmark.pace_research.scan_source_cap import CANDIDATES, K, OUT_DIR, TAG  # noqa: E402
from benchmark.pace_research.snapshot_wide_candidates import DEFAULT_DATASET, DEFAULT_EVIDENCE_STORE  # noqa: E402
from benchmark.pace_research.vector_policy import POLICY_VERSION  # noqa: E402
from prenatal_rag.evidence_store import EvidenceStore  # noqa: E402

BUDGETS = (8192, 24000)
SUBSETS = ("with_query_vector", "without_query_vector")
CODE_FILES = (
    "eval/src/benchmark/pace_research/prompt_budget_report.py",
    "eval/src/benchmark/pace_research/arm_contexts.py",
    "eval/src/benchmark/pace_research/arm_selection.py",
    "eval/src/benchmark/pace_research/s_variants.py",
    "eval/src/benchmark/pace_research/evidence_budget.py",
    "eval/src/benchmark/pace_research/run_offline_compare.py",
    "eval/src/benchmark/pace_research/scan_source_cap.py",
    "eval/src/benchmark/baseline/prenatal_rag_client/prompting.py",
)
RETIRED_PREDECESSORS = {
    "prompt_budget-20261014.json": (
        "退役:仓库内未找到其生成脚本;规则字段为'超 token_cap 按序截止',"
        "与现行装包规则(超限完整锚点跳过并继续)不一致;不再引用。"
    ),
}


def _sha256_file(rel: str) -> str:
    return hashlib.sha256((REPO / rel).read_bytes()).hexdigest()


def _load_scan(c: int, budget: int) -> dict[str, Any]:
    path = OUT_DIR / f"source_cap_mps{c}-{TAG}-B{budget}.json"
    if not path.exists():
        raise FileNotFoundError(f"缺少扫描产物 {path};需先运行 scan_source_cap --token-budget {budget}")
    return json.loads(path.read_text(encoding="utf-8"))


def _cell_rows(
    budget: int,
    report: dict[str, Any],
    questions: dict[str, dict[str, Any]],
    anchor_text: dict[int, str],
    sources_of: dict[str, dict[int, str | None]],
) -> list[dict[str, Any]]:
    rows: list[dict[str, Any]] = []
    for q in report["per_question"]:
        qid = q["question_id"]
        question = SimpleNamespace(question=questions[qid]["question"])
        subset = "with_query_vector" if q["has_query_vector"] else "without_query_vector"
        for arm in ARMS_THREE:
            a = q["arms"][arm]
            contexts = [
                {"anchor_id": aid, "source_id": sources_of[qid].get(aid), "text": anchor_text[aid]}
                for aid in a["anchors"]
            ]
            rendered = render_arm_report(question, contexts, token_budget=budget)
            try:
                validate_render_report(rendered, label=f"B={budget} {qid} {arm}", token_budget=budget)
            except ValueError as exc:
                raise AssertionError(str(exc)) from exc
            rows.append(
                {
                    "question_id": qid,
                    "subset": subset,
                    "arm": arm,
                    "n_context": rendered["n_context"],
                    "full_prompt_tokens": rendered["full_prompt_tokens"],
                    "evidence_block_tokens": rendered["evidence_block_tokens"],
                    "gold_source_recall": a["gold_source_recall"],
                    "budget_binding": q["budget_binding_by_arm"][arm],
                }
            )
    return rows


def _mean(xs: list[float]) -> float | None:
    return round(sum(xs) / len(xs), 4) if xs else None


def _frac(flags: list[bool]) -> float | None:
    return round(sum(flags) / len(flags), 4) if flags else None


def _summarize(rows: list[dict[str, Any]]) -> dict[str, Any]:
    recalls = [r["gold_source_recall"] for r in rows if r["gold_source_recall"] is not None]
    binding = [r["budget_binding"] for r in rows if r["budget_binding"] is not None]
    return {
        "n_questions": len(rows),
        "mean_n_context": _mean([r["n_context"] for r in rows]),
        "frac_full_k": _frac([r["n_context"] == K for r in rows]),
        "mean_evidence_block_tokens": _mean([r["evidence_block_tokens"] for r in rows]),
        "max_evidence_block_tokens": max((r["evidence_block_tokens"] for r in rows), default=None),
        "mean_full_prompt_tokens": _mean([r["full_prompt_tokens"] for r in rows]),
        "max_full_prompt_tokens": max((r["full_prompt_tokens"] for r in rows), default=None),
        "frac_budget_binding": _frac(binding),
        "mean_gold_source_recall": _mean(recalls),
    }


def main() -> int:
    # 材料漂移门禁:先核对扫描产物与当前材料,不一致即拒绝,不读材料、不写文件。
    current_fp = current_material_fingerprint(DEFAULT_SNAPSHOT)
    for budget in BUDGETS:
        for c in CANDIDATES:
            report = _load_scan(c, budget)
            if report["fingerprint_sha256"] != current_fp:
                raise SystemExit(
                    f"材料指纹漂移:扫描产物与当前材料不一致 "
                    f"(scan={report['fingerprint_sha256']}, current={current_fp})"
                )

    retrieval = [
        json.loads(line)
        for line in (DEFAULT_SNAPSHOT / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    sources_of = {row["question_id"]: fuse_row(row)[1] for row in retrieval}
    questions = {q["question_id"]: q for q in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))}
    anchor_text = {c.anchor_id: c.text for c in EvidenceStore(DEFAULT_EVIDENCE_STORE).iter_chunks()}

    fingerprints: set[str] = set()
    results: dict[str, Any] = {}
    for budget in BUDGETS:
        results[str(budget)] = {}
        for c in CANDIDATES:
            report = _load_scan(c, budget)
            fingerprints.add(json.dumps(report["fingerprint_sha256"], sort_keys=True))
            rows = _cell_rows(budget, report, questions, anchor_text, sources_of)
            results[str(budget)][f"c{c}"] = {
                arm: {
                    subset: _summarize([r for r in rows if r["arm"] == arm and r["subset"] == subset])
                    for subset in SUBSETS
                }
                for arm in ARMS_THREE
            }
    if len(fingerprints) != 1:
        raise AssertionError(f"扫描产物数据指纹不一致: {sorted(fingerprints)}")

    out = {
        "artifact": f"prompt_budget-{TAG}",
        "policy_version": POLICY_VERSION,
        "tokenizer": TOKENIZER,
        "k": K,
        "budgets": list(BUDGETS),
        "candidates": list(CANDIDATES),
        "fingerprint_sha256": json.loads(next(iter(fingerprints))),
        "code_sha256": {p: _sha256_file(p) for p in CODE_FILES},
        "note": "A00 不使用来源限额,各 c 下 A00 结果应相同;描述性统计,不含选择规则。",
        "retired_predecessors": RETIRED_PREDECESSORS,
        "results": results,
    }
    path = OUT_DIR / f"prompt_budget-{TAG}.json"
    body = json.dumps(out, ensure_ascii=False, indent=2) + "\n"
    if path.exists():
        if path.read_text(encoding="utf-8") != body:
            raise SystemExit(f"产物已存在且内容不同,拒绝静默覆盖: {path}(请使用新版本后缀)")
        print(f"unchanged, skip write: {path}")
        return 0
    path.write_text(body, encoding="utf-8")

    for budget in BUDGETS:
        for c in CANDIDATES:
            for arm in ARMS_THREE:
                s = results[str(budget)][f"c{c}"][arm]["with_query_vector"]
                print(
                    f"B={budget} c={c} {arm}: mean_n={s['mean_n_context']} frac_k={s['frac_full_k']} "
                    f"binding={s['frac_budget_binding']} mean_full={s['mean_full_prompt_tokens']} "
                    f"max_full={s['max_full_prompt_tokens']} recall={s['mean_gold_source_recall']}"
                )
    print(f"wrote {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

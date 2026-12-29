"""三臂运行时 CLI(stub 验收入口,零 API):加载材料 → 三臂选择 → 渲染 → stub 生成/评分 → 写出。

- 真实生成/Judge 未接入;``--stub-fail qid:arm:repeat`` / ``--stub-judge-fail qid:arm:repeat``
  注入单元级失败,用于验证失败路径。
- 逐单元记录状态、答案、证据引用(anchor_id)与材料/代码指纹;参数显式传入,不视为配置冻结。
- B 与来源限额显式传参;不改 ``run_arms.py``。

用法:
    uv run python eval/src/benchmark/pace_research/three_arm_cli.py --out /tmp/three_arm_stub.json --limit 2
"""

from __future__ import annotations

import argparse
import asyncio
import json
import sys
from dataclasses import dataclass
from pathlib import Path
from types import SimpleNamespace
from typing import Any

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row, load_pool_inputs  # noqa: E402
from benchmark.pace_research.run_offline_compare import (  # noqa: E402
    DEFAULT_DATASET,
    DEFAULT_LIGHT_RAG,
    DEFAULT_SNAPSHOT,
    _sha256,
)
from benchmark.pace_research.snapshot_wide_candidates import DEFAULT_EVIDENCE_STORE  # noqa: E402
from benchmark.pace_research.three_arm_runtime import run_three_arm  # noqa: E402
from prenatal_rag.conditions import classify_text, parse_query_conditions  # noqa: E402

MATERIAL_KEYS = ("retrieval.jsonl", "vdb_chunks.json", "dataset", "evidence.sqlite3")

CODE_FILES = (
    "eval/src/benchmark/pace_research/three_arm_cli.py",
    "eval/src/benchmark/pace_research/three_arm_runtime.py",
    "eval/src/benchmark/pace_research/arm_contexts.py",
    "eval/src/benchmark/pace_research/arm_selection.py",
    "eval/src/benchmark/pace_research/pool_inputs.py",
    "eval/src/benchmark/pace_research/vector_policy.py",
    "eval/src/benchmark/pace_research/s_variants.py",
    "eval/src/benchmark/pace_research/evidence_budget.py",
    "eval/src/benchmark/baseline/prenatal_rag_client/prompting.py",
)


@dataclass(frozen=True)
class StubConfig:
    fail_generation: frozenset[str]
    fail_judge: frozenset[str]


def _stub_generate(question: Any, contexts: list[dict[str, Any]], run_id: str, cfg: StubConfig) -> str:
    if run_id in cfg.fail_generation:
        raise TimeoutError(f"stub 注入的生成失败:{run_id}")
    cited = ",".join(str(c["anchor_id"]) for c in contexts)
    return f"[stub:{run_id}] evidence={cited}"


def _stub_score(question: Any, answer: str, contexts: list[dict[str, Any]], run_id: str, cfg: StubConfig) -> Any:
    if run_id in cfg.fail_judge:
        raise RuntimeError(f"stub 注入的 required Judge 失败:{run_id}")
    return SimpleNamespace(final_score=0.0)


def _fingerprint(snapshot_dir: Path) -> dict[str, str]:
    fp = {
        "retrieval.jsonl": _sha256(snapshot_dir / "retrieval.jsonl"),
        "vdb_chunks.json": _sha256(DEFAULT_LIGHT_RAG / "vdb_chunks.json"),
        "dataset": _sha256(DEFAULT_DATASET),
        "evidence.sqlite3": _sha256(DEFAULT_EVIDENCE_STORE / "evidence.sqlite3"),
    }
    for rel in CODE_FILES:
        fp[rel] = _sha256(REPO / rel)
    return fp


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--snapshot", type=Path, default=DEFAULT_SNAPSHOT)
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--token-budget", type=int, default=8192)
    parser.add_argument("--max-per-source", type=int, default=2)
    parser.add_argument("--k", type=int, default=16)
    parser.add_argument("--repeats", type=int, default=3)
    parser.add_argument("--limit", type=int, default=None, help="只取快照前 N 题(stub 验收用)")
    parser.add_argument(
        "--stub-fail",
        action="append",
        default=[],
        metavar="QID:ARM:REPEAT",
        help="注入 stub 生成失败,可多次",
    )
    parser.add_argument(
        "--stub-judge-fail",
        action="append",
        default=[],
        metavar="QID:ARM:REPEAT",
        help="注入 stub required Judge 失败,可多次",
    )
    parser.add_argument(
        "--expect-fingerprint",
        type=Path,
        default=None,
        help="材料指纹清单 JSON(name→sha256);运行前核对,不一致即非零退出且不写输出",
    )
    args = parser.parse_args(argv)
    if args.repeats <= 0:
        raise SystemExit(f"--repeats 必须为正整数,得到 {args.repeats}")

    # 材料漂移门禁:在任何计算之前核对预期指纹;失败时不触碰输出文件。
    # 清单必须覆盖全部材料键,类型与哈希格式须合法;空清单、缺项、非法哈希均拒绝。
    if args.expect_fingerprint is not None:
        expected = json.loads(args.expect_fingerprint.read_text(encoding="utf-8"))
        if not isinstance(expected, dict):
            raise SystemExit("预期指纹清单必须是 JSON 对象")
        required = set(MATERIAL_KEYS)
        missing = sorted(required - set(expected))
        unknown = sorted(set(expected) - required)
        bad = sorted(
            k
            for k, v in expected.items()
            if not isinstance(v, str) or len(v) != 64 or any(c not in "0123456789abcdef" for c in v)
        )
        if missing or unknown or bad:
            raise SystemExit(
                f"预期指纹清单不合法: 缺项={missing} 未知键={unknown} 非法哈希={bad}(须为 64 位小写 hex)"
            )
        actual = _fingerprint(args.snapshot)
        mismatched = {k: (expected[k], actual.get(k)) for k in required if actual[k] != expected[k]}
        if mismatched:
            raise SystemExit(f"材料指纹漂移,拒绝运行: {mismatched}")

    cfg = StubConfig(
        # 运行时 run_id 形如 "qid|arm|repeat";同时接受 ":" 分隔便于命令行书写。
        fail_generation=frozenset(s.replace(":", "|") for s in args.stub_fail),
        fail_judge=frozenset(s.replace(":", "|") for s in args.stub_judge_fail),
    )
    pool_inputs = load_pool_inputs()
    retrieval = [
        json.loads(line)
        for line in (args.snapshot / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    questions = {q["question_id"]: q for q in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))}

    if args.limit is not None:
        retrieval = retrieval[: args.limit]
    questions_in: list[dict[str, Any]] = []
    questions_ns: list[SimpleNamespace] = []
    fused_by_q: dict[str, list[dict[str, Any]]] = {}
    verdict_by_q: dict[str, Any] = {}
    for row in retrieval:
        qid = row["question_id"]
        question = questions.get(qid)
        if question is None:
            raise ValueError(f"快照题 {qid} 不在数据集中")
        fused, sources = fuse_row(row)
        pool = eligible_pool(fused, pool_inputs.vectors, sources)
        questions_in.append(question)
        questions_ns.append(SimpleNamespace(**question))
        fused_by_q[qid] = pool
        cond = parse_query_conditions(question["question"])

        def verdict_of(r: dict[str, Any], _cond=cond) -> Any:
            return classify_text(pool_inputs.anchor_text.get(r["anchor_id"], ""), _cond)

        verdict_by_q[qid] = verdict_of

    async def _generate(question: dict[str, Any], contexts: list[dict[str, Any]], run_id: str) -> str:
        return _stub_generate(question, contexts, run_id, cfg)

    def _score(question: dict[str, Any], answer: str, contexts: list[dict[str, Any]], run_id: str) -> Any:
        # ScoreFn 无 run_id 参数;stub 答案前缀携带 run_id,供失败注入定位。
        return _stub_score(question, answer, contexts, run_id, cfg)

    report = asyncio.run(
        run_three_arm(
            questions=questions_ns,
            fused_rows_by_q=fused_by_q,
            verdict_of_by_q=verdict_by_q,
            anchor_text=pool_inputs.anchor_text,
            vectors=pool_inputs.vectors,
            token_budget=args.token_budget,
            k=args.k,
            max_per_source=args.max_per_source,
            repeats=args.repeats,
            generate=_generate,
            score=_score,
        )
    )
    report["fingerprint_sha256"] = _fingerprint(args.snapshot)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.out} | questions={len(questions_in)} | repeats={args.repeats}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

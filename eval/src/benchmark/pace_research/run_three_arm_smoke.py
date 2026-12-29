"""三臂真实生成/required Judge 冒烟(已授权;链路口径,不冻结配置)。

计量与预算(本文件的核心约束):
- 所有生成、Judge、显式重试共用**同一持久账本**;发送前原子扣占,重启/换目录不重置。
- 生成使用受控单次补全(SDK ``max_retries=0``,无 lightrag/litellm 包装层);
  Judge 使用 litellm 但 ``num_retries=0``;输出上限进入请求参数。
- 费用上限为具体数值,发送前检查;usage 缺失记未知,不按 0 计。
- 逐单元保存答案、评分、失败、证据哈希、usage、模型、结束原因、请求标识。

用法:
    uv run python eval/src/benchmark/pace_research/run_three_arm_smoke.py \
        --run-dir <新目录> --cost-cap-usd 1.0 \
        --input-price-per-mtok 1.25 --output-price-per-mtok 10.0
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import Any

REPO = Path(__file__).resolve().parents[4]
sys.path.insert(0, str(REPO))

from benchmark.common.endpoints import (
    RESPONSES,
    EndpointMismatch,
    endpoints_match,
    require_endpoint,
)
from benchmark.config import load_environment  # noqa: E402
from benchmark.baseline.prenatal_rag_client.evaluate import score_arm  # noqa: E402
from benchmark.baseline.prenatal_rag_client.generator import a_generate  # noqa: E402
from benchmark.baseline.prenatal_rag_client.prompting import build_generation_messages  # noqa: E402
from benchmark.common import load_scoring_options  # noqa: E402
from benchmark.pace_research.arm_contexts import (  # noqa: E402
    ARMS_THREE,
    build_arm_contexts,
    render_arm_report,
    validate_render_report,
)
from benchmark.pace_research.acceptance import AcceptanceError  # noqa: E402
from benchmark.pace_research.acceptance import verify as verify_acceptance  # noqa: E402
from benchmark.pace_research.budget_ledger import BudgetExceeded, BudgetLedger  # noqa: E402
from benchmark.pace_research.llm_client import build_client, complete_once  # noqa: E402
from benchmark.pace_research.official_pricing import (
    compute_official_cost,
    price_matches_official,
    price_source_payload,
    resolve_cached_input_price,
)
from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row, load_pool_inputs  # noqa: E402
from benchmark.pace_research.run_offline_compare import (  # noqa: E402
    DEFAULT_SNAPSHOT,
    current_material_fingerprint,
)
from benchmark.pace_research.snapshot_wide_candidates import DEFAULT_DATASET  # noqa: E402
from benchmark.pace_research.three_arm_runtime import run_three_arm  # noqa: E402
from benchmark.qa.build_dataset import load_questions  # noqa: E402
from benchmark.pace_research.evidence_budget import count_tokens  # noqa: E402
from benchmark.qa.judge import JudgeConfig, build_judge_messages, judge_model_from_env  # noqa: E402
from benchmark.qa.scoring import JudgeFailure  # noqa: E402
from prenatal_rag.conditions import classify_text, parse_query_conditions  # noqa: E402

from benchmark.pace_research.acceptance import CODE_FILES  # noqa: E402

SCAN_TAG = "20261019-v2"


# 消息框架开销(role 标记、分隔符、请求级框架)的预留余量。当前沿用 M3 的 16:
# 该值当时按 chat.completions 两条消息形态、以 o200k_base 标定;Responses 形态
# 尚未重新标定,运行时以实际 usage 校验,超出预留即停机。换接口须重新标定并留依据
# (见 docs/archive/2026-10-19/metering-overhead.md)。
DEFAULT_MESSAGE_OVERHEAD_TOKENS = 16


def reserve_input_tokens(system: str, user: str, overhead: int) -> int:
    """按实际发送的完整 messages 预留输入 token(文本 token + 消息框架余量)。"""
    return count_tokens(system) + count_tokens(user) + overhead


def _response_meter_problem(
    usage: dict[str, Any] | None,
    actual_cost: float | None,
    reserved_input_tokens: int,
    est_cost: float,
    text: str,
) -> str | None:
    """逐请求检查:失败、usage 缺失、输入 token 或费用超出预留 → 返回停机原因。"""
    if not text:
        return "empty_response"
    if not usage or usage.get("prompt_tokens") is None:
        return "usage_missing"
    if usage["prompt_tokens"] > reserved_input_tokens:
        return f"input_tokens_exceeded_reservation({usage['prompt_tokens']}>{reserved_input_tokens})"
    if actual_cost is None:
        return "cost_unknown"
    if actual_cost > est_cost:
        return f"cost_exceeded_reservation({actual_cost}>{est_cost})"
    return None


def classify_send_state(exc: BaseException) -> str:
    """发送状态三态:``sent`` / ``not_sent`` / ``unknown``。

    - HTTP 错误响应(4xx/5xx)= 确认已发送;
    - 连接/超时 = 无法确认请求是否到达 = unknown;
    - 其余本地异常(参数、key、序列化)= 确认未发送。
    """
    name = type(exc).__name__
    # 客户端超时/连接错误优先:litellm 会给 Timeout 设 status_code=408,但并未收到响应。
    if any(k in name for k in ("Timeout", "Connection")):
        return "unknown"
    if isinstance(exc, EndpointMismatch):
        return "not_sent"  # 发送前接口校验失败
    status = getattr(exc, "status_code", None)
    if status is None:
        response = getattr(exc, "response", None)
        status = getattr(response, "status_code", None) if response is not None else None
    if status is not None:
        return "sent"  # 任何 HTTP 响应(含 401/403)= 确认已发送
    if isinstance(exc, (ValueError, TypeError, KeyError)):
        return "not_sent"  # 明确发生在发送前的本地错误
    return "unknown"  # 无法判定:不得伪装成确定未发送


class _BudgetBlocked(RuntimeError):
    """预算阻断:不发送,由运行时记为失败,运行结束后以非零退出码报告。"""


class _MeterStop(RuntimeError):
    """逐请求计量检查未通过:保存记录并立即停止,不再发送。"""
DEFAULT_LEDGER_DIR = REPO / "eval/src/benchmark/results/pace_research/budget"


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_text(text: str) -> str:
    return _sha256_bytes(text.encode("utf-8"))


def _cost_detail(
    usage: dict[str, Any] | None,
    *,
    input_price: float,
    cached_input_price: float | None,
    output_price: float,
) -> dict[str, Any]:
    """按 OpenAI 官方公式折算;缓存明细缺失时返回未扣折扣的估算上界。"""
    return compute_official_cost(
        usage,
        input_price=input_price,
        cached_input_price=cached_input_price,
        output_price=output_price,
    )


def _cost(
    usage: dict[str, Any] | None,
    *,
    input_price: float,
    output_price: float,
    cached_input_price: float | None = None,
) -> float | None:
    return _cost_detail(
        usage,
        input_price=input_price,
        cached_input_price=cached_input_price,
        output_price=output_price,
    )["cost_usd"]


def _check_materials() -> dict[str, str]:
    current = current_material_fingerprint(DEFAULT_SNAPSHOT)
    for budget in ("8192", "24000"):
        path = REPO / f"eval/src/benchmark/results/pace_research/offline_compare/source_cap_selection-{SCAN_TAG}-B{budget}.json"
        scan = json.loads(path.read_text(encoding="utf-8"))
        if scan["fingerprint_sha256"] != current:
            raise SystemExit(f"材料指纹漂移,拒绝运行: {path}(scan={scan['fingerprint_sha256']}, current={current})")
    return current


def resolve_runtime_config() -> SimpleNamespace:
    """一次性解析实际模型与路由;规格、预估、真实调用共用该结果。"""
    env = load_environment()
    probe = JudgeConfig(model=judge_model_from_env())
    judge_model = probe.resolve_model()  # 未配置时落到默认模型,与真实调用一致
    return SimpleNamespace(
        env=env,
        gen_model=env.completion_model,
        judge_model=judge_model,
        gen_api_base=env.api_base or "",
        judge_api_base=probe.resolve_api_base() or "",
        route={
            "provider": env.provider,
            "api_base": env.api_base or "",
            "judge_api_base": probe.resolve_api_base() or "",
        },
    )


def build_spec(args: Any, cfg: SimpleNamespace) -> dict[str, Any]:
    """批次规格(用于验收绑定;任何影响计量的参数都纳入)。"""
    gen_cached_price = resolve_cached_input_price(
        cfg.gen_model,
        args.gen_input_price_per_mtok,
        getattr(args, "gen_cached_input_price_per_mtok", None),
    )
    judge_cached_price = resolve_cached_input_price(
        cfg.judge_model,
        args.judge_input_price_per_mtok,
        getattr(args, "judge_cached_input_price_per_mtok", None),
    )
    return {
        "n_questions": args.n_questions,
        "question_selection_rule": "with_query_vector 按 question_id 升序取前 N",
        "token_budget": args.token_budget,
        "max_per_source": args.max_per_source,
        "k": args.k,
        "mmr_lambda": args.mmr_lambda,
        "repeats": args.repeats,
        "batch_max_requests": args.batch_max_requests,
        "cost_cap_usd": args.cost_cap_usd,
        "gen_input_price_per_mtok": args.gen_input_price_per_mtok,
        "gen_cached_input_price_per_mtok": gen_cached_price,
        "gen_output_price_per_mtok": args.gen_output_price_per_mtok,
        "judge_input_price_per_mtok": args.judge_input_price_per_mtok,
        "judge_cached_input_price_per_mtok": judge_cached_price,
        "judge_output_price_per_mtok": args.judge_output_price_per_mtok,
        "price_matches_official": {
            "generate": price_matches_official(
                cfg.gen_model,
                input_price=args.gen_input_price_per_mtok,
                cached_input_price=gen_cached_price,
                output_price=args.gen_output_price_per_mtok,
            ),
            "judge": price_matches_official(
                cfg.judge_model,
                input_price=args.judge_input_price_per_mtok,
                cached_input_price=judge_cached_price,
                output_price=args.judge_output_price_per_mtok,
            ),
        },
        "price_source": price_source_payload(),
        "max_output_tokens": args.max_output_tokens,
        "judge_output_tokens": args.judge_output_tokens,
        "message_overhead_tokens": args.message_overhead_tokens,
        "gen_max_attempts": args.gen_max_attempts,
        "gen_model": cfg.gen_model,
        "judge_model": cfg.judge_model,
        "endpoints": {
            "generate": dict(RESPONSES),
            "judge": dict(RESPONSES),
        },
        "route": cfg.route,
    }


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run-dir", type=Path, required=True, help="新运行目录(必须不存在)")
    parser.add_argument("--token-budget", type=int, default=8192)
    parser.add_argument("--max-per-source", type=int, default=2)
    parser.add_argument("--k", type=int, default=16)
    parser.add_argument("--mmr-lambda", type=float, default=0.7)
    parser.add_argument("--n-questions", type=int, default=3)
    parser.add_argument("--repeats", type=int, default=1)
    parser.add_argument("--batch-id", default="smoke-20261019-b8192-c2")
    parser.add_argument("--ledger-dir", type=Path, default=DEFAULT_LEDGER_DIR)
    parser.add_argument("--batch-max-requests", type=int, default=36)
    parser.add_argument("--cost-cap-usd", type=float, required=True)
    parser.add_argument("--gen-input-price-per-mtok", type=float, required=True)
    parser.add_argument(
        "--gen-cached-input-price-per-mtok",
        type=float,
        default=None,
        help="缓存输入价;缺省取 OpenAI 官方 Standard 价,未知模型则为空",
    )
    parser.add_argument("--gen-output-price-per-mtok", type=float, required=True)
    parser.add_argument("--judge-input-price-per-mtok", type=float, required=True)
    parser.add_argument(
        "--judge-cached-input-price-per-mtok",
        type=float,
        default=None,
        help="Judge 缓存输入价;缺省取 OpenAI 官方 Standard 价,未知模型则为空",
    )
    parser.add_argument("--judge-output-price-per-mtok", type=float, required=True)
    parser.add_argument("--max-output-tokens", type=int, default=512)
    parser.add_argument("--judge-output-tokens", type=int, default=256)
    parser.add_argument("--message-overhead-tokens", type=int, default=DEFAULT_MESSAGE_OVERHEAD_TOKENS)
    parser.add_argument(
        "--expect-acceptance",
        type=Path,
        required=True,
        help="本地验收记录 JSON;批次/规格/代码指纹任一不一致即拒绝发送",
    )
    parser.add_argument("--gen-max-attempts", type=int, default=1, help="每单元显式生成尝试次数(每次扣占额度)")
    return parser


def _require_endpoints(spec: dict[str, Any]) -> None:
    """发送前硬校验:两端都必须是 Responses,且 method/path 完整。"""
    for role, label in (("generate", "生成"), ("judge", "Judge")):
        endpoint = (spec.get("endpoints") or {}).get(role)
        try:
            require_endpoint(endpoint, RESPONSES, label)
        except EndpointMismatch as exc:
            raise SystemExit(f"接口规格拒绝发送: {exc}") from exc


def _require_official_prices(spec: dict[str, Any]) -> None:
    """强制官方 Standard 费率:错价或未登记模型在创建账本/发送前拒绝。"""
    matches = spec.get("price_matches_official") or {}
    for role, label in (("generate", "生成"), ("judge", "Judge")):
        match = matches.get(role)
        if match is not True:
            raise SystemExit(
                f"官方费率拒绝发送: {label} 不是 OpenAI 官方 Standard 价或模型未登记 "
                f"(price_matches_official={match!r})"
            )


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.run_dir.exists():
        raise SystemExit(f"--run-dir 必须是不存在的新目录: {args.run_dir}")
    if args.gen_max_attempts < 1:
        raise SystemExit("--gen-max-attempts 必须 ≥ 1")

    cfg = resolve_runtime_config()
    if not cfg.judge_api_base:
        # 路由未配置:直接拒绝。不得在发送时回退读取环境变量(否则验收绑定的路由会漂移)。
        raise SystemExit("Judge 路由未配置:拒绝运行(请在验收前显式配置 JUDGE_API_BASE 或 OPENAI_API_BASE)")
    spec = build_spec(args, cfg)
    _require_endpoints(spec)
    try:
        acceptance = verify_acceptance(args.expect_acceptance, batch_id=args.batch_id, spec=spec)
    except AcceptanceError as exc:
        raise SystemExit(f"验收绑定拒绝发送: {exc}") from exc
    # 即使验收记录绑定了同样的错价,也必须在创建账本前拒绝。
    _require_official_prices(spec)

    ledger = BudgetLedger(
        args.ledger_dir / f"{args.batch_id}.jsonl",
        batch_id=args.batch_id,
        max_requests=args.batch_max_requests,
        cost_cap_usd=args.cost_cap_usd,
    )
    state = ledger.state()
    if state.n_reserved >= args.batch_max_requests:
        raise SystemExit(f"批次额度已在账本中用尽: {state}")
    if state.n_reserved + args.n_questions * 3 * args.repeats * 2 > args.batch_max_requests:
        raise SystemExit(f"剩余额度不足本次最小需求: used={state.n_reserved}, cap={args.batch_max_requests}")

    materials_fp = _check_materials()
    questions_all = load_questions(DEFAULT_DATASET)
    retrieval = [
        json.loads(line)
        for line in (DEFAULT_SNAPSHOT / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    smoke_ids = sorted(row["question_id"] for row in retrieval if row["vector"]["ranking"])[: args.n_questions]
    args.run_dir.mkdir(parents=True, exist_ok=True)
    (args.run_dir / "question_ids.json").write_text(
        json.dumps(
            {
                "selection_rule": "with_query_vector 的题按 question_id 升序取前 N",
                "n": len(smoke_ids),
                "question_ids": smoke_ids,
            },
            ensure_ascii=False,
            indent=2,
        )
        + "\n",
        encoding="utf-8",
    )

    pool_inputs = load_pool_inputs()
    questions_by_id = {q.question_id: q for q in questions_all}
    questions_in = [questions_by_id[qid] for qid in smoke_ids]
    fused_by_q, verdict_by_q = {}, {}
    for row in retrieval:
        qid = row["question_id"]
        if qid not in set(smoke_ids):
            continue
        fused, sources = fuse_row(row)
        fused_by_q[qid] = eligible_pool(fused, pool_inputs.vectors, sources)
        cond = parse_query_conditions(questions_by_id[qid].question)

        def verdict_of(r: dict[str, Any], _cond=cond) -> Any:
            return classify_text(pool_inputs.anchor_text.get(r["anchor_id"], ""), _cond)

        verdict_by_q[qid] = verdict_of

    # 调用前逐单元渲染:输入 token 与费用估算(输出按显式上限)。
    prompt_tokens_by_run: dict[str, int] = {}
    estimates: list[dict[str, Any]] = []
    for qid in smoke_ids:
        built = {
            arm: build_arm_contexts(
                fused_by_q[qid],
                arm=arm,
                k=args.k,
                max_per_source=args.max_per_source,
                token_budget=args.token_budget,
                anchor_text=pool_inputs.anchor_text,
                verdict_of=verdict_by_q[qid],
                vectors=pool_inputs.vectors if arm == "S_mmr" else None,
            )
            for arm in ARMS_THREE
        }
        question = questions_by_id[qid]
        for arm in ARMS_THREE:
            report = render_arm_report(question, built[arm]["contexts"], token_budget=args.token_budget)
            validate_render_report(report, label=f"估算 {qid} {arm}", token_budget=args.token_budget)
            for repeat in range(args.repeats):
                prompt_tokens_by_run[f"{qid}|{arm}|{repeat}"] = report["full_prompt_tokens"]
            estimates.append(
                {
                    "question_id": qid,
                    "arm": arm,
                    "n_context": report["n_context"],
                    "full_prompt_tokens": report["full_prompt_tokens"],
                    "context_anchor_ids": [c["anchor_id"] for c in built[arm]["contexts"]],
                }
            )
    n_gen = len(smoke_ids) * 3 * args.repeats
    judge_input_tokens_by_run: dict[str, int] = {}
    for qid in smoke_ids:
        for arm in ARMS_THREE:
            system, user = build_judge_messages(
                question=questions_by_id[qid].question,
                answer="",
                context="\n\n".join(
                    pool_inputs.anchor_text.get(a, "") for a in next(
                        e["context_anchor_ids"] for e in estimates if e["question_id"] == qid and e["arm"] == arm
                    )
                ),
                gold_answer=questions_by_id[qid].gold_answer,
                must_have_statements=questions_by_id[qid].must_have_statements,
                config=JudgeConfig(
                    model=cfg.judge_model,
                    api_base=cfg.judge_api_base,
                    max_output_tokens=args.judge_output_tokens,
                ),
            )
            # 实际答案长度未知:预留时按"上下文 + 空答案"的下界再补输出上限,答案部分在发送前无法上界,
            # 因此以证据上下文 token + 输出上限作为可保证的预留下界,并在账本中记为 est(未知结算前占用)。
            for repeat in range(args.repeats):
                judge_input_tokens_by_run[f"{qid}|{arm}|{repeat}"] = reserve_input_tokens(system, user, args.message_overhead_tokens)
    est = {
        "n_generation_units": n_gen,
        "n_judge_units": n_gen,
        "gen_input_tokens": sum(prompt_tokens_by_run.values()),
        "gen_output_cap_tokens": n_gen * args.max_output_tokens,
        "judge_input_tokens_estimated": sum(judge_input_tokens_by_run.values()),
        "judge_output_cap_tokens": n_gen * args.judge_output_tokens,
        "message_overhead_tokens": args.message_overhead_tokens,
        "gen_model": cfg.gen_model,
        "judge_model": cfg.judge_model,
        "answer_length_unknown": "答案长度在发送前未知;Judge 预留在发送时按实际答案消息计算,预估表为运行前下界",
        "reservation_basis": "文本 token + 消息框架余量 + 输出上限;非精确计费 token,结算以 usage 为准",
        "note": "仅记录 token 预估。",
        "per_unit": estimates,
    }
    (args.run_dir / "token_estimate.json").write_text(json.dumps(est, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")

    client = build_client(base_url=cfg.gen_api_base or None, api_key=cfg.env.api_key)
    # 路由已在预检阶段确认为非空:这里不做 ``or None`` 回退,避免任何环境回读路径。
    judge_config = JudgeConfig(
        model=cfg.judge_model,
        api_base=cfg.judge_api_base,
        max_output_tokens=args.judge_output_tokens,
        endpoint=spec["endpoints"]["judge"],
    )
    hard_stop = False
    stop_reason: str | None = None
    scoring_options = load_scoring_options()
    gen_meta_by_run: dict[str, dict[str, Any]] = {}
    gen_failure_by_run: dict[str, dict[str, Any]] = {}
    judge_failure_by_run: dict[str, dict[str, Any]] = {}

    async def generate(question: Any, contexts: list[dict[str, Any]], run_id: str) -> str:
        nonlocal hard_stop, stop_reason
        model = cfg.gen_model
        gen_system, gen_user = build_generation_messages(question, contexts)
        reserved_input_tokens = reserve_input_tokens(gen_system, gen_user, args.message_overhead_tokens)
        est_cost = (
            reserved_input_tokens * args.gen_input_price_per_mtok
            + args.max_output_tokens * args.gen_output_price_per_mtok
        ) / 1e6
        def llm_func(system_prompt: str, user_prompt: str) -> Any:
            async def _call() -> str:
                nonlocal hard_stop, stop_reason
                try:
                    seq = ledger.reserve(
                        kind="generate",
                        est_cost_usd=est_cost,
                        meta={
                            "run_id": run_id,
                            "model": model,
                            "request_model": model,
                            "endpoint": dict(spec["endpoints"]["generate"]),
                            "max_output_tokens": args.max_output_tokens,
                            "reserved_input_tokens": reserved_input_tokens,
                        },
                    )
                except BudgetExceeded as exc:
                    nonlocal hard_stop
                    hard_stop = True
                    raise _BudgetBlocked(f"预算阻断(生成): {exc}") from exc
                try:
                    res = await complete_once(
                        client,
                        model=model,
                        system_prompt=system_prompt,
                        user_prompt=user_prompt,
                        max_output_tokens=args.max_output_tokens,
                        endpoint=spec["endpoints"]["generate"],
                    )
                except _BudgetBlocked:
                    raise
                except Exception as exc:  # noqa: BLE001 - 记录后抛出,由运行时计失败
                    state = classify_send_state(exc)
                    hard_stop = True
                    stop_reason = f"request_failed:{state}"
                    ledger.error(
                        seq,
                        kind="generate",
                        detail=f"{type(exc).__name__}: {exc}",
                        sent={"sent": True, "not_sent": False, "unknown": None}[state],
                        error_kind=state,
                        endpoint=dict(spec["endpoints"]["generate"]),
                        request_model=model,
                        cost_label="费用未知",
                        cost_basis="unknown",
                    )
                    gen_failure_by_run[run_id] = {"error_kind": state, "sent": state}
                    raise
                cost_info = _cost_detail(
                    res["usage"],
                    input_price=args.gen_input_price_per_mtok,
                    cached_input_price=spec["gen_cached_input_price_per_mtok"],
                    output_price=args.gen_output_price_per_mtok,
                )
                actual = cost_info["cost_usd"]
                request_model = res.get("request_model") or model
                response_model = res.get("response_model")
                response_endpoint = res.get("endpoint")
                if not endpoints_match(response_endpoint, spec["endpoints"]["generate"]):
                    hard_stop = True
                    stop_reason = "interface_mismatch:generate"
                    ledger.error(
                        seq,
                        kind="generate",
                        detail=f"endpoint 不符: actual={response_endpoint!r}",
                        sent=True,
                        error_kind="interface_mismatch",
                        usage=res["usage"],
                        request_id=res["request_id"],
                        actual_cost_usd=actual,
                        endpoint=response_endpoint,
                        request_model=request_model,
                        response_model=response_model,
                        cost_label=cost_info["label"],
                        cost_basis=cost_info["cost_basis"],
                        cached_input_tokens=cost_info["cached_input_tokens"],
                        cache_detail_present=cost_info["cache_detail_present"],
                        upper_bound=cost_info["upper_bound"],
                    )
                    raise _MeterStop(f"接口不符(生成): actual={response_endpoint!r}")
                ledger.response(
                    seq,
                    actual_cost_usd=actual,
                    usage=res["usage"],
                    model=response_model or res["model"],
                    request_model=request_model,
                    response_model=response_model,
                    endpoint=response_endpoint,
                    request_id=res["request_id"],
                    cost_label=cost_info["label"],
                    cost_basis=cost_info["cost_basis"],
                    cached_input_tokens=cost_info["cached_input_tokens"],
                    cache_detail_present=cost_info["cache_detail_present"],
                    upper_bound=cost_info["upper_bound"],
                )
                reason = _response_meter_problem(
                    res["usage"], actual, reserved_input_tokens, est_cost, res["text"]
                )
                if reason is not None:
                    hard_stop, stop_reason = True, reason
                    raise _MeterStop(f"计量停机(生成): {reason}")
                gen_meta_by_run[run_id] = {
                    "model": response_model or res["model"],
                    "request_model": request_model,
                    "response_model": response_model,
                    "endpoint": response_endpoint,
                    "usage": res["usage"],
                    "finish_reason": res["finish_reason"],
                    "request_id": res["request_id"],
                }
                return res["text"]

            return _call()

        last_exc: Exception | None = None
        for _attempt in range(args.gen_max_attempts):
            try:
                return await a_generate(question, contexts, llm_func=llm_func)
            except _BudgetBlocked:
                raise
            except Exception as exc:  # noqa: BLE001
                last_exc = exc
        assert last_exc is not None
        raise last_exc

    def score(question: Any, answer: str, contexts: list[dict[str, Any]], run_id: str) -> Any:
        nonlocal hard_stop, stop_reason
        judge_system, judge_user = build_judge_messages(
            question=question.question,
            answer=answer,
            context="\n\n".join(str(c.get("text", "")) for c in contexts),
            gold_answer=question.gold_answer,
            must_have_statements=question.must_have_statements,
            config=judge_config,
        )
        reserved_judge_tokens = reserve_input_tokens(judge_system, judge_user, args.message_overhead_tokens)
        est_cost = (
            reserved_judge_tokens * args.judge_input_price_per_mtok
            + args.judge_output_tokens * args.judge_output_price_per_mtok
        ) / 1e6
        try:
            seq = ledger.reserve(
                kind="judge",
                est_cost_usd=est_cost,
                meta={
                    "model": judge_config.model,
                    "request_model": judge_config.model,
                    "endpoint": dict(spec["endpoints"]["judge"]),
                    "reserved_input_tokens": reserved_judge_tokens,
                    "max_output_tokens": args.judge_output_tokens,
                },
            )
        except BudgetExceeded as exc:
            hard_stop = True
            raise _BudgetBlocked(f"预算阻断(Judge): {exc}") from exc
        try:
            result = score_arm(
                question,
                answer,
                contexts,
                judge_mode="required",
                judge_config=judge_config,
                judge_model=judge_config.model,
                k=args.k,
                source_match_mode=scoring_options["source_match_mode"],
                source_equivalence=scoring_options["source_equivalence"],
            )
        except _BudgetBlocked:
            raise
        except JudgeFailure as exc:
            metrics = exc.metrics
            usage = dict(metrics.usage or {})
            error_kind = metrics.error_kind or "unknown"
            hard_stop = True
            stop_reason = f"request_failed:{error_kind}"
            cost_info = _cost_detail(
                usage,
                input_price=args.judge_input_price_per_mtok,
                cached_input_price=spec["judge_cached_input_price_per_mtok"],
                output_price=args.judge_output_price_per_mtok,
            )
            actual = cost_info["cost_usd"]
            judge_endpoint = getattr(metrics, "endpoint", None) or dict(spec["endpoints"]["judge"])
            judge_request_model = (
                getattr(metrics, "request_model", "") or metrics.model or judge_config.model
            )
            judge_response_model = getattr(metrics, "response_model", "") or None
            ledger.error(
                seq,
                kind="judge",
                detail=str(exc),
                sent={"sent": True, "not_sent": False, "unknown": None}[error_kind],
                usage=usage,
                request_id=usage.get("request_id"),
                error_kind=error_kind,
                actual_cost_usd=actual,
                endpoint=judge_endpoint,
                request_model=judge_request_model,
                response_model=judge_response_model,
                cost_label=cost_info["label"],
                cost_basis=cost_info["cost_basis"],
                cached_input_tokens=cost_info["cached_input_tokens"],
                cache_detail_present=cost_info["cache_detail_present"],
                upper_bound=cost_info["upper_bound"],
            )
            judge_failure_by_run[run_id] = {
                "error_kind": error_kind,
                "usage": usage,
                "request_id": usage.get("request_id"),
                "model": metrics.model,
                "request_model": judge_request_model,
                "response_model": judge_response_model,
                "endpoint": judge_endpoint,
            }
            raise
        except Exception as exc:  # noqa: BLE001
            state = classify_send_state(exc)
            hard_stop = True
            stop_reason = f"request_failed:{state}"
            ledger.error(
                seq,
                kind="judge",
                detail=f"{type(exc).__name__}: {exc}",
                sent={"sent": True, "not_sent": False, "unknown": None}[state],
                error_kind=state,
                endpoint=dict(spec["endpoints"]["judge"]),
                request_model=judge_config.model,
                cost_label="费用未知",
                cost_basis="unknown",
            )
            raise
        judge_metrics = getattr(result, "judge", None)
        usage = (judge_metrics.usage if judge_metrics else {}) or {}
        usage = dict(usage)  # 保留 request_id / cost 字段,不重建
        cost_info = _cost_detail(
            usage,
            input_price=args.judge_input_price_per_mtok,
            cached_input_price=spec["judge_cached_input_price_per_mtok"],
            output_price=args.judge_output_price_per_mtok,
        )
        actual = cost_info["cost_usd"]
        judge_endpoint = (
            (getattr(judge_metrics, "endpoint", None) if judge_metrics else None)
            or dict(spec["endpoints"]["judge"])
        )
        judge_request_model = (
            (getattr(judge_metrics, "request_model", "") if judge_metrics else "")
            or (judge_metrics.model if judge_metrics else "")
            or judge_config.model
        )
        judge_response_model = (
            getattr(judge_metrics, "response_model", "") if judge_metrics else ""
        ) or None
        if not endpoints_match(judge_endpoint, spec["endpoints"]["judge"]):
            hard_stop = True
            stop_reason = "interface_mismatch:judge"
            ledger.error(
                seq,
                kind="judge",
                detail=f"endpoint 不符: actual={judge_endpoint!r}",
                sent=True,
                error_kind="interface_mismatch",
                usage=usage,
                request_id=usage.get("request_id"),
                actual_cost_usd=actual,
                endpoint=judge_endpoint,
                request_model=judge_request_model,
                response_model=judge_response_model,
                cost_label=cost_info["label"],
                cost_basis=cost_info["cost_basis"],
                cached_input_tokens=cost_info["cached_input_tokens"],
                cache_detail_present=cost_info["cache_detail_present"],
                upper_bound=cost_info["upper_bound"],
            )
            raise _MeterStop(f"接口不符(Judge): actual={judge_endpoint!r}")
        ledger.response(
            seq,
            actual_cost_usd=actual,
            usage=usage,
            model=(judge_metrics.model if judge_metrics else None),
            request_model=judge_request_model,
            response_model=judge_response_model,
            endpoint=judge_endpoint,
            request_id=usage.get("request_id"),
            cost_label=cost_info["label"],
            cost_basis=cost_info["cost_basis"],
            cached_input_tokens=cost_info["cached_input_tokens"],
            cache_detail_present=cost_info["cache_detail_present"],
            upper_bound=cost_info["upper_bound"],
        )
        reason = _response_meter_problem(usage, actual, reserved_judge_tokens, est_cost, "ok")
        if reason is not None:
            hard_stop, stop_reason = True, reason
            raise _MeterStop(f"计量停机(Judge): {reason}")
        result._smoke_detail = {
            "retrieval": getattr(result.retrieval, "__dict__", {}),
            "generation": getattr(result.generation, "__dict__", {}),
            "safety": getattr(result.safety, "__dict__", {}),
            "scoring_method": result.scoring_method,
            "judge_usage": usage,
            "judge_request_model": judge_request_model,
            "judge_response_model": judge_response_model,
            "judge_endpoint": judge_endpoint,
        }
        return result

    report = asyncio.run(
        run_three_arm(
            questions=questions_in,
            fused_rows_by_q=fused_by_q,
            verdict_of_by_q=verdict_by_q,
            anchor_text=pool_inputs.anchor_text,
            vectors=pool_inputs.vectors,
            token_budget=args.token_budget,
            k=args.k,
            max_per_source=args.max_per_source,
            repeats=args.repeats,
            generate=generate,
            score=score,
            should_stop=lambda: hard_stop,
        )
    )

    # 逐单元补:生成 usage、哈希、失败说明。
    for q_entry in report["per_question"]:
        qid = q_entry["question_id"]
        for arm, runs in q_entry["runs"].items():
            for run_key, unit in runs.items():
                repeat = int(run_key.split("_")[1])
                run_id = f"{qid}|{arm}|{repeat}"
                if "answer" in unit:
                    unit["answer_sha256"] = _sha256_text(unit["answer"])
                error = unit.get("error") or ""
                if "预算阻断" in error:
                    unit["status"] = "budget_blocked"
                elif "计量停机" in error:
                    unit["status"] = "meter_stopped"
                if unit["status"] == "generation_failed":
                    fail = gen_failure_by_run.get(run_id)
                    if fail:
                        unit["generation_error_kind"] = fail["error_kind"]
                        unit["generation_send_state"] = fail["sent"]
                if unit["status"] == "ok":
                    unit["generation"] = gen_meta_by_run.get(run_id, {"usage": None, "model": None})
                elif unit["status"] in ("judge_failed", "budget_blocked"):
                    unit["generation"] = gen_meta_by_run.get(run_id, {"usage": None, "model": None})
                    meta = judge_failure_by_run.get(run_id)
                    if meta:
                        unit["judge_error_kind"] = meta["error_kind"]
                        unit["judge_send_state"] = meta["error_kind"]
                        unit["judge_usage"] = meta["usage"]
                        unit["judge_request_id"] = meta["request_id"]
                        unit["judge_model"] = meta["model"]
                        unit["judge_request_model"] = meta.get("request_model")
                        unit["judge_response_model"] = meta.get("response_model")
                        unit["judge_endpoint"] = meta.get("endpoint")
                    elif unit["status"] == "judge_failed":
                        unit["judge_usage_note"] = "失败单元 usage 未知(不按 0 计)"

    # 汇总与逐单元状态保持一致(预算阻断/未开始须出现在汇总中)。
    for arm in ARMS_THREE:
        counts: dict[str, int] = {}
        for q_entry in report["per_question"]:
            for unit in q_entry["runs"].get(arm, {}).values():
                counts[unit["status"]] = counts.get(unit["status"], 0) + 1
        report["summary"][arm]["n_units_by_status"] = counts
        report["summary"][arm]["generation_failed"] = counts.get("generation_failed", 0)
        report["summary"][arm]["judge_failed"] = counts.get("judge_failed", 0)

    code_fp = {rel: _sha256_bytes((REPO / rel).read_bytes()) for rel in CODE_FILES}
    final_state = ledger.state()
    public_spec = {
        key: value
        for key, value in spec.items()
        if not key.endswith("_price_per_mtok")
        and key not in {"cost_cap_usd", "price_matches_official", "price_source"}
    }
    out = {
        "artifact": "three_arm_smoke",
        "scan_tag": SCAN_TAG,
        "batch_id": args.batch_id,
        "acceptance": {
            "path": str(args.expect_acceptance),
            "local_acceptance": acceptance.get("local_acceptance"),
        },
        "spec": public_spec,
        "internal_spec_sha256": hashlib.sha256(
            json.dumps(spec, ensure_ascii=False, sort_keys=True).encode("utf-8")
        ).hexdigest(),
        "protocol": report["protocol"],
        "summary": report["summary"],
        "materials_fingerprint_sha256": materials_fp,
        "code_sha256": code_fp,
        "ledger": {
            "path": str(ledger.path),
            "state": {
                "n_reserved": final_state.n_reserved,
                "n_responses": final_state.n_responses,
                "n_errors": final_state.n_errors,
                "prompt_tokens": final_state.prompt_tokens,
                "cached_input_tokens": final_state.cached_input_tokens,
                "completion_tokens": final_state.completion_tokens,
                "reasoning_tokens": final_state.reasoning_tokens,
                "total_tokens": final_state.total_tokens,
                "n_usage_known": final_state.n_usage_known,
                "n_usage_unknown": final_state.n_usage_unknown,
                "token_totals_complete": final_state.token_totals_complete,
            },
            "batch_max_requests": args.batch_max_requests,
            "message_overhead_tokens": args.message_overhead_tokens,
            "gen_model": cfg.gen_model,
            "judge_model": cfg.judge_model,
            "answer_length_unknown": "答案长度在发送前未知;Judge 预留在发送时按实际答案消息计算,预估表为运行前下界",
            "reservation_basis": "文本 token + 消息框架余量 + 输出上限;非精确计费 token,结算以 usage 为准",
        },
        "token_summary": {
            "prompt_tokens": final_state.prompt_tokens,
            "cached_input_tokens": final_state.cached_input_tokens,
            "completion_tokens": final_state.completion_tokens,
            "reasoning_tokens": final_state.reasoning_tokens,
            "total_tokens": final_state.total_tokens,
            "n_usage_known": final_state.n_usage_known,
            "n_usage_unknown": final_state.n_usage_unknown,
            "complete": final_state.token_totals_complete,
            "note": "仅记录 usage tokens 与响应标识。",
        },
        "hard_stop": hard_stop,
        "stop_reason": stop_reason,
        "token_estimate_ref": "token_estimate.json",
        "per_question": report["per_question"],
        "usage_note": "usage 缺失记为 null(未知);本报告只记录 token usage 与响应标识。",
    }
    (args.run_dir / "smoke_report.json").write_text(json.dumps(out, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"wrote {args.run_dir}/smoke_report.json | reserved={final_state.n_reserved}/{args.batch_max_requests}")
    print(json.dumps(out["summary"], ensure_ascii=False))
    if hard_stop:
        print("预算阻断:已完成单元已保存,后续单元未发送", file=sys.stderr)
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

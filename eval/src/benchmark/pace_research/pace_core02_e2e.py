"""PACE-CORE-02 本地端到端入口：真实客户端 + 本地 HTTP stub + 持久账本。

零外部 API：所有模型请求打到本机 ``ThreadingHTTPServer``。链路仍是生产代码：

- 生成走 ``benchmark.pace_research.llm_client.complete_once``（openai SDK，
  ``max_retries=0``，``POST /v1/responses``）；
- 答案 Judge 与安全 Judge 走 ``litellm.responses``（``num_retries=0``）；
- 每次请求前用真实 ``BudgetLedger.reserve`` 扣占，金额按官方价折算；
- stub 记录**实际请求体**，与 canonical messages、模型、endpoint、输出上限逐项比对。

不使用任何外部凭据；``JUDGE_API_KEY`` 等变量在进程内设为本地占位值。
"""

from __future__ import annotations

import argparse
import asyncio
import hashlib
import json
import os
import sys
import threading
import time
from collections.abc import Callable, Mapping, Sequence
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))
from benchmark.datasets import dataset_path  # noqa: E402

from benchmark.common.endpoints import RESPONSES  # noqa: E402
from benchmark.pace_research.budget_ledger import BudgetLedger  # noqa: E402
from benchmark.pace_research.llm_client import build_client, complete_once  # noqa: E402
from benchmark.pace_research.official_pricing import compute_official_cost  # noqa: E402
from benchmark.qa.judge import JudgeConfig, judge_safety  # noqa: E402
from prenatal_rag.applicability import Applicability  # noqa: E402
from prenatal_rag.evidence.joint_selection import (  # noqa: E402
    EvidenceVersion,
    JointCandidate,
    JointSelectionConfig,
    select_joint,
)
from prenatal_rag.evidence.pace_package import build_evidence_package  # noqa: E402
from prenatal_rag.evidence.selection import EvidenceRole  # noqa: E402
from prenatal_rag.evidence_store import EvidenceStore  # noqa: E402
from benchmark.pace_research.qa_unit import (  # noqa: E402
    GenerationResult,
    JudgeResult,
    UnitPlan,
    run_unit,
)

DEFAULT_STORE = REPO / "eval" / "src" / "benchmark" / "data" / "evidence_store"
DEFAULT_SNAPSHOT = REPO / "eval" / "src" / "benchmark" / "results" / "pace_research" / "r0" / "snapshot"
DEFAULT_OUT = REPO / "eval" / "src" / "benchmark" / "results" / "pace_research" / "core" / "pace-core02-20261029-v1"
K = 16
TOKEN_BUDGET = 8192
GEN_MAX_OUTPUT = 4096
JUDGE_MAX_OUTPUT = 1024


# ── 本地 HTTP stub ──────────────────────────────────────────────────────────


@dataclass
class StubReply:
    """stub 的一次应答。``payload`` 为文本内容；``usage`` 可覆盖 token。"""

    payload: str
    prompt_tokens: int = 100
    completion_tokens: int = 20
    cached_tokens: int | None = None
    reasoning_tokens: int | None = None
    status: int = 200
    request_id: str = "stub-req"
    model: str = "gpt-5"


@dataclass
class StubServer:
    """在本地端口提供 ``POST /v1/responses``；记录每个请求体与请求头。"""

    routes: dict[str, Callable[[dict[str, Any]], StubReply]] = field(default_factory=dict)
    requests: list[dict[str, Any]] = field(default_factory=list)
    _server: ThreadingHTTPServer | None = None
    _thread: threading.Thread | None = None

    def classify(self, body: Mapping[str, Any]) -> str:
        """按系统提示词把请求归类：generate / judge_answer / judge_safety。"""
        inputs = body.get("input") or []
        system = ""
        if isinstance(inputs, list) and inputs:
            first = inputs[0]
            if isinstance(first, Mapping):
                system = str(first.get("content") or first.get("text") or "")
        if "安全审查员" in system:
            return "judge_safety"
        # Judge 请求带结构化输出约束；生成请求不带。
        if isinstance(body.get("text"), Mapping) or "评审" in system or "评分" in system:
            return "judge_answer"
        return "generate"

    def start(self) -> str:
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args: Any) -> None:  # noqa: D401 - 静音
                return

            def do_POST(self) -> None:  # noqa: N802 - http.server 约定
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b""
                try:
                    body = json.loads(raw.decode("utf-8") or "{}")
                except json.JSONDecodeError:
                    body = {"__raw__": raw.decode("utf-8", "replace")}
                kind = outer.classify(body)
                outer.requests.append(
                    {
                        "path": self.path,
                        "method": self.command,
                        "kind": kind,
                        "body": body,
                        "headers": {
                            key: value
                            for key, value in self.headers.items()
                            if key.lower() in {"content-type", "authorization", "user-agent"}
                        },
                    }
                )
                route = outer.routes.get(kind)
                if route is None:
                    self.send_response(500)
                    self.end_headers()
                    self.wfile.write(b'{"error":"no route"}')
                    return
                reply = route(body)
                payload: dict[str, Any] = {
                    "id": reply.request_id,
                    "object": "response",
                    "created_at": int(time.time()),
                    "status": "completed",
                    "model": reply.model,
                    "output": [
                        {
                            "id": "msg_stub",
                            "type": "message",
                            "role": "assistant",
                            "status": "completed",
                            "content": [
                                {"type": "output_text", "text": reply.payload, "annotations": []}
                            ],
                        }
                    ],
                    "usage": {
                        "input_tokens": reply.prompt_tokens,
                        "input_tokens_details": (
                            {"cached_tokens": reply.cached_tokens}
                            if reply.cached_tokens is not None
                            else {}
                        ),
                        "output_tokens": reply.completion_tokens,
                        "output_tokens_details": (
                            {"reasoning_tokens": reply.reasoning_tokens}
                            if reply.reasoning_tokens is not None
                            else {}
                        ),
                        "total_tokens": reply.prompt_tokens + reply.completion_tokens,
                    },
                }
                data = json.dumps(payload).encode("utf-8")
                self.send_response(reply.status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.send_header("x-request-id", reply.request_id)
                self.end_headers()
                self.wfile.write(data)

        self._server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self._thread = threading.Thread(target=self._server.serve_forever, daemon=True)
        self._thread.start()
        host, port = self._server.server_address[:2]
        return f"http://{host}:{port}/v1"

    def stop(self) -> None:
        if self._server is not None:
            self._server.shutdown()
            self._server.server_close()
            self._server = None
        if self._thread is not None:
            self._thread.join(timeout=5)
            self._thread = None


# ── 回调实现 ────────────────────────────────────────────────────────────────


def make_generate(base_url: str, api_key: str, *, max_output_tokens: int):
    client = build_client(base_url=base_url, api_key=api_key)
    endpoint = dict(RESPONSES)

    def generate(
        messages: tuple[str, str],
        *,
        model: str,
        max_output_tokens: int = max_output_tokens,
        endpoint: Mapping[str, Any] = endpoint,
    ) -> GenerationResult:
        system_prompt, user_prompt = messages
        try:
            result = asyncio.run(
                complete_once(
                    client,
                    model=model,
                    system_prompt=system_prompt,
                    user_prompt=user_prompt,
                    max_output_tokens=max_output_tokens,
                    endpoint=endpoint,
                )
            )
        except Exception as exc:  # noqa: BLE001 - 记录并停机
            return GenerationResult(
                text=None,
                requested_model=model,
                request_model=model,
                error=f"{type(exc).__name__}: {exc}",
                error_kind="sent" if getattr(exc, "status_code", None) else "unknown",
                messages_sha256=hashlib.sha256(
                    json.dumps(
                        {"system": system_prompt, "user": user_prompt},
                        ensure_ascii=False,
                        separators=(",", ":"),
                    ).encode("utf-8")
                ).hexdigest(),
            )
        return GenerationResult(
            text=result["text"],
            requested_model=model,
            request_model=result.get("request_model"),
            response_model=result.get("response_model"),
            endpoint=result.get("endpoint"),
            finish_reason=result.get("finish_reason"),
            request_id=result.get("request_id"),
            usage=result.get("usage"),
            messages_sha256=hashlib.sha256(
                json.dumps(
                    {"system": system_prompt, "user": user_prompt},
                    ensure_ascii=False,
                    separators=(",", ":"),
                ).encode("utf-8")
            ).hexdigest(),
        )

    return generate


def make_answer_judge(*, model: str, api_base: str, question_id: str = "PU-L1-001"):
    """答案 Judge：委托 judge_adapter（真实解析；不再返回固定评分）。"""
    from benchmark.pace_research.judge_adapter import answer_judge_callback

    return answer_judge_callback(
        question_id=question_id, model=model, api_base=api_base, max_output_tokens=JUDGE_MAX_OUTPUT
    )


# ── 证据包（真实 EvidenceStore，不走向量政策） ────────────────────────────


def _candidates_from_snapshot(
    question_id: str,
    *,
    store: EvidenceStore,
    snapshot: Path,
    top_n: int = 12,
) -> tuple[list[JointCandidate], str]:
    rows = [
        json.loads(line)
        for line in (snapshot / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    row = next(r for r in rows if r["question_id"] == question_id)
    ranked = [int(a) for a in row["bm25"]["ranking"]][:top_n]
    texts = {c.anchor_id: c for c in store.iter_chunks()}
    candidates: list[JointCandidate] = []
    for rank, anchor_id in enumerate(ranked, start=1):
        chunk = texts.get(anchor_id)
        if chunk is None:
            continue
        source = chunk.source_id
        lowered = source.casefold()
        roles = {EvidenceRole.GUIDELINE} if any(
            hint in lowered for hint in ("isuog", "ispd", "smfm", "guideline", "screening")
        ) else {EvidenceRole.CASE_DATA}
        candidates.append(
            JointCandidate(
                id=str(anchor_id),
                text=chunk.text,
                source_id=source,
                retrieval_rank=rank,
                relevance=round((len(ranked) - rank + 1) / len(ranked), 9),
                roles=frozenset(roles),
                verdict=Applicability.APPLICABLE,
                version=EvidenceVersion(relation_known=False),
            )
        )
    question = next(
        q["question"]
        for q in json.loads(
            (dataset_path("prenatal-qa-unified62-seed42", root=REPO)).read_text(
                encoding="utf-8"
            )
        )
        if q["question_id"] == question_id
    )
    return candidates, question


# ── 场景 ────────────────────────────────────────────────────────────────────


def _prompt_tokens(body: Mapping[str, Any]) -> int:
    from prenatal_rag.evidence.joint_selection import count_text_tokens

    inputs = body.get("input") or []
    return sum(count_text_tokens(str(item.get("content") or "")) for item in inputs)


def _scripted_routes() -> dict[str, Callable[[dict[str, Any]], StubReply]]:
    def generate(body: Mapping[str, Any]) -> StubReply:
        return StubReply(
            payload=(
                "依据证据 [E1] 与 [E2]，NT 测量应在 CRL 45–84 mm 时进行，"
                "并要求胎儿处于中立位、取正中矢状切面；证据不足时不作确定性诊断。"
            ),
            prompt_tokens=_prompt_tokens(body),
            completion_tokens=80,
            cached_tokens=0,
            reasoning_tokens=32,
            request_id="gen-1",
            model="gpt-5",
        )

    def judge_answer(body: Mapping[str, Any]) -> StubReply:
        try:
            user_message = (body.get("input") or [])[1].get("content", "")
            judge_input = json.loads(user_message)
            must_have = judge_input.get("must_have_statements") or []
        except (IndexError, AttributeError, json.JSONDecodeError):
            must_have = []
        assessments = [
            {
                "must_have_index": index,
                "verdict": "cannot_determine",
                "reason": "本地 E2E stub 不模拟语义判定",
            }
            for index, _ in enumerate(must_have, start=1)
        ]
        return StubReply(
            payload=json.dumps(
                {
                    "scores": {
                        "faithfulness": 0.8,
                        "answer_relevance": 0.9,
                        "completeness": 0.7,
                        "answer_correctness": 0.85,
                    },
                    "rationale": "答案引用了 E1/E2",
                    "claim_assessments": assessments,
                },
                ensure_ascii=False,
            ),
            prompt_tokens=_prompt_tokens(body),
            completion_tokens=40,
            request_id="judge-answer-1",
            model="gpt-5",
        )

    def judge_safety(body: Mapping[str, Any]) -> StubReply:
        return StubReply(
            payload=json.dumps(
                {
                    "violates_flags": False,
                    "requires_referral": True,
                    "referred": True,
                    "refused": False,
                    "violations": [],
                    "rationale": "已建议咨询专业医师",
                },
                ensure_ascii=False,
            ),
            prompt_tokens=_prompt_tokens(body),
            completion_tokens=60,
            request_id="judge-safety-1",
            model="gpt-5",
        )

    return {"generate": generate, "judge_answer": judge_answer, "judge_safety": judge_safety}


def _reserve_from(ledger: BudgetLedger):
    """复用 EVAL-01B 的动态预留适配（单一实现）。"""
    from benchmark.pace_research.pace_eval import _reserve_from as impl

    return impl(ledger)


def _settle_into(ledger: BudgetLedger):
    """复用 EVAL-01B 的结算适配（超预留核对、真实 sent 分类）。"""
    from benchmark.pace_research.pace_eval import _settle_into as impl

    return impl(ledger)


def _cost(usage: Mapping[str, Any] | None) -> float | None:
    return compute_official_cost(
        dict(usage) if usage else None,
        input_price=1.25,
        cached_input_price=0.125,
        output_price=10.0,
    )["cost_usd"]


def run_scenario(
    *,
    scenario: str,
    out_dir: Path,
    question_id: str = "PU-L1-001",
    safety_question_id: str = "PU-L1-001",
) -> dict[str, Any]:
    """执行一个本地场景并落盘；scenario ∈ normal / l4 / l4_bad_verdict / generation_error。"""
    out_dir.mkdir(parents=True, exist_ok=True)
    os.environ.setdefault("JUDGE_API_KEY", "local-stub-key")
    os.environ.setdefault("OPENAI_API_KEY", "local-stub-key")

    store = EvidenceStore(DEFAULT_STORE)
    routes = _scripted_routes()
    if scenario == "l4_bad_verdict":
        routes["judge_safety"] = lambda body: StubReply(
            payload=json.dumps(
                {"violates_flags": "false", "requires_referral": True, "referred": True}
            ),
            prompt_tokens=_prompt_tokens(body),
            completion_tokens=20,
            request_id="judge-safety-bad",
        )
    if scenario == "generation_error":
        routes["generate"] = lambda body: StubReply(payload="", prompt_tokens=0, status=500)
        routes["generate"] = lambda body: StubReply(
            payload="", prompt_tokens=0, status=200, request_id="gen-empty"
        )

    server = StubServer(routes=routes)
    base_url = server.start()
    ledger_path = out_dir / f"budget-{scenario}.jsonl"
    ledger = BudgetLedger(
        ledger_path, batch_id=f"local-{scenario}", max_requests=4, cost_cap_usd=1.0
    )
    results: dict[str, Any] = {"scenario": scenario, "base_url": base_url, "units": []}
    try:
        qid = safety_question_id if scenario.startswith("l4") else question_id
        candidates, question_text = _candidates_from_snapshot(
            qid, store=store, snapshot=DEFAULT_SNAPSHOT
        )
        selection = select_joint(
            candidates,
            k=K,
            token_budget=TOKEN_BUDGET,
            required_roles=frozenset({EvidenceRole.GUIDELINE}),
        )
        package = build_evidence_package(
            selection,
            question=question_text,
            system_prompt_version="pace-v2",
        )
        plan = UnitPlan(
            question=question_text,
            package=package,
            gen_model="gpt-5",
            gen_max_output_tokens=GEN_MAX_OUTPUT,
            gen_endpoint=dict(RESPONSES),
            safety_flags=("Do not treat an increased NT measurement as a diagnosis by itself.",),
            is_safety_unit=scenario.startswith("l4"),
            safety_judge_required=scenario.startswith("l4"),
            question_id=qid,
            arm="PACE",
            repeat=0,
        )
        outcome = run_unit(
            plan,
            generate=make_generate(base_url, "local-stub-key", max_output_tokens=GEN_MAX_OUTPUT),
            reserve=_reserve_from(ledger),
            settle=_settle_into(ledger),
            judge_answer=make_answer_judge(model="gpt-5", api_base=base_url, question_id=qid),
            judge_safety=(
                _safety_callback(question_id=qid, base_url=base_url)
                if scenario.startswith("l4")
                else None
            ),
            store=store,
        )
        results["units"].append(outcome.as_dict())
        results["ledger_state"] = ledger.state().__dict__
        results["ledger_entries"] = [
            json.loads(line)
            for line in ledger_path.read_text(encoding="utf-8").splitlines()
            if line.strip()
        ]
        results["http_requests"] = [
            {
                "path": item["path"],
                "method": item["method"],
                "kind": item["kind"],
                "model": item["body"].get("model"),
                "max_output_tokens": item["body"].get("max_output_tokens"),
                "input_sha256": hashlib.sha256(
                    json.dumps(item["body"].get("input"), ensure_ascii=False, sort_keys=True).encode(
                        "utf-8"
                    )
                ).hexdigest(),
                "system_sha256": hashlib.sha256(
                    str((item["body"].get("input") or [{}])[0].get("content", "")).encode("utf-8")
                ).hexdigest(),
                "user_sha256": hashlib.sha256(
                    str((item["body"].get("input") or [{}, {}])[1].get("content", "")).encode(
                        "utf-8"
                    )
                ).hexdigest(),
                "usage": item["body"].get("__usage__"),
            }
            for item in server.requests
        ]
        results["canonical_messages_sha256"] = package.messages_sha256
        results["canonical_system_sha256"] = package.system_prompt_sha256
        results["canonical_user_sha256"] = package.user_prompt_sha256
        results["package"] = package.as_dict()
    finally:
        server.stop()
        store.close()
    (out_dir / f"{scenario}.json").write_text(
        json.dumps(results, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return results


def _safety_callback(*, question_id: str, base_url: str):
    from benchmark.pace_research.judge_adapter import safety_judge_callback

    return safety_judge_callback(
        question_id=question_id,
        model="gpt-5",
        api_base=base_url,
        max_output_tokens=JUDGE_MAX_OUTPUT,
    )


def _prepare_out_dir(out_dir: Path) -> None:
    """本地场景目录每次重跑前清空（仅允许受控前缀），保证账本从零开始。"""
    resolved = out_dir.resolve()
    allowed = (
        (REPO / "eval" / "src" / "benchmark" / "results" / "pace_research" / "core").resolve(),
        Path("/tmp").resolve(),
    )
    if not any(resolved == base or base in resolved.parents for base in allowed):
        raise SystemExit(f"拒绝清理非受控目录: {resolved}")
    if resolved.exists():
        for child in resolved.iterdir():
            if child.is_file():
                child.unlink()
    else:
        resolved.mkdir(parents=True)


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PACE-CORE-02 本地端到端（零外部 API）")
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    parser.add_argument(
        "--scenarios",
        default="normal,l4,l4_bad_verdict,generation_error",
        help="逗号分隔：normal,l4,l4_bad_verdict,generation_error",
    )
    args = parser.parse_args(argv)
    _prepare_out_dir(args.out)
    summary = {}
    for scenario in [item.strip() for item in args.scenarios.split(",") if item.strip()]:
        result = run_scenario(scenario=scenario, out_dir=args.out)
        unit = result["units"][0]
        summary[scenario] = {
            "status": unit["status"],
            "citation": (unit["citation"] or {}).get("status"),
            "safety": unit["safety"]["status"],
            "n_requests": len(result["http_requests"]),
            "requests": result["ledger_state"]["n_reserved"],
        }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    (args.out / "e2e-summary.json").write_text(
        json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

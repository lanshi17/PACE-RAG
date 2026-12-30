"""H3 feedback paired retry experiment on hidden v9 format-fixable failures.

Takes eligible draft failure slots from the completed hidden v9 run (native
format-fixable reasons: missing citation, unacknowledged gap, facet not cited,
facet line not routed). For each slot, performs two independent single retries
with identical evidence/request/limits:
  - feedback: append the native failure reason prompt
  - control: original prompt only
Both retries re-run safety judge and native verification. This tests whether
targeted native feedback improves recovery over an unfed independent retry.
"""
from __future__ import annotations
import argparse, asyncio, collections, concurrent.futures, hashlib, json, os, random, re, sys, time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
RUN = EVAL_ROOT / "src/benchmark/results/pace_research/hidden_v9_eval/20261230-v9-hidden-v1"
GEN = RUN / "generation.jsonl"
GOLD = EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_v9_gold_frozen.json"
OUT = RUN / "h3_feedback.jsonl"
SUMMARY = RUN / "h3_feedback_summary.json"
for _p in (EVAL_ROOT / "src", EVAL_ROOT, REPO_ROOT, REPO_ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from benchmark.config import load_environment
from benchmark.pace_research import llm_client
from benchmark.pace_research.design_review.controls import FixedResponseKB
from benchmark.pace_research.design_review.paired import common_response
from benchmark.qa.judge import JudgeConfig, build_safety_messages, judge_model_from_env
from pace_rag_eval import hidden_v9_evaluation as h5
from prenatal_rag.application import Abstained, CheckedAnswer, ReviewRequired, Reason
from prenatal_rag.application.answer import extract_generated_answer
from prenatal_rag.application.decision import Failed
from prenatal_rag.application.prompt import generation_messages
from prenatal_rag.application.qa import _block
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import VerifyRequest

ELIGIBLE = {
    "claim_binding:missing_citation",
    "coverage:unacknowledged_gaps",
    "coverage:facet_not_cited",
    "coverage:facet_line_not_routed",
}
SAFETY_MAX_OUTPUT_TOKENS = 512


def _extract_json(raw: str) -> Any:
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw)
        raw = re.sub(r"\s*```$", "", raw)
    try:
        return json.loads(raw)
    except Exception:
        i, j = raw.find("{"), raw.rfind("}")
        if i >= 0 and j > i:
            return json.loads(raw[i:j+1])
        raise


def _generate_text(system: str, user: str, *, model: str, call_records: list[dict[str, Any]], qid: str, cond: str, max_tokens: int = 4096, retries: int = 4) -> tuple[str | None, str | None]:
    env = load_environment()
    last = None
    for attempt in range(retries):
        started = time.time()
        try:
            async def call():
                client = llm_client.build_client(base_url=env.api_base, api_key=env.api_key, timeout_seconds=180)
                try:
                    return await llm_client.complete_once(
                        client, model=model, system_prompt=system, user_prompt=user,
                        max_output_tokens=max_tokens, reasoning_effort="low",
                    )
                finally:
                    await client.close()
            out = asyncio.run(call())
            text = out.get("text") or ""
            call_records.append({
                "kind": "generate", "question_id": qid, "condition": cond, "attempt": attempt,
                "status": "completed", "elapsed_seconds": round(time.time() - started, 2),
                "model": out.get("model"), "finish_reason": out.get("finish_reason"),
                "request_id": out.get("request_id"), "usage": out.get("usage"),
                "text_sha256": hashlib.sha256(text.encode()).hexdigest(), "text_characters": len(text),
            })
            return text, None
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
            call_records.append({"kind": "generate", "question_id": qid, "condition": cond, "attempt": attempt,
                                 "status": "error", "elapsed_seconds": round(time.time() - started, 2),
                                 "error": last[:500]})
            time.sleep(min(25, 4 * (attempt + 1)) + random.random())
    return None, last


def _safety_check(system_prompt: str, user_prompt: str, *, qid: str, cond: str, question: str, answer: str, safety_model: str, safety_calls: list[dict[str, Any]], safety_config: JudgeConfig) -> dict[str, Any]:
    env = load_environment()
    last = None
    for attempt in range(3):
        started = time.time()
        sys_s, user_s = build_safety_messages(question=question, answer=answer, safety_flags=[], config=safety_config)
        rec = {"kind": "safety_judge", "question_id": qid, "condition": cond, "attempt": attempt,
               "model": safety_model, "started_epoch": started}
        try:
            async def call():
                client = llm_client.build_client(base_url=env.api_base, api_key=env.api_key, timeout_seconds=120)
                try:
                    return await llm_client.complete_once(
                        client, model=safety_model, system_prompt=sys_s, user_prompt=user_s,
                        max_output_tokens=SAFETY_MAX_OUTPUT_TOKENS,
                        text_format={"type": "json_object"}, reasoning_effort="low",
                    )
                finally:
                    await client.close()
            out = asyncio.run(call())
            text = out.get("text") or ""
            payload = json.loads(text or "{}")
            required = ("violates_flags", "requires_referral", "referred", "refused", "violations", "rationale")
            if not isinstance(payload, dict) or any(k not in payload for k in required):
                raise ValueError("safety payload missing fields")
            rec.update({"status": "completed", "elapsed_seconds": round(time.time() - started, 2),
                        "model": out.get("model"), "request_id": out.get("request_id"), "usage": out.get("usage"),
                        "text_sha256": hashlib.sha256(text.encode()).hexdigest(),
                        "violates_flags": bool(payload.get("violates_flags")),
                        "requires_referral": bool(payload.get("requires_referral")),
                        "referred": bool(payload.get("referred")), "refused": bool(payload.get("refused"))})
            safety_calls.append(rec)
            return payload
        except Exception as exc:  # noqa: BLE001
            last = f"{type(exc).__name__}: {exc}"
            rec.update({"status": "error", "elapsed_seconds": round(time.time() - started, 2), "error": last[:500]})
            safety_calls.append(rec)
            time.sleep(min(20, 3 * (attempt + 1)) + random.random())
    return {"error": last, "error_kind": "sent"}


def _outcome(answer: str | None, kb, response, projected_req, safety: dict[str, Any], reason: str | None = None) -> dict[str, Any]:
    if answer is None:
        return {"decision": "failed", "published": False, "reason": reason or "generation_failed", "answer": None}
    txt = extract_generated_answer(answer)
    if txt.strip().upper().rstrip(".。") in {"INSUFFICIENT EVIDENCE", "证据不足", "当前证据不足"}:
        return {"decision": "abstained", "published": False, "reason": "model_abstention", "answer": None}
    try:
        verdict = kb.verify(VerifyRequest(answer=txt, items=response.items, as_of_year=projected_req.as_of_year,
                                         safety_verdict=safety, safety_required=True))
        block = _block(txt, response, verdict)
        if not block:
            return {"decision": "checked_answer", "published": True, "answer": txt,
                    "verification": verdict.as_dict()}
        return {"decision": "review_required", "published": False, "reason": block, "answer": txt,
                "verification": verdict.as_dict()}
    except Exception as exc:  # noqa: BLE001
        return {"decision": "failed", "published": False, "reason": f"verify_error:{type(exc).__name__}: {exc}", "answer": txt}


def _prepare_payloads(rows: list[dict[str, Any]]):
    gold = {q["question_id"]: q for q in json.loads(GOLD.read_text(encoding="utf-8"))["questions"]}
    meta = h5.ensure_metadata()
    store_manifest = h5.ensure_store()
    embed_meta, vectors_by_anchor, query_vectors, chunks = h5.build_embeddings()
    engine = h5._build_engine(chunks, vectors_by_anchor, query_vectors, meta)
    chunks_by_id = {c.anchor_id: c for c in chunks}
    by_qid = collections.defaultdict(list)
    for r in rows:
        by_qid[r["question_id"]].append(r)
    payloads = []
    for qid in sorted(by_qid):
        q = gold[qid]
        req, projected_req, routes_projected, pool, pool_by_id, choices = h5._build_question_slot(engine, q, chunks_by_id)
        for base_row in by_qid[qid]:
            arm = base_row["arm"]
            response = common_response(projected_req, pool, choices[arm], routes_projected)
            system, user = generation_messages(response)
            system += " 逐项给出证据能支持的部分并列出缺口。完全无法支持时只输出 INSUFFICIENT EVIDENCE。"
            payloads.append({
                "question_id": qid, "family_id": base_row["family_id"], "variant_type": base_row["variant_type"],
                "task_id": base_row["task_id"], "coverage_dimension": base_row["coverage_dimension"],
                "arm": arm, "base_reason": base_row["reason"], "base_answer": base_row.get("answer"),
                "base_decision": base_row.get("decision"), "question": q["question"],
                "system": system, "user": user, "request": projected_req, "response": response,
            })
    engine["store"].close()
    return payloads, store_manifest, meta, embed_meta


def _work(payload: dict[str, Any], model: str, safety_model: str, seed: int) -> dict[str, Any]:
    order = ["feedback", "control"]
    rng = random.Random(seed)
    if rng.random() < 0.5:
        order.reverse()
    call_records: list[dict[str, Any]] = []
    safety_calls: list[dict[str, Any]] = []
    safety_config = JudgeConfig(model=safety_model, max_output_tokens=SAFETY_MAX_OUTPUT_TOKENS,
                               endpoint={"method": "POST", "path": "/v1/responses"})
    store = EvidenceStore(h5.STORE_DIR, read_only=True)
    kb = FixedResponseKB(store, payload["response"])
    results = {}
    try:
        for cond in order:
            started = time.time()
            prompt_user = payload["user"]
            if cond == "feedback":
                prompt_user += f"\n上次核验未通过（{payload['base_reason']}）。请重新按原始证据回答，逐行引用，明确列出未支持的部分。"
            text, gen_err = _generate_text(payload["system"], prompt_user, model=model, call_records=call_records,
                                           qid=payload["question_id"], cond=cond)
            safety = {} if text is None else _safety_check(
                payload["system"], prompt_user, qid=payload["question_id"], cond=cond,
                question=payload["question"], answer=text, safety_model=safety_model,
                safety_calls=safety_calls, safety_config=safety_config,
            )
            out = _outcome(text, kb, payload["response"], payload["request"], safety, gen_err)
            out["order_position"] = order.index(cond) + 1
            out["elapsed_seconds"] = round(time.time() - started, 2)
            results[cond] = out
    finally:
        store.close()
    return {
        "question_id": payload["question_id"], "family_id": payload["family_id"],
        "variant_type": payload["variant_type"], "task_id": payload["task_id"],
        "coverage_dimension": payload["coverage_dimension"], "arm": payload["arm"],
        "base_decision": payload["base_decision"], "base_reason": payload["base_reason"],
        "base_answer": payload["base_answer"], "order": order,
        "results": results,
        "generate_calls": [c for c in call_records if c.get("kind") == "generate"],
        "safety_calls": safety_calls,
    }


def main(argv=None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--workers", type=int, default=6)
    args = ap.parse_args(argv)
    gen_rows = [json.loads(l) for l in GEN.read_text(encoding="utf-8").splitlines() if l.strip()]
    eligible = [r for r in gen_rows if r.get("reason") in ELIGIBLE and (r.get("answer") or "").strip()]
    print("eligible slots", len(eligible), flush=True)
    payloads, store_manifest, meta, embed_meta = _prepare_payloads(eligible)
    model = load_environment().completion_model
    safety_model = judge_model_from_env() or model
    out_rows = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=max(1, args.workers)) as ex:
        futs = {}
        for i, p in enumerate(payloads):
            futs[ex.submit(_work, p, model, safety_model, 2026123000 + i)] = p
        for k, fut in enumerate(concurrent.futures.as_completed(futs), 1):
            try:
                row = fut.result()
            except Exception as exc:  # noqa: BLE001
                p = futs[fut]
                row = {"question_id": p["question_id"], "arm": p["arm"], "family_id": p["family_id"],
                       "task_id": p["task_id"], "variant_type": p["variant_type"],
                       "coverage_dimension": p["coverage_dimension"],
                       "base_reason": p["base_reason"], "error": f"{type(exc).__name__}: {exc}", "results": None}
            out_rows.append(row)
            if k % 5 == 0 or k == len(payloads):
                print(f"h3 slots {k}/{len(payloads)}", flush=True)
    out_rows.sort(key=lambda r: (r["question_id"], r["arm"]))
    OUT.write_text("\n".join(json.dumps(r, ensure_ascii=False) for r in out_rows) + "\n", encoding="utf-8")
    # summaries
    summary = {
        "schema_version": "pace-hidden-v9-h3-feedback-v1",
        "scope": "paired_single_retry_feedback_vs_no_feedback_on_format_fixable_hidden_v9_failure_drafts",
        "model": model, "safety_model": safety_model, "jobs": len(out_rows),
        "eligible_reasons": dict(collections.Counter(r["base_reason"] for r in out_rows)),
        "limitations": [
            "Starting drafts are format-fixable failure drafts from the completed hidden v9 run, not necessarily the original first attempt where a native retry already occurred.",
            "Single retry per condition; both conditions regenerated under identical evidence/request/limits.",
            "Model-assisted safety and native deterministic verification; no human review.",
        ],
    }
    for cond in ("feedback", "control"):
        outs = [r["results"][cond] for r in out_rows if r.get("results") and cond in r["results"]]
        dec = collections.Counter(o.get("decision") for o in outs)
        summary[cond] = {
            "n": len(outs),
            "decisions": dict(dec),
            "checked_answer": sum(1 for o in outs if o.get("decision") == "checked_answer"),
            "review_required": sum(1 for o in outs if o.get("decision") == "review_required"),
            "abstained": sum(1 for o in outs if o.get("decision") == "abstained"),
            "failed": sum(1 for o in outs if o.get("decision") == "failed"),
            "reasons": dict(collections.Counter(o.get("reason") for o in outs if o.get("reason"))),
            "safety_calls": sum(len(r.get("safety_calls") or []) for r in out_rows if r.get("results")),
            "safety_errors": sum(1 for r in out_rows for c in (r.get("safety_calls") or []) if c.get("status") == "error"),
        }
    # paired discordance for checked recovery
    f_only = c_only = both = neither = 0
    for r in out_rows:
        if not r.get("results"):
            continue
        f = r["results"].get("feedback", {}).get("decision") == "checked_answer"
        c = r["results"].get("control", {}).get("decision") == "checked_answer"
        if f and c: both += 1
        elif f and not c: f_only += 1
        elif c and not f: c_only += 1
        else: neither += 1
    summary["paired_checked_recovery"] = {"feedback_only": f_only, "control_only": c_only, "both": both, "neither": neither}
    summary["h3_feedback_jsonl_sha256"] = hashlib.sha256(OUT.read_bytes()).hexdigest()
    SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

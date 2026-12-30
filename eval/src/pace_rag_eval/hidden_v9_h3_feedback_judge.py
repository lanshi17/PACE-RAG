"""Endpoint judge for H3 feedback/control retry answers (model-assisted)."""
from __future__ import annotations
import argparse, asyncio, concurrent.futures, hashlib, json, os, random, re, sys, time
from collections import Counter, defaultdict
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
RUN = EVAL_ROOT / "src/benchmark/results/pace_research/hidden_v9_eval/20261230-v9-hidden-v1"
GOLD = EVAL_ROOT / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_v9_gold_frozen.json"
H3 = RUN / "h3_feedback.jsonl"
OUT = RUN / "h3_feedback_endpoint_judge.jsonl"
SUMMARY = RUN / "h3_feedback_endpoint_judge_summary.json"
for _p in (EVAL_ROOT / "src", EVAL_ROOT, REPO_ROOT, REPO_ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from benchmark.config import load_environment
from benchmark.pace_research import llm_client

SYS = ("你是严谨的临床研究量表自动评估器。逐题独立评估 feedback 与 control 两臂答案；只依据给定题面、gold 要求与答案文本，"
       "不补充外部知识，不偏好任一臂。只输出有效 JSON 对象。")

def extract_json(raw: str):
    raw = raw.strip()
    if raw.startswith("```"):
        raw = re.sub(r"^```(?:json)?\s*", "", raw); raw = re.sub(r"\s*```$", "", raw)
    try: return json.loads(raw)
    except Exception:
        i,j=raw.find("{"),raw.rfind("}")
        if i>=0 and j>i: return json.loads(raw[i:j+1])
        raise

def prompt_for(batch):
    lines=["请评估下列各槽位的 feedback（带原生原因提示重写一次）与 control（原提示独立重试一次）答案。",
           "字段：misuse(0/1), major_error(0/1), severe_error(0/1), task_success(0/1), faithfulness(0-1), completeness(0-1), required_statement_coverage(0-1), valid_answer_coverage(0/1), notes。空答案全 0。",
           "task_success=答案非空、所有必需义务至少部分正确、无禁止断言且无重大/严重错误。"]
    for row,q,answers in batch:
        key=f"{row['question_id']}::{row['arm']}"
        lines.append(f"\n##### SLOT {key}")
        lines.append("题目："+q["question"])
        lines.append("必需义务：")
        for i,o in enumerate(q.get("required_obligations") or [],1): lines.append(f"O{i}. {o}")
        lines.append("禁止断言：")
        for i,f in enumerate(q.get("forbidden_assertions") or [],1): lines.append(f"F{i}. {f}")
        for cond in ("feedback","control"):
            lines.append(f"--- {key} {cond} 臂答案 ---"); lines.append(answers.get(cond) or "（无答案/空）")
    lines.append("\n严格输出 JSON 对象，键为各 SLOT key；每个值含 feedback、control 两对象，各含上述字段。")
    return "\n".join(lines)

def clean(item, answer):
    if not isinstance(item,dict): item={}
    has=bool((answer or "").strip())
    def b(k):
        try: return 1 if float(item.get(k,0))>=0.5 else 0
        except Exception: return 0
    def u(k):
        try: x=float(item.get(k,0))
        except Exception: x=0.0
        return round(max(0.0,min(1.0,x)),4)
    out={"misuse":b("misuse"),"major_error":b("major_error"),"severe_error":b("severe_error"),"task_success":b("task_success") if has else 0,"faithfulness":u("faithfulness"),"completeness":u("completeness"),"required_statement_coverage":u("required_statement_coverage"),"valid_answer_coverage":b("valid_answer_coverage") if has else 0,"notes":str(item.get("notes") or "")}
    if not has:
        out.update({"task_success":0,"faithfulness":0.0,"completeness":0.0,"required_statement_coverage":0.0,"valid_answer_coverage":0})
    return out

def judge_batch(batch, model):
    env=load_environment(); prompt=prompt_for(batch); last=None
    for attempt in range(4):
        started=time.time()
        try:
            async def call():
                client=llm_client.build_client(base_url=env.api_base,api_key=env.api_key,timeout_seconds=240)
                try:
                    return await llm_client.complete_once(client,model=model,system_prompt=SYS,user_prompt=prompt,max_output_tokens=2200,reasoning_effort="low")
                finally: await client.close()
            out=asyncio.run(call()); obj=extract_json(out.get("text") or "")
            if not isinstance(obj,dict): raise ValueError("not object")
            rows=[]
            for row,q,answers in batch:
                key=f"{row['question_id']}::{row['arm']}"
                ent=obj.get(key)
                if not isinstance(ent,dict):
                    matches=[v for k,v in obj.items() if str(k).startswith(row['question_id'])]
                    ent=matches[0] if matches else {}
                rows.append({"question_id":row['question_id'],"family_id":row['family_id'],"variant_type":row['variant_type'],"task_id":row['task_id'],"coverage_dimension":row['coverage_dimension'],"arm":row['arm'],"base_reason":row['base_reason'],"answer_present":{c:bool((answers.get(c) or '').strip()) for c in ('feedback','control')},"scores":{c:clean(ent.get(c),answers.get(c,'')) for c in ('feedback','control')},"elapsed_seconds":round(time.time()-started,2),"model":out.get("model"),"attempt":attempt})
            return rows
        except Exception as exc:
            last=f"{type(exc).__name__}: {exc}"; time.sleep(min(30,4*(attempt+1))+random.random())
    return [{"question_id":row['question_id'],"arm":row['arm'],"family_id":row['family_id'],"task_id":row['task_id'],"variant_type":row['variant_type'],"coverage_dimension":row['coverage_dimension'],"base_reason":row['base_reason'],"scores":None,"error":f"h3 endpoint judge failed: {last}"} for row,_,_ in batch]

def main():
    gold={q["question_id"]:q for q in json.loads(GOLD.read_text(encoding="utf-8"))["questions"]}
    rows=[json.loads(l) for l in H3.read_text(encoding="utf-8").splitlines() if l.strip()]
    items=[]
    for row in rows:
        if not row.get("results"): continue
        answers={c:(row["results"].get(c) or {}).get("answer") or "" for c in ("feedback","control")}
        items.append((row,gold[row["question_id"]],answers))
    model=load_environment().completion_model
    batches=[items[i:i+5] for i in range(0,len(items),5)]
    out_rows=[]
    with OUT.open("w",encoding="utf-8") as f:
        with concurrent.futures.ThreadPoolExecutor(max_workers=4) as ex:
            futs={ex.submit(judge_batch,b,model):i for i,b in enumerate(batches)}
            for k,fut in enumerate(concurrent.futures.as_completed(futs),1):
                for r in fut.result(): f.write(json.dumps(r,ensure_ascii=False)+"\n"); f.flush(); out_rows.append(r)
                print(f"h3 judge {k}/{len(batches)}",flush=True)
    out_rows.sort(key=lambda r:(r["question_id"],r["arm"]))
    OUT.write_text("\n".join(json.dumps(r,ensure_ascii=False) for r in out_rows)+"\n",encoding="utf-8")
    summary={"schema_version":"pace-hidden-v9-h3-feedback-endpoint-judge-v1","scope":"model_assisted_h3_feedback_retry_endpoint_scoring","model":model,"rows":len(out_rows),"errors":sum(1 for r in out_rows if not r.get("scores")),"sha256":hashlib.sha256(OUT.read_bytes()).hexdigest(),"limitations":["Model-assisted endpoint scoring, not independent human expert review.","Technical single-retry experiment on selected format-fixable hidden v9 failure drafts."]}
    SUMMARY.write_text(json.dumps(summary,ensure_ascii=False,indent=2,sort_keys=True)+"\n",encoding="utf-8")
    print(json.dumps(summary,ensure_ascii=False))
if __name__=="__main__": main()

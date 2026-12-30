"""E7 M4 split: citation instruction vs abstention/publish gate on MedQA top-5.

M4 historically bundled two changes:
  1. prompt-level citation/answer-format instruction, and
  2. abstention/publish gate (pre-score gate + model-abstention parser +
     valid-choice/citation requirement).

This script keeps the historical local-MedCPT MedQA top-5 panel (500 questions
x 3 repeats) and existing Full/no-M4 cached generations, generates one new
citation-instruction-only prompt arm (citation+format, no abstention wording,
no gate), and deterministically replays the gate on raw responses. It reports
coverage, accuracy and citation tradeoffs without launching a new retriever.
"""
from __future__ import annotations

import argparse
import collections
import hashlib
import json
import math
import random
import re
import sys
import time
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[5]
EVAL_ROOT = REPO_ROOT / "eval"
for _p in (EVAL_ROOT / "src", EVAL_ROOT, REPO_ROOT):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_medqa
from benchmark.medical.evals.metrics import accuracy
from benchmark.medical.infra import CONTEXT_BUDGET_TOKENS
from benchmark.medical.retrievers.base import RetrievalHit
from benchmark.medical.runner.harness import RESULTS, evaluate_system
from benchmark.medical.systems.base import SystemOutput
from benchmark.medical.systems.ours import OursPACE, _FINAL_ABSTENTION, _FINAL_ANSWER

E7 = RESULTS / "e7"
SOURCE_RAW = E7 / "e7_raw.jsonl"
NEW_RAW = E7 / "m4_split_raw.jsonl"
SUMMARY = E7 / "m4_split_summary.json"
REPORT_JSON = EVAL_ROOT / "reports/e7-m4-split.json"
REPORT_MD = EVAL_ROOT / "reports/e7-m4-split.md"
NEW_ARM = "ours_m4_citation_prompt"
CITATION_SYSTEM = (
    "Answer the benchmark question using only the supplied evidence. Cite each supporting "
    "passage by its exact label, such as [E1] or [E2]. If the evidence is contradictory, "
    "say so and cite the opposing passages. Otherwise, put the answer letter (or option key "
    "if not a letter) on the final line in the exact format Answer: X."
)


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for block in iter(lambda: f.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def citation_prompt_messages(record, context_block: str) -> list[dict[str, str]]:
    options = "\n".join(f"{key}. {value}" for key, value in record.choices.items())
    user = f"Evidence:\n{context_block}\n\nQuestion: {record.question}\n\nOptions:\n{options}"
    return [{"role": "system", "content": CITATION_SYSTEM}, {"role": "user", "content": user}]


class M4CitationPromptSystem(OursPACE):
    """Citation+format instruction only: no abstention wording, no publish gate."""

    NAME = NEW_ARM

    def __init__(self, contexts: dict[str, tuple[str, list[RetrievalHit], dict[str, Any]]]):
        super().__init__(None, enable_m4=False)
        self.contexts = contexts

    def _prepare(self, record, k):
        context_block, evidence, meta = self.contexts[record.qid]
        return context_block, evidence, dict(meta)

    def mcq_prompt(self, record, context_block: str):
        return citation_prompt_messages(record, context_block)

    def answer_question(self, record, k, generate):
        block, evidence, meta = self._prepare(record, k)
        meta["generated"] = True
        raw = generate(self.mcq_prompt(record, block))
        if not isinstance(raw, str) or not raw.strip():
            return SystemOutput("", contexts=evidence, meta={**meta, "error": "empty_completion"})
        citations = self.extract_citations(raw, evidence)
        match = _FINAL_ANSWER.search(raw)
        key = match.group(1) if match else raw.strip()
        options = {opt.casefold(): opt for opt in record.choices}
        choice = options.get(key.casefold(), "")
        model_abstention = bool(_FINAL_ABSTENTION.search(raw))
        meta.update(citations_count=len(citations), model_abstention_text=model_abstention)
        return SystemOutput(
            answer_text=raw, choice=choice, contexts=evidence, citations=citations,
            abstained=model_abstention, meta=meta,
        )


def selected_source_rows(path: Path = SOURCE_RAW) -> dict[tuple[str, str, int], dict[str, Any]]:
    rows = {}
    with path.open() as f:
        for line in f:
            r = json.loads(line)
            if r.get("dataset") == "medqa" and r.get("k") == 5 and r.get("ablation") in ("ours_full", "ours_no_m4"):
                key = (r["ablation"], r["qid"], int(r["repeat"]))
                if key in rows:
                    raise ValueError(f"duplicate source row {key}")
                rows[key] = r
    return rows


def build_contexts(records, source_rows) -> dict[str, tuple[str, list[RetrievalHit], dict[str, Any]]]:
    chunks = {c.chunk_id: c for c in build_base_corpus()}
    contexts = {}
    for record in records:
        rows = [source_rows[(arm, record.qid, repeat)] for arm in ("ours_full", "ours_no_m4") for repeat in range(3)]
        context_ids = list(rows[0]["context_ids"])
        if len(context_ids) != 5 or any(list(r["context_ids"]) != context_ids for r in rows):
            raise ValueError(f"unpaired or unexpected context ids for {record.qid}")
        hits = []
        for rank, cid in enumerate(context_ids):
            chunk = chunks.get(cid)
            if chunk is None:
                raise ValueError(f"missing chunk {cid} for {record.qid}")
            hits.append(RetrievalHit(
                chunk_id=cid, doc_id=chunk.doc_id, text=chunk.text, score=0.0,
                rank=rank, source=chunk.source, version=chunk.version,
                timestamp=chunk.timestamp, retracted=chunk.retracted,
            ))
        block, included = OursPACE._pack_context(hits, CONTEXT_BUDGET_TOKENS)
        if [h.chunk_id for h in included] != context_ids:
            raise ValueError(f"context reconstruction changed chunks for {record.qid}")
        meta = {
            "conflict_pairs": rows[0]["meta"].get("conflict_pairs", 0),
            "n_evidence": len(hits),
            "modules": {"m1": True, "m2": True, "m3": True, "m4": "citation_instruction_without_gate"},
            "context_block_sha256": hashlib.sha256(block.encode("utf-8")).hexdigest(),
        }
        contexts[record.qid] = (block, hits, meta)
    return contexts


def generate(concurrency: int = 16) -> int:
    records = load_medqa()
    source_rows = selected_source_rows()
    contexts = build_contexts(records, source_rows)
    system = M4CitationPromptSystem(contexts)
    all_rows: dict[tuple[str, int], dict[str, Any]] = {}
    for repeat in range(3):
        started = time.time()
        latest: dict[str, dict[str, Any]] = {}
        for attempt in range(1, 6):
            rows = evaluate_system(system, records, k=5, repeat=repeat, concurrency=concurrency)
            for r in rows:
                r["eval"] = "e7_m4_split"
                r["ablation"] = NEW_ARM
                r["prompt_variant"] = "citation_instruction_no_abstention_no_gate"
                latest[r["qid"]] = r
            bad = [
                qid for qid, r in latest.items()
                if (r.get("meta") or {}).get("error") or not str(r.get("answer_text") or "").strip()
            ]
            print(
                f"[m4-split] repeat {repeat} attempt {attempt} rows={len(latest)} "
                f"bad={len(bad)} elapsed={time.time()-started:.1f}s",
                flush=True,
            )
            if not bad and len(latest) == len(records):
                break
        if len(latest) != len(records) or bad:
            raise RuntimeError(f"incomplete repeat {repeat}: rows={len(latest)} bad={len(bad)} sample={bad[:5]}")
        all_rows.update({(qid, repeat): r for qid, r in latest.items()})
        if len(all_rows) != (repeat + 1) * len(records):
            raise ValueError(f"incomplete repeat {repeat}: {len(all_rows)}")
        tmp = NEW_RAW.with_suffix(".tmp")
        with tmp.open("w", encoding="utf-8") as f:
            for key in sorted(all_rows, key=lambda k: (int(k[0].split("-")[-1]), k[1])):
                f.write(json.dumps(all_rows[key], ensure_ascii=False) + "\n")
        tmp.replace(NEW_RAW)
    print(f"[m4-split] wrote {NEW_RAW} rows={len(all_rows)} sha256={sha256_file(NEW_RAW)}", flush=True)
    return 0


def extract_citation_ids(raw: str, context_ids: list[str]) -> list[int]:
    return list(dict.fromkeys(
        int(label) for label in re.findall(r"\[E([1-9][0-9]*)\]", raw or "")
        if 1 <= int(label) <= len(context_ids)
    ))


def parse_fields(raw: str, record, context_ids: list[str], *, exact: bool) -> dict[str, Any]:
    raw = raw or ""
    citations = extract_citation_ids(raw, context_ids)
    options = {opt.casefold(): opt for opt in record.choices}
    match = _FINAL_ANSWER.search(raw)
    if exact:
        key = match.group(1) if match else raw.strip()
        choice = options.get(key.casefold(), "")
    else:
        if match:
            choice = options.get(match.group(1).casefold(), "")
        else:
            choice = ""
            if not _FINAL_ABSTENTION.search(raw):
                # Do not fall back to RAGSystem.extract_choice here: its option-letter
                # regex can read the "C" of "Answer: Cannot..." as option C.
                stripped = raw.strip()
                if stripped.casefold() in options:
                    choice = options[stripped.casefold()]
                else:
                    lead = re.match(r"^[\(\[]?([A-Za-z])[\)\].:\s]", stripped)
                    if lead and lead.group(1).casefold() in options:
                        choice = options[lead.group(1).casefold()]
                    else:
                        answer = re.search(
                            r"\banswer\s*(?:is|:)?\s*[\(\[]?([A-Z])(?:[\)\].]|\s|$)",
                            stripped, re.IGNORECASE,
                        )
                        if answer:
                            choice = options.get(answer.group(1).casefold(), "")
    return {
        "choice": choice,
        "citations": citations,
        "model_abstention_text": bool(_FINAL_ABSTENTION.search(raw)),
        "final_format": bool(match),
    }


def gate_outcome(raw: str, record, context_ids: list[str], *, require_citation: bool = True,
                 require_final_format: bool = True) -> dict[str, Any]:
    parsed = parse_fields(raw, record, context_ids, exact=require_final_format)
    answered = bool(parsed["choice"]) and not parsed["model_abstention_text"]
    if require_citation:
        answered = answered and bool(parsed["citations"])
    if parsed["model_abstention_text"]:
        reason = "model_abstention"
    elif not parsed["choice"]:
        reason = "invalid_choice"
    elif require_citation and not parsed["citations"]:
        reason = "missing_citation"
    else:
        reason = "answered"
    return {
        "answered": bool(answered),
        "choice": parsed["choice"] if answered else "",
        "citations": parsed["citations"] if answered else [],
        "reason": reason,
        "correct": int(answered and parsed["choice"] == record.answer),
    }


def qstats(rows: list[dict[str, Any]]) -> dict[str, float]:
    n = len(rows)
    if not n:
        return {}
    answered = [r for r in rows if r["answered"]]
    correct = sum(r["correct"] for r in answered)
    cited = sum(1 for r in answered if r["citations"])
    return {
        "n_attempts": n,
        "n_answered": len(answered),
        "coverage": len(answered) / n,
        "n_correct": correct,
        "accuracy_all": correct / n,
        "answered_accuracy": correct / len(answered) if answered else None,
        "n_cited_answered": cited,
        "cited_answer_coverage": cited / n,
        "citation_rate_answered": cited / len(answered) if answered else None,
        "mean_citations_answered": (sum(len(r["citations"]) for r in answered) / len(answered)) if answered else None,
        "n_model_abstention_text": sum(1 for r in rows if r.get("model_abstention_text")),
    }


def paired(by_q: dict[str, list[dict]], arm: str, baseline: str, metric: str) -> dict[str, Any]:
    from benchmark.medical.stats import paired_bootstrap
    def per_q(qid, a):
        vals = []
        for r in by_q[qid]:
            if metric == "coverage":
                v = float(r[a]["answered"])
            elif metric == "accuracy_all":
                v = float(r[a]["correct"])
            elif metric == "cited_answer_coverage":
                v = float(r[a]["answered"] and bool(r[a]["citations"]))
            elif metric == "answered_accuracy":
                v = float(r[a]["correct"]) if r[a]["answered"] else float("nan")
            else:
                raise KeyError(metric)
            vals.append(v)
        if metric == "answered_accuracy":
            valid = [v for v in vals if not math.isnan(v)]
            return sum(valid) / len(valid) if valid else float("nan")
        return sum(vals) / len(vals)
    qids = sorted(by_q)
    aa = [per_q(q, arm) for q in qids]
    bb = [per_q(q, baseline) for q in qids]
    keep = [(x, y) for x, y in zip(aa, bb) if not (math.isnan(x) or math.isnan(y))]
    if not keep:
        return {"mean_diff": None, "n": 0}
    xs, ys = zip(*keep)
    return paired_bootstrap(list(xs), list(ys))


def analyze() -> int:
    records = {q.qid: q for q in load_medqa()}
    source = selected_source_rows()
    if not NEW_RAW.exists():
        raise FileNotFoundError(NEW_RAW)
    new_rows = {}
    for line in NEW_RAW.read_text().splitlines():
        if not line.strip():
            continue
        r = json.loads(line)
        if r.get("dataset") == "medqa" and r.get("k") == 5 and r.get("ablation") == NEW_ARM:
            new_rows[(r["qid"], int(r["repeat"]))] = r
    expected = {(qid, repeat) for qid in records for repeat in range(3)}
    if set(new_rows) != expected:
        raise ValueError(f"new arm incomplete: {len(new_rows)}/{len(expected)}")
    by_q: dict[str, list[dict[str, Any]]] = collections.defaultdict(list)
    for qid, record in records.items():
        for repeat in range(3):
            full = source[("ours_full", qid, repeat)]
            no_m4 = source[("ours_no_m4", qid, repeat)]
            new = new_rows[(qid, repeat)]
            if not (list(full["context_ids"]) == list(no_m4["context_ids"]) == list(new["context_ids"])):
                raise ValueError(f"context drift {qid}/{repeat}")
            cids = list(full["context_ids"])
            no_raw, cite_raw = no_m4["answer_text"], new["answer_text"]
            no_gate_parse = parse_fields(no_raw, record, cids, exact=False)
            no_gate = {
                "answered": bool(no_gate_parse["choice"]) and not no_gate_parse["model_abstention_text"],
                "choice": no_gate_parse["choice"],
                "citations": no_gate_parse["citations"],
                "model_abstention_text": no_gate_parse["model_abstention_text"],
            }
            no_gate["correct"] = int(no_gate["answered"] and no_gate["choice"] == record.answer)
            cite_parse = parse_fields(cite_raw, record, cids, exact=False)
            cite_no_gate = {
                "answered": bool(cite_parse["choice"]) and not cite_parse["model_abstention_text"],
                "choice": cite_parse["choice"],
                "citations": cite_parse["citations"],
                "model_abstention_text": cite_parse["model_abstention_text"],
            }
            cite_no_gate["correct"] = int(cite_no_gate["answered"] and cite_no_gate["choice"] == record.answer)
            full_row = {
                "answered": (not full["abstained"]) and bool(full["choice"]),
                "choice": full["choice"],
                "citations": list(full.get("citations") or []),
                "model_abstention_text": bool(_FINAL_ABSTENTION.search(full.get("answer_text") or "")),
            }
            full_row["correct"] = int(full_row["answered"] and full_row["choice"] == record.answer)
            arm_data = {
                "plain_no_gate": no_gate,
                "plain_gate_replay": gate_outcome(no_raw, record, cids),
                "citation_prompt_no_gate": cite_no_gate,
                "citation_prompt_choice_gate": gate_outcome(
                    cite_raw, record, cids, require_citation=False, require_final_format=True),
                "citation_prompt_gate": gate_outcome(cite_raw, record, cids, require_citation=True, require_final_format=True),
                "full_bundled": full_row,
            }
            by_q[qid].append({"repeat": repeat, **arm_data})
    arm_names = [
        "plain_no_gate", "plain_gate_replay", "citation_prompt_no_gate",
        "citation_prompt_choice_gate", "citation_prompt_gate", "full_bundled",
    ]
    arms = {
        name: qstats([row[name] for rows in by_q.values() for row in rows])
        for name in arm_names
    }
    # Add reason counts for gate arms / full.
    reasons = {}
    for name in ("plain_gate_replay", "citation_prompt_choice_gate", "citation_prompt_gate"):
        reasons[name] = dict(collections.Counter(row[name]["reason"] for rows in by_q.values() for row in rows))
    reasons["full_bundled"] = dict(collections.Counter(
        "model_abstention" if row["full_bundled"]["model_abstention_text"] else
        ("answered" if row["full_bundled"]["answered"] else "gate_rejected")
        for rows in by_q.values() for row in rows
    ))
    comparisons = {
        "citation_prompt_no_gate - plain_no_gate": ("citation_prompt_no_gate", "plain_no_gate"),
        "citation_prompt_choice_gate - citation_prompt_no_gate": ("citation_prompt_choice_gate", "citation_prompt_no_gate"),
        "citation_prompt_gate - citation_prompt_no_gate": ("citation_prompt_gate", "citation_prompt_no_gate"),
        "full_bundled - citation_prompt_gate": ("full_bundled", "citation_prompt_gate"),
        "full_bundled - plain_no_gate": ("full_bundled", "plain_no_gate"),
        "plain_gate_replay - plain_no_gate": ("plain_gate_replay", "plain_no_gate"),
    }
    paired_diffs = {}
    for label, (arm, base) in comparisons.items():
        paired_diffs[label] = {
            metric: paired(by_q, arm, base, metric)
            for metric in ("coverage", "accuracy_all", "cited_answer_coverage")
        }
    # Coverage-accuracy-citation tradeoff curve for the citation-prompt arm across gate strictness.
    curve = {
        "no_gate_relaxed_parse": arms["citation_prompt_no_gate"],
        "final_format_gate": arms["citation_prompt_choice_gate"],
        "final_format_plus_citation_gate": arms["citation_prompt_gate"],
        "plain_prompt_plus_full_gate_illustrative": arms["plain_gate_replay"],
        "full_bundled_original": arms["full_bundled"],
    }
    summary = {
        "schema_version": "pace-e7-m4-split-v1",
        "status": "technical_m4_split_completed",
        "scope": "E7 local MedCPT MedQA top-5 500 questions x 3 repeats = 1500 attempts/arm; technical decomposition, not clinical/confirmatory.",
        "protocol": {
            "dataset": "medqa", "k": 5, "questions": 500, "repeats": 3,
            "retrieval": "historical local MedCPT; same ordered context_ids across all five arms",
            "generator_model": "gpt-6-luna:stable",
            "prompt_arms": {
                "plain": "base RAG prompt; answer single option letter; no citations asked; no gate",
                "citation_prompt": CITATION_SYSTEM,
                "full": "original M4 prompt = citation_prompt + insufficient-evidence instruction; plus deterministic publish gate",
            },
            "gate_replay": "Deterministic on raw responses: pre-score gate is vacuous for RRF top-5 because top RRF score >= 1/(60+1)=threshold; gate checks model-abstention termination, exact final-format valid option, and >=1 valid [E#] citation label.",
        },
        "inputs": {
            "e7_raw_sha256": sha256_file(SOURCE_RAW),
            "m4_split_raw_sha256": sha256_file(NEW_RAW),
            "m4_split_raw_rows": len(new_rows),
        },
        "arms": arms,
        "outcome_reasons": reasons,
        "paired_question_differences": paired_diffs,
        "coverage_accuracy_citation_curve": curve,
        "interpretation": {
            "citation_instruction_effect": (
                "Citation/format prompt alone lowers coverage from "
                f"{arms['plain_no_gate']['coverage']:.1%} to {arms['citation_prompt_no_gate']['coverage']:.1%} "
                f"while answered accuracy is {arms['citation_prompt_no_gate']['answered_accuracy']:.1%} vs "
                f"{arms['plain_no_gate']['answered_accuracy']:.1%} without gate and cited-answer coverage rises to "
                f"{arms['citation_prompt_no_gate']['cited_answer_coverage']:.1%}."
            ),
            "gate_effect": (
                "Under the citation prompt, deterministic final-format + citation gate lowers coverage from "
                f"{arms['citation_prompt_no_gate']['coverage']:.1%} to {arms['citation_prompt_gate']['coverage']:.1%} "
                f"(final-format gate alone {arms['citation_prompt_choice_gate']['coverage']:.1%}); answered accuracy stays "
                f"{arms['citation_prompt_gate']['answered_accuracy']:.1%} vs {arms['citation_prompt_no_gate']['answered_accuracy']:.1%}, "
                "so the gate mostly trades coverage for citation compliance, not answered correctness."
            ),
            "abstention_instruction_increment": (
                "Adding the explicit insufficient-evidence instruction to Full (both with gate) lowers coverage from "
                f"{arms['citation_prompt_gate']['coverage']:.1%} to {arms['full_bundled']['coverage']:.1%} and overall accuracy from "
                f"{arms['citation_prompt_gate']['accuracy_all']:.1%} to {arms['full_bundled']['accuracy_all']:.1%}."
            ),
            "coupled_full_minus_plain": (
                f"Bundled M4 changes coverage by {arms['full_bundled']['coverage'] - arms['plain_no_gate']['coverage']:+.1%} and "
                f"overall accuracy by {arms['full_bundled']['accuracy_all'] - arms['plain_no_gate']['accuracy_all']:+.1%}."
            ),
            "gate_without_citation_instruction": (
                f"Applying the citation-requiring gate to the plain prompt yields {arms['plain_gate_replay']['coverage']:.1%} coverage because no answers contain citations; "
                "the bundle is coupled and cannot be interpreted as gate-only."
            ),
        },
        "limitations": [
            "Historical E7 local MedCPT protocol; Full/no-M4 rows are existing cached generations, new citation-prompt arm is freshly generated; not a shared-API/BGE-M3 replication.",
            "Citation presence/label validity is deterministic; semantic support of each citation is not adjudicated here.",
            "Single generator model; gate replay is deterministic, no new gate model calls.",
            "Answer coverage/accuracy tradeoff is on public exam QA and not a clinical quality/confirmatory claim.",
        ],
    }
    SUMMARY.parent.mkdir(parents=True, exist_ok=True)
    SUMMARY.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    REPORT_JSON.write_text(json.dumps(summary, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    REPORT_MD.write_text(render_md(summary), encoding="utf-8")
    print(json.dumps({"status": summary["status"], "arms": {k: {"coverage": v["coverage"], "accuracy_all": v["accuracy_all"],
        "answered_accuracy": v["answered_accuracy"], "cited_answer_coverage": v["cited_answer_coverage"]} for k, v in arms.items()}},
        ensure_ascii=False, indent=2))
    return 0


def pct(x):
    return "n/a" if x is None else f"{100*x:.2f}%"


def render_md(s: dict[str, Any]) -> str:
    lines = [
        "# E7 M4 拆分实验：引用指令 vs 弃答/发布门控",
        "",
        "**状态：** `technical_m4_split_completed`（技术/描述性，非确认性临床结果）。",
        "",
        "## 设计",
        "",
        "- 数据：MedQA top-5，500 题 × 3 repeat = 1,500 次/臂（历史本地 MedCPT 检索；所有臂共享相同的 5 个有序证据 ID）。",
        "- 新增生成臂：`citation_prompt`（仅引用+最终答案格式指令，无 insufficient-evidence 指令，无门控）。",
        "- 门控臂：对原始回答做确定性重放（模型明确输出 insufficient、非精确最终格式、无有效 `[E#]` 引用）。",
        "- Full/no-M4 使用已有 `e7_raw.jsonl` 缓存；所有数值为技术描述，不代表共享 API 协议或临床确认。",
        "",
        "## 各臂结果（1,500 次尝试）",
        "",
        "| 臂 | 平均覆盖 | 全题准确率 | 已答准确率 | 有引用覆盖 | 有引用/已答 |",
        "|---|---:|---:|---:|---:|---:|",
    ]
    labels = {
        "plain_no_gate": "plain no gate (historical no-M4)",
        "plain_gate_replay": "plain prompt + full gate (replay; illustrative)",
        "citation_prompt_no_gate": "citation prompt, no gate (new)",
        "citation_prompt_choice_gate": "citation prompt + final-format gate",
        "citation_prompt_gate": "citation prompt + final-format & citation gate",
        "full_bundled": "Full bundled (historical M4)",
    }
    for key in ["plain_no_gate", "citation_prompt_no_gate", "citation_prompt_choice_gate",
                "citation_prompt_gate", "full_bundled", "plain_gate_replay"]:
        a = s["arms"][key]
        lines.append(f"| {labels[key]} | {pct(a['coverage'])} | {pct(a['accuracy_all'])} | {pct(a['answered_accuracy'])} | {pct(a['cited_answer_coverage'])} | {pct(a['citation_rate_answered'])} |")
    lines += [
        "",
        "覆盖率=非弃答且有效选项的尝试占比；全题准确率=正确数/全部尝试；有引用覆盖=已答且至少一个有效 `[E#]` 引用的尝试占比。",
        "",
        "## 配对差（问题级，3 repeat 平均；95% bootstrap CI）",
        "",
        "| 比较 | 覆盖差 | 全题准确率差 | 有引用覆盖差 |",
        "|---|---:|---:|---:|",
    ]
    for label, vals in s["paired_question_differences"].items():
        def fmt(v):
            if not v or v.get("mean_diff") is None:
                return "n/a"
            return f"{v['mean_diff']:+.4f} [{v['ci_lo']:+.4f}, {v['ci_hi']:+.4f}]"
        lines.append(f"| {label} | {fmt(vals['coverage'])} | {fmt(vals['accuracy_all'])} | {fmt(vals['cited_answer_coverage'])} |")
    ia = s["arms"]
    lines += [
        "",
        "## 覆盖率—准确率—引用权衡（门控严格度曲线）",
        "",
        "| 门控/臂 | 覆盖 | 全题准确率 | 已答准确率 | 有引用覆盖 |",
        "|---|---:|---:|---:|---:|",
        f"| plain no gate | {ia['plain_no_gate']['coverage']*100:.2f}% | {ia['plain_no_gate']['accuracy_all']*100:.2f}% | {ia['plain_no_gate']['answered_accuracy']*100:.2f}% | {ia['plain_no_gate']['cited_answer_coverage']*100:.2f}% |",
        f"| citation prompt no gate | {ia['citation_prompt_no_gate']['coverage']*100:.2f}% | {ia['citation_prompt_no_gate']['accuracy_all']*100:.2f}% | {ia['citation_prompt_no_gate']['answered_accuracy']*100:.2f}% | {ia['citation_prompt_no_gate']['cited_answer_coverage']*100:.2f}% |",
        f"| + final-format gate | {ia['citation_prompt_choice_gate']['coverage']*100:.2f}% | {ia['citation_prompt_choice_gate']['accuracy_all']*100:.2f}% | {ia['citation_prompt_choice_gate']['answered_accuracy']*100:.2f}% | {ia['citation_prompt_choice_gate']['cited_answer_coverage']*100:.2f}% |",
        f"| + final-format & citation gate | {ia['citation_prompt_gate']['coverage']*100:.2f}% | {ia['citation_prompt_gate']['accuracy_all']*100:.2f}% | {ia['citation_prompt_gate']['answered_accuracy']*100:.2f}% | {ia['citation_prompt_gate']['cited_answer_coverage']*100:.2f}% |",
        f"| Full bundled (adds insufficient-evidence prompt) | {ia['full_bundled']['coverage']*100:.2f}% | {ia['full_bundled']['accuracy_all']*100:.2f}% | {ia['full_bundled']['answered_accuracy']*100:.2f}% | {ia['full_bundled']['cited_answer_coverage']*100:.2f}% |",
        "",
        "## 结论与边界",
        "",
        f"- **引用/格式指令是主要覆盖率收缩来源**：plain→citation prompt 覆盖率 {ia['plain_no_gate']['coverage']:.1%}→{ia['citation_prompt_no_gate']['coverage']:.1%}、全题准确率 {ia['plain_no_gate']['accuracy_all']:.1%}→{ia['citation_prompt_no_gate']['accuracy_all']:.1%}，但已答准确率 {ia['citation_prompt_no_gate']['answered_accuracy']:.1%}、有引用覆盖 {ia['citation_prompt_no_gate']['cited_answer_coverage']:.1%}。",
        f"- **在引用提示下，确定性门控主要把无引用的有效选项挡掉**：final-format gate 覆盖 {ia['citation_prompt_choice_gate']['coverage']:.1%}；再加引用门控覆盖 {ia['citation_prompt_gate']['coverage']:.1%}，已答准确率 {ia['citation_prompt_gate']['answered_accuracy']:.1%}，全题准确率牺牲主要来自覆盖收缩。",
        f"- **Full 的额外 insufficient-evidence 指令是第二次大幅收缩**：citation prompt+gate → Full bundled，覆盖 {ia['citation_prompt_gate']['coverage']:.1%}→{ia['full_bundled']['coverage']:.1%}、全题准确率 {ia['citation_prompt_gate']['accuracy_all']:.1%}→{ia['full_bundled']['accuracy_all']:.1%}。",
        f"- **门控与引用指令强耦合**：把完整门控直接套在 plain prompt 上覆盖 {ia['plain_gate_replay']['coverage']:.1%}（无引用可过），不能把 bundled M4 差异单独归因为门控。",
        "- 预生成低分门控在该 RRF 设置下不触发（top RRF 分数结构上 ≥ `1/(60+1)` 阈值）；有效门控成分是模型弃答文本解析与最终格式/引用检查。",
        "- 局限：历史本地 MedCPT 协议；Full/no-M4 为已有缓存；新臂为单模型单次生成；引用仅验证标签有效性，未做语义支持判定；不作确认性临床结论。",
        "",
        "产物：`eval/reports/e7-m4-split.json`、`eval/src/benchmark/medical/results/e7/m4_split_summary.json`、`m4_split_raw.jsonl`。",
        "",
    ]
    return "\n".join(lines)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=["generate", "analyze"])
    ap.add_argument("--concurrency", type=int, default=24)
    args = ap.parse_args(argv)
    if args.action == "generate":
        return generate(args.concurrency)
    return analyze()


if __name__ == "__main__":
    raise SystemExit(main())

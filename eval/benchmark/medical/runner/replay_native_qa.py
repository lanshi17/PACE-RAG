"""Offline, paired E7 policy replay. No generation, training or clinical release."""

from __future__ import annotations

import json
from collections import defaultdict
from hashlib import sha256
from pathlib import Path

from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.evals.answer_coverage import coverage_metrics
from benchmark.medical.runner.harness import RESULTS, _reusable
from benchmark.medical.stats import paired_bootstrap
from prenatal_rag.application.decision import (
    Abstained, CitedChoice, ExamChoice, Failed, Fallback, Reason, parse_choice, resolve_exam,
)


def legacy_reason(row: dict) -> Reason:
    if not row["context_ids"]:
        return Reason.LOW_SCORE if row["meta"]["n_evidence"] else Reason.NO_EVIDENCE
    if row["answer_text"] == "INSUFFICIENT EVIDENCE":
        return Reason.LEGACY_UNKNOWN
    return Reason.MODEL


def summarize(rows: list[dict]) -> dict:
    valid = [row for row in rows if _reusable(row)]
    cited = sum(bool(row["citations"]) and not row["abstained"] for row in valid)
    m = coverage_metrics(valid)
    return {
        "attempts": len(rows), "failures": len(rows) - len(valid),
        **m,
        "correct": sum(row["acc"] for row in valid),
        "accuracy": sum(row["acc"] for row in valid) / len(valid) if valid else None,
        "cited_answers": cited, "uncited_answers": m["n_answered"] - cited,
        "cited_fraction_answered": cited / m["n_answered"] if m["n_answered"] else None,
        "mean_calls_simulated": sum(row["meta"].get("generation_calls", 1) for row in rows) / len(rows) if rows else None,
    }


def replay_attempts(records, rows: list[dict]) -> dict:
    """Pair by question and repeat. Never pool repeats from different contexts."""
    paired = {(r["qid"], r["repeat"], r["ablation"]): r for r in rows}
    expected = {(q.qid, i, arm) for q in records for i in range(3) for arm in ("ours_full", "ours_no_m4")}
    if len(rows) != len(paired) or set(paired) != expected or len({r["k"] for r in rows}) != 1:
        raise ValueError("Duplicate, missing or mixed-cutoff rows")
    by_policy = defaultdict(list)
    full = []
    for q in records:
        keys = tuple(q.choices)
        base = [paired[q.qid, i, "ours_full"] for i in range(3)]
        choices = [paired[q.qid, i, "ours_no_m4"] for i in range(3)]
        for r in base + choices:
            if (r["dataset"] != q.dataset or r["gold"] != q.answer or not _reusable(r)
                    or not r["context_ids"] or r["context_ids"] != base[0]["context_ids"]
                    or r["meta"]["conflict_pairs"] != base[0]["meta"]["conflict_pairs"]):
                raise ValueError(f"Unpaired or failed source attempt: {q.qid}")
        for i, row in enumerate(base):
            full.append(row)
            primary = parse_choice(row["answer_text"], keys, row["context_ids"], require_citations=True)
            if row["abstained"]:
                if primary != Abstained(Reason.MODEL):
                    raise ValueError(f"Unexpected historical refusal: {q.qid}")
                primary = Abstained(legacy_reason(row))
            elif not isinstance(primary, CitedChoice) or primary.choice != row["choice"]:
                raise ValueError(f"Cannot reproduce cited response: {q.qid}")
            for policy in Fallback:
                calls = 0

                def retry():
                    nonlocal calls
                    raw = choices[(i + calls) % 3]["answer_text"]
                    calls += 1
                    return raw

                decision = resolve_exam(primary, fallback=policy, conflict=bool(row["meta"]["conflict_pairs"]),
                                        keys=keys, generate_choice=retry)
                if isinstance(decision, Failed):
                    raise ValueError("Invalid completion in paired replay")
                answered = isinstance(decision, (CitedChoice, ExamChoice))
                choice = decision.choice if isinstance(decision, (CitedChoice, ExamChoice)) else ""
                meta = {"generation_calls": 1 + calls}
                if isinstance(decision, Abstained):
                    meta["abstention_reason"] = decision.reason
                by_policy[policy].append({
                    "answer_text": choice or "INSUFFICIENT EVIDENCE",
                    "choice": choice, "abstained": not answered, "acc": int(choice == q.answer and answered),
                    "citations": list(decision.citations) if isinstance(decision, CitedChoice) else [],
                    "meta": meta,
                })
    if any(row["acc"] != original["acc"] or row["abstained"] != original["abstained"]
           for row, original in zip(by_policy[Fallback.OFF], full, strict=True)):
        raise ValueError("Full did not reproduce")
    return by_policy


def replay_cell(records, rows: list[dict]) -> dict:
    by_policy = replay_attempts(records, rows)
    result = {policy: summarize(items) for policy, items in by_policy.items()}

    def per_question(items, field):
        values = [float(not r["abstained"]) if field == "coverage" else r["acc"] for r in items]
        return [sum(values[i:i+3]) / 3 for i in range(0, len(values), 3)]

    result["agree_two_minus_full"] = {
        field: paired_bootstrap(per_question(by_policy[Fallback.AGREE_TWO], field), per_question(by_policy[Fallback.OFF], field))
        for field in ("accuracy", "coverage")
    }
    return result


def replay(path: Path = RESULTS / "e7/e7_raw.jsonl") -> dict:
    datasets = {**load_mirage(), "medhopqa": load_medhopqa()}
    cells = defaultdict(list)
    digest = sha256()
    with path.open("rb") as stream:
        for line in stream:
            digest.update(line)
            row = json.loads(line)
            if row["ablation"] in ("ours_full", "ours_no_m4") and row["dataset"] in datasets:
                cells[row["dataset"], row["k"]].append(row)
    return {
        "source": "E7 local MedCPT", "source_sha256": digest.hexdigest(),
        "external_requests": 0, "production_ready": False, "bootstrap_unit": "question",
        "scope": "Post hoc. Keep Full answers. On abstention try no-M4 completions in cyclic repeat order. "
                 "Old bare refusals have unknown origin. Ordered context IDs matched, prompt bytes unverified. "
                 "Votes overlap. Citation labels do not establish support.",
        "cells": {f"{ds}|k{k}": replay_cell(records, cells[ds, k])
                  for ds, records in datasets.items() for k in (5, 10, 20)},
    }


def render_curve(report: dict) -> str:
    """A compact, linear-scale SVG with one panel per dataset."""
    colors = {"off": "#546679", "agree_three": "#7247b2", "agree_two": "#006e64", "single": "#ba5018"}
    svg = ['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 990 610" font-family="sans-serif" font-size="14">',
           '<rect width="990" height="610" fill="white"/>',
           '<text x="38" y="30" font-size="19">E7 · top-5 · historical replay</text>',
           '<text x="38" y="55">x = answer coverage (%)     y = accuracy on all attempts (%)</text>']
    for j, (policy, color) in enumerate(colors.items()):
        x = 545 + j * 110
        svg.extend([f'<circle cx="{x}" cy="45" r="5" fill="{color}"/>',
                    f'<text x="{x+9}" y="50">{policy}</text>'])
    cells = [(key, cell) for key, cell in report["cells"].items() if key.endswith("|k5")]
    for i, (name, cell) in enumerate(cells):
        x, y = 54 + i % 3 * 326, 291 + i // 3 * 258
        svg.append(f'<text x="{x}" y="{y-193}" font-weight="bold">{name.split("|")[0]}</text>')
        for tick in (0, 50, 100):
            tx, ty = x + tick * 2.45, y - tick * 1.76
            svg.extend([f'<path d="M{x} {ty}h245 M{tx} {y}v-176" stroke="#d4dee4"/>',
                        f'<text x="{x-8}" y="{ty+5}" text-anchor="end">{tick}</text>',
                        f'<text x="{tx}" y="{y+21}" text-anchor="middle">{tick}</text>'])
        points = [(x + cell[p]["answer_coverage"] * 245, y - cell[p]["accuracy"] * 176) for p in colors]
        coords = " ".join(f"{u},{v}" for u, v in points)
        svg.append(f'<polyline points="{coords}" fill="none" stroke="#819199" stroke-width="2"/>')
        for j, (policy, (u, v)) in enumerate(zip(colors, points)):
            label = f'{policy} {cell[policy]["answer_coverage"]:.2%} / {cell[policy]["accuracy"]:.2%}'
            svg.append(f'<circle cx="{u}" cy="{v}" r="{7-j*1.5}" fill="{colors[policy]}"><title>{label}</title></circle>')
    svg.append('</svg>')
    return "\n".join(svg)


if __name__ == "__main__":
    output = RESULTS / "native_qa"
    output.mkdir(exist_ok=True)
    report = replay()
    (output / "replay.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    (output / "curve.svg").write_text(render_curve(report), encoding="utf-8")
    for name, cell in report["cells"].items():
        if name.endswith("|k5"):
            print(name, [(p.value, round(cell[p]["answer_coverage"], 4), round(cell[p]["accuracy"], 4)) for p in Fallback])

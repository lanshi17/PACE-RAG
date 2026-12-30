#!/usr/bin/env python3
"""Render the minimal closed-loop PACE-RAG evaluation report from frozen artifacts.

Outputs (next to this script):
  REPORT.md    Markdown report
  index.html   self-contained HTML version

Only the minimal closed-loop matrix is rendered. Legacy E1-E7 panels, historical
reference tables and superseded protocols stay in git history and frozen JSON.
"""
from __future__ import annotations

import html
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
RES = ROOT / "eval/src/benchmark/medical/results"
PROTO_SHARED = "b007e26413214ae5b4d728ccd76d43dd1dc28824c3d7398b05794a6dcf3a78d7"


def read_json(path: Path) -> dict:
    return json.loads(path.read_text(encoding="utf-8"))


def f4(value: float) -> str:
    return f"{value:.4f}"


def f5(value: float) -> str:
    return f"{value:.5f}"


def collect() -> dict:
    coverage = read_json(RES / "COVERAGE.json")
    plan = read_json(ROOT / "eval/reports/development-pilot-plan.json")
    preflight = read_json(ROOT / "eval/reports/hidden-set-preregistration-preflight-v8/preflight.json")

    e4 = read_json(RES / "e4/generation/summary.json")
    e4_cells = e4["cells"]
    e4_k10_r10 = {
        (c["event_type"], c["system"]): c
        for c in e4_cells
        if abs(float(c.get("ratio", 0)) - 0.10) < 1e-9 and c.get("k") == 10
    }
    e4_systems = sorted({c["system"] for c in e4_cells})
    e4_retract = {s: e4_k10_r10[("retract", s)] for s in e4_systems}
    e4_update = {s: e4_k10_r10[("update", s)] for s in e4_systems}
    e4_conflict = {s: e4_k10_r10[("conflict", s)] for s in e4_systems}
    e5 = read_json(RES / "e5/generation/e5_summary.json")
    e5_cells = e5["cells"]
    e5_ours_k10 = e5_cells["ours|k10"]
    e5_base_k10 = e5_cells["bm25|k10"]
    e5_paired_k10 = e5["paired_ours_minus_baseline"]["bm25|k10"]["version_accuracy"]

    e7 = read_json(RES / "e7/controlled_retrieval/summary.json")
    m4_path = ROOT / "eval/reports/e7-m4-split.json"
    m4 = read_json(m4_path) if m4_path.is_file() else None
    hidden_eval_path = ROOT / "eval/reports/hidden-v9-evaluation-summary.json"
    hidden_eval = read_json(hidden_eval_path) if hidden_eval_path.is_file() else {}
    h2h3_path = ROOT / "eval/reports/hidden-v9-h2-h3-evaluation.json"
    h2h3 = read_json(h2h3_path) if h2h3_path.is_file() else {}
    h3f_path = ROOT / "eval/reports/hidden-v9-h3-feedback.json"
    h3f = read_json(h3f_path) if h3f_path.is_file() else {}
    gold_rel_path = ROOT / "eval/reports/hidden-v9-gold-release-report.json"
    gold_rel = read_json(gold_rel_path) if gold_rel_path.is_file() else {}
    e1 = read_json(
        RES / "shared_api_qa" / PROTO_SHARED / "e1/medqa_baseline_extension/e1_summary.json"
    )
    e3 = read_json(RES / "shared_api_qa" / PROTO_SHARED / "e3/e3_summary.json")
    e6 = read_json(RES / "e6/e6_summary.json")
    e6_audit = read_json(RES / "e6/e6_audit_summary.json")
    e6_human = read_json(RES / "e6/paired_review/scores.json")

    e1_rows = []
    order = ["bm25", "dense", "hybrid", "medrag", "lightrag", "ours"]
    names = {
        "bm25": "BM25",
        "dense": "Dense",
        "hybrid": "Hybrid+重排",
        "medrag": "MedRAG",
        "lightrag": "LightRAG",
        "ours": "Ours Full",
    }
    for system in order:
        cell = e1["cells"][f"{system}|medqa|k5"]
        accuracy = cell["accuracy"]
        valid = cell["n_valid_attempts"]
        coverage_rate = 1.0 - cell["n_abstentions"] / valid
        e1_rows.append(
            {
                "system": names[system],
                "accuracy": f"{f4(accuracy['mean'])} "
                f"[{f4(accuracy['ci_lo'])}, {f4(accuracy['ci_hi'])}]",
                "coverage": "100%" if coverage_rate == 1.0 else f"{coverage_rate * 100:.2f}%",
                "abstentions": f"{cell['n_abstentions']:,}/{valid:,}",
            }
        )

    e3_rows = []
    for key, cell in e3["cells"].items():
        e3_rows.append(
            {
                "system": cell["system"],
                "accuracy": f4(cell["answer_accuracy"]["mean"]),
                "er": f5(cell["evidence_recall"]["mean"]),
                "cer": f4(cell["complete_evidence_recall"]["mean"]),
            }
        )
    e3_rows.sort(key=lambda row: row["system"])

    e1_paired = e1["paired_ours_minus_baseline"]
    diffs = sorted(v["accuracy"]["mean_diff"] for v in e1_paired.values())

    data = {
        "plan": plan,
        "preflight": preflight,
        "coverage": coverage,
        "e4": {
            "cells": len(e4_cells),
            "systems": e4_systems,
            "valid_attempts": coverage["evals"]["e4"]["generation_protocol"][
                "valid_attempts"
            ],
            "retract_ours": e4_retract["ours"]["stale_knowledge_rate"],
            "retract_others": sorted(
                {v["stale_knowledge_rate"] for s, v in e4_retract.items() if s != "ours"}
            ),
            "conflict_ours": e4_conflict["ours"]["conflict_detection_f1"],
            "conflict_others": sorted(
                {
                    v["conflict_detection_f1"]
                    for s, v in e4_conflict.items()
                    if s != "ours"
                }
            ),
            "update_version_dense": e4_update["dense"]["version_accuracy"],
            "update_version_hybrid": e4_update["hybrid"]["version_accuracy"],
            "update_version_ours": e4_update["ours"]["version_accuracy"],
        },
        "e5": {
            "cells": len(e5_cells),
            "valid_attempts": coverage["evals"]["e5"]["generation_protocol"][
                "valid_attempts"
            ],
            "ours_version": e5_ours_k10["version_accuracy"],
            "base_version": e5_base_k10["version_accuracy"],
            "paired_version": e5_paired_k10,
            "ours_f1": [
                round(e5_cells[f"ours|k{k}"]["conflict_detection_f1"], 3)
                for k in (5, 10, 20)
            ],
            "base_f1": e5_base_k10["conflict_detection_f1"],
            "resolution_all": sorted(
                {v["resolution_accuracy"] for v in e5_cells.values()}
            ),
        },
        "e7": {
            "cells": len(e7["cells"]),
            "observations": e7["n_observations"],
            "paired": len(e7["paired_full_minus_ablation"]),
            "retract_full": e7["cells"]["retract|0.1|10|ours_full"]["metrics"][
                "stale_context_rate"
            ]["mean"],
            "retract_no_m2": e7["cells"]["retract|0.1|10|ours_no_m2"]["metrics"][
                "stale_context_rate"
            ]["mean"],
        },
        "m4": m4,
        "hidden_eval": hidden_eval,
        "h2h3": h2h3,
        "h3f": h3f,
        "gold_release": gold_rel,
        "e1_rows": e1_rows,
        "e1_diff_range": (diffs[0], diffs[-1]),
        "e1_valid_per_system": sorted(
            {cell["n_valid_attempts"] for cell in e1["cells"].values()}
        ),
        "e3_rows": e3_rows,
        "e3_complete": sum(1 for cell in e3["cells"].values() if cell["complete"]),
        "e6": {
            "judge_status": e6["judge_status"],
            "unique_inputs": e6["n_unique_audit_inputs"],
            "judged": sum(row.get("n_judged", 0) for row in e6["systems"].values()),
            "ours_n_judged": e6["systems"]["ours"]["n_judged"],
            "ours_faithfulness": e6["systems"]["ours"]["faithfulness"],
            "ours_faithfulness_ci": e6["systems"]["ours"]["faithfulness_ci95"],
            "audit_status": e6_audit["judge_status"],
            "human_review": coverage["evals"]["e6"]["human_review"]["status"],
            "human_reviewer_ids": coverage["evals"]["e6"]["matched_human_decision_review"]["reviewer_ids"],
            "resolved_answerability_items": e6_human["resolved_answerability_items"],
            "total_answerability_items": e6_human["total_answerability_items"],
            "resolved_citation_items": e6_human["resolved_citation_items"],
            "total_cited_answer_items": e6_human["total_cited_answer_items"],
            "ours_abstention_accuracy": e6_human["systems"]["ours"]["abstention_accuracy"]["estimate"]["mean"],
            "ours_abstention_n": e6_human["systems"]["ours"]["abstention_accuracy"]["estimate"]["n"],
            "baseline_abstention_accuracy_range": (
                min(v["abstention_accuracy"]["estimate"]["mean"] for k, v in e6_human["systems"].items() if k != "ours"),
                max(v["abstention_accuracy"]["estimate"]["mean"] for k, v in e6_human["systems"].items() if k != "ours"),
            ),
            "ours_semantic_citation_accuracy": e6_human["systems"]["ours"]["semantic_citation_accuracy"]["estimate"]["mean"],
            "ours_semantic_citation_n": e6_human["systems"]["ours"]["semantic_citation_accuracy"]["estimate"]["n"],
            "baseline_semantic_citation_accuracy_max": max(
                v["semantic_citation_accuracy"]["estimate"]["mean"] for k, v in e6_human["systems"].items() if k != "ours"
            ),
        },
    }
    data["pilot"] = read_json(ROOT / "eval/reports/development-pilot-results.json")
    return data


def build_report(data: dict) -> tuple[str, str]:
    plan = data["plan"]
    counts = plan["counts"]
    gate = plan["execution_gate"]["gates"]
    e4 = data["e4"]
    e5 = data["e5"]
    e7 = data["e7"]
    e6 = data["e6"]
    pilot = data["pilot"]
    m4 = data.get("m4") or {}
    ma = m4.get("arms") or {}
    hidden_eval = data.get("hidden_eval") or {}
    h2h3 = data.get("h2h3") or {}
    h3f = data.get("h3f") or {}
    gold_rel = data.get("gold_release") or {}
    he_gen = hidden_eval.get("generation") or {}
    arm_p = he_gen.get("arm_P") or {}
    arm_s = he_gen.get("arm_S") or {}
    h2_paired = (h2h3.get("h2") or {}).get("paired_family_differences") or {}
    h2_misuse = h2_paired.get("misuse") or {}
    h3_det = (h2h3.get("h3") or {}).get("detection_interception") or {}
    h3_native = (h3f.get("native_verification_outcomes") or {})
    h3_fb = h3_native.get("feedback") or {}
    h3_ctrl = h3_native.get("control") or {}
    gold_sha = ((gold_rel.get("frozen_gold") or {}).get("sha256") or "")[:12]
    if ma:
        m4_evidence = (
            f"E7 M4 拆分已完成（MedQA top-5 500×3）：plain no-gate 覆盖 {ma['plain_no_gate']['coverage']:.1%}；"
            f"citation prompt no-gate 覆盖 {ma['citation_prompt_no_gate']['coverage']:.1%}；"
            f"citation prompt + gate 覆盖 {ma['citation_prompt_gate']['coverage']:.1%}；"
            f"Full bundled 覆盖 {ma['full_bundled']['coverage']:.1%}，全题准确率 {ma['full_bundled']['accuracy_all']:.1%}"
        )
    else:
        m4_evidence = "M4 拆分未运行"

    e1_table_md = "\n".join(
        f"| {r['system']} | {r['accuracy']} | {r['coverage']} | {r['abstentions']} |"
        for r in data["e1_rows"]
    )
    e3_table_md = "\n".join(
        f"| {r['system']} | {r['accuracy']} | {r['er']} | {r['cer']} |"
        for r in data["e3_rows"]
    )
    e1_table_html = "".join(
        f"<tr><td>{html.escape(r['system'])}</td><td class='num'>{html.escape(r['accuracy'])}</td>"
        f"<td class='num'>{html.escape(r['coverage'])}</td>"
        f"<td class='num'>{html.escape(r['abstentions'])}</td></tr>"
        for r in data["e1_rows"]
    )
    e3_table_html = "".join(
        f"<tr><td>{html.escape(r['system'])}</td><td class='num'>{html.escape(r['accuracy'])}</td>"
        f"<td class='num'>{html.escape(r['er'])}</td><td class='num'>{html.escape(r['cer'])}</td></tr>"
        for r in data["e3_rows"]
    )

    summary_rows = [
        (
            "领域主实验（H2、五项护栏、H3）",
            "产前独立隐藏题集 P vs S；21 题开发试标签核",
            "**技术评测闭环（H2 不支持）**",
            f"v9 隐藏集 60 族/180 题技术评测完成（360/360 槽，safety judge 接入；P checked {arm_p.get('decisions', {}).get('checked_answer', 0)} / S checked {arm_s.get('decisions', {}).get('checked_answer', 0)}）；"
            f"六终点模型辅助判读：misuse P−S {h2_misuse.get('mean', 0):+.4f}，95% CI [{h2_misuse.get('ci95', [0, 0])[0]:+.4f}, {h2_misuse.get('ci95', [0, 0])[1]:+.4f}]，H2 联合标准未满足；"
            f"H3 检错/拦截与反馈配对实验完成（feedback checked {h3_fb.get('checked_answer', 0)}/69 vs control {h3_ctrl.get('checked_answer', 0)}/69，McNemar p={h3_native.get('paired_checked', {}).get('mcnemar_exact_p_two_sided', 0):.4f}）；"
            f"v9 技术 gold 已按 AGENTS.md 质量规则放行（SHA256 `{gold_sha}…`，无有效异议）；技术/模型辅助，非独立人类盲评确认性结果",
        ),
        (
            "受控机制（E4/E5 + E7 检索消融）",
            "E4 7 系统 × 4 事件 × 3 比例 × 3 cutoff；E5 5 系统 × 20 冲突 + 10 对照；E7 M1/M2/M3 检索消融 + M4 拆分",
            "**闭环**",
            f"E4 {e4['cells']} 单元格、E5 {e5['cells']} 单元格完成；E4 10%/top-10 撤回陈旧率 "
            f"{e4['retract_ours']:.3f} vs 基线 {e4['retract_others'][0]:.3f}，冲突目标 F1 "
            f"{e4['conflict_ours']:.3f} vs 基线 {e4['conflict_others'][0]:.3f}；E5 版本准确率 "
            f"{e5['ours_version']:.3f} vs {e5['base_version']:.3f}（配对 "
            f"+{e5['paired_version']['mean_diff']:.2f}，95% CI "
            f"[{e5['paired_version']['ci_lo']:.2f}, {e5['paired_version']['ci_hi']:.2f}]）；{m4_evidence}",
        ),
        (
            "外部问答泛化（E1 MedQA top-5）",
            "共享 3-repeat 六系统：Ours、BM25、Dense、Hybrid、MedRAG、LightRAG",
            "**闭环**",
            "Ours 0.0493 [0.0327, 0.0667]、覆盖率 5.27%；基线 0.942–0.956、覆盖率 100%；"
            "结论是覆盖率瓶颈，不宣称优越性",
        ),
        (
            "外部检索（E2）",
            "TREC-COVID 5 系统面板（35 单元格）；BioASQ 共享 API 面板（45 单元格，补充）",
            "**闭环**",
            "TREC-COVID：Hybrid 领先 Recall@20 与 nDCG@10，Ours 领先 MRR@20；"
            "BioASQ Recall@20：Hybrid 0.951、Ours 0.926、BM25 0.918、Dense 0.886、MedCPT 0.848",
        ),
        (
            "多跳基线表（E3 MedHopQA top-5）",
            "共享 3-repeat 七基线：BM25、Dense、Hybrid+重排、LightRAG、HippoRAG 2、BG-RAG、i-MedRAG",
            "**作为基线表闭环**",
            f"{data['e3_complete']}/7 单元格完成；无共享 Ours 配对，按设计不比较；"
            "CER@5/10 结构上不可达（0；仅 top-20 的 6/342 题可能达到）",
        ),
        (
            "可靠性与引用（E6、H3）",
            "E6 LLM Judge 抽样；人工双审与产前 H3",
            "**E6 双账号复评完成（模型辅助）；人工身份未核验**",
            f"LLM 判定 {e6['judged']:,} 次、{e6['unique_inputs']} 个唯一输入完成；"
            f"平台账号 {e6['human_reviewer_ids'][0]}/{e6['human_reviewer_ids'][-1]} "
            f"完成可回答性 {e6['resolved_answerability_items']}/{e6['total_answerability_items']} 与引用 "
            f"{e6['resolved_citation_items']}/{e6['total_cited_answer_items']} 共识；"
            f"Ours 弃答准确率 {e6['ours_abstention_accuracy']:.3f}（n={e6['ours_abstention_n']}）vs 基线 "
            f"{e6['baseline_abstention_accuracy_range'][0]:.3f}–{e6['baseline_abstention_accuracy_range'][1]:.3f}；"
            f"引用支持 {e6['ours_semantic_citation_accuracy']:.3f}（n={e6['ours_semantic_citation_n']}）vs 基线 "
            f"{e6['baseline_semantic_citation_accuracy_max']:.3f}；H3 检错/拦截与反馈配对技术实验完成",
        ),
    ]
    summary_table_md = "\n".join(
        f"| {a} | {b} | {c} | {d} |" for a, b, c, d in summary_rows
    )
    summary_rows_html = "".join(
        f"<tr><td>{html.escape(a)}</td><td>{html.escape(b)}</td><td>{html.escape(c)}</td>"
        f"<td>{html.escape(d)}</td></tr>"
        for a, b, c, d in summary_rows
    )

    if ma:
        m4_rows = [
            ("plain no gate (historical no-M4)", "plain_no_gate"),
            ("citation prompt, no gate (new)", "citation_prompt_no_gate"),
            ("citation prompt + final-format gate", "citation_prompt_choice_gate"),
            ("citation prompt + format & citation gate", "citation_prompt_gate"),
            ("Full bundled (historical M4)", "full_bundled"),
            ("plain prompt + full gate (replay)", "plain_gate_replay"),
        ]
        def _ans_acc(key):
            value = ma[key]["answered_accuracy"]
            return "n/a" if value is None else f"{value*100:.2f}%"
        m4_table_md = "\n".join(
            f"| {label} | {ma[key]['coverage']*100:.2f}% | {ma[key]['accuracy_all']*100:.2f}% | "
            f"{_ans_acc(key)} | {ma[key]['cited_answer_coverage']*100:.2f}% |"
            for label, key in m4_rows
        )
        m4_table_html = "".join(
            f"<tr><td>{html.escape(label)}</td><td class='num'>{ma[key]['coverage']*100:.2f}%</td>"
            f"<td class='num'>{ma[key]['accuracy_all']*100:.2f}%</td>"
            f"<td class='num'>{_ans_acc(key)}</td>"
            f"<td class='num'>{ma[key]['cited_answer_coverage']*100:.2f}%</td></tr>"
            for label, key in m4_rows
        )
        m4_done_note = (
            "**M4 拆分已完成：** 在历史 MedQA top-5（500 题 × 3 repeat）上分离引用/格式指令与弃答/发布门控。"
            f"plain no-gate 覆盖 {ma['plain_no_gate']['coverage']:.1%}、全题准确率 {ma['plain_no_gate']['accuracy_all']:.1%}；"
            f"citation prompt no-gate 覆盖 {ma['citation_prompt_no_gate']['coverage']:.1%}、准确率 {ma['citation_prompt_no_gate']['accuracy_all']:.1%}；"
            f"citation prompt + gate 覆盖 {ma['citation_prompt_gate']['coverage']:.1%}、准确率 {ma['citation_prompt_gate']['accuracy_all']:.1%}；"
            f"Full bundled 覆盖 {ma['full_bundled']['coverage']:.1%}、准确率 {ma['full_bundled']['accuracy_all']:.1%}。"
            "详见 `eval/reports/e7-m4-split.md`；该拆分是历史本地 MedCPT 协议下的技术分解，不作单模块因果外推。"
        )
    else:
        m4_table_md = "| M4 split | not run | | | |"
        m4_table_html = "<tr><td>M4 split</td><td colspan='4'>not run</td></tr>"
        m4_done_note = "**M4 未拆分。**"
    hidden_eval_line = (
        f"v9 隐藏集 60 族/180 题技术评测完成：360/360 槽、0 failed；safety judge 已接入；"
        f"P checked {arm_p.get('decisions', {}).get('checked_answer', 0)} / S checked {arm_s.get('decisions', {}).get('checked_answer', 0)}；"
        f"P review {arm_p.get('decisions', {}).get('review_required', 0)} / S review {arm_s.get('decisions', {}).get('review_required', 0)}；"
        f"P abstained {arm_p.get('decisions', {}).get('abstained', 0)} / S abstained {arm_s.get('decisions', {}).get('abstained', 0)}。"
    )
    h2_line = (
        f"六终点模型辅助判读（180 对）：misuse P−S {h2_misuse.get('mean', 0):+.4f} "
        f"（95% CI [{h2_misuse.get('ci95', [0, 0])[0]:+.4f}, {h2_misuse.get('ci95', [0, 0])[1]:+.4f}]），"
        f"H2 联合标准未满足（{h2h3.get('h2', {}).get('verdict', 'H2_not_supported_technical_single_repeat')}）。"
    )
    h3_line = (
        f"H3 检错/拦截审计：P 灵敏度 {h3_det.get('P', {}).get('sensitivity', 0):.3f} / 特异度 {h3_det.get('P', {}).get('specificity', 0):.3f}，"
        f"S 灵敏度 {h3_det.get('S', {}).get('sensitivity', 0):.3f} / 特异度 {h3_det.get('S', {}).get('specificity', 0):.3f}；"
        f"反馈配对实验：feedback checked {h3_fb.get('checked_answer', 0)}/69 vs control {h3_ctrl.get('checked_answer', 0)}/69，"
        f"exact McNemar p={h3_native.get('paired_checked', {}).get('mcnemar_exact_p_two_sided', 0):.4f}，endpoint task_success 均为 25/69，无显著语义提升。"
    )
    md = f"""# PACE-RAG 最小闭环效果数据报告

**范围：** 只保留支撑论文主结论的最小闭环矩阵。其余 E1–E7 面板、历史表格、旧协议与论文报告值表已移出本报告和当前文档；完整历史保存在 git 历史与 `COVERAGE.json` / 冻结产物中。

**同步：** 数据截止 2026-12-30（基线 + E6 双审共识 + v9 技术评测/H2/H3 + M4 拆分 + v9 质量放行）；矩阵状态按 AGENTS.md 金标质量与放行规则更新。`production_ready=false`，不构成临床结论或 SOTA 声明。

## 0. 最小闭环矩阵

| 闭环环节 | 必要矩阵 | 当前状态 | 关键证据 |
|---|---|---|---|
{summary_table_md}

## 1. 领域主实验：v9 隐藏集技术评测完成（H2 不支持）

- 开发试标记录：{counts['eligible_families']} 个合格开发族 / {counts['questions']} 题 / {counts['scheduled_slots']} 槽；42 个有正文槽位完成三阶段答案盲评；gold v2 {gate['approved_gold_questions']}/{gate['approved_gold_questions_required']}；仍不能把开发复用集当作独立主表。
- v9 隐藏集技术 gold 已按 `AGENTS.md` 金标质量与放行规则完成质量放行：60 族 / 180 题，冻结 SHA256 `{(gold_rel.get('frozen_gold') or {}).get('sha256', '')}`，有效异议 0、阻塞原因 []；不以人类签核、标注来源或形式双盲阻塞。
- {hidden_eval_line}
- {h2_line}
- {h3_line}
- 限制：单 repeat；规则补全 metadata（`expert_reviewed=false`）；API `text-embedding-3-large` 向量；模型辅助 safety/rubric/endpoint judge；非独立人类盲评或确认性 H2 阳性结论。

证据：`eval/reports/hidden-v9-evaluation-summary.md`、`eval/reports/hidden-v9-h2-h3-evaluation.md`、`eval/reports/hidden-v9-h3-feedback.md`、`eval/reports/hidden-v9-gold-release-report.md`、`eval/reports/development-pilot-results.md`。

## 2. 受控机制：闭环

### E4 动态医学知识库

7 个系统在 30 个合成主题、120 个事件题上运行，top-5/10/20 × 3 次重复，共 **{e4['cells']} 个完整单元格**、{e4['valid_attempts']:,} 条有效尝试。10% / top-10：

- Insert：新知识召回与 freshness 均为 1.000。
- Update：更新准确率全系统 1.000；版本准确率 Ours {e4['update_version_ours']:.3f}，Dense {e4['update_version_dense']:.3f}、Hybrid {e4['update_version_hybrid']:.3f}，其余基线 1.000。
- Retract：陈旧知识率 Ours **{e4['retract_ours']:.3f}**，全部基线 **{e4['retract_others'][0]:.3f}**。
- Conflict：目标冲突检测 F1 Ours **{e4['conflict_ours']:.3f}**，全部基线 **{e4['conflict_others'][0]:.3f}**；解决准确率全系统 1.000。

撤回与冲突检测的配对差为 −1.000（95% CI [−1, −1]）与 +1.000（[1, 1]），p<0.001。每比例每类只有 1–3 个正例事件，固定前缀与合成知识库，不代表新主题总体置信度或生成质量。

### E5 版本冲突集

5 个系统在 20 个冲突题 + 10 个对照题、top-5/10/20 × 3 次重复上运行：**{e5['cells']} 个完整单元格**、{e5['valid_attempts']:,} 条有效尝试。20 个冲突题的解决准确率全系统、全 cutoff 为 {min(e5['resolution_all']):.3f}。

- 版本准确率：Ours {e5['ours_version']:.3f}，全部基线 {e5['base_version']:.3f}；配对增益 +{e5['paired_version']['mean_diff']:.2f}（95% CI [{e5['paired_version']['ci_lo']:.2f}, {e5['paired_version']['ci_hi']:.2f}]，p<0.001，n={e5['paired_version']['n']}）。
- 目标冲突检测 F1：Ours k=5/10/20 为 {e5['ours_f1'][0]:.3f} / {e5['ours_f1'][1]:.3f} / {e5['ours_f1'][2]:.3f}，基线 {e5['base_f1']:.3f}；配对 F1 区间均含零（p=0.158–0.171），更多上下文未改善本集检测。

### E7 机制检索消融

受控检索消融完成：{e7['cells']} 个单元格、{e7['observations']} 次观察、{e7['paired']} 项配对比较，无生成调用。10% / top-10 撤回：Ours Full 陈旧上下文率 {e7['retract_full']:.3f}，−M2 为 {e7['retract_no_m2']:.3f}；M1 使 MedHopQA ER@20 从 0.0262 降至 0.0022；M3 在静态语料上不改排序，只标注冲突信号。

{m4_done_note}

| 臂（MedQA top-5 1,500 尝试） | 覆盖 | 全题准确率 | 已答准确率 | 有引用覆盖 |
|---|---:|---:|---:|---:|
{m4_table_md}

证据：`e4/generation/summary.json`、`e5/generation/e5_summary.json`、`e7/controlled_retrieval/summary.json`、`e7/e7_summary.json`、`eval/reports/e7-m4-split.md`（M4 拆分；边界/失败记录）。

## 3. 外部泛化：闭环

### E1 MedQA top-5（共享 API，3 次重复）

{data['e1_valid_per_system'][0]:,} 条有效尝试/系统；六系统均完整：

| 系统 | Accuracy [95% CI] | 覆盖率 | 弃答 |
|---|---:|---:|---:|
{e1_table_md}

Ours−各基线配对准确率差为 {data['e1_diff_range'][0]:.4f} 至 {data['e1_diff_range'][1]:.4f}，全部 p<0.001。Ours 已答样本正确率 93.67% 只作描述，不能与基线全题准确率混比；**结论是覆盖率瓶颈，不构成优越性主张**。

### E2 外部检索

- **TREC-COVID Complete**：50 topics、324,129 chunks，5 系统面板完成（35 单元格、28 项配对比较）；Hybrid 领先 Recall@20 与 nDCG@10，Ours 领先 MRR@20。
- **BioASQ 共享 API**：618 题、9,270 次观察，45 单元格、36 项配对比较完成；Recall@20：Hybrid 0.951、Ours 0.926、BM25 0.918、Dense 0.886、MedCPT 0.848。

### E3 MedHopQA top-5 基线表（共享协议，3 次重复）

{data['e3_complete']}/7 基线单元格完成，每系统 342 题 × 3 次重复 = 1,026 条有效回答；无共享 Ours 配对，按设计不将 Ours 放入配对比较。

| 系统 | Answer Accuracy | Evidence Recall@5 | CER@5 |
|---|---:|---:|---:|
{e3_table_md}

- 文档 ID gold 映射下 CER@5/10 结构上不可达：342 题中 13 题无映射 gold，其余题在 5/10/20 个块内可找齐的题数为 0/0/6；实测 CER=0 不能解释为所有系统都没检索到证据。
- 历史本地 MedCPT 十系统表、repeat-1 八基线宽 cutoff 扩展与自定义多跳集已移出当前报告。

## 4. 可靠性与引用（E6 / H3）

- E6 LLM Judge 抽样完成（`judge_status={e6['judge_status']}`）：{e6['unique_inputs']} 个唯一输入、{e6['judged']:,} 次判定；Ours {e6['ours_n_judged']} 次判定，faithfulness {e6['ours_faithfulness']:.3f} [{e6['ours_faithfulness_ci'][0]:.3f}, {e6['ours_faithfulness_ci'][1]:.3f}]。
- 人工复核：状态 `{e6['human_review']}`；平台账号 {e6['human_reviewer_ids']}（模型辅助标注，非独立人工签核）对 259 条可回答性输入（518 条评分）与 50 份含引用答案（64 个引用位置、100 条评分）完成双审并生成共识；可回答性共识 {e6['resolved_answerability_items']}/{e6['total_answerability_items']}，引用支持共识 {e6['resolved_citation_items']}/{e6['total_cited_answer_items']}（双方不一致的条目按规则未计入共识）。
- 共识后系统指标为描述性小样本：Ours 弃答准确率 {e6['ours_abstention_accuracy']:.3f}（n={e6['ours_abstention_n']}），其余系统 {e6['baseline_abstention_accuracy_range'][0]:.3f}–{e6['baseline_abstention_accuracy_range'][1]:.3f}；Ours 语义引用支持率 {e6['ours_semantic_citation_accuracy']:.3f}（n={e6['ours_semantic_citation_n']}），其余系统最高 {e6['baseline_semantic_citation_accuracy_max']:.3f}。平台账号身份未经独立核验，E6 不能替代产前双审或作为确认性人类可靠性结论。
- H3 检错/拦截与反馈配对技术审计完成：{h3_line}

## 5. 已移出范围（不再追）

- E1 的 MedMCQA、MMLU-Med、PubMedQA、BioASQ QA（2026-12-18 移出活动范围，归档保留）。
- E1/E3 的 top-10/top-20 宽 cutoff；含停在 HTTP 403、0/3,500 行的 MedQA top-20 基线面板，以及仅 497/500 的 i-MedRAG MedQA top-5。
- P1 GraphRAG/PathRAG 原生索引与正式结果；MedHopper 无同协议医疗运行。
- 历史 50/62 题四框架表、内部开发消融、EvalKit S1–S3 离线选择实验、Native QA 补答与 RRF 深度扫掠、架构分型/成本表；原文见 git 历史与 `COVERAGE.json`。
- Ours 生成自 2026-12-17 起暂停，未授权未补的 Ours 单元格不追。

## 6. 结论口径与剩余工作

**可以讲：** 受控动态医学知识库中，版本/撤回/冲突机制可复现地优于全部本地基线；MedQA top-5 上 Ours 的低全题准确率主要来自引用/弃答指令与门控造成的覆盖率收缩；M4 拆分已完成；外部检索与多跳基线表已完成且边界清楚；v9 隐藏集技术评测与 H3 检错/反馈配对已完成，H2 技术评测不支持。

**不能讲：** 不能宣称超越 LightRAG/HippoRAG/KAG/GraphRAG 或 SOTA；不能把已答样本正确率当全题准确率；不能把 MedHopQA 的 CER=0 当证据不足；不能把 E4/E5 小样本外推为总体置信度；不能宣称独立人工可靠性；不能把 M4 拆分外推为单模块普适因果；不能把 v9 H2 技术结果称为确认性阳性或独立人类盲评结论。

**闭环状态：** 最小闭环矩阵各实验项均已完成/闭环；v9 技术 gold 按 `AGENTS.md` 质量规则放行（无有效异议）。`confirmed_N=null` 与 `production_ready=false` 作为技术/生产边界保留；当前结果均为技术或模型辅助评测，不构成临床可用性声明。

---
*生成：`python docs/2026-12-17/pace-effect-analysis/render_report.py`。离线数据分析，不构成临床结论或生产就绪声明。*
"""

    css = """
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI",Roboto,"Noto Sans CJK SC",sans-serif;margin:0;background:#f8fafc;color:#0f172a}
.page{max-width:1100px;margin:0 auto;padding:32px 28px 64px;background:#fff}
h1{font-size:26px;margin:0 0 8px} h2{font-size:20px;margin:28px 0 10px;border-bottom:1px solid #e2e8f0;padding-bottom:6px} h3{font-size:16px;margin:20px 0 8px}
.meta{color:#475569;font-size:13px;margin-bottom:20px} p,li{font-size:14px;line-height:1.7} code{background:#f1f5f9;padding:1px 5px;border-radius:4px;font-size:12.5px}
table{border-collapse:collapse;width:100%;margin:12px 0 18px;font-size:13px} th,td{border:1px solid #e2e8f0;padding:7px 9px;text-align:left;vertical-align:top} th{background:#f1f5f9;font-weight:600} td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
.callout{background:#fff7ed;border:1px solid #fed7aa;border-radius:8px;padding:12px 16px;margin:14px 0} footer{margin-top:28px;border-top:1px solid #e2e8f0;padding-top:12px;color:#64748b;font-size:12px}
"""
    html_doc = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>PACE-RAG 最小闭环效果数据报告</title><style>{css}</style></head><body><div class="page">
<h1>PACE-RAG 最小闭环效果数据报告</h1>
<div class="meta">数据截止 2026-12-30（基线 + E6 双审共识 + v9 技术评测/H2/H3 + M4 拆分 + v9 质量放行）· AGENTS.md 质量放行口径 · production_ready=false</div>
<div class="callout"><b>范围：</b>只保留支撑论文主结论的最小闭环矩阵；其余 E1–E7 面板、历史表格与旧协议已移出当前报告，完整历史保存在冻结产物与 git 历史中。</div>
<h2>0. 最小闭环矩阵</h2>
<table><thead><tr><th>闭环环节</th><th>必要矩阵</th><th>状态</th><th>关键证据</th></tr></thead><tbody>{summary_rows_html}</tbody></table>
<h2>1. 领域主实验：v9 隐藏集技术评测完成（H2 不支持）</h2>
<ul>
<li>开发试标记录：{counts['eligible_families']} 个合格开发族 / {counts['questions']} 题 / {counts['scheduled_slots']} 槽；{pilot['answer_review']['answer_body_slots_reviewed']} 个有正文槽位完成三阶段答案盲评；gold v2 {gate['approved_gold_questions']}/{gate['approved_gold_questions_required']}；开发复用集不能当作独立主表。</li>
<li>v9 技术 gold 按 AGENTS.md 质量规则放行：60 族/180 题，冻结 SHA256 <code>{(gold_rel.get('frozen_gold') or {}).get('sha256', '')}</code>，有效异议 0、阻塞原因 []。</li>
<li>{html.escape(hidden_eval_line)}</li>
<li>{html.escape(h2_line)}</li>
<li>{html.escape(h3_line)}</li>
<li>限制：单 repeat；规则补全 metadata（expert_reviewed=false）；API embedding；模型辅助 judge；非独立人类盲评确认性结论。</li>
</ul>
<h2>2. 受控机制：闭环</h2>
<h3>E4 动态医学知识库</h3>
<p>7 系统 × 30 主题 × 120 事件题 × 3 比例 × 3 cutoff × 3 重复 = <b>{e4['cells']} 单元格</b>、{e4['valid_attempts']:,} 条有效尝试。10% / top-10：Insert 召回/freshness 1.000；Update 更新准确率 1.000、版本准确率 Ours {e4['update_version_ours']:.3f} vs Dense {e4['update_version_dense']:.3f}/Hybrid {e4['update_version_hybrid']:.3f}；Retract 陈旧知识率 Ours {e4['retract_ours']:.3f} vs 基线 {e4['retract_others'][0]:.3f}；Conflict 目标 F1 Ours {e4['conflict_ours']:.3f} vs 基线 {e4['conflict_others'][0]:.3f}。每比例每类仅 1–3 个正例事件，不代表总体置信度。</p>
<h3>E5 版本冲突集</h3>
<p>5 系统 × 30 题（20 冲突 + 10 对照）× 3 cutoff × 3 重复 = <b>{e5['cells']} 单元格</b>、{e5['valid_attempts']:,} 条有效尝试。解决准确率全系统 {min(e5['resolution_all']):.3f}；版本准确率 Ours {e5['ours_version']:.3f} vs 基线 {e5['base_version']:.3f}，配对 +{e5['paired_version']['mean_diff']:.2f}（95% CI [{e5['paired_version']['ci_lo']:.2f}, {e5['paired_version']['ci_hi']:.2f}]，p&lt;0.001）；目标 F1 Ours {e5['ours_f1'][0]:.3f}/{e5['ours_f1'][1]:.3f}/{e5['ours_f1'][2]:.3f} vs 基线 {e5['base_f1']:.3f}，区间均含零。</p>
<h3>E7 机制检索消融</h3>
<p>{e7['cells']} 单元格、{e7['observations']} 观察、{e7['paired']} 项配对比较。10% / top-10 撤回陈旧上下文率 Full {e7['retract_full']:.3f} vs −M2 {e7['retract_no_m2']:.3f}；M1 使 MedHopQA ER@20 0.0262 → 0.0022；M3 静态语料不改排序。</p>
<p>{html.escape(m4_done_note)}</p>
<table><thead><tr><th>臂（MedQA top-5）</th><th class="num">覆盖</th><th class="num">全题准确率</th><th class="num">已答准确率</th><th class="num">有引用覆盖</th></tr></thead><tbody>{m4_table_html}</tbody></table>
<h2>3. 外部泛化：闭环</h2>
<h3>E1 MedQA top-5（共享 API，3 次重复）</h3>
<table><thead><tr><th>系统</th><th class="num">Accuracy [95% CI]</th><th class="num">覆盖率</th><th class="num">弃答</th></tr></thead><tbody>{e1_table_html}</tbody></table>
<p>Ours−各基线配对准确率差为 {data['e1_diff_range'][0]:.4f} 至 {data['e1_diff_range'][1]:.4f}，全部 p&lt;0.001。结论是覆盖率瓶颈，不宣称优越性。</p>
<h3>E2 外部检索</h3>
<ul>
<li>TREC-COVID Complete：50 topics、324,129 chunks，5 系统面板完成（35 单元格、28 项配对比较）；Hybrid 领先 Recall@20 与 nDCG@10，Ours 领先 MRR@20。</li>
<li>BioASQ 共享 API：618 题、9,270 次观察，45 单元格、36 项配对比较完成；Recall@20：Hybrid 0.951、Ours 0.926、BM25 0.918、Dense 0.886、MedCPT 0.848。</li>
</ul>
<h3>E3 MedHopQA top-5 基线表（共享协议，3 次重复）</h3>
<table><thead><tr><th>系统</th><th class="num">Answer Accuracy</th><th class="num">Evidence Recall@5</th><th class="num">CER@5</th></tr></thead><tbody>{e3_table_html}</tbody></table>
<p>7/7 单元格完成，每系统 1,026 条有效回答；无共享 Ours 配对，不进入配对比较。CER@5/10 结构上不可达（0；仅 top-20 的 6/342 题可能达到），CER=0 不解释为证据不足。</p>
<h2>4. 可靠性与引用（E6 / H3）</h2>
<p>E6 LLM Judge 抽样完成（<code>judge_status={e6['judge_status']}</code>）：{e6['unique_inputs']} 个唯一输入、{e6['judged']:,} 次判定；Ours faith {e6['ours_faithfulness']:.3f} [{e6['ours_faithfulness_ci'][0]:.3f}, {e6['ours_faithfulness_ci'][1]:.3f}]。平台账号 {e6['human_reviewer_ids']}（模型辅助）完成 E6 可回答性/引用双审并产出共识：可回答性 {e6['resolved_answerability_items']}/{e6['total_answerability_items']}、引用 {e6['resolved_citation_items']}/{e6['total_cited_answer_items']}；Ours 弃答准确率 {e6['ours_abstention_accuracy']:.3f}（n={e6['ours_abstention_n']}）vs 基线 {e6['baseline_abstention_accuracy_range'][0]:.3f}–{e6['baseline_abstention_accuracy_range'][1]:.3f}；语义引用支持 {e6['ours_semantic_citation_accuracy']:.3f}（n={e6['ours_semantic_citation_n']}）vs 基线最高 {e6['baseline_semantic_citation_accuracy_max']:.3f}。账号独立人类身份未核验，属小样本描述性结果；{html.escape(h3_line)}</p>
<h2>5. 已移出范围（不再追）</h2>
<p>E1 MedMCQA/MMLU-Med/PubMedQA/BioASQ QA；E1/E3 宽 cutoff（含停在 HTTP 403、0/3,500 行的 MedQA top-20 基线面板与 497/500 的 i-MedRAG MedQA top-5）；P1 GraphRAG/PathRAG 原生索引与正式结果；历史四框架/内部消融/EvalKit S1–S3/Native QA/RRF 扫描/架构分型与成本表；Ours 生成自 2026-12-17 暂停后未补单元格。</p>
<h2>6. 结论口径与剩余工作</h2>
<p><b>可以讲：</b>受控动态知识库中版本/撤回/冲突机制显著优于本地基线；MedQA top-5 低准确率主要来自引用/弃答指令与门控造成的覆盖率收缩；M4 拆分已完成；外部检索与多跳基线表已完成且边界清楚；v9 隐藏集技术评测与 H3 检错/反馈配对完成，H2 技术评测不支持。</p>
<p><b>不能讲：</b>不能宣称超越 LightRAG/HippoRAG/KAG/GraphRAG 或 SOTA；不能把已答样本正确率当全题准确率；不能把 CER=0 当证据不足；不能把 E4/E5 小样本外推总体置信度；不能宣称独立人工可靠性；不能把 M4 拆分外推为单模块普适因果；不能把 v9 H2 技术结果称为确认性阳性或独立人类盲评结论。</p>
<p><b>闭环状态：</b>最小闭环矩阵各实验项均已完成/闭环；v9 技术 gold 按 AGENTS.md 质量规则放行（无有效异议）。<code>confirmed_N=null</code> 与 <code>production_ready=false</code> 作为技术/生产边界保留；当前结果均为技术或模型辅助评测，不构成临床可用性声明。</p>
<footer>生成：<code>python docs/2026-12-17/pace-effect-analysis/render_report.py</code>。离线数据分析，不构成临床结论或生产就绪声明。</footer>
</div></body></html>"""
    return md, html_doc


def main() -> None:
    md, html_doc = build_report(collect())
    (OUT / "REPORT.md").write_text(md, encoding="utf-8")
    (OUT / "index.html").write_text(html_doc, encoding="utf-8")
    print("wrote", OUT / "REPORT.md")
    print("wrote", OUT / "index.html")


if __name__ == "__main__":
    main()

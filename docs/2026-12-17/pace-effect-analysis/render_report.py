#!/usr/bin/env python3
"""Render the PACE-RAG effect data-analysis report from frozen benchmark artifacts.

Outputs:
  figures/fig01_coverage.svg ... fig08_evidence_landscape.svg
  index.html   (self-contained HTML with inline SVG figures)
  REPORT.md    (Markdown version referencing figures/)
"""
from __future__ import annotations

import json
from pathlib import Path

import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from matplotlib import font_manager as fm
from matplotlib.colors import LinearSegmentedColormap
from matplotlib.patches import Rectangle

ROOT = Path(__file__).resolve().parents[3]
OUT = Path(__file__).resolve().parent
FIG = OUT / "figures"
FIG.mkdir(parents=True, exist_ok=True)

for p in (
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Regular.ttc",
    "/usr/share/fonts/opentype/noto/NotoSansCJK-Bold.ttc",
):
    if Path(p).exists():
        fm.fontManager.addfont(p)

plt.rcParams.update(
    {
        "font.family": "Noto Sans CJK SC",
        "axes.unicode_minus": False,
        "svg.fonttype": "path",
        "figure.facecolor": "white",
        "axes.facecolor": "white",
        "axes.edgecolor": "#CBD5E1",
        "axes.labelcolor": "#334155",
        "axes.titlecolor": "#0F172A",
        "text.color": "#1F2937",
        "xtick.color": "#475569",
        "ytick.color": "#475569",
        "axes.grid": True,
        "grid.color": "#E2E8F0",
        "grid.linewidth": 0.8,
        "axes.spines.top": False,
        "axes.spines.right": False,
        "savefig.bbox": "tight",
        "savefig.pad_inches": 0.12,
    }
)

C_OURS = "#C2410C"
C_BASE = "#64748B"
C_BASE_LIGHT = "#94A3B8"
C_POS = "#0F766E"
C_NEG = "#B91C1C"
C_BLUE = "#2563EB"
C_AMBER = "#D97706"
C_TEXT = "#1F2937"

LABEL = {
    "bm25": "BM25",
    "dense": "Dense",
    "hybrid": "Hybrid+重排",
    "medcpt": "MedCPT",
    "medrag": "MedRAG",
    "imedrag": "i-MedRAG",
    "lightrag": "LightRAG",
    "hipporag2": "HippoRAG 2",
    "bgrag": "BG-RAG",
    "ours": "Ours Full",
}


def read_json(rel: str):
    with open(ROOT / rel, encoding="utf-8") as f:
        return json.load(f)


def save(fig, name: str) -> str:
    path = FIG / name
    fig.savefig(path, format="svg")
    plt.close(fig)
    return name


def clean_ax(ax):
    ax.spines["left"].set_color("#CBD5E1")
    ax.spines["bottom"].set_color("#CBD5E1")
    ax.tick_params(length=3)


# ---------------------------------------------------------------------------
# Figure 1 — evaluation coverage ledger
# ---------------------------------------------------------------------------
def fig01_coverage():
    groups = [
        ("E1 MIRAGE\n本地 6 系统面板", ["k=5", "k=10", "k=20"], [(26, 30), (7, 30), (7, 30)]),
        ("E3 MedHopQA\n本地 5 系统面板", ["k=5", "k=10", "k=20"], [(5, 5), (1, 5), (1, 5)]),
        ("E3 自建多跳\n本地 5 系统面板", ["k=5", "k=10", "k=20"], [(5, 5), (5, 5), (5, 5)]),
        ("E7 QA 消融\n5 变体 × 7 数据集", ["k=5", "k=10", "k=20"], [(34, 35), (34, 35), (34, 35)]),
    ]
    rows = []
    for scope, cutoffs, counts in groups:
        for c, (done, total) in zip(cutoffs, counts):
            rows.append((scope, c, done, total))
    rows = rows[::-1]

    fig, ax = plt.subplots(figsize=(13.5, 6.4))
    y = np.arange(len(rows))
    for yi, (scope, c, done, total) in zip(y, rows):
        miss = total - done
        ax.barh(yi, done, color=C_POS, height=0.62, zorder=2)
        ax.barh(yi, miss, left=done, color="#E2E8F0", height=0.62, zorder=2)
        pct = 100 * done / total
        txt_color = "white" if done / total > 0.28 else "#0F172A"
        ax.text(float(done / 2), float(yi), f"{done}", ha="center", va="center", color=txt_color, fontsize=9.5, fontweight="bold")
        ax.text(float(total + 0.5), float(yi), f"{done}/{total} ({pct:.0f}%)", ha="left", va="center", fontsize=9, color="#334155")
    ax.set_yticks(y)
    ax.set_yticklabels([f"{r[0].replace(chr(10), ' · ')} — {r[1]}" for r in rows], fontsize=9)
    ax.set_xlim(0, 43)
    ax.set_xlabel("完整单元格数（每格 = 3 次重复全部有效）")
    ax.set_title("实验矩阵完整单元格覆盖：本地历史协议（未补全项仍为已知缺口）", loc="left", fontsize=13, fontweight="bold")
    ax.grid(axis="y", visible=False)
    ax.grid(axis="x", linestyle="--", alpha=0.6)
    ax.tick_params(axis="y", length=0)
    fig.text(
        0.01,
        -0.02,
        "来源：eval/benchmark/medical/results/BENCHMARK_REPORT.md（Generation cutoff coverage）。共享 API E1 MedQA top-5 优先面板 6/6 完整；其余共享面板与宽 cutoff 未全量。",
        fontsize=8.5,
        color="#64748B",
    )
    clean_ax(ax)
    return save(fig, "fig01_coverage.svg")


# ---------------------------------------------------------------------------
# Figure 2 — end-to-end accuracy decomposition (accuracy vs accuracy|answered)
# ---------------------------------------------------------------------------
def fig02_end_to_end():
    t = read_json("eval/benchmark/medical/results/THREE_TIER_MATCHED.json")
    fig, axes = plt.subplots(1, 2, figsize=(15.5, 6.2))
    specs = [
        ("mmlu_med", "大组 · MMLU-Med 医学问答（1,079 题共同面板）", 100, 108),
        ("medhopqa", "中组 · QAngaroo MedHop 多跳（342 题）", 42, 48),
    ]
    for ax, (key, title, xcap, xlim) in zip(axes, specs):
        sysd = t["panels"][key]["systems"]
        acc_key = "accuracy" if "accuracy" in sysd["ours"] else "answer_accuracy"

        def _acc(s):
            return sysd[s][acc_key]["mean"]

        order = ["ours"] + sorted([s for s in sysd if s != "ours"], key=_acc, reverse=True)
        y = np.arange(len(order))
        for i, s in enumerate(order):
            v = sysd[s]
            ci = v[acc_key]
            acc = ci["mean"] * 100
            aw = v["accuracy_when_answered"] * 100
            cov = v["coverage"] * 100
            lo = (ci["mean"] - ci["lo"]) * 100
            hi = (ci["hi"] - ci["mean"]) * 100
            is_ours = s == "ours"
            col = C_OURS if is_ours else C_BASE
            ax.barh(i, acc, color=col, alpha=0.88 if is_ours else 0.5, height=0.6, zorder=2)
            ax.errorbar(acc, i, xerr=[[lo], [hi]], fmt="none", ecolor=C_TEXT, elinewidth=1.1, capsize=3, zorder=4)
            ax.scatter(
                aw,
                i,
                marker="D",
                s=74,
                facecolor="white",
                edgecolor=C_OURS if is_ours else C_BASE,
                linewidth=1.7,
                zorder=5,
            )
            if is_ours:
                ax.plot([acc, aw], [i, i], linestyle=(0, (3, 3)), color=C_OURS, lw=1.5, zorder=3)
                if key == "mmlu_med":
                    ax.annotate(
                        f"端到端准确率 {acc:.2f}%（弃答计错）\n覆盖 {cov:.2f}% → 作答样本正确率 {aw:.2f}%",
                        xy=(aw, i),
                        xytext=(20, 0.02),
                        va="center",
                        fontsize=9,
                        color=C_OURS,
                        bbox=dict(boxstyle="round,pad=0.38", facecolor="#FFF7ED", edgecolor="#FDBA74"),
                        arrowprops=dict(arrowstyle="->", color=C_OURS, lw=1.1, connectionstyle="arc3,rad=-0.15"),
                    )
                else:
                    ax.annotate(
                        f"端到端 {acc:.2f}%\n覆盖 {cov:.2f}% → 作答正确率 {aw:.2f}%",
                        xy=(aw, i),
                        xytext=(19, 0.25),
                        va="center",
                        fontsize=8.6,
                        color=C_OURS,
                        bbox=dict(boxstyle="round,pad=0.35", facecolor="#FFF7ED", edgecolor="#FDBA74"),
                        arrowprops=dict(arrowstyle="->", color=C_OURS, lw=1.1, connectionstyle="arc3,rad=-0.15"),
                    )
            else:
                ax.text(2.0 if xlim > 60 else 0.8, i, f"{acc:.1f}", ha="left", va="center", fontsize=8.2, color="white")
        ax.set_yticks(y)
        ax.set_yticklabels([LABEL[s] for s in order], fontsize=9.5)
        ax.invert_yaxis()
        ax.set_xlim(0, xlim)
        ax.set_xlabel("准确率 (%)")
        ax.set_title(title, loc="left", fontsize=12.5, fontweight="bold")
        ax.grid(axis="y", visible=False)
        ax.grid(axis="x", linestyle="--", alpha=0.55)
        ax.tick_params(axis="y", length=0)
        clean_ax(ax)
    from matplotlib.lines import Line2D
    from matplotlib.patches import Patch

    handles = [
        Patch(facecolor=C_OURS, alpha=0.88, label="Ours：端到端准确率"),
        Patch(facecolor=C_BASE, alpha=0.5, label="基线：端到端准确率"),
        Line2D([0], [0], marker="D", color="none", markerfacecolor="white", markeredgecolor=C_BASE, markersize=7, label="作答样本正确率（仅已作答）"),
    ]
    fig.legend(handles=handles, loc="upper center", ncol=3, frameon=False, fontsize=9, bbox_to_anchor=(0.5, 1.03))
    fig.text(
        0.01,
        -0.02,
        "来源：eval/benchmark/medical/results/THREE_TIER_MATCHED.json；顶部 1,079 题为 10 系统共同完成面板。Ours 作答样本正确率为描述性数值，不能与全题覆盖基线直接混比。",
        fontsize=8.5,
        color="#64748B",
    )
    fig.tight_layout(rect=(0, 0.02, 1, 0.95))
    return save(fig, "fig02_end_to_end.svg")


# ---------------------------------------------------------------------------
# Figure 3 — shared-protocol E1 MedQA top-5 paired contrasts + abstention
# ---------------------------------------------------------------------------
def fig03_shared_e1():
    d = read_json(
        "eval/benchmark/medical/results/shared_api_qa/"
        "b007e26413214ae5b4d728ccd76d43dd1dc28824c3d7398b05794a6dcf3a78d7/"
        "e1/medqa_baseline_extension/e1_summary.json"
    )
    cells = d["cells"]
    paired = d["paired_ours_minus_baseline"]
    ours = cells["ours|medqa|k5"]
    n_att = ours["n_valid_attempts"]
    n_abs = ours["n_abstentions"]
    n_ans = n_att - n_abs

    fig = plt.figure(figsize=(15, 5.9))
    gs = fig.add_gridspec(1, 2, width_ratios=[2.35, 1], wspace=0.12)
    ax = fig.add_subplot(gs[0, 0])
    order = ["bm25", "dense", "hybrid", "medrag", "lightrag"]
    y = np.arange(len(order))[::-1]
    for yi, b in zip(y, order):
        p = paired[f"{b}|medqa|k5"]["accuracy"]
        m, lo, hi = p["mean_diff"], p["ci_lo"], p["ci_hi"]
        ax.errorbar(
            m,
            yi,
            xerr=[[m - lo], [hi - m]],
            fmt="o",
            color=C_BASE,
            ecolor=C_BASE,
            elinewidth=1.6,
            capsize=4,
            markersize=7,
            zorder=3,
        )
        ax.text(0.02, yi, f"{m:.3f}  [{lo:.3f}, {hi:.3f}]", va="center", fontsize=9, color="#334155")
    ax.axvline(0, color="#0F172A", lw=1.0, linestyle="--", zorder=1)
    ax.axvline(-0.5, color="#CBD5E1", lw=0.9, linestyle=":", zorder=1)
    ax.set_yticks(y)
    ax.set_yticklabels([LABEL[b] for b in order], fontsize=10)
    ax.set_xlim(-1.05, 0.42)
    ax.set_ylim(-1.05, 4.45)
    ax.set_xlabel("Ours − baseline 配对准确率差（95% bootstrap CI，n=500 题）")
    ax.set_title("共享协议 E1 · MedQA top-5：5 项配对差全部显著为负", loc="left", fontsize=12.5, fontweight="bold")
    ax.text(-0.98, -0.90, "全部 p < 0.001（双侧配对，下限 1e-4）；无反向差异。", fontsize=9, color="#475569")
    ax.grid(axis="y", visible=False)
    ax.tick_params(axis="y", length=0)
    clean_ax(ax)

    ax2 = fig.add_subplot(gs[0, 1])
    ax2.pie(
        [n_abs, n_ans],
        colors=["#E2E8F0", C_POS],
        startangle=90,
        counterclock=False,
        wedgeprops=dict(width=0.34, edgecolor="white", linewidth=1.5),
    )
    ax2.text(0, 0.1, f"{100 * n_ans / n_att:.2f}%", ha="center", va="center", fontsize=20, fontweight="bold", color=C_POS)
    ax2.text(0, -0.16, "答案覆盖率", ha="center", va="center", fontsize=10, color="#475569")
    ax2.set_title("Ours 的 1,500 次有效尝试", fontsize=12.5, fontweight="bold")
    ax2.text(
        0.0,
        -1.28,
        f"弃答 {n_abs:,} 次（{100*n_abs/n_att:.1f}%）\n作答 {n_ans} 次；已答正确率 93.67%（描述性）\n准确率 {100*ours['accuracy']['mean']:.2f}% [95% CI {100*ours['accuracy']['ci_lo']:.2f}–{100*ours['accuracy']['ci_hi']:.2f}%]",
        ha="center",
        va="top",
        fontsize=8.8,
        color="#334155",
        bbox=dict(boxstyle="round,pad=0.45", facecolor="#F8FAFC", edgecolor="#E2E8F0"),
    )
    fig.text(
        0.01,
        -0.06,
        "来源：eval/benchmark/medical/results/shared_api_qa/b007e264.../e1/medqa_baseline_extension/e1_summary.json（共享协议，500 题 × 3 次重复）。",
        fontsize=8.5,
        color="#64748B",
    )
    fig.tight_layout()
    return save(fig, "fig03_shared_e1.svg")


# ---------------------------------------------------------------------------
# Figure 4 — controlled knowledge-update mechanism matrix + E5 independent set
# ---------------------------------------------------------------------------
def fig04_mechanism():
    d4 = read_json("eval/benchmark/medical/results/e4/generation/summary.json")
    d5 = read_json("eval/benchmark/medical/results/e5/generation/e5_summary.json")
    systems = ["ours", "bm25", "dense", "hybrid", "lightrag", "hipporag2", "bgrag"]
    cols = ["Update\n版本准确率", "Retract\n(1 − 陈旧率)", "Conflict\n检测 F1", "Conflict\n解决准确率"]
    lookup = {}
    for c in d4["cells"]:
        if c["ratio"] == 0.1 and c["k"] == 10:
            lookup[(c["system"], c["event_type"])] = c
    vals = np.zeros((len(systems), len(cols)))
    for i, s in enumerate(systems):
        vals[i, 0] = lookup[(s, "update")]["version_accuracy"]
        vals[i, 1] = 1.0 - lookup[(s, "retract")]["stale_knowledge_rate"]
        vals[i, 2] = lookup[(s, "conflict")]["conflict_detection_f1"]
        vals[i, 3] = lookup[(s, "conflict")]["resolution_accuracy"]

    fig = plt.figure(figsize=(15.5, 6.2))
    gs = fig.add_gridspec(1, 2, width_ratios=[1.28, 1], wspace=0.22)
    ax = fig.add_subplot(gs[0, 0])
    cmap = LinearSegmentedColormap.from_list("teal_seq", ["#F8FAFC", "#99F6E4", "#0F766E"])
    ax.imshow(vals, cmap=cmap, vmin=0, vmax=1, aspect="auto")
    for i in range(len(systems)):
        for j in range(len(cols)):
            v = vals[i, j]
            ax.text(j, i, f"{v:.2f}", ha="center", va="center", fontsize=10, fontweight="bold" if i == 0 else "normal", color="white" if v > 0.68 else "#0F172A")
    ax.add_patch(Rectangle((-0.5, -0.5), len(cols), 1, fill=False, edgecolor=C_OURS, linewidth=2.4, zorder=5))
    ax.set_xticks(range(len(cols)))
    ax.set_xticklabels(cols, fontsize=9.5)
    ax.set_yticks(range(len(systems)))
    ax.set_yticklabels([LABEL[s] for s in systems], fontsize=9.5)
    ax.set_title("E4 动态知识库 · 10% 事件 / top-10（7 系统同快照同题）", loc="left", fontsize=12.2, fontweight="bold")
    ax.grid(False)
    ax.tick_params(length=0)
    for lbl in ax.get_yticklabels():
        if lbl.get_text() == "Ours Full":
            lbl.set_color(C_OURS)
            lbl.set_fontweight("bold")
    fig.text(0.012, 0.005, "↑ 越高越好。旧版本/撤回暴露在 Ours 上被机制消除；其余 6 个本地基线（BM25/Dense/Hybrid/LightRAG/HippoRAG 2/BG-RAG）在撤回与冲突检测上均为 1.00→0.00。", fontsize=8.3, color="#64748B")

    ax2 = fig.add_subplot(gs[0, 1])
    sys5 = ["ours", "medrag", "lightrag", "bgrag", "bm25"]
    x = np.arange(len(sys5))
    w = 0.36
    f1 = [d5["cells"][f"{s}|k10"]["conflict_detection_f1"] for s in sys5]
    va = [d5["cells"][f"{s}|k10"]["version_accuracy"] for s in sys5]
    lo5, hi5 = d5["cells"]["ours|k10"]["conflict_detection_f1_ci95"]
    ax2.bar(x - w / 2, f1, width=w, color=[C_OURS if s == "ours" else C_POS for s in sys5], alpha=0.9, label="Conflict 检测 F1")
    ax2.bar(x + w / 2, va, width=w, color=[C_OURS if s == "ours" else C_BLUE for s in sys5], alpha=0.55, label="Version 准确率")
    ax2.errorbar(x[0] - w / 2, f1[0], yerr=[[f1[0] - lo5], [hi5 - f1[0]]], fmt="none", ecolor="#0F172A", capsize=4, lw=1.2)
    for i, (xi, v) in enumerate(zip(x - w / 2, f1)):
        if i == 0:
            continue
        ax2.text(xi, v + 0.04, f"{v:.2f}", ha="center", fontsize=8.4)
    for xi, v in zip(x + w / 2, va):
        ax2.text(xi, v + 0.03, f"{v:.2f}", ha="center", fontsize=8.4, color="#334155")
    ax2.annotate(
        "F1 = 0.17\n95% CI [0, 0.385]",
        xy=(x[0] - w / 2, hi5),
        xytext=(x[0] - w / 2 + 0.62, 0.86),
        fontsize=8.0,
        color=C_OURS,
        ha="left",
        va="center",
        arrowprops=dict(arrowstyle="->", lw=0.9, color=C_OURS),
    )
    ax2.set_xticks(x)
    ax2.set_xticklabels([LABEL[s] for s in sys5], fontsize=9)
    ax2.set_ylim(0, 1.06)
    ax2.set_ylabel("得分")
    ax2.set_title("E5 独立指南冲突集 · top-10（20 冲突 + 10 对照）", loc="left", fontsize=12.2, fontweight="bold")
    from matplotlib.patches import Patch as _Patch
    ax2.legend(
        handles=[
            _Patch(facecolor=C_POS, alpha=0.9, label="Conflict 检测 F1"),
            _Patch(facecolor=C_BLUE, alpha=0.55, label="Version 准确率"),
            _Patch(facecolor=C_OURS, alpha=0.9, label="Ours（高亮橙）"),
        ],
        loc="upper right",
        frameon=False,
        fontsize=8.2,
    )
    ax2.text(0.02, 0.93, "全部系统 Resolution 准确率 = 1.00", transform=ax2.transAxes, fontsize=8.3, color="#475569")
    ax2.grid(axis="x", visible=False)
    for lbl in ax2.get_xticklabels():
        if lbl.get_text() == "Ours Full":
            lbl.set_color(C_OURS)
            lbl.set_fontweight("bold")
    clean_ax(ax2)
    fig.tight_layout(rect=(0, 0.04, 1, 1))
    return save(fig, "fig04_mechanism.svg")


# ---------------------------------------------------------------------------
# Figure 5 — M2 causal ablation
# ---------------------------------------------------------------------------
def fig05_m2():
    cr = read_json("eval/benchmark/medical/results/e7/controlled_retrieval/summary.json")
    fig = plt.figure(figsize=(15.5, 5.6))
    gs = fig.add_gridspec(1, 3, width_ratios=[1.15, 1, 1], wspace=0.32)

    ax = fig.add_subplot(gs[0, 0])
    cats = ["Ours Full", "Ours −M2"]
    new = [10.0, 4.90]
    old = [0.0, 5.10]
    y = [1, 0]
    ax.barh(y, new, color=C_POS, height=0.52)
    ax.barh(y, old, left=new, color=C_NEG, height=0.52)
    for yi, n, o in zip(y, new, old):
        ax.text(n / 2 if n > 0 else 0.2, yi, f"新版 {n:.1f}", ha="center", va="center", color="white", fontsize=10, fontweight="bold")
        if o > 0:
            ax.text(n + o / 2, yi, f"旧版 {o:.1f}", ha="center", va="center", color="white", fontsize=10, fontweight="bold")
        else:
            ax.text(n + 0.25, yi, "旧版 0.0", ha="left", va="center", color=C_NEG, fontsize=9.5)
    ax.set_yticks(y)
    ax.set_yticklabels(cats, fontsize=10)
    ax.set_xlim(0, 12.2)
    ax.set_xlabel("top-10 上下文中的文档块数")
    ax.set_title("更新事件：上下文版本构成", loc="left", fontsize=12, fontweight="bold")
    ax.grid(axis="y", visible=False)
    clean_ax(ax)

    ratios = [0.01, 0.05, 0.1]
    ratio_labels = ["1%", "5%", "10%"]
    variants = [("ours_full", "Ours Full", C_POS), ("ours_no_m2", "Ours −M2", C_NEG)]

    for idx, (task, metric, title) in enumerate(
        [("update", "old_version_in_context", "更新：旧版本进入上下文比例"), ("retract", "stale_context_rate", "撤回：陈旧证据暴露比例")],
        start=1,
    ):
        ax = fig.add_subplot(gs[0, idx])
        for var, lab, col in variants:
            ys = [cr["cells"][f"{task}|{r}|10|{var}"]["metrics"][metric]["mean"] for r in ratios]
            ax.plot(range(3), ys, marker="o", lw=2, ms=7, color=col, label=lab)
            for xi, yi in zip(range(3), ys):
                ax.annotate(f"{yi:.1f}", (xi, yi), textcoords="offset points", xytext=(0, 9 if yi < 0.5 else -16), ha="center", fontsize=8.5, color=col)
        ax.set_xticks(range(3))
        ax.set_xticklabels(ratio_labels)
        ax.set_ylim(-0.12, 1.18)
        ax.set_yticks([0, 0.5, 1.0])
        ax.set_xlabel("事件比例")
        ax.set_title(title, loc="left", fontsize=12, fontweight="bold")
        ax.grid(axis="x", visible=False)
        if idx == 1:
            ax.set_ylabel("比例")
        if idx == 2:
            ax.legend(loc="center right", frameon=False, fontsize=8.5)
        clean_ax(ax)

    fig.text(
        0.01,
        -0.04,
        "来源：eval/benchmark/medical/results/e7/controlled_retrieval/summary.json（k=10，三个事件比例）与 THREE_TIER_EVALUATION.md（top-10 块构成，3 个更新事件）。纯检索消融，无生成调用；Full 与 −M2 的 Version Accuracy 均 1.0，Conflict F1 均 1.0。",
        fontsize=8.5,
        color="#64748B",
    )
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    return save(fig, "fig05_m2.svg")


# ---------------------------------------------------------------------------
# Figure 6 — M4 ablation
# ---------------------------------------------------------------------------
def fig06_m4():
    d = read_json("eval/benchmark/medical/results/e7/e7_summary.json")
    cells = d["cells"]
    paired = d["paired_full_minus_ablation"]

    fig = plt.figure(figsize=(15.5, 5.8))
    gs = fig.add_gridspec(1, 2, width_ratios=[1.25, 1], wspace=0.22)

    ax = fig.add_subplot(gs[0, 0])
    specs = [("mmlu_med", "MMLU-Med\n(n=1089)", 0), ("medhopqa", "MedHopQA\n(n=342)", 1)]
    for ds, lab, yi in specs:
        f = cells[f"ours_full|{ds}|k5"]
        m4 = cells[f"ours_no_m4|{ds}|k5"]
        fm, fl, fh = f["accuracy"]["mean"] * 100, f["accuracy"]["ci_lo"] * 100, f["accuracy"]["ci_hi"] * 100
        mm, ml, mh = m4["accuracy"]["mean"] * 100, m4["accuracy"]["ci_lo"] * 100, m4["accuracy"]["ci_hi"] * 100
        ax.errorbar([fm], [yi + 0.11], xerr=[[fm - fl], [fh - fm]], fmt="o", ms=9, color=C_NEG, capsize=4, lw=1.5)
        ax.errorbar([mm], [yi - 0.11], xerr=[[mm - ml], [mh - mm]], fmt="o", ms=9, color=C_POS, capsize=4, lw=1.5)
        ax.annotate("", xy=(mm, yi - 0.11), xytext=(fm, yi + 0.11), arrowprops=dict(arrowstyle="->", color="#475569", lw=1.5, connectionstyle="arc3,rad=-0.25"))
        p = paired[f"ours_no_m4|{ds}|k5"]["accuracy"]
        delta = -p["mean_diff"] * 100
        ci_lo, ci_hi = -p["ci_hi"] * 100, -p["ci_lo"] * 100
        ax.text(46, yi + 0.02, f"移除 M4：Δ = +{delta:.2f} pp\n95% CI [{ci_lo:.2f}, {ci_hi:.2f}]", ha="center", va="center", fontsize=9.2, color="#334155", bbox=dict(boxstyle="round,pad=0.35", facecolor="#F8FAFC", edgecolor="#E2E8F0"))
        ax.annotate(f"Full {fm:.2f}%", xy=(fm, yi + 0.11), xytext=(0, 15), textcoords="offset points", ha="center", va="bottom", fontsize=8.8, color=C_NEG)
        ax.annotate(f"−M4 {mm:.2f}%", xy=(mm, yi - 0.11), xytext=(8, 0), textcoords="offset points", ha="left", va="center", fontsize=8.8, color=C_POS)
    ax.set_yticks([0, 1])
    ax.set_yticklabels(["MMLU-Med\n(n=1089)", "MedHopQA\n(n=342)"], fontsize=9.5)
    ax.set_xlim(0, 124)
    ax.set_ylim(-0.42, 1.34)
    ax.set_xlabel("准确率 (%)")
    ax.set_title("M4 消融：移除引用/弃答门控后的准确率跃升", loc="left", fontsize=12.2, fontweight="bold")
    ax.grid(axis="y", visible=False)
    clean_ax(ax)

    ax2 = fig.add_subplot(gs[0, 1])
    rows = [
        ("MMLU Full", cells["ours_full|mmlu_med|k5"]),
        ("MMLU −M4", cells["ours_no_m4|mmlu_med|k5"]),
        ("MedHop Full", cells["ours_full|medhopqa|k5"]),
        ("MedHop −M4", cells["ours_no_m4|medhopqa|k5"]),
    ]
    y = np.arange(len(rows))[::-1]
    for yi, (lab, c) in zip(y, rows):
        att = c["n_valid_attempts"]
        abst = c["n_abstentions"]
        answered = att - abst
        ax2.barh(yi, 100 * abst / att, color="#E2E8F0", height=0.55)
        ax2.barh(yi, 100 * answered / att, left=100 * abst / att, color=C_BLUE if "Full" in lab else C_POS, height=0.55)
        if abst == 0:
            ax2.text(98, yi, "无弃答", va="center", ha="right", fontsize=8.4, color="white")
        else:
            ax2.text(2, yi, f"弃答 {100*abst/att:.1f}%", va="center", fontsize=8.6, color="#334155" if abst / att < 0.7 else "#0F172A")
        if answered:
            ax2.text(101, yi, f"作答 {100*answered/att:.2f}%\n({answered:,}/{att:,})", va="center", fontsize=8.3, color=C_BLUE)
        else:
            ax2.text(101, yi, "作答 0%", va="center", fontsize=8.3, color=C_POS)
    ax2.set_yticks(y)
    ax2.set_yticklabels([r[0] for r in rows], fontsize=9.5)
    ax2.set_xlim(0, 128)
    ax2.set_xlabel("尝试占比 (%)")
    ax2.set_title("回答覆盖率：门控把绝大多数尝试变为弃答", loc="left", fontsize=12.2, fontweight="bold")
    ax2.grid(axis="y", visible=False)
    clean_ax(ax2)
    fig.text(
        0.01,
        -0.04,
        "来源：eval/benchmark/medical/results/e7/e7_summary.json（top-5，本地 MedCPT，QAngular 生成 gpt-5-mini）。MedHop 的 ER 在 Full 与 −M4 均为 0.0115：准确率变化来自弃答门控而非检索改善。",
        fontsize=8.5,
        color="#64748B",
    )
    fig.tight_layout(rect=(0, 0.03, 1, 1))
    return save(fig, "fig06_m4.svg")


# ---------------------------------------------------------------------------
# Figure 7 — RRF depth sweep
# ---------------------------------------------------------------------------
def fig07_retrieval():
    d = read_json("docs/2026-12-03/pace-rrf-depth-sweep-v2.json")
    depths = [int(x) for x in d["depths_per_channel"]]
    xs = np.arange(len(depths))
    series = {}
    for ch in ("bm25", "vector", "rrf"):
        series[ch] = {
            "recall": [d["per_depth"][str(dep)]["retrieval_means"][ch]["recall_at_k"] for dep in depths],
            "precision": [d["per_depth"][str(dep)]["retrieval_means"][ch]["source_precision_at_k"] for dep in depths],
            "lexical": [d["per_depth"][str(dep)]["retrieval_means"][ch]["gold_facet_term_recall"] for dep in depths],
        }
    tokens = [d["per_depth"][str(dep)]["selected_context"]["mean_tokens"] for dep in depths]
    colors = {"bm25": C_BASE, "vector": C_BLUE, "rrf": C_OURS}
    names = {"bm25": "BM25", "vector": "向量", "rrf": "RRF（BM25+向量）"}
    idx8 = depths.index(8)

    fig, axes = plt.subplots(2, 2, figsize=(15.5, 9.4))
    for ax, metric, title, ylim in [
        (axes[0, 0], "recall", "检索来源召回（Recall@深度）", (0.80, 1.03)),
        (axes[0, 1], "lexical", "词面分面术语召回（线） + 平均 token（柱）", (0.80, 0.97)),
        (axes[1, 0], "precision", "来源精度（Precision@深度）", (0.08, 0.50)),
    ]:
        for ch in ("bm25", "vector", "rrf"):
            ax.plot(xs, series[ch][metric], marker="o", lw=2.2 if ch == "rrf" else 1.5, ms=5.5, color=colors[ch], label=names[ch])
        ax.axvline(idx8, color="#94A3B8", ls="--", lw=1)
        ax.text(idx8 + 0.12, ylim[1] - 0.02, "默认深度 8", fontsize=8.5, color="#475569", va="top")
        ax.set_xticks(xs)
        ax.set_xticklabels([str(x) for x in depths])
        ax.set_ylim(*ylim)
        ax.set_xlabel("每通道候选深度")
        ax.set_title(title, loc="left", fontsize=11.8, fontweight="bold")
        if metric == "recall":
            ax.legend(loc="lower right", frameon=False, fontsize=8.5)
        if metric == "precision":
            clean_ax(ax)
        else:
            clean_ax(ax)
        clean_ax(ax)

    # twin-axis bars for token cost on lexical panel
    ax_t = axes[0, 1].twinx()
    ax_t.bar(xs, tokens, color="#CBD5E1", alpha=0.45, width=0.55, zorder=0)
    ax_t.set_ylim(0, max(tokens) * 1.45)
    ax_t.set_ylabel("平均 token（柱，右轴）", color="#475569", fontsize=8.8)
    ax_t.tick_params(colors="#475569", labelsize=8)
    ax_t.grid(False)
    ax_t.spines["top"].set_visible(False)

    # depth-8 channel comparison
    ax = axes[1, 1]
    d8 = d["per_depth"]["8"]["retrieval_means"]
    metrics = [("recall_at_k", "Recall"), ("source_precision_at_k", "Precision"), ("gold_facet_term_recall", "词面召回")]
    x = np.arange(len(metrics))
    w = 0.25
    for k, ch in enumerate(("bm25", "vector", "rrf")):
        vals = [d8[ch][m] for m, _ in metrics]
        bars = ax.bar(x + (k - 1) * w, vals, width=w, color=colors[ch], label=names[ch], alpha=0.9 if ch == "rrf" else 0.65)
        for b, v in zip(bars, vals):
            ax.text(b.get_x() + b.get_width() / 2, v + 0.015, f"{v:.2f}", ha="center", fontsize=8.1)
    ax.set_xticks(x)
    ax.set_xticklabels([label for _, label in metrics])
    ax.set_ylim(0, 1.20)
    ax.set_title("深度 8 的三通道代理指标对比", loc="left", fontsize=11.8, fontweight="bold")
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, 1.0), ncol=3, frameon=False, fontsize=7.8)
    ax.grid(axis="x", visible=False)
    clean_ax(ax)

    fig.text(
        0.01,
        -0.015,
        "来源：docs/2026-12-03/pace-rrf-depth-sweep-v2.json（冻结 50 题开发集，无外部请求）。RRF 相对逐题最佳单通道：Recall Δ +0.01 CI [−0.02, 0.04]；Precision Δ −0.0194 CI [−0.046, 0.0064]；词面召回 Δ −0.0108 CI [−0.025, 0.0012]；均不支持优越性结论。",
        fontsize=8.4,
        color="#64748B",
    )
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    return save(fig, "fig07_retrieval.svg")


# ---------------------------------------------------------------------------
# Figure 8 — evidence landscape forest plots
# ---------------------------------------------------------------------------
def fig08_evidence_landscape():
    d4 = read_json("eval/benchmark/medical/results/e4/generation/summary.json")
    shared = read_json(
        "eval/benchmark/medical/results/shared_api_qa/"
        "b007e26413214ae5b4d728ccd76d43dd1dc28824c3d7398b05794a6dcf3a78d7/"
        "e1/medqa_baseline_extension/e1_summary.json"
    )
    rrf = read_json("docs/2026-12-03/pace-rrf-depth-sweep-v2.json")

    fig, axes = plt.subplots(2, 2, figsize=(15.5, 9.2))
    ax = axes[0, 0]
    # Controlled mechanism against BM25 baseline (10% / top-10)
    rows = []
    for c in d4["paired_ours_minus_baseline"]:
        if c["baseline"] == "bm25" and c["ratio"] == 0.1 and c["k"] == 10:
            if c["event_type"] == "retract":
                m = c["metrics"]["stale_knowledge_rate"]
                rows.append(("撤回：陈旧知识率 Δ", m["mean_diff"], m["ci_lo"], m["ci_hi"]))
            if c["event_type"] == "conflict":
                m = c["metrics"]["conflict_detection_f1"]
                rows.append(("冲突：检测 F1 Δ", m["mean_diff"], m["ci_lo"], m["ci_hi"]))
    y = np.arange(len(rows))[::-1]
    for yi, (lab, m, lo, hi) in zip(y, rows):
        ax.errorbar(m, yi, xerr=[[m - lo], [hi - m]], fmt="o", ms=9, color=C_OURS, capsize=5, lw=1.8)
        ax.text(m, yi + 0.17, f"{m:+.1f} [{lo:+.1f}, {hi:+.1f}]", va="bottom", ha="center", fontsize=8.8, color="#334155")
    ax.axvline(0, color="#0F172A", ls="--", lw=0.9)
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows], fontsize=9.5)
    ax.set_xlim(-1.25, 1.25)
    ax.set_ylim(-0.65, len(rows) - 0.45)
    ax.set_title("A · 受控知识更新机制（E4 10%/top-10）", loc="left", fontsize=12, fontweight="bold")
    ax.text(0.02, 0.04, "6 个本地基线在两项上均为 0（同向一致，n 小）", transform=ax.transAxes, fontsize=8.4, color="#475569")
    ax.grid(axis="y", visible=False)
    clean_ax(ax)

    ax = axes[0, 1]
    order = ["bm25", "dense", "hybrid", "medrag", "lightrag"]
    y = np.arange(len(order))[::-1]
    for yi, b in zip(y, order):
        p = shared["paired_ours_minus_baseline"][f"{b}|medqa|k5"]["accuracy"]
        m, lo, hi = p["mean_diff"], p["ci_lo"], p["ci_hi"]
        ax.errorbar(m, yi, xerr=[[m - lo], [hi - m]], fmt="o", ms=7, color=C_BASE, capsize=4, lw=1.5)
        ax.text(0.02, yi, f"{m:.3f}", va="center", fontsize=8.5, color="#334155")
    ax.axvline(0, color="#0F172A", ls="--", lw=0.9)
    ax.set_yticks(y)
    ax.set_yticklabels([LABEL[b] for b in order], fontsize=9.5)
    ax.set_xlim(-1.05, 0.45)
    ax.set_xlabel("Ours − baseline 准确率差")
    ax.set_title("B · 端到端共享 E1（MedQA top-5，n=500）", loc="left", fontsize=12, fontweight="bold")
    ax.grid(axis="y", visible=False)
    clean_ax(ax)

    ax = axes[1, 0]
    m, lo, hi = 0.0044, -0.0224, 0.0356
    ax.errorbar([m], [0], xerr=[[m - lo], [hi - m]], fmt="o", ms=10, color=C_AMBER, capsize=6, lw=2)
    ax.axvline(0, color="#0F172A", ls="--", lw=0.9)
    ax.axvspan(lo, hi, color=C_AMBER, alpha=0.12)
    ax.set_yticks([0])
    ax.set_yticklabels(["综合四轴均值差"], fontsize=9.5)
    ax.set_xlim(-0.05, 0.05)
    ax.set_ylim(-0.7, 0.7)
    ax.set_xlabel("PACE − ReMe（40/50 完整配对）")
    ax.set_title("C · 配对框架评测 v11：区间跨零，晋升拒绝", loc="left", fontsize=12, fontweight="bold")
    ax.text(m, 0.18, f"{m:+.4f}\n95% CI [{lo:+.4f}, {hi:+.4f}]", ha="center", fontsize=8.8, color="#334155")
    ax.text(0.02, 0.06, "符号检验 p=0.864；相关性 −0.0120、完整性 −0.0023；两臂安全违规均为 0；判分覆盖仍不完整。", transform=ax.transAxes, fontsize=8.2, color="#475569")
    ax.grid(axis="y", visible=False)
    clean_ax(ax)

    ax = axes[1, 1]
    best = rrf["per_depth"]["8"]["rrf_vs_per_question_best_single"]
    rows = [
        ("来源召回 Δ", best["recall_at_k"]),
        ("词面召回 Δ", best["gold_facet_term_recall"]),
        ("来源精度 Δ", best["source_precision_at_k"]),
    ]
    y = np.arange(len(rows))[::-1]
    for yi, (lab, p) in zip(y, rows):
        m, (lo, hi) = p["mean_delta"], p["paired_bootstrap_95_ci"]
        ax.errorbar(m, yi, xerr=[[m - lo], [hi - m]], fmt="o", ms=7, color=C_BASE, capsize=4, lw=1.5)
        w = p["wins_ties_losses"]
        ax.text(0.075, yi, f"{m:+.4f} [{lo:+.4f}, {hi:+.4f}]  胜/平/负 {w[0]}/{w[1]}/{w[2]}", va="center", fontsize=8.1, color="#334155")
    ax.axvline(0, color="#0F172A", ls="--", lw=0.9)
    ax.set_yticks(y)
    ax.set_yticklabels([r[0] for r in rows], fontsize=9.5)
    ax.set_xlim(-0.06, 0.235)
    ax.set_ylim(-0.65, 2.65)
    ax.set_xlabel("RRF − 逐题最佳单通道（depth=8）")
    ax.set_title("D · 检索层代理指标：小幅差异，区间均跨零", loc="left", fontsize=12, fontweight="bold")
    ax.grid(axis="y", visible=False)
    clean_ax(ax)

    fig.text(
        0.01,
        -0.015,
        "来源：E4 e4/generation/summary.json；共享 E1 e1/medqa_baseline_extension/e1_summary.json；v11 docs/2026-11-19/pace-v11-evaluation-checkpoint.md；检索 docs/2026-12-03/pace-rrf-depth-sweep-v2.json。",
        fontsize=8.4,
        color="#64748B",
    )
    fig.tight_layout(rect=(0, 0.02, 1, 1))
    return save(fig, "fig08_evidence_landscape.svg")


# ---------------------------------------------------------------------------
# Build HTML + Markdown
# ---------------------------------------------------------------------------
def svg_inline(name: str) -> str:
    text = (FIG / name).read_text(encoding="utf-8")
    # strip XML prolog / doctype if present
    for prefix in ("<?xml", "<!DOCTYPE"):
        idx = text.find(prefix)
        if idx != -1:
            end = text.find(">", idx)
            if end != -1:
                text = text[end + 1 :]
    return text.strip()


def build():
    figures = [
        fig01_coverage(),
        fig02_end_to_end(),
        fig03_shared_e1(),
        fig04_mechanism(),
        fig05_m2(),
        fig06_m4(),
        fig07_retrieval(),
        fig08_evidence_landscape(),
    ]

    # ---------------- HTML ----------------
    css = """
:root{--fg:#0f172a;--muted:#64748b;--border:#e2e8f0;--surface:#f8fafc;--accent:#0f766e;--ours:#c2410c;--neg:#b91c1c;--pos:#0f766e;--blue:#2563eb;}
*{box-sizing:border-box}
body{margin:0;background:#f1f5f9;color:var(--fg);font:15px/1.75 "Noto Sans SC","Noto Sans CJK SC","PingFang SC","Microsoft YaHei",sans-serif;}
.page{max-width:1180px;margin:28px auto;background:#fff;border:1px solid var(--border);border-radius:14px;padding:44px 54px 56px;box-shadow:0 8px 30px rgba(15,23,42,.06);}
h1{font-size:30px;line-height:1.3;margin:0 0 6px;letter-spacing:.2px}
.subtitle{font-size:16px;color:#334155;margin:0 0 14px}
.meta{font-size:12.5px;color:var(--muted);border-bottom:1px solid var(--border);padding-bottom:16px;margin-bottom:26px}
.badge{display:inline-block;padding:2px 10px;border-radius:999px;font-size:12px;font-weight:600;background:#fff7ed;color:#9a3412;border:1px solid #fdba74;margin-right:6px}
h2{font-size:21px;margin:42px 0 12px;padding-left:12px;border-left:4px solid var(--accent)}
h3{font-size:16.5px;margin:26px 0 8px;color:#1e293b}
p{margin:9px 0}
small,.note{color:var(--muted);font-size:12.5px}
.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin:20px 0 8px}
.kpi{border:1px solid var(--border);border-radius:10px;padding:14px 15px;background:var(--surface)}
.kpi .v{font-size:22px;font-weight:700;line-height:1.25;color:#0f172a}
.kpi .l{font-size:12px;color:var(--muted);margin-top:4px}
.kpi.warn{border-color:#fed7aa;background:#fff7ed}
.kpi.ok{border-color:#99f6e4;background:#f0fdfa}
.kpi.bad{border-color:#fecaca;background:#fef2f2}
.callout{border:1px solid #99f6e4;background:#f0fdfa;border-radius:10px;padding:12px 16px;margin:14px 0}
.callout.warn{border-color:#fed7aa;background:#fff7ed}
.callout.bad{border-color:#fecaca;background:#fef2f2}
.callout b{color:#0f172a}
figure{margin:20px 0 26px;padding:14px;border:1px solid var(--border);border-radius:12px;background:#fff}
figure svg{width:100%;height:auto;display:block}
figcaption{font-size:12.5px;color:var(--muted);margin-top:8px;line-height:1.6}
table{border-collapse:collapse;width:100%;margin:14px 0 18px;font-size:13.5px}
th,td{border:1px solid var(--border);padding:7px 9px;text-align:left;vertical-align:top}
th{background:#f1f5f9;font-weight:600;color:#0f172a}
td.num,th.num{text-align:right;font-variant-numeric:tabular-nums}
tr.hl td{background:#fff7ed;font-weight:600}
code{background:#f1f5f9;padding:1px 5px;border-radius:4px;font-size:12.5px}
ul,ol{margin:8px 0 12px;padding-left:22px}
li{margin:4px 0}
.toc{background:var(--surface);border:1px solid var(--border);border-radius:10px;padding:12px 18px;font-size:13.5px;columns:2;column-gap:34px}
.toc a{color:#0f766e;text-decoration:none}
footer{margin-top:36px;border-top:1px solid var(--border);padding-top:14px;font-size:12px;color:var(--muted)}
@media(max-width:900px){.page{padding:24px 18px}.kpis{grid-template-columns:1fr 1fr}.toc{columns:1}}
@media print{body{background:#fff}.page{box-shadow:none;border:0;margin:0;max-width:none;padding:0}figure{break-inside:avoid}}
"""

    html = f"""<!doctype html>
<html lang="zh-CN">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>PACE-RAG 效果数据分析报告</title>
<style>{css}</style>
</head>
<body>
<div class="page">
<header>
<h1>PACE-RAG 效果数据分析报告</h1>
<p class="subtitle">端到端、受控机制与检索代理三层证据的量化拆解：能下什么结论，不能下什么结论</p>
<div class="meta">
<span class="badge">数据截至 2026-12-17</span>
<span class="badge">production_ready = false</span>
<span class="badge">语义审阅 0 / 648</span>
仓库基线 commit <code>0004560</code> · 图表由仓库冻结 JSON / 报告自动生成 ·
主要数据源：<code>eval/benchmark/medical/results/</code>、<code>docs/2026-12-03/</code>、<code>docs/2026-11-19/</code>、<code>README.md</code>
</div>
</header>

<div class="toc">
<a href="#summary">0. 摘要与核心判断</a><br>
<a href="#scope">1. 分析口径与数据基础</a><br>
<a href="#e2e">2. 端到端效果：覆盖率是主瓶颈</a><br>
<a href="#mechanism">3. 受控知识更新机制：明确优势</a><br>
<a href="#ablation">4. 机制归因：M2 与 M4 的因果证据</a><br>
<a href="#retrieval">5. 检索层代理效果与边界</a><br>
<a href="#external">6. 外部对照与证据强度</a><br>
<a href="#next">7. 结论、口径与下一步</a>
</div>

<h2 id="summary">0. 摘要与核心判断</h2>
<div class="kpis">
  <div class="kpi bad"><div class="v">6.58%</div><div class="l">MMLU-Med 端到端准确率（Ours Full）；覆盖率 6.92%，作答样本正确率 95.09%</div></div>
  <div class="kpi ok"><div class="v">0.000 vs 1.000</div><div class="l">受控更新快照撤回陈旧知识率：Ours vs 6 个本地基线（10%/top-10）</div></div>
  <div class="kpi warn"><div class="v">+0.0044</div><div class="l">v11 PACE−ReMe 四轴均值差；95% CI [−0.0224, 0.0356]，p=0.864，晋升门拒绝</div></div>
  <div class="kpi warn"><div class="v">0 / 648</div><div class="l">语义审阅完成项；无独立 holdout；当前不宣称 SOTA 或临床可用</div></div>
</div>

<div class="callout">
<b>一句话结论：</b>现有证据分层非常清楚——<b>受控知识更新机制（版本、撤回、冲突）有稳定且可复现的因果优势；端到端公开问答的性能被“弃答/覆盖门控”压到很低，核心瓶颈是覆盖率而不是单题可靠性；检索代理指标与跨框架比较均未达到统计显著或独立验证门槛。</b>
</div>

<ul>
<li><b>可以讲的：</b>在动态医学知识库的受控快照上，Ours 对已更新/已撤回/冲突证据的处理显著优于全部本地基线；M2 消融确认版本与撤回收益来自该模块。</li>
<li><b>必须讲清的：</b>在 MMLU-Med、MedHopQA 与共享 MedQA 面板上，Full 的端到端准确率很低，原因是 93%–99% 的尝试被门控转为弃答；<b>作答样本正确率 93.67%–95.09% 是小样本描述性数值，不能当作全题准确率</b>。</li>
<li><b>暂不能讲的：</b>不能宣称超越 LightRAG/HippoRAG/KAG/GraphRAG（统一四框架比较无显著排序），不能把早期“PACE 0.99”事后片段重放当成默认配置结论，不能把检索层 Recall@16 的小幅提升当作生成层收益。</li>
</ul>

<h2 id="scope">1. 分析口径与数据基础</h2>
<p>本报告不是新实验，而是对仓库内已冻结产物的二次统计分析。图表中的每个点都来自已提交的 JSON 或报告；不同协议的结果严格分开呈现，不做拼接：</p>
<ul>
<li><b>统计单位：</b>先平均同题 3 次重复，再以题目为单位做 bootstrap 95% 置信区间；配对比较使用同题对齐差值和双侧 p 值。弃答算有效输出且计错，空输出/供应商错误单独计数。</li>
<li><b>三套协议：</b>历史本地 MedCPT 协议（MMLU-Med 1,079 题共同面板、MedHop 342 题、E4/E5 合成知识库）；共享 API 协议（MedQA 500 题 × 3 次，系统间同生成器/同 embedding）；开发集检索代理（50 题，无生成与 Judge）。</li>
<li><b>已知缺口：</b>原始语料只覆盖 50 题中的 45 题；3 个 gold 来源缺失导致 recall 上限被语料锁死；MedHop 的 CER@5/10 因映射要求找齐全部上下文语块而无法达到（342 题中 13 题无映射语块，top-20 也只有 6 题可能）；E6 仅 LLM 判定样本、无人工盲审；语义审阅 0/648。</li>
</ul>
<figure>{svg_inline(figures[0])}<figcaption><b>图 1 · 实验矩阵完整单元格覆盖。</b>本地历史 E1/E3 在宽 cutoff 下大量单元格缺失（如 E1 k=10/20 仅 7/30），E7 QA 为 34/35。覆盖不均意味着某些结论只能代表已完成子集，不能外推为完整矩阵。</figcaption></figure>

<h2 id="e2e">2. 端到端效果：覆盖率是主瓶颈</h2>
<p>把准确率拆成 <b>覆盖率 × 作答样本正确率</b> 后，图像完全改变。基线系统的覆盖率接近 100%，其端到端准确率就是全题正确率（MMLU-Med 约 95%，MedHop 约 22%–34%）；Ours Full 的作答样本正确率在 MMLU-Med 上同样达到 95.09%，但覆盖率只有 6.92%，所以端到端准确率只有 6.58%。</p>
<figure>{svg_inline(figures[1])}<figcaption><b>图 2 · 端到端准确率 vs 作答样本正确率。</b>柱形 = 端到端准确率（弃答计错，带 95% CI）；菱形 = 仅统计已作答样本的正确率。Ours 在 MMLU-Med 上菱形与基线柱形几乎重合，但柱形极低——差距全部来自弃答；MedHop 上菱形 16.7%（仅 6 次作答中 1 次正确）连条件正确率也不具优势。</figcaption></figure>

<h3>共享协议复核：MedQA top-5（500 题 × 3 次重复）</h3>
<table>
<thead><tr><th>系统</th><th class="num">Accuracy [95% CI]</th><th class="num">覆盖率</th><th class="num">弃答次数 / 1500</th><th>说明</th></tr></thead>
<tbody>
<tr class="hl"><td>Ours Full</td><td class="num">0.0493 [0.0327, 0.0667]</td><td class="num">5.27%</td><td class="num">1,421</td><td>79 次作答、已答正确率 93.67%（描述性）</td></tr>
<tr><td>BM25</td><td class="num">0.9560 [0.9387, 0.9713]</td><td class="num">100%</td><td class="num">0</td><td>Ours−BM25 = −0.9067</td></tr>
<tr><td>Dense</td><td class="num">0.9420 [0.9213, 0.9613]</td><td class="num">100%</td><td class="num">0</td><td>Ours−Dense = −0.8927</td></tr>
<tr><td>Hybrid+重排</td><td class="num">0.9527 [0.9340, 0.9707]</td><td class="num">100%</td><td class="num">0</td><td>Ours−Hybrid = −0.9033</td></tr>
<tr><td>MedRAG</td><td class="num">0.9520 [0.9340, 0.9687]</td><td class="num">100%</td><td class="num">0</td><td>Ours−MedRAG = −0.9027</td></tr>
<tr><td>LightRAG</td><td class="num">0.9513 [0.9327, 0.9680]</td><td class="num">100%</td><td class="num">0</td><td>Ours−LightRAG = −0.9020</td></tr>
</tbody>
</table>
<figure>{svg_inline(figures[2])}<figcaption><b>图 3 · 共享协议 E1 配对差与 Ours 弃答构成。</b>左：5 个基线的 Ours−baseline 配对准确率差全部显著为负（p&lt;0.001）。右：Ours 的 1,500 次有效尝试中 1,421 次弃答，仅 79 次作答；5.27% 的覆盖率是端到端差距的直接来源。</figcaption></figure>
<div class="callout warn"><b>读图边界：</b>“作答样本正确率 93.67%/95.09%”不能与基线的全题准确率混比——前者分母是 79 次或数百次已被门控筛选后的作答。要提升端到端表现，必须解决覆盖率/门控阈值，而不是把条件正确率包装成整体效果。</div>

<h2 id="mechanism">3. 受控知识更新机制：明确优势</h2>
<p>E4 动态医学知识库（30 个合成主题、120 个事件题；每类事件 30 题，3 次重复，7 个系统共享快照/题目）给出了最清晰的正向证据。10% 事件比例、top-10 下：</p>
<table>
<thead><tr><th>事件</th><th>指标</th><th class="num">Ours Full</th><th class="num">6 个本地基线</th><th>配对证据</th></tr></thead>
<tbody>
<tr class="hl"><td>Update</td><td>版本准确率</td><td class="num">1.000</td><td class="num">BM25/LightRAG/HippoRAG 2/BG-RAG 1.000；Dense、Hybrid 0.667</td><td>对 BM25 等无差；对 Dense/Hybrid 高 0.333</td></tr>
<tr class="hl"><td>Retract</td><td>陈旧知识率（越低越好）</td><td class="num">0.000</td><td class="num">全部 1.000</td><td>Δ=−1.000，CI [−1,−1]，p&lt;0.001</td></tr>
<tr class="hl"><td>Conflict</td><td>目标冲突检测 F1</td><td class="num">1.000</td><td class="num">全部 0.000</td><td>Δ=+1.000，CI [1,1]，p&lt;0.001</td></tr>
<tr><td>Conflict</td><td>解决准确率</td><td class="num">1.000</td><td class="num">全部 1.000</td><td>无差异</td></tr>
<tr><td>Insert</td><td>新知识召回 / Freshness</td><td class="num">1.000 / 1.000</td><td class="num">全部 1.000</td><td>无差异</td></tr>
</tbody>
</table>
<figure>{svg_inline(figures[3])}<figcaption><b>图 4 · 受控知识更新机制矩阵与独立冲突集复核。</b>左：E4 10%/top-10 下 7 个系统的四项机制指标（Ours 高亮框）。右：E5 独立指南版本冲突集（20 冲突 + 10 对照，top-10）显示 Ours 检测 F1 0.17（95% CI [0, 0.385]）vs 基线 0.00，版本准确率 0.75 vs 0.50——方向一致但样本小、区间宽，不能当作高精度估计。</figcaption></figure>
<p>共享 Embedding 协议（top-5，10%）复现同一方向：Update 版本准确率 Ours 1.000、Dense 0.333、Hybrid 0.667；Retract 陈旧知识率 Ours 0.000、全部基线 1.000；Conflict 检测 F1 Ours 1.000、全部基线 0.000。该组证据的边界同样明确：<b>合成主题、固定事件、每个比例只有 1/2/3 个事件</b>，不代表新主题的置信度，也不等于生成质量或临床安全。</p>

<h2 id="ablation">4. 机制归因：M2 与 M4 的因果证据</h2>
<h3>4.1 M2（版本/撤回机制）的因果单元</h3>
<figure>{svg_inline(figures[4])}<figcaption><b>图 5 · M2 消融（纯检索，无生成）。</b>左：更新事件 top-10 上下文中，Full 取回 10.0 个新版块、0 个旧版块；−M2 为 4.90 新 / 5.10 旧。中/右：在 1%/5%/10% 三个事件比例上，Full 的旧版本进入上下文比例与撤回陈旧暴露比例均为 0，−M2 均为 1；与此同时两者的 Version Accuracy 与 Conflict F1 均保持 1.0，说明 M2 作用于版本/撤回检索分支，而不改变冲突检测。</figcaption></figure>

<h3>4.2 M4（引用/弃答门控）：覆盖率瓶颈的直接证据</h3>
<figure>{svg_inline(figures[5])}<figcaption><b>图 6 · M4 消融。</b>移除 M4 后，MMLU-Med 准确率从 6.52% 升至 95.29%（+88.77 pp，95% CI [86.93, 90.48]），MedHopQA 从 0.10% 升至 29.14%（+29.04 pp，95% CI [25.44, 32.85]）；弃答占比从 93.1%/99.4% 降至 0。注意 M4 同时包含指令与门控，不能拆分二者贡献；MedHop 的 ER 不变（0.0115），准确率变化不是检索改善。</figcaption></figure>

<h3>4.3 其他消融与内部演进（为何不能“堆模块”）</h3>
<table>
<thead><tr><th>对照</th><th class="num">结果</th><th>解读</th></tr></thead>
<tbody>
<tr><td>B1 显式条件过滤（只动是否过滤）</td><td class="num">final +0.0020；correctness +0.0084</td><td>50 题中仅 2 题丢弃 6 条 Inapplicable 上下文；faithfulness/completeness 基本持平；效应接近噪声</td></tr>
<tr><td>运行时三通道 vs 两通道（+向量）</td><td class="num">final +0.0011（25 改善 / 21 变差）</td><td>recall +0.04 集中在 2 题；其余 48 题 recall 不变；层 N 指标改善不自动抬高层 N+1</td></tr>
<tr><td>B0 冻结 vs B0_ctrl（同上下文重生成）</td><td class="num">0.9299 vs 0.8795</td><td>差距未经隔离实验解释，不能把 B0 与跨框架结果并列排序</td></tr>
<tr><td>M1 / M3 消融（E7）</td><td class="num">无稳定主效应</td><td>MMLU 5.09% vs Full 6.52%（−M1，含 15 次内容过滤）；MedHop 变化在 1–3 题量级</td></tr>
</tbody>
</table>
<p>PACE 内部 50 题演进（仅供对照，不用于框架排序）：B0 冻结 0.9299 → B0_ctrl 0.8795 → B1 条件过滤 0.8815 → 运行期两通道 0.8812 → 三通道 0.8823。可见在冻结上下文下的生成质量与运行期检索质量是两套不同测量，汇报时应分表呈现。</p>

<h2 id="retrieval">5. 检索层代理效果与边界</h2>
<figure>{svg_inline(figures[6])}<figcaption><b>图 7 · RRF 候选深度扫描（冻结 50 题开发集，gold-blind 构建上下文）。</b>默认深度 8 时，RRF 来源召回 0.96、来源精度 0.31、词面召回 0.879，高于 BM25（0.95/0.2739/0.8771）与向量（0.85/0.29/0.8304）；但深度 6 的词面代理最高（0.8812）、深度 16+ 增加召回却降低精度并抬高 token 成本。RRF 相对逐题最佳单通道的三项配对差 95% CI 均跨 0，未支持优越性；无独立 holdout、无 ReMe 上下文处理、无答案级 Judge，因此不修改默认深度、不构成 SOTA 或生产结论。</figcaption></figure>
<p>补充代理结果：真实 <code>service/search</code> 资源分面回放 v4 完成 50/50 题，来源召回均值 0.95、词面 claim overlap 0.8851、平均选中锚点 6.7、每题平均 2.44 个 query recall 阶段（无生成/Judge/专家审阅）；候选深度 8/16/32 的离线扫掠中 16 的代理差异 CI 跨零、32 回升但未改善词面覆盖，因此默认 <code>candidate_limit=8</code> 保持不变。</p>

<h2 id="external">6. 外部对照与证据强度</h2>
<h3>6.1 统一受控四框架（50 题成熟子集，2026-10-09）</h3>
<table>
<thead><tr><th>框架（50 题）</th><th class="num">final</th><th class="num">R@16</th><th class="num">P@16</th><th class="num">faithfulness</th><th class="num">completeness</th><th class="num">correctness</th></tr></thead>
<tbody>
<tr><td>LightRAG</td><td class="num">0.9279</td><td class="num">0.98</td><td class="num">0.8013</td><td class="num">0.942</td><td class="num">0.8066</td><td class="num">0.9096</td></tr>
<tr><td>HippoRAG</td><td class="num">0.9090</td><td class="num">0.96</td><td class="num">0.79</td><td class="num">0.9726</td><td class="num">0.714</td><td class="num">0.8668</td></tr>
<tr><td>KAG</td><td class="num">0.9067</td><td class="num">0.96</td><td class="num">0.8187</td><td class="num">0.8914</td><td class="num">0.7698</td><td class="num">0.9416</td></tr>
<tr><td>GraphRAG</td><td class="num">0.8733</td><td class="num">0.84</td><td class="num">0.704</td><td class="num">0.8312</td><td class="num">0.7842</td><td class="num">0.9018</td></tr>
</tbody>
</table>
<p>Friedman n=50：p=0.090（未过 0.05），Kendall's W=0.043；Holm 校正后 6 对中仅 GraphRAG−LightRAG 显著（中位数差 −0.0141，p_holm=0.017，bootstrap CI [−0.084, −0.027]），LightRAG−HippoRAG p_holm=0.073，其余 ≥0.37。<b>不能据此给出框架排序，更不能把 PACE 的 0.99 事后片段重放列入该表</b>（已更正撤回，原始绑定保留追溯）。</p>

<h3>6.2 PACE vs ReMe 配对评测 v11</h3>
<p>40/50 完整配对，四轴均值差 +0.0044，95% CI [−0.0224, 0.0356]，符号检验 p=0.864166；相关性 −0.0120、完整性 −0.0023；安全违规两臂均为 0。评分覆盖不完整、区间跨零、相关性与完整性回退，<b>晋升门拒绝</b>。v12 续跑在中转站 EOF/429 处按 fail-closed 封存，无完整评分集。</p>

<figure>{svg_inline(figures[7])}<figcaption><b>图 8 · 证据强度地图。</b>A：受控机制（E4）效应大且一致；B：共享协议端到端显著为负（瓶颈是弃答）；C：配对评测 v11 区间跨零，晋升拒绝；D：检索代理差异小且多项不支持优越性。四类证据不能混成一个总分。</figcaption></figure>

<div class="callout bad"><b>风险与误读清单：</b>① 不要把 93.67%/95.09% 的“已答正确率”写成总体准确率；② 不要把 B0 冻结 0.9299 与 LightRAG 0.9279 并排比较；③ 不要把 E4/E5 合成知识库结论外推到真实临床患者；④ 不要把检索层 Recall 提升当作端到端生成效果；⑤ 不要把“机制正确”写成“系统已可发布”。</div>

<h2 id="next">7. 结论、口径与下一步</h2>
<div class="callout">
<b>汇报口径（三句版）：</b><br>
1）项目已建立可审计的产前适用性证据框架：证据真值层 + 三值适用性 + 强制 BM25/向量 RRF + 强制 ReMe 压缩 + 发布门禁；<br>
2）在受控动态知识更新场景中，版本/撤回/冲突处理机制显著优于所有本地基线（撤回陈旧率 0→1、冲突检测 F1 1→0、M2 因果消融可复现）；<br>
3）端到端公开问答仍受覆盖率瓶颈制约（MMLU-Med 6.58%、MedQA 4.93% 准确率，弃答 93%–95%），配对评测未过晋升门，下一步重点是独立 holdout + 语义/安全审阅 + 门控阈值与语料覆盖。
</div>
<ol>
<li><b>P0 · 发布资格门：</b>冻结 ≥50 道分层独立 holdout 题（现有 5 个候选均不合格）；完成 648 项语义与安全盲审（当前 0/648）；锁定预注册协议与 rubric 哈希；补交 MMLU-Med 对齐脚本（当前仅本地日志可复算）。</li>
<li><b>P1 · 解决覆盖率瓶颈：</b>拆分 M4 的“指令”与“弃答/发布门控”，给出覆盖率—准确性权衡曲线与场景阈值；接入已下载但未整合的 MedRAG 教科书语料（125,847 chunks，约 4 小时重嵌入，需先做协议升级）；补齐共享协议 Ours MedHop、宽 cutoff 基线与统一 embedding 的 top-k 全对照。</li>
<li><b>P2 · 工程与交付：</b>验证公开 ReMe wheel 与全新环境依赖解析（当前仅本地 .venv 源码快照）；补齐生产 release identity 与多块授权认证；保持 fail-closed、只读哈希审计与代理指标不自动晋升。</li>
<li><b>需要拍板的资源项：</b>专家盲审投入（648 项）、API 预算（剩余矩阵约 19 万最终答案槽，E7 移除约 13 万槽，不含重试与判分），以及“精度优先 vs 覆盖率优先”的产品目标。</li>
</ol>

<footer>
数据来源（均在仓库内冻结）：<code>README.md</code>、<code>eval/benchmark/medical/results/BENCHMARK_REPORT.md</code>、<code>eval/benchmark/medical/results/THREE_TIER_EVALUATION.md</code>、<code>eval/benchmark/medical/results/THREE_TIER_MATCHED.json</code>、<code>eval/benchmark/medical/results/e4/generation/summary.json</code>、<code>eval/benchmark/medical/results/e5/generation/e5_summary.json</code>、<code>eval/benchmark/medical/results/e7/e7_summary.json</code>、<code>eval/benchmark/medical/results/e7/controlled_retrieval/summary.json</code>、<code>eval/benchmark/medical/results/shared_api_qa/b007e264.../e1/medqa_baseline_extension/e1_summary.json</code>、<code>docs/2026-12-03/pace-rrf-depth-sweep-v2.json</code>、<code>docs/2026-12-03/pace-service-facet-replay-current-v4.md</code>、<code>docs/2026-11-19/pace-v11-evaluation-checkpoint.md</code>、<code>docs/2026-12-02/pace-current-experiment-state.md</code>。<br>
生成方式：<code>python docs/2026-12-17/pace-effect-analysis/render_report.py</code>；图表为 SVG，数据取自冻结 JSON 与报告，未手工改写。本报告为离线数据分析，不构成临床结论或生产就绪声明。
</footer>
</div>
</body>
</html>
"""
    (OUT / "index.html").write_text(html, encoding="utf-8")

    # ---------------- Markdown ----------------
    md = f"""# PACE-RAG 效果数据分析报告

**端到端、受控机制与检索代理三层证据的量化拆解：能下什么结论，不能下什么结论**

> 数据截至 2026-12-17 · 基线 commit `0004560` · `production_ready = false` · 语义审阅 0/648  
> 交互式排版版本：<code>index.html</code>。图表由仓库冻结 JSON / 报告自动生成，未手工改写。

## 0. 摘要与核心判断

| 指标 | 数值 | 含义 |
|---|---:|---|
| MMLU-Med 端到端准确率（Ours Full） | 6.58%（覆盖 6.92%） | 作答样本正确率 95.09%，差距来自弃答 |
| 受控更新撤回陈旧知识率（E4 10%/top-10） | 0.000 vs 基线 1.000 | 6 个本地基线一致，p<0.001 |
| v11 PACE−ReMe 四轴均值差 | +0.0044，95% CI [−0.0224, 0.0356] | 符号检验 p=0.864，晋升门拒绝 |
| 语义审阅 / 独立 holdout | 0/648 / 无 | 不宣称 SOTA 或临床可用 |

**一句话结论：** 受控知识更新机制（版本、撤回、冲突）有稳定且可复现的因果优势；端到端公开问答被“弃答/覆盖门控”压到很低，核心瓶颈是覆盖率而非单题可靠性；检索代理与跨框架比较未达到统计显著或独立验证门槛。

- **可以讲：** 动态医学知识库受控快照上，Ours 对更新/撤回/冲突证据的处理显著优于全部本地基线；M2 消融确认版本与撤回收益来自该模块。
- **必须讲清：** MMLU-Med、MedHopQA、共享 MedQA 上 Full 端到端准确率很低，因为 93%–99% 尝试被门控转为弃答；作答样本正确率 93.67%–95.09% 是小样本描述性数值，不能当作全题准确率。
- **暂不能讲：** 不能宣称超越 LightRAG/HippoRAG/KAG/GraphRAG；不能把早期“PACE 0.99”事后片段重放当默认配置结论；不能把检索层 Recall 提升当作生成层收益。

## 1. 分析口径与数据基础

- **统计单位：** 先平均同题 3 次重复，再以题目为单位做 bootstrap 95% CI；配对比较用同题对齐差值与双侧 p 值。弃答算有效输出且计错，空输出/供应商错误单独计数。
- **三套协议：** 历史本地 MedCPT 协议（MMLU-Med 1,079 题共同面板、MedHop 342 题、E4/E5 合成知识库）；共享 API 协议（MedQA 500 题 × 3 次重复）；开发集检索代理（50 题，无生成与 Judge）。
- **已知缺口：** 原始语料仅覆盖 50 题中的 45 题（3 个 gold 来源缺失）；MedHop CER@5/10 因映射要求找齐全部语块而无法达到；E6 仅 LLM 判定样本、无人工盲审。

![图1 实验矩阵完整单元格覆盖](figures/fig01_coverage.svg)

*图 1 · 实验矩阵完整单元格覆盖：本地历史 E1/E3 宽 cutoff 大量缺失（E1 k=10/20 仅 7/30），E7 QA 为 34/35。*

## 2. 端到端效果：覆盖率是主瓶颈

准确率 = 覆盖率 × 作答样本正确率。基线覆盖率接近 100%，其端到端准确率就是全题正确率；Ours Full 在 MMLU-Med 上作答样本正确率同样达到 95.09%，但覆盖率只有 6.92%，因此端到端准确率只有 6.58%。

![图2 端到端准确率与条件正确率](figures/fig02_end_to_end.svg)

*图 2 · 柱形 = 端到端准确率（带 95% CI）；菱形 = 仅已作答样本正确率。Ours 在 MMLU-Med 上的差距全部来自弃答；MedHop 作答样本仅 6 次中 1 次正确（16.7%），条件正确率也不具优势。*

### 共享协议复核：MedQA top-5（500 题 × 3 次重复）

| 系统 | Accuracy [95% CI] | 覆盖率 | 弃答/1500 |
|---|---:|---:|---:|
| **Ours Full** | **0.0493 [0.0327, 0.0667]** | 5.27% | 1,421 |
| BM25 | 0.9560 [0.9387, 0.9713] | 100% | 0 |
| Dense | 0.9420 [0.9213, 0.9613] | 100% | 0 |
| Hybrid+重排 | 0.9527 [0.9340, 0.9707] | 100% | 0 |
| MedRAG | 0.9520 [0.9340, 0.9687] | 100% | 0 |
| LightRAG | 0.9513 [0.9327, 0.9680] | 100% | 0 |

Ours 的 5 项配对差（vs BM25/Dense/Hybrid/MedRAG/LightRAG）为 −0.9067 / −0.8927 / −0.9033 / −0.9027 / −0.9020，全部 p<0.001。79 次作答、已答正确率 93.67%（描述性）。

![图3 共享协议配对差与弃答构成](figures/fig03_shared_e1.svg)

*图 3 · 左：5 项 Ours−baseline 配对差均显著为负。右：Ours 1,500 次有效尝试中 1,421 次弃答，覆盖率 5.27%。*

> **读图边界：** “作答样本正确率 93.67%/95.09%”不能与基线全题准确率混比；分母是被门控筛选后的作答子集。

## 3. 受控知识更新机制：明确优势

E4 动态医学知识库（30 个合成主题、120 个事件题，3 次重复，7 系统共享快照/题目），10% 事件比例、top-10：

| 事件 | 指标 | Ours Full | 6 个本地基线 |
|---|---|---:|---|
| Update | 版本准确率 | 1.000 | Dense/Hybrid 0.667，其余 1.000 |
| Retract | 陈旧知识率（越低越好） | **0.000** | 全部 1.000 |
| Conflict | 目标冲突检测 F1 | **1.000** | 全部 0.000 |
| Conflict | 解决准确率 | 1.000 | 全部 1.000 |
| Insert | 新知识召回 / Freshness | 1.000 / 1.000 | 全部 1.000 |

撤回配对差 −1.000（CI [−1,−1]），冲突检测 +1.000（CI [1,1]），p<0.001。共享 Embedding top-5 复核方向一致（Update 版本准确率 Ours 1.000、Dense 0.333、Hybrid 0.667；Retract 0.000 vs 1.000；Conflict F1 1.000 vs 0.000）。

![图4 受控更新机制矩阵与 E5 对照](figures/fig04_mechanism.svg)

*图 4 · 左：E4 10%/top-10 四项机制指标矩阵（Ours 高亮）。右：E5 独立指南冲突集 top-10：Ours 检测 F1 0.17（95% CI [0, 0.385]）vs 基线 0，版本准确率 0.75 vs 0.50；方向一致但样本小、区间宽。*

**边界：** 合成主题、固定事件、每比例仅 1/2/3 个事件；不代表新主题置信度，也不等于生成质量或临床安全。

## 4. 机制归因：M2 与 M4 的因果证据

### 4.1 M2（版本/撤回机制）

![图5 M2 消融](figures/fig05_m2.svg)

*图 5 · 更新事件 top-10：Full 10.0 新 / 0 旧；−M2 4.90 新 / 5.10 旧。在 1%/5%/10% 三个比例上，Full 的旧版进入上下文与撤回陈旧暴露均为 0，−M2 均为 1；两者 Version Accuracy 与 Conflict F1 均保持 1.0。*

### 4.2 M4（引用/弃答门控）

![图6 M4 消融](figures/fig06_m4.svg)

*图 6 · 移除 M4：MMLU-Med 6.52% → 95.29%（+88.77 pp，CI [86.93, 90.48]）；MedHopQA 0.10% → 29.14%（+29.04 pp，CI [25.44, 32.85]）；弃答占比 93.1%/99.4% → 0。注意 M4 同时改动指令与门控，不能拆分贡献；MedHop ER 不变（0.0115）。*

### 4.3 其他消融与内部演进

| 对照 | 结果 | 解读 |
|---|---:|---|
| B1 显式条件过滤 | final +0.0020；correctness +0.0084 | 50 题中仅 2 题丢弃 6 条 Inapplicable；接近噪声 |
| 三通道 vs 两通道（+向量） | final +0.0011（25 改善/21 变差） | recall +0.04 集中在 2 题；层 N 改善不自动抬高层 N+1 |
| B0 冻结 vs B0_ctrl | 0.9299 vs 0.8795 | 差距未经隔离实验解释，不能与跨框架结果并列 |
| M1 / M3 消融 | 无稳定主效应 | MMLU −M1 5.09% vs Full 6.52%（含 15 次内容过滤） |

内部 50 题演进（不作框架排序）：B0 0.9299 → B0_ctrl 0.8795 → B1 0.8815 → 两通道 0.8812 → 三通道 0.8823。

## 5. 检索层代理效果与边界

![图7 RRF 候选深度扫描](figures/fig07_retrieval.svg)

*图 7 · 冻结 50 题开发集：深度 8 时 RRF 来源召回 0.96、来源精度 0.31、词面召回 0.879，高于 BM25（0.95/0.2739/0.8771）与向量（0.85/0.29/0.8304）。RRF 相对逐题最佳单通道三项配对差 CI 均跨 0，未支持优越性；无独立 holdout/Judge，不修改默认深度。*

补充：真实 `service/search` 资源分面回放 v4 完成 50/50 题，来源召回 0.95、词面 claim overlap 0.8851、平均选中锚点 6.7；候选深度 8/16/32 扫掠中 16 的差异 CI 跨零，默认 `candidate_limit=8` 保持不变。

## 6. 外部对照与证据强度

### 统一受控四框架（50 题，2026-10-09）

| 框架 | final | R@16 | P@16 | faithfulness | completeness | correctness |
|---|---:|---:|---:|---:|---:|---:|
| LightRAG | 0.9279 | 0.98 | 0.8013 | 0.942 | 0.8066 | 0.9096 |
| HippoRAG | 0.9090 | 0.96 | 0.79 | 0.9726 | 0.714 | 0.8668 |
| KAG | 0.9067 | 0.96 | 0.8187 | 0.8914 | 0.7698 | 0.9416 |
| GraphRAG | 0.8733 | 0.84 | 0.704 | 0.8312 | 0.7842 | 0.9018 |

Friedman p=0.090，Kendall's W=0.043；Holm 后仅 GraphRAG−LightRAG 显著（中位数差 −0.0141，p_holm=0.017）。**不作框架排序；PACE 0.99 事后片段重放已更正撤回，不列入该表。**

### PACE vs ReMe 配对评测 v11

40/50 完整配对，四轴均值差 +0.0044，95% CI [−0.0224, 0.0356]，符号检验 p=0.864166；相关性 −0.0120、完整性 −0.0023；两臂安全违规均为 0；**晋升门拒绝**。v12 无完整评分集。

![图8 证据强度地图](figures/fig08_evidence_landscape.svg)

*图 8 · 四类证据：A 受控机制效应大且一致；B 端到端显著为负（瓶颈弃答）；C 配对评测区间跨零；D 检索代理差异小且不支持优越性。*

## 7. 结论、口径与下一步

**汇报口径（三句版）：**
1. 项目已建立可审计的产前适用性证据框架：证据真值层 + 三值适用性 + 强制 BM25/向量 RRF + 强制 ReMe 压缩 + 发布门禁；
2. 受控动态知识更新场景中，版本/撤回/冲突机制显著优于全部本地基线（撤回陈旧率 0 vs 1、冲突检测 F1 1 vs 0、M2 因果消融可复现）；
3. 端到端公开问答仍受覆盖率瓶颈制约（MMLU-Med 6.58%、MedQA 4.93%，弃答 93%–95%），配对评测未过晋升门，下一步重点是独立 holdout + 语义/安全审阅 + 门控阈值与语料覆盖。

1. **P0 · 发布资格门：** 冻结 ≥50 道分层独立 holdout（现有 5 个候选均不合格）；完成 648 项语义/安全盲审（当前 0/648）；锁定预注册与 rubric 哈希；补交 MMLU-Med 对齐脚本。
2. **P1 · 解决覆盖率瓶颈：** 拆分 M4 的指令与弃答/发布门控，给出覆盖率—准确性权衡曲线；接入已下载未整合的 MedRAG 教科书语料（125,847 chunks，约 4 小时重嵌入，先做协议升级）；补齐共享协议 Ours MedHop、宽 cutoff 基线与统一 embedding 的 top-k 全对照。
3. **P2 · 工程交付：** 验证公开 ReMe wheel 与全新环境依赖解析；补齐生产 release identity 与多块授权认证；保持 fail-closed 与只读哈希审计。
4. **资源决策：** 专家盲审投入（648 项）、API 预算（剩余矩阵约 19 万最终答案槽 + E7 移除约 13 万槽）、精度优先 vs 覆盖率优先的产品目标。

---
*生成：`python docs/2026-12-17/pace-effect-analysis/render_report.py`。离线数据分析，不构成临床结论或生产就绪声明。*
"""
    (OUT / "REPORT.md").write_text(md, encoding="utf-8")


if __name__ == "__main__":
    build()
    print("wrote", OUT / "index.html")
    print("wrote", OUT / "REPORT.md")
    print("figures:", sorted(p.name for p in FIG.glob("*.svg")))

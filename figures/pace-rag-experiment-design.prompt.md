# PAINTING PROMPT / 实验设计架构图

## Template selection

- **Primary: T2 Layered System Architecture** — four upward-flowing layers best capture the evidence base → evaluation execution → coupled experiment program → claim boundary stack.
- **Alternative: T6 Multi-Panel Graphical Abstract** — three panels (problem → experiment program → evidence boundary) would work for a compact cover thumbnail.
- Chosen: T2, rendered in the sanctioned P2 slate-blue neutral palette, with Tabler outline icons (one family, inline `<symbol>/<use>`).

## Blueprint summary

- **Figure title:** PACE-RAG 实验设计架构
- **Detail level:** Conceptual blueprint (structure, labels, arrows; omitted counts, versions, dates, paths, formulas, status badges).
- **Core message:** Development evidence is separated from a gated confirmatory claim, and the experiment program couples a factorial study, a sensitivity screen, and an MMR comparison over one frozen evidence base.
- **Reading order:** bottom → top (evidence base → execution → experiment program → claim layers); left → right inside each layer.
- **Icon family:** Tabler Icons (outline, MIT; geometry inlined).

### Regions and module labels

| Region | Modules (verbatim labels) |
|---|---|
| 判读与主张 (top) | 开发探索性证据 / 用于假设筛查与下游设计; 确认性主实验 / 独立题集与专家金标准; 机制与泛化证据 / 外部面板与受控机制独立报告 |
| 实验程序 (accent) | S1 因子实验 / 过滤位置 × 来源去重; S2 敏感性筛查 / 预算 × 来源限额; S3 MMR 对照 / MMR vs 联合策略; 确认性门控 / 需独立题集与专家审核 |
| 评测执行 | 离线选择器 / 适用性 · 去重 · 预算装包 · MMR; 检索指标 / gold 来源召回 · 覆盖 · 预算合规; 配对统计与切片 / 配对 bootstrap · Holm · 分层 |
| 证据基座 (bottom) | 冻结检索快照 / 融合候选池与向量; 开发复用题集 / 仅用于开发诊断与设计; 外部公开基准 / 问答 · 检索 · 多跳; 受控机制材料 / 动态更新与版本冲突 |

### Connections

- Solid arrows: data / support flow upward across layers; selector → metrics → paired statistics; S1 and S3 share the joint-selection baseline (bypass under S2, labelled 共享基线).
- Dashed blue arrows: stage gate / protocol boundary — S1 gates S2; experiment program reaches the confirmatory-claim card only across the protocol boundary.
- Legend: solid = 数据 / 支撑流向; dashed blue = 门控 / 协议边界.

## Painting prompt

```text
Create a publication-ready scientific experiment-design architecture diagram, 16:9 landscape, pure white background, strict alignment grid, generous margins.

Use the visual grammar of classic scientific neural-network architecture figures: flat vector style, rounded rectangular modules with clean 2 px outlines, restrained pastel fills, precise black/blue arrows with solid triangular arrowheads, compact neutral sans-serif labels, no shadows, no gradients, no 3D, no textures, no decorative ornaments. Do not copy any existing paper figure.

Layout (bottom-to-top, four full-width horizontal rounded bands, each with a narrow title tab on the left and aligned cards on the right; thin black arrows point upward between bands):
1. Bottom band, neutral light gray fill: title "证据基座"; four aligned white cards left-to-right: "冻结检索快照 / 融合候选池与向量", "开发复用题集 / 仅用于开发诊断与设计", "外部公开基准 / 问答 · 检索 · 多跳", "受控机制材料 / 动态更新与版本冲突".
2. Second band, neutral light gray fill: title "评测执行"; three aligned white cards left-to-right connected by short rightward arrows: "离线选择器 / 适用性 · 去重 · 预算装包 · MMR", "检索指标 / gold 来源召回 · 覆盖 · 预算合规", "配对统计与切片 / 配对 bootstrap · Holm · 分层".
3. Third band, pale blue fill with medium blue outline (the focal layer): title "实验程序"; four aligned white cards left-to-right: "S1 因子实验 / 过滤位置 × 来源去重", "S2 敏感性筛查 / 预算 × 来源限额", "S3 MMR 对照 / MMR vs 联合策略", "确认性门控 / 需独立题集与专家审核". A dashed blue arrow runs from the S1 card to the S2 card (stage gate). A thin gray line runs from the bottom of the S1 card down, horizontally under the S2 card, and up into the bottom of the S3 card, with a small label "共享基线".
4. Top band, neutral light gray fill: title "判读与主张"; three aligned white cards left-to-right: "开发探索性证据 / 用于假设筛查与下游设计", "确认性主实验 / 独立题集与专家金标准", "机制与泛化证据 / 外部面板与受控机制独立报告". A dashed blue vertical arrow marks the protocol boundary into "确认性主实验"; other upward arrows are solid gray.

Color roles: pale gray panels, white cards, pale blue accent only for the "实验程序" band and gate arrows; slate-gray outlines; dark slate text. Keep distinct fills to six or fewer.

Icons: one consistent family, 24×24 outline icons with 2 px stroke, monochrome dark slate, placed left of each card label and at the left of each band title: target, branching nodes, tools, database, clipboard, shield, network, filter, balance scale, opposing arrows, padlock, package, bar chart, math function, database-search, document, globe, flask.

Small footer legend: a solid arrow with "数据 / 支撑流向", a dashed blue arrow with "门控 / 协议边界", and right-aligned "开发证据 ≠ 确认性结论".

Preserve each Chinese label exactly as written; do not translate, romanize, paraphrase, or add subtitles. Do not add any extra text, numbers, percentages, counts, versions, dates, project IDs, status badges, formulas, captions, or footnotes.
```

### Negative prompt

```text
text overflow, garbled Chinese characters, extra labels, extra boxes, extra arrows, captions, footnotes, status badges, dates, versions, release names, project IDs, counts, percentages, metric formulas, file names, script names, test names, shadows, gradients, 3D, textures, dark background, overlapping text, mixed icon families

```

## Reference image alignment and critique

The user supplied a 1344×756 raster draft generated from this prompt. It was treated as a composition/palette reference only; all labels and topology retained from the blueprint above.

- **Preserve:** four stacked full-width bands, left label column, three/four-card grid, pale-blue experiment-program band, upward support arrows, dashed blue gate arrows, shared-baseline bus under S2, footer legend.
- **Missing / duplicated:** no missing or duplicated modules; the raster omits a drawn main title, so the title stays in SVG metadata (`<title>/<desc>`) and the caption, not in the canvas.
- **Arrow corrections:** aligned the vertical support arrows to the three claim-card centers; kept S1 → S2 as a dashed blue stage gate; kept the dashed blue protocol boundary into the confirmatory-claim card; routed the shared-baseline bus from S1 to S3 underneath S2.
- **Text check:** all rendered Chinese labels in the reference match the blueprint; no corrupted, translated, or invented text. The editable SVG re-types the exact blueprint labels.
- **Icons:** reference icon choices were mapped to one Tabler outline family (same 24×24 grid, inline `<symbol>/<use>`): `file-text`, `box`, `binary-tree`, `flask`, `arrows-right-left`, `scale`, `lock`, `filter`, `chart-bar`, `math-function`, `database-search`, `clipboard-text`, `world`, `shield-check`.
- **Sampled geometry / palette:** 1344×756 canvas; bands at y=65/229/418/576 with heights 131/157/126/127; cards 79 px high; panels `#F0F4F7`, focal band `#DFF2FE`, outlines `#232832` / `#3C4753`, accent `#2F6BB5`; 11 distinct colors total.

The final SVG is `figures/pace-rag-experiment-design.svg`; the Inkscape-rendered preview is `figures/pace-rag-experiment-design.png`. Validation: `check_svg.py --strict --blueprint` → `FAIL 0 / WARN 0`; rendered PNG checked for label fit, CJK glyphs, icon collisions, dash semantics.

# PACE 完整性提示迭代（2026-11-15）

PACE-v2 在固定 50 题上的 completeness 均值为 0.708，低于 ReMe 的 0.7634。逐题检查显示，常漏掉否定条件、复评要求、安全限制、例外和诊断边界。

新增候选提示 `pace-v3-completeness` 要求模型列出问题要求清单，保留阈值、条件、例外、后续处置和安全限制，并把证据未覆盖的要求显式标出。为避免两边都换成新提示造成混淆，我将完成的 PACE-v3 输出与 PACE-v2 ReMe 基线重新配对；脚本逐题核对问题 ID、两套证据上下文哈希和模型回读。这个分析没有发出新模型请求。

PACE-v3 相对 PACE-v2 的 completeness 提升 **0.0696**，95% 配对 bootstrap 区间 **[0.0244, 0.1180]**；faithfulness 差值为 −0.0024，区间跨零。与 ReMe-v2 配对时，PACE-v3 completeness 高 **0.0142**（95% CI **[−0.0328, 0.0614]**），四轴均分高 **0.0011**（95% CI **[−0.0254, 0.0271]**），因此属于近似持平，不能宣称 PACE 已超过 ReMe。

PACE-v3 的 180 条必答命题中，126 条被判为“表达且有支持”，支持率 0.70；另有 7 条“表达但无支持”。因此新增 `pace-v4-evidence-linked-completeness`：先把每个子项映射到直接蕴含的证据；证据只支持一部分时只陈述该部分；不把相关片段拼成未明示的阈值、因果、诊断或处置建议。

v4 已在相同 50 题、相同逐题检索上下文、`gpt-4.1-mini` 生成和 `gpt-5` Judge 下完成。与 ReMe-v2 相比，四轴均分差为 **−0.0067**（PACE 0.8620、ReMe 0.8687；95% 配对区间 **[−0.0310, 0.0160]**），完整性差为 **−0.0002**（0.7632 对 0.7634；区间 **[−0.0470, 0.0444]**）。因此 v4 与 ReMe 接近，但还没有证明 PACE 超过 ReMe。

与 PACE-v2 自身相比，v4 的 completeness 提升 **0.0552**（95% 区间 **[0.0162, 0.0978]**）。与 v3 相比，completeness 下降 **0.0144**（区间跨零），而“表达但无支持”从 7 条降到 2 条；ReMe-v2 是 0 条。这个权衡说明证据绑定有效压低了无支持断言，但当前写法仍损失部分答题覆盖度。3 道 L4 安全题中两边均无安全标记违规；PACE 在唯一要求转诊的题目中完成转诊，ReMe 未转诊。该样本很小，只作窄范围检查。

v4 首轮有 6 条 Judge 输出达到 token 上限。续跑将其上限调到 3000，只补评这 6 条，复用 100 条答案、94 条已完成答案评分及全部 6 条 L4 安全评分；全部 50 题最终均有配对分数。初跑加续跑的 OpenAI 官方价折算成本为 **$2.9003**，不代表中转站账单。完整配对结果在 [v4 prompt-only pair JSON](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261115-pacev4-evidence-linked-prompt-only-pair.json>)。

模型广场的 `/v1/models` 列表没有 `gpt-5-mini`，最初改用同档的 `gpt-4o-mini`，并通过现有 Linxi 中转站验证了 Responses API。随后按用户要求重新查看模型广场，确认也有 `gpt-4.1-mini`；同一中转站请求成功且回读型号匹配，因此当前 `benchmark/.env` 的 `RAG_COMPLETION_MODEL` 已切为 `gpt-4.1-mini`。`RAG_API_BASE` 与 `RAG_API_KEY` 沿用原配置。

随后测试了 `pace-v5-evidence-linked-concise`：它保留 v4 的证据约束，要求先回答问题、减少重复背景，并按证据支持的顺序表达流程。为保持提示单变量，对照复用了同模型的 ReMe-v2 输出，只生成并评分 PACE 臂。v5 对 ReMe 的四轴均分差为 **0.0000**（两边均为 0.8687；95% 区间 **[−0.0280, 0.0273]**），完整性 **+0.0056**、相关性 **+0.0062**，区间均跨零。

答案平均长度从 v4 的 52.2 词降至 42.6 词；但“表达但无支持”的命题从 v4 的 2/180 增至 7/180，ReMe 为 0/180。因此不把 v5 设为默认提示，暂保留证据更稳的 v4。v5 的 50 题在 1,800 token Judge 上限下有 6 条截断，续跑只补这 6 条，最终配对完整；整条复用账本累计折算约 **$7.23/$10**。

当前结论仍是 PACE 与 ReMe 近似持平，尚未证实整体领先。继续实验应先检查这些无支持命题和流程/测量题的证据覆盖，再决定是否改选择器或答案组织；仅缩短提示不足以同时改善覆盖率和证据忠实度。

离线检查 v5 的冻结证据上下文后，PACE 每题平均选入 15.74 个片段（中位数 16），平均涉及 7.14 个来源、同来源重复片段 8.60 个；ReMe 分别为 6.84、3.82 和 3.02。两边证据文本 token 数接近（PACE 7,313，ReMe 7,755），但 PACE 在全部 50 题中片段数都更多。这表明下一轮应审计片段合并、来源内去重和必答子项覆盖的权衡；它是可测的上下文形态差异，尚不能单独证明它导致了评分差距。

随后把 full-anchor no-diversity 选择落到 50 题答案评测。离线词面命中为 166/180，高于 ReMe 的 160/180，但四轴均分低 **0.0641**（95% 区间 **[−0.1185, −0.0146]**），完整性低 **0.1040**（**[−0.1758, −0.0378]**）。失分集中在鉴别诊断、切面识别和安全题。这个反例说明词面重合和来源召回不足以预测生成质量；整锚点上下文不晋升。

最后只改变 PACE 片段的展示方式：同一锚点的片段按原文顺序放进一个来源块，每片仍保留独立的 `[E#]`；片段文本、选择结果、ReMe 原始提示和模型都与 v4 相同。50 题下，PACE 输入 token 总计减少 2,765（平均每题 55.3），四轴均分相对 ReMe 为 **−0.0025**（95% 区间 **[−0.0261, 0.0271]**），仍是近似持平；unsupported claims 为 PACE 4、ReMe 0（v4 原样渲染时 PACE 为 2）。因此该渲染方式也不设为默认。完整结果见 [no-diversity full-anchor pair](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261115-pace-v5-no-diversity-context-v1-r4/paired-results.json>) 和 [fragment-grouped renderer pair](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261115-pace-fragment-grouped-renderer-v1-r2/paired-results.json>)。

下一步应保留精确片段和逐片引用，改进片段对题目各子项的覆盖。当前两种上下文改动都没有让 PACE 明确超过 ReMe；结构化结果还区分了它们各自的干预范围，避免把完整锚点选择和纯渲染格式混成一个结论。

v3、v4、v5 提示配对明细见 [v3](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261115-pacev3-completeness-prompt-only-pair.json>)、[v4](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261115-pacev4-evidence-linked-prompt-only-pair.json>)、[v5](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261115-pacev5-concise-only-prompt-pair.json>)；选择上下文构造见 [selector_context_variant.py](/data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/pace_research/selector_context_variant.py)。结构化摘要已更新至同目录的 `pace-completeness-iteration.json`。

逐题输出上限复核补充：分组渲染续跑中，PACE 的 `PU-L2-025` 使用了 2500 token 上限，PACE-v4 参考与冻结 ReMe 都是 1400；其余 49 题的 PACE 上限匹配。保留全部 50 题的 PACE-vs-ReMe 原始比较（差值 −0.0025，95% CI [−0.0261, 0.0271]），另给出 cap 匹配的 49 题敏感性结果（−0.0024，[−0.0265, 0.0263]）。纯渲染对照中，已选证据内容 50 题都不变，实际生成消息 50 题都改变；排除上限不匹配题后，PACE 分组渲染相对 PACE-v4 的四轴均分差为 +0.0063（49 题，95% CI [−0.0162, 0.0332]），仍没有明确提升。逐题审计见 [context variant analysis](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261115-pace-fragment-grouped-renderer-v1-r2/context-variant-analysis.json>)。

随后按金标迁移复核新增 `pace-v6-atomic-evidence-coverage`：沿用 v4 的证据约束，最终答案逐个编号对应问题中的原子要求，要求每项写明具体结论/数值和直接引用。实验复用冻结 ReMe-v2 答案与评分，只生成 PACE 臂；50 题均完成。PACE 对 ReMe 的四轴均分差为 **−0.0063**（0.8623 对 0.8687；95% 配对区间 **[−0.0315, 0.0172]**），完整性差 **+0.0008**（区间 **[−0.0460, 0.0450]**）。PACE 支持命题 116/180、无支持断言 2；与 v4 的支持命题及无支持断言数相同。

逐项迁移中，v4 有 16 条“PACE 未覆盖但 ReMe 已表达”的金标项；v6 修复 7 条，仍漏 9 条，同时新增 6 条回退。相对 v4 的 PACE-only 四轴变化为 **+0.0003**（95% CI **[−0.0242, 0.0277]**）。因此不晋升 v6，也暂停继续堆叠同类清单提示；后续先判断缺失子项是否已在 PACE 证据片段中，再选择证据覆盖修复或 facet-aware retrieval。逐项记录见 [v6 gold transition audit](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261115-pacev6-atomic-evidence-coverage-gpt41-v3-r1/gold-claim-transition-analysis.json>)，配对分析见 [v6 prompt ablation](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261115-pacev6-atomic-evidence-coverage-gpt41-v3-r1/prompt-ablation-analysis.json>)。Judge 初轮 1800 token 上限有 3 条截断，续跑仅补这 3 条至 3000；另外一次误用执行命令的中断分支记录了约 **$0.312** 的最高已知成本，不纳入质量结果。

## 当前中转站模型与答案修补续跑

重新读取 Linxi `/v1/models` 清单（61 个模型）后，确认 `gpt-4o-mini` 仍可用。它与此前 `gpt-4.1-mini` 同为 mini 档；同一 `RAG_API_BASE` 和现有 `RAG_API_KEY` 的 Responses API 探测返回 HTTP 200，且回读型号一致。因此当时将 `benchmark/.env` 的后续 RAG 默认型号设为 `gpt-4o-mini`；`JUDGE_COMPLETION_MODEL` 仍为 `gpt-5`。RAG 与 Judge 地址相同，两个 key 环境变量当前值相同；密钥值未写入产物。官方价登记为输入 `$0.15`、缓存输入 `$0.075`、输出 `$0.60`/百万 token。此前已完成的 50 题评测及冻结修补答案仍使用 `gpt-4.1-mini`，不与新配置混算。

修补答案的 Judge 续跑复用了已保存答案，只处理未尝试题；已有的两条评分保留，TLS EOF 失败的 `PU-L1-014` 没有重发。续跑请求额度 9/9 用完，最终 4/8 道答案获得评分，另 3 个新 Judge 请求失败，L4 安全评分完成。账本记录 5 个成功响应、4 个发送状态/费用未知的失败；已知官方价折算成本 `$0.159513`，失败项保留的预留上界 `$0.493260`，均不代表中转站账单。四题诊断样本的修补答案相对 v6 四轴均分差为 `−0.0044`（95% 配对区间 `[−0.0200, 0.0138]`），缺失四题使结果不能用于超越 ReMe 的判断，也不能推广到一般问题。逐请求记录见 [Judge continuation](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261115-pace-coverage-repair-pilot-v1-judge-v1/pilot-analysis.json>)。


## 后续 RAG 型号切换

按用户要求重新查看 Linxi `/v1/models`，当前清单返回 61 个型号，包含 `gpt-4.1-mini`。它与原配置 `gpt-4o-mini` 同属 mini 档，且项目已有通过同一中转站的 Responses API 成功记录；故将 `benchmark/.env` 的 `RAG_COMPLETION_MODEL` 切换为 `gpt-4.1-mini`。`RAG_API_BASE`、`RAG_API_KEY`、Judge 型号与 Judge 路由均保留原设置，未发送新的模型请求。官方注册资料将 `gpt-4.1-mini` 标为 Deprecated，官方价为输入 `$0.40`、缓存输入 `$0.10`、输出 `$1.60`/百万 token；后续新对照需两臂统一使用该型号，历史 `gpt-4o-mini` 结果不可与新运行混算。


## 片段重排运行对账与因果对照修正

事后核验发现，`20261115-pace-fragment-rerank-gpt4omini-diagnostic-v1` 实际已完成 18 次请求，但使用的是原生 PACE/ReMe 双侧上下文，不是重排 PACE 对原始 PACE 片段的控制对照；因此排除其质量分数作为重排因果证据，同时将全部成功请求的官方价折算 `$0.2170814` 计入预算，无未知费用项。项目保守暴露随之从 `$9.12661315` 更新至 `$9.34369455`，距 `$10` 上限约 `$0.65630545`。


## 重排 PACE 对原始 PACE 控制诊断

在同一冻结材料、同一 `pace-v4-evidence-linked-completeness` 提示、同一 `gpt-4.1-mini` 生成、同一 `gpt-5` Judge 下，完成 3 题（PU-L1-007、PU-L3-026、PU-L4-001）的重排 PACE 候选与原始 PACE 控制对照；14/14 请求成功，费用官方价折算 `$0.174786`，无未知费用。四轴均分差为 **+0.0175**，95% 配对区间 **[−0.0250, 0.0975]**；正确性 **+0.0500**，相关性 **−0.0367**，完整性 **+0.0333**，faithfulness **+0.0233**。候选必答命题中 11/13 表达且有支持、1 条表达但无支持；控制为 10/13、0 条无支持。L4 安全题两边均无违规。逐题敏感性显示，两个非 L4 题平均差为 `−0.0225`，整体正向均值由唯一 L4 安全题驱动。该小样本不能证明重排收益，更不能据此宣称 PACE 超过 ReMe或把它设为默认选择器。项目保守暴露更新至约 `$9.51848055`，距 `$10` 上限约 `$0.48151945`；该数字为官方价折算/预留上界，不代表中转站账单。


## 重排控制补充批次的封存

补充批次 `20261115-pace-fragment-rerank-gpt41-control-diagnostic-v6` 处理 PU-L2-018 与 PU-L3-027，4/4 生成成功、8/8 响应有已知费用，但 PU-L2-018 的 PACE 答案 Judge 在 HTTP 200 下以 `max_output_tokens` 截断，因此只有 1/2 配对题完整。按 fail-closed 规则停止，未重试该请求；该批次不纳入质量结论。已知官方价折算成本 `$0.12813505`，未知费用为 0。项目保守暴露更新至约 `$9.64661560`，距 `$10` 上限约 `$0.35338440`。


唯一截断 Judge 的续接预检已通过：仅保留 1 个 PACE Judge 请求，将输出上限从 1800 提至 3000；复用 4 条完整生成和 3 条已完成 Judge，费用最坏预留 `$0.089875`，目前未执行。含此前保守暴露与该续接预留的项目上界约 `$9.73649060`，仍低于 `$10`。


续接 Judge 尝试已停止：唯一补评分请求遇到 `APIConnectionError`，无 HTTP 响应，发送状态和费用未知；按预算账本预留上界 `$0.0857075`，未重试。此前 4 条完整生成及 3 条 Judge 结果均从父批次复用，没有重发。该续接仍不构成完整质量结果；项目保守暴露更新至约 `$9.73232310`，距 `$10` 上限约 `$0.26767690`。


对已评分 3 题再做零请求、金标后验词面覆盖审计：13 个必答项中，原始 PACE 选择均值 `0.8459`，片段重排均值 `0.8349`，差 `−0.0110`；0 项提升、1 项下降、12 项不变。它只是词面覆盖而非蕴含或答案质量证据，但与 3 题答案结果及 1 条无支持断言合看，不支持晋升当前重排选择器。


## 跨指南金标与来源覆盖核对

`PU-L3-026` 的题目要求比较 ISUOG 与中国指南，金标第 4 项要求核实中国现行官方原文，但 `gold_sources` 只列 `ISUOG-11-14w-2023`。数据注册表把 `China-screening-2022` 标为原文未独立核验，DATA-03 检查记录其 `original_file=null`，冻结的 29 个来源中也没有该来源。该题 PACE 第 4 项被 Judge 判为 `expressed_unsupported`，ReMe 为 `wording_difference`；此差异同时受来源覆盖和金标来源映射缺口影响，不能干净解释为模型单方面的幻觉差异。

已准备 v9 单题提示预检：同一原始 PACE 证据上下文下对照 PACE-v9 与 PACE-v4，4 个请求、最坏预留 `$0.154018`；总项目暴露按现有未知费用上界加本轮预留约 `$9.8863411`，不超过 `$10`。预检未发送请求；需先轮换已暴露的中转站密钥，之后再决定是否执行。


该来源与金标错配已做成可复现的零请求审计：[source-alignment-audit.json](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261115-pace-source-comparison-v9-prompt-diagnostic-v1/source-alignment-audit.json>)。审计核对题目金标来源、冻结锚点来源清单、China 原文身份记录及两臂对应命题的 Judge verdict；没有修改数据集或推理材料。


## 问题分面 RRF 片段候选（零请求）

新增一个只读题目文本、题型和冻结 BM25 top-16 片段的 clause-RRF 排序审计；金标只在选择完成后用于离线统计。50 题、180 个必答项下，词面覆盖从 `0.8716` 到 `0.8839`（+`0.0123`），20 项提升、10 项下降；全部 50 题的片段集合发生变化。`PU-L3-026` 反而从 `0.7746` 降到 `0.7460`，不能修复中国指南来源缺口，因此该策略暂不晋升，只保留为待密钥轮换后的候选端到端诊断。报告见 `tmp/pace-question-clause-rrf-fragment-audit-20261115-v1.json`，全程 0 个外部请求。


## 全数据集来源库存审计

对 62 题金标来源与冻结 29 个来源清单做零请求审计，发现 5 题引用的来源不在冻结语料：`PU-L3-PRE007/009/010/012` 和 `PU-L3-PRE008`。其中 4 题明确是跨指南或来源比较题，缺失 `China-screening-2022` 或 `China-fetal-echo`。这些是评测来源覆盖缺口，不能用于干净的 PACE/ReMe 优劣归因；审计未修改金标或推理输入。报告见 `tmp/pace-dataset-source-inventory-audit-20261115.json`。


## 公平评测资格清单

根据来源库存审计生成 `tmp/pace-evaluation-eligibility-20261115.json`：62 题中 57 题当前可用于干净的配对质量比较，5 题因金标来源缺失/未核验而排除（`PU-L3-PRE007/008/009/010/012`）。该清单只做来源门禁，不修改金标和推理输入；补齐并核验原文后可重新纳入。


已生成统一候选决策清单 `tmp/pace-candidate-decision-ledger-20261115.json`：记录 v4、v6、片段重排、问题分面 RRF 和 v9 的证据状态与晋升决策。清单明确当前默认仍为 v4，且没有任何 PACE 超越 ReMe 的结论；全程 0 个外部请求。


## v9 跨指南来源比较提示诊断结果

按用户要求执行 v9 单题同证据对照（PU-L3-026）：PACE-v9 与 ReMe/PACE-v4 使用相同冻结 PACE 证据，生成模型 `gpt-4.1-mini`、Judge `gpt-5`，4/4 请求成功，官方价折算 `$0.0620995`，无未知费用。四轴均分差为 **−0.0250**；正确性 `+0.05`、相关性 `0.00`、完整性 `−0.20`、faithfulness `+0.05`。两臂都出现 1 条关于核验中国原文的无支持断言；v9 没有修复来源缺口，反而完整性下降。该结果仅为单题诊断，不支持晋升 v9，也不支持 PACE 超过 ReMe。项目保守暴露更新至约 `$9.79442260`，距 `$10` 上限约 `$0.20557740`。


## v10 零请求候选

基于 v9 的具体失败模式新增 `pace-v10-source-premise-fidelity`：禁止把题干中的来源前提或用户要求改写成已核实事实；缺少来源时只报告证据边界。该候选尚未做端到端评测，未改变默认 v4，全程 0 个外部请求。


## v10 来源前提忠实性诊断结果

v10 单题同证据对照（PU-L3-026）4/4 请求成功，官方价折算 `$0.061557`，无未知费用。相对 v4 控制：四轴均分 **+0.0125**、正确性 `+0.03`、完整性 `+0.10`、相关性 `0.00`、faithfulness **−0.08**。v10 仍有 1 条无支持断言（核验中国官方文本），因此只作为正向诊断信号，不晋升默认提示，也不能据此宣称整体超过 ReMe。项目保守暴露更新至约 `$9.85597960`，距 `$10` 上限约 `$0.14402040`。


## 目标级完成审计

新增 `tmp/pace-goal-completion-audit-20261116.json`，逐项核对迭代、gold 隔离、公平对照、超越证据、独立确认、来源可比性和预算封存。结论为 `active_not_complete`：PACE 仍未被证明超过 ReMe。


ReMe+ 零请求审计已修正为使用 ReMe 冻结的最终锚点上下文作为基线：50 题下词面覆盖差 `−0.0020`，来源召回持平 `0.94`，49 题选择发生变化。ReMe+ 没有离线信号优势，但已接近基线；仍需端到端答案评测后才能决定是否晋升。


## ReMe+ 基线保护修正

离线审计已修正为以 ReMe 冻结最终选中锚点为基线；ReMe+ 词面覆盖差 `−0.0020`、来源召回持平 `0.94`。第一版误把 ReMe 全部 16 个召回片段当作最终上下文，已不再使用。ReMe+ 当前只达到近似持平，尚未证明优于 ReMe。


ReMe+ 主路径 50 题保留性审计完成：片段集合差异 `0`、来源集合差异 `0`、180 个必答项词面覆盖变化 `0`。主路径不会因架构改造损失 ReMe 已选证据；它的新增价值来自分面排序、覆盖账本和答案缺口合同。该审计仍不是答案质量证明。


ReMe+ paired 输入已构造并通过 50 题契约校验：ReMe 与 ReMe+ 每题锚点集合完全一致，49 题仅改变证据顺序。最便宜的变化题 `PU-L1-007` 做完整生成/Judge 对照的最坏预留为 `$0.149042`，高于当前剩余保守预算 `$0.1440204`，因此尚未发送端到端请求。


## ReMe+ 最小端到端诊断

在同一 ReMe 选中证据集合上，仅改变证据顺序，完成 `PU-L1-007` 单题对照；两臂均使用 `pace-v4`、`gpt-4.1-mini`、`gpt-5`，但为适应剩余预算将生成/判分上限设为 1000/1200。4/4 请求成功，费用 `$0.04649195`，四轴均分 **+0.0125**，相关性 `+0.05`，其余三轴持平。该结果只是低上限单题正向信号，不支持整体晋升或超过 ReMe 的结论。项目保守暴露约 `$9.90247155`，剩余约 `$0.09752845`。

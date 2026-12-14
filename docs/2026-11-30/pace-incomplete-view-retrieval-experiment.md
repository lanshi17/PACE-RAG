# 必需切面未显示：检索缺口实验候选

状态：**开发集先导回放已完成；50 题配对回放等待缓存刷新**。此记录依据 PRE holdout 的事后诊断，用来规划新的开发集验证；不能当作该 holdout 上的独立确认结果。

## 已观测到的缺口

在 `PU-L4-PRE001` 的冻结 v33 预检中，baseline 和 corrective 的 anchor 列表都不含 `ISUOG-midtrimester-2022#264`；最终选择只有该来源的心脏切面锚点 `#271`。因此 selector 当时无法挑到 `#264`，这不是 selector 在现有候选池中因预算将它淘汰。

全文库中 `#264` 明确写道：如果未能按采用的中孕期指南完成检查，应记录偏离原因，并复查或转诊给另一位检查者。该段适用于常规中孕期检查，支持问题所需的“说明未完成并安排完成评估”义务。

当前 `plan_search_facets` 对该问题只生成原问题及通用 `follow-up / reassessment / referral / management / counseling` facet。一个只读 BM25 诊断查询加入 `cannot be completed / document reasons / repeat or refer` 词组后，将 `#264` 排到第 2 名；这是 BM25 诊断证据，不代表候选 RRF 路径已获得该锚点。

非 PRE 开发集有通用 incompletion 案例 `PU-L2-020`：“What should be done if the mid-trimester examination cannot be completed according to the guidelines?” 其 gold 明确包含复查、转诊和尽快处理。旧 R0 检索快照里 `#264` 在 BM25 排名第 2、向量排名第 3；用项目固定 RRF `k=60` 在两条保存的排名上融合后，`#264` 为第 1 名。快照与当前证据库的 `#264` 文本哈希一致。它可作为通用 incomplete-exam sanity case，但尚不能检验“胎位导致某个必需心脏视图未显示”的具体问题形状，也不能替代当前版本的 RRF+selector 回放。

## 实验假设与隔离

假设：对明确描述必需结构未显示、检查无法完成或受胎位限制的问题，增加一个 gold-blind 的“检查完整性/记录原因/复查或转诊”查询分面，可提高适用流程锚点的召回；它不直接向答案添加任何处置事实。

实验先在 `PU-L2-020` 做通用流程回归，再加入新增或现有的**专家审核开发题**，覆盖胎位/技术因素导致必需视图未显示的具体形状。PRE holdout 保持冻结，不用于阈值选择或候选调优。语料、问题、向量模型、必选 BM25+向量通道、固定 RRF `k=60`、PACE `select_joint` 和 token 预算保持一致；候选 facet 仍通过两条必选通道检索，不设置 BM25-only 生产分支。新 facet 的向量必须按正常 embedding 协议生成并记录哈希，不能用原问题向量冒充。

## 判定指标

先做零生成的检索级配对回放：

- 首要指标：专家审核 gold obligation 对应锚点的召回率与最终上下文覆盖率。
- 约束指标：每题候选池 precision、额外候选数、token 预算是否满足，以及误召回的邻近/不适用段落。
- 只有检索级收益稳定且不损害约束指标后，才冻结新开发集以外的答案级对照；答案评分仍须独立 Judge、claim binding 与 safety 分开报告。

这项候选实验未运行前，不晋升 facet 规则、不修改生产路由，也不对 PRE holdout 的单题缺口宣称修复成功。

## 2026-11-30 执行记录

先对 `PU-L2-020` 使用当前 PACE service 做了零请求配对回放，固定 BM25 + 向量、每通道 top-8、RRF `k=60`、相同的证据选择器与预算。可复核的锚点、检索 trace 和输入哈希见[单题 pilot 产物](pace-incomplete-view-single-query-pilot.json)：

| 臂 | 最终锚点顺序 | `#264` 排名 | 词面义务覆盖 | Gold 来源召回 | 选中数 |
| --- | --- | ---: | ---: | ---: | ---: |
| 仅原问题 | `264, 397, 263, 262, 274, 396, 273` | 1 | 1.00 | 1.00 | 7 |
| 当前规划分面 | `270, 397, 264, 263, 273, 262, 274` | 3 | 1.00 | 1.00 | 7 |

两臂都召回并选中了通用未完成检查锚点 `ISUOG-midtrimester-2022#264`；当前随访分面没有改善该题的覆盖，并把目标锚点从第 1 位移到第 3 位。此单题代理指标不支持增加新分面或晋升生产路由，只说明查询分面会改变证据选择顺序。

50 题回放入口已新增为 [`incomplete_view_retrieval_experiment.py`](../../benchmark/pace_research/incomplete_view_retrieval_experiment.py)，契约测试为 `tests/test_incomplete_view_retrieval_experiment.py`。最初使用默认 v33 缓存时发现当前规划器生成 120 个不同查询，而绑定缓存只有 119 个；唯一缺项是 NT≥3.5 mm 心脏评估 query，供 `PU-L2-017` 和 `PU-L2-019` 共用。当时 preflight 阻止了回放，没有用原问题向量顶替缺项。随后在 r2 缓存中找到精确 query 记录；当前版回放及缓存状态见下方 2026-12-01 记录。

此前缓存差异计划曾考虑在 Judge 流结束后请求一次 embedding。后续审计在本地 r2 cache 中找到了与当前 query 文本完全匹配的向量，因此无需执行该外部请求；`tmp/pace_wait_judge_embed_replay.py` 不再是当前运行依赖。此前单题结果、历史 v1 快照与下方当前 planner v3 配对结果分开报告。

完成 gold-blind preflight 后，用以下命令运行当前 planner 完整回放；输出会校验运行前后的全部输入指纹：

```bash
.venv/bin/python -m benchmark.pace_research.incomplete_view_retrieval_experiment \
  --cache benchmark/results/pace_research/facet_embeddings/20261128-v33-planned-facets-r2.json \
  --out docs/2026-12-01/pace-incomplete-view-retrieval-replay-v3.json
```

先运行新增的纯离线 preflight。它只读取题集、缓存和输入文件哈希，不读取 Gold 内容、不初始化检索资源，也不发 embedding 请求。退出码 `0` 表示缓存覆盖与维度检查通过，`2` 表示需先处理报告中的输入/缓存问题；只有 preflight ready 后才运行上面的回放命令：

```bash
.venv/bin/python -m benchmark.pace_research.incomplete_view_retrieval_experiment \
  --preflight \
  --cache benchmark/results/pace_research/facet_embeddings/20261127-v33-planned-facets.json \
  --preflight-out /tmp/pace-incomplete-view-preflight.json
```

## 2026-12-01 输入指纹复核

工作区中存在同名的 [`pace-incomplete-view-retrieval-replay-v1.json`](pace-incomplete-view-retrieval-replay-v1.json)，记录了 50 题的 `completed_no_requests` 结果。复核发现该历史报告的 `planner_code_sha256` 和 `facet_cache_sha256` 均与当前工作区不一致；题集、证据库和向量投影哈希在 gold-blind preflight 中匹配。preflight 刻意不读取 Gold 文件，因此不对当前 Gold 哈希作比较。历史报告只代表旧 planner/cache 快照，不能视作当前 planner 的回放结果。历史结果的 macro claim overlap 差值为 +0.0088（95% paired bootstrap CI [-0.0037, 0.0223]），gold-source recall 差值为 +0.01（CI [-0.02, 0.04]），都不支持 superiority；平均多选择 0.18 个锚点、增加约 243 tokens。

默认 v33 cache 仍与同一题集哈希绑定且 `gold_read=false`，但当前 planner 生成 120 个唯一查询，而该 cache 只有 119 条 query 记录。缺少的 NT 心脏评估 query 已存在于本地 r2 cache `20261128-v33-planned-facets-r2.json`：其题集绑定、120 个 query 记录、全部向量解码和 3072 维检查均通过 gold-blind preflight，未请求 embedding。当前 planner 的 50 题零请求回放结果见[回放 v3](../2026-12-01/pace-incomplete-view-retrieval-replay-v3.json)。

## 2026-12-01 当前 planner 回放与 NT 分面消融

固定 50 题、BM25+向量、每通道 top-8、RRF `k=60`、PACE selector 与相同上下文预算。当前 planner 的 macro claim overlap 从 0.8764 到 0.8851（配对差 +0.0088，95% bootstrap CI [-0.0037, 0.0223]）；gold-source recall 从 0.94 到 0.95（差 +0.01，CI [-0.02, 0.04]）。两项区间都跨 0，不支持 superiority。计划分面相较仅问题检索多选平均 0.18 个锚点、增加约 243 tokens。该 50 题是公开开发集，指标仅为词面/来源召回代理，不代表答案正确性或安全性。

对目标 PU-L2-017/019 的三臂消融比较问题原文、现有分面、现有分面加 NT≥3.5 mm 心脏评估分面。PU-L2-017 的新增分面将 gold-source recall 从 0.5 提到 1.0，但与“现有分面”臂的 claim overlap 相同（0.8578），多用 411 tokens；PU-L2-019 的 gold-source recall 保持 0.5，claim overlap 从 0.8078 降至 0.7714，多用 521 tokens。PU-L2-019 的 ISUOG 2023 心脏指征锚点 `#542` 已进入融合候选池，但 selector 最终选择旧版 `#426` 而未保留 `#542`；这把下一项候选定位为选择阶段的覆盖/预算取舍，而非 query 未召回。两题消融样本太小，不能推广到其他题或晋升规则。完整逐臂锚点和检索 trace 见[NT 分面消融 v3](../2026-12-01/pace-nt-facet-ablation-v3.json)。

回放 v3 的七项输入哈希（包含 runner、planner、题集、Gold、缓存、证据库和向量投影）均在运行前后保持一致，结果为 `completed_no_requests`、50/50 题；两题消融还绑定了独立的消融 runner 哈希。本地 ReMe/PACE/Coverage/RRF/preflight/selector 回归共 169 项通过，Ruff 与 diff 检查通过。没有运行答案生成、Judge、专家评审、外部 HTTP 或发布。生产默认策略保持不变。

## 2026-12-01 版本感知复核

发现上述 v3 replay 和 endpoint 消融未注入 PACE 已审核的 version metadata。sidecar 记录的验证关系链为 ISUOG 心脏指南 2006→2013→2023：检索候选 `#426` 属于已被替代的整份 2006 指南，应标记 comparative；`#542` 属于 2023 指南，sidecar 未标记它被替代。因而无 metadata 的 selector 结论不能直接代表真实 PACE 版本策略。

runner 的标准 CLI 现默认使用 `pace-eval03-preflight-20261030-v1/metadata`。新的 [版本感知 replay v5](../2026-12-01/pace-incomplete-view-retrieval-replay-v5-metadata.json) 与无 metadata 的 v3 使用相同题集、查询计划、120 个缓存 query vectors 和相同检索设置。对 50 题逐条比较显示 BM25/vector channel ranking、每 query RRF 和 query-level RRF 候选集合/顺序完全相同；version sidecar 只改变 selection bucket。版本感知下 question-only/planned-facets claim-overlap 均值 0.8732/0.8834，差 +0.0102（95% bootstrap CI [-0.0049, 0.0264]）；source recall 0.94/0.95，差 +0.01（CI [-0.02, 0.04]），两项仍不支持 superiority。

版本感知两题 rank-cap × reserve 消融中，PU-L2-019 baseline 留下 `#426` 作 comparative，未选到 `#542`；rank-cap-only、reserve-only 和组合策略均选入 `#542`，该题 lexical claim overlap 0.7714→0.7896，gold-source recall 0.5→1.0，tokens 8129→7751。扩展到 50 题的版本感知 head/tail endpoint 消融仍未过 superiority gate：head-only 来源召回 +0.01（95% CI [0.00, 0.03]），claim overlap -0.0049（CI [-0.0157, 0.0029]）；tail-only 无来源召回收益，head+tail claim overlap -0.0068。故当前证据支持修正版本 bucket 的机制行为，不支持 head/tail reserve 全局晋升。所有版本依据、输入哈希、题级结果和限制见[版本感知选择审计](../2026-12-01/pace-version-aware-selection-audit.json)。

## 2026-12-01 selector reserve 2×2 消融

以回放 v3 固定的 PU-L2-017/019 候选池运行 rank-cap × reserve-protection 2×2 消融；所有策略先冻结，再读取 Gold。rank-cap 单独启用没有改变两题的选择结果。reserve protection 将 PU-L2-019 的目标指南锚点 `#542` 放入最终上下文：该题 gold-source recall 从 0.5 升到 1.0，macro claim overlap 从 0.7714 降至 0.7678（-0.0036），tokens 从 8086 降至 8051。PU-L2-017 原本已保留 `#542`，所以 reserve 没有改变该题。rank-cap + reserve 与 reserve-only 结果相同。

此消融支持“该题目标已召回但被 selector 丢弃”的机制判断，却只有两个按目标锚点挑选的开发题，不能支持全局 reserve 规则或生产晋升。完整四臂输出见[selector factorial 消融](../2026-12-01/pace-nt-selector-factorial-ablation-v1.json)；selector 契约测试及相邻离线回归共 169 项通过，Ruff 与 diff 检查通过。没有模型或外部请求。

随后将策略推广到当前 replay v3 的 50 个开发问题，固定各题候选池与顺序，只改变是否保护多查询召回的 query-head/query-tail。head-only 的 macro claim overlap 配对差值为 -0.0045（95% CI [-0.0155, 0.0032]），来源召回为 +0.01（CI [0.00, 0.03]）；两项均不满足预设 superiority 判定。tail-only 两项基本持平；head+tail 的 macro claim overlap 为 -0.0071（CI [-0.0181, 0.0007]）。head-only 在 PU-L2-019 保住 `#542` 并把来源召回从 0.5 提至 1.0，但这点题级收益没有转化为全组显著优势，因此仍不启用全局 reserve。详细 2×2 结果见[50 题 facet endpoint reserve 消融](../2026-12-01/pace-facet-endpoint-reserve-factorial-v1.json)。

## 2026-12-01 版本感知选择实验

复核发现上面的 replay v3 与其 selector 消融没有给 PACE `search()` 注入审核过的 version metadata。PACE metadata 明确登记整文替代链：`ISUOG_2005_basic-cardiac-screening`（首页出版信息为 2006）→ `ISUOG-Practice-Guidelines-sonographic-screening-fetal-heart`（2013）→ `ISUOG-fetal-cardiac-screening-2023`。其中 `#426` 属于第一份来源，已由已核实版本关系降为 `whole_source_superseded` / `comparative`；`#542` 属于 2023 来源，没有 supersession 关系，仍是直接支持候选。侧车依据、DOI、PDF/text hashes 与 source span 见 DATA-02/DATA-03 metadata。

`incomplete_view_retrieval_experiment` CLI 现在默认载入 `pace-eval03-preflight-20261030-v1/metadata`；preflight 对 sidecar 严格加载并冻结四个 metadata 文件的哈希，不读取 Gold。版本感知 replay v5 在相同 50 道题、query 计划、cached query vectors 和 retrieval configuration 下运行。逐题比对证实 question-only 与 planned-facets 两臂的 BM25/vector channel rankings、每 query RRF 与 query-level RRF 候选完全相同；改动只发生在选择阶段。metadata 下 macro claim overlap 的两臂均值为 0.8732 / 0.8834，配对差 +0.0102（95% bootstrap CI [-0.0049, 0.0264]）；source recall 为 0.94 / 0.95，差 +0.01（CI [-0.02, 0.04]）。两项均未通过 superiority。

版本感知两题 rank-cap × reserve factorial 中，PU-L2-019 的基础 arm 保留已被替代的 `#426` 作 comparative，没有选到已核实替代链末端来源 `#542`。rank-cap-only、reserve-only 和二者同时启用都选到 `#542`、移除 `#426`；该题 claim overlap 从 0.7714 提升至 0.7896，gold-source recall 从 0.5 到 1.0，token 8129 降至 7751。PU-L2-017 原本已有 `#542`，策略只改变其顺序。该两题样本是按目标锚点挑选的机制诊断。

将 head/tail reserve factorial 扩展到版本感知的 50 题 replay v5 后，head-only 的 source-recall 差为 +0.01（95% CI [0.00, 0.03]，strict gate 未判 superiority），macro claim overlap 差为 -0.0049（CI [-0.0157, 0.0029]）；tail-only 的召回没有变化，head+tail overlap 差为 -0.0068。不能据此启用全局 reserve。机器可读输入绑定、两条已核实 supersession edges、v3/v5 retrieval signature 等同性、题级选择结果及限制汇总在[版本感知 selection audit](../2026-12-01/pace-version-aware-selection-audit.json)。版本感知 selector 契约和相邻 ReMe/PACE 离线回归 173 项通过，Ruff 与 diff 检查通过；未运行生成、Judge、模型、外网或 release。

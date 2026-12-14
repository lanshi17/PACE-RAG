# PACE-RAG 实验驱动迭代状态（2026-12-01）

## 当前架构约束

- PACE 负责证据真值、BM25+向量 RRF 检索、适用性过滤、引用/版本核验和发布门。
- ReMe 是问答阶段必经的上下文窗口优化器，负责已锚定证据的重排与预算内打包，不承担知识库或证据真值。
- 默认 `reme_pace_adapter.run_qa` 是真实 ReMe 异步入口；旧同步本地实验路径已改名为 `run_qa_local_experiment`。
- 通用 `AnswerWorkflow` 现在必须显式注入上下文优化器和发布检查，并把优化后的同一份 `SearchResponse` 同时交给提示渲染和 PACE verify；默认生产入口 `run_qa` 通过真实 ReMe 异步流程，旧同步工厂已拒绝调用，本地实验使用显式命名的兼容工厂。
- PACE 核心没有反向 import ReMe。

## 已实现并经局部动态验证的改动

1. PACE verify 使用显式编号版 claim binding，按证据原始 `index` 解析，支持重排后保留原始引用编号；重复、非正整数编号会 fail-closed。历史离线配对审计继续使用按渲染顺序的兼容入口。
2. 生成前后使用同一份优化后证据，避免提示上下文和核验证据集合漂移。
3. 通用工作流发布结果要求 PACE claim binding 明确 `safe_to_publish=true`。

本地离线回归现已获授权。此前较宽的 ReMe/PACE 相邻回归记录报告 57 项通过；本轮包含旧 ReMePlus prompt/finalizer 的 Coverage 确认回归共 135 项通过，Ruff 与 diff 检查通过。HTTP 往返仅使用 localhost，没有发起模型、外部 HTTP、benchmark 或发布请求。

## 本轮实验协议修复

跨框架配对门此前使用 `dict.get()` 比较条件，可能把“字段缺失”和“字段显式为 null”视为相同，也可能把 JSON 中不同的 `true` 与 `1` 视为相同。`benchmark.common.benchmark_protocol.assert_comparable_conditions` 现要求条件键集合完全一致，并以规范化 JSON 比较每个值；非有限或非 JSON 值 fail-closed。相关协议与配对门本地回归为 11 项通过，Ruff 和 diff 检查通过。该修复只加强实验可比性校验，不改变生产检索、上下文策略或冻结的历史结果。

## 本轮检索 Coverage 归属修复

旧实现用“证据文本是否与分面共享任意词”推断上下文压缩后是否仍覆盖该分面，容易把无关共词当成保留证据。PACE 现在按每个 query 的 BM25+向量 RRF 候选（长文分片时按该 query 的分片 BM25 候选）记录已选证据编号；ReMe 按编号交集更新 Coverage。该指标表示检索归属，不等同于语义蕴含；claim binding 仍单独核验。旧服务若没有归属 trace，会走明确标注的兼容词面回退。由于 Coverage 语义发生变化，PACE KB schema 升至 `pace-kb-v2`；v2 缺少归属 trace 时 fail-closed，只有明确标记为 v1 的旧响应才使用词面回退。空证据路径同样校验并记录 Coverage，且清除没有对应证据项的残留文本块。相关本地回归为 37 项通过，涵盖上下文预算、服务搜索、分片锚点、应用工作流、RRF 契约与 localhost ReMe HTTP 适配；没有运行模型或外部网络评测。

## 本轮发布 Coverage 确认门

检索缺口此前只进入生成提示，PACE claim binding 安全通过时仍可能发布未确认缺口的答案。现在提示为每个未覆盖分面、缺少角色和缺失比较方提供逐行确认格式；默认 `run_qa` 的 PACE 发布门在真实 ReMe 压缩后继续执行同一确认规则，缺少任一确认时标记 `coverage:unacknowledged_gaps` 并阻止发布。旧同步本地实验入口和通用 `AnswerWorkflow` 仍需显式使用，不能单独代表真实 ReMe。旧 ReMePlus prompt 和抽取式回退使用同一精确分面标记；其 finalizer 的 `accepted` 明确不是 PACE 发布许可，并输出 `publication_ready=false`。确认门只核验是否逐项披露检索缺口，不把检索归属当作语义蕴含判断。

## 本轮分面引用路由检查

对 PACE KB v2，提示展示每个已覆盖分面的已选候选编号；两个标准问答入口在 PACE verify 后均要求每个已覆盖分面至少有一条归属证据被引用，或者明确逐行声明该分面证据不足。归属映射缺失或无有效已选证据时拒绝发布。直接发布门改为接收完整优化后 `SearchResponse`，确保 verify 和分面检查使用相同的证据及 Coverage。该检查使用全答案引用集合，不能证明分面已被回答或引用语义正确。相关本地回归 139 项通过。

### 2026-12-01 复核

逐行路由词项的大小写、引用标签和停用词处理已修正；错误 E 编号映射用例按每个分面单独一行检查。相关离线回归现为 140 项通过，Ruff 与 diff 检查通过。该门仍是路由预检，不替代 PACE claim binding。

同日先发现默认 v33 cache 少 1 条 query，随后确认本地 r2 cache 含精确向量且 gold-blind preflight 全部通过；没有请求 embedding。当前 planner 的 50 题配对回放已完成，七项输入哈希（含 runner、planner、数据和检索投影）运行前后一致：macro claim overlap 差值 +0.0088（95% paired bootstrap CI [-0.0037, 0.0223]），gold-source recall 差值 +0.01（CI [-0.02, 0.04]），两区间均跨 0；平均多选 0.18 个锚点并增加约 243 tokens。针对 PU-L2-017/019 的三臂消融显示，NT 心脏分面只在 PU-L2-017 提升 gold-source recall（0.5→1.0），但不增加相对现有分面的 claim overlap；PU-L2-019 没有 recall 收益且 overlap 下降。rank-cap × reserve 两题 2×2 消融显示，rank-cap 单独无效，reserve-only 将 PU-L2-019 的来源召回 0.5→1.0，claim overlap 轻降 0.0036，tokens 减少 35；PU-L2-017 原本已有 `#542`。随后进行的 50 题 endpoint reserve 2×2 消融中，head-only 来源召回提升 +0.01（95% CI [0.00, 0.03]），claim overlap -0.0045（CI 跨 0）；tail-only 持平，head+tail 的 overlap -0.0071，均未通过 superiority 判定。目标题有召回改善，但全组结果不支持全局 reserve 规则或生产晋升。详见回放 v3、NT 分面消融、两题 selector factorial 和 50 题 endpoint reserve 消融。

版本 metadata 复核发现，原回放 v3 未加载已审核 sidecar：`#426` 实际属于整文已被替代的 2006 心脏指南，而 `#542` 属于已核实替代链末端的 2023 版。runner 的 CLI 现默认加载 DATA-02/DATA-03 sidecar，并将 sidecar 文件哈希与 runner 哈希一同冻结。版本感知回放 v5 与 v3 的所有 50 题 query 级及 query-RRF 候选签名完全相同，因此评分差异仅来自选择门；`#426` 变为 comparative，不承担直接支持。版本感知 planned-facets 对 question-only 的 claim overlap 差值 +0.0102（95% CI [-0.0049, 0.0264]）、来源召回 +0.01（CI [-0.02, 0.04]），仍不支持 superiority。

版本感知两题 2×2 中，PU-L2-019 的普通 planned arm 未选入 `#542`；rank-cap 或 reserve 都令它入选，claim overlap 从 0.7714 升至 0.7896，来源召回从 0.5 升至 1.0，tokens 减少 378。50 题版本感知 endpoint 消融仍未通过全组 superiority：head-only 来源召回 +0.01（95% CI [0.00, 0.03]）、claim overlap -0.0049（CI [-0.0157, 0.0029]）；tail-only无召回收益，head+tail overlap -0.0068。该结果定位到版本门与 head 候选保护的交互，但不支持全局策略变更。完整输入、关系链、题级结果与代码哈希见 `pace-version-aware-selection-audit.json`。

为避免后续误将旧快照或不完整缓存直接送进实验，`incomplete_view_retrieval_experiment.py` 新增 `--preflight`：它只读取冻结问题、缓存结构和非 Gold 文件哈希，检查当前 query 覆盖、向量解码与维数；不打开或哈希 Gold 内容、不初始化 BM25/vector selector，也不调用 embedding 或检索。报告 `ready_for_local_replay` 时退出码为 0，缓存/输入不满足条件时退出码为 2。默认 v33 cache 预检因一条缺失 query 返回 exit 2；已找到完全匹配的 r2 cache，预检返回 exit 0 并用于回放 v3。实验产物现在把执行 runner 哈希和 planner 哈希一并绑定。跨 ReMe、PACE service、Coverage gate、RRF、预检及 selector factorial 契约的本地回归 169 项通过，Ruff 与 diff 检查通过。

## 已审核继任版本选择消融

固定版本感知 v5 的 50 题候选池，基线逐题重现原 selector，比较两个因子：保护已审核整文替代链末端的可直接支持候选；以及当链末端有可用直接支持候选时，在非比较题中不把旧版段落放入本次实验上下文。明确比较题豁免两个因子；四臂全部冻结后才读取 Gold。该排除策略仅为实验，不改变 PACE 保留 comparative 证据的生产契约。

仅保护继任候选时，claim overlap 平均 +0.0039（95% bootstrap CI [0, 0.0096]，3 胜 47 平），gold-source recall +0.01（CI [0, 0.03]），均未通过 superiority；平均 tokens +37.12。仅排除旧版时平均 tokens -126.54（CI [-240.08, -33.94]），但 claim overlap +0.0011（CI [-0.005, 0.0075]），且 PU-L3-032 从 1.0 降到 0.9047。替代关系不等于新版涵盖每条旧版内容，因此不能据此在生产中删除旧版证据。实验是事后开发集代理评估，没有生成或临床审核；详细逐题结果见 `pace-version-successor-selector-ablation-v1.json`。离线相邻回归 178 项通过，Ruff 和 diff 检查通过。

对 PU-L3-032 的原文复核进一步表明，该题两个 claim 各丢失同一个词 `requires`：它出现在被排除的旧版 `#292` 中；保留的 2023 版 `#542` 则在“胎儿超声心动图适应证”表列明持续性心动过缓 ≤110 bpm、持续性心动过速 ≥180 bpm 和频繁或持续心律不齐。因此该题的词面回落主要反映措辞差异，而不是已经证实的临床内容缺失。该单题复核不证明旧版排除策略总体安全；原文 span、哈希及逐 claim 指标见 `pace-pu-l3-032-lexical-regression-review.json`。

进一步审计冻结的 50 题、每臂 180 条 gold claim：基线原有跨片段子串指标的 claim 均值为 0.8731，33 条至少含一个仅由子串匹配的词项；改为精确词元并集均值 0.8377，最佳单锚点精确词元均值 0.7511，80 条的完整词项并集需要跨锚点组合。这些是按 claim 加权的诊断统计，不能与原报告按题宏平均直接比较；词形变化也会被精确词元视为不匹配，而合法主张可能确需多来源，三个指标均不能证明语义蕴含。新增 `lexical_metric_audit.py` 保留历史指标并并列报告两种诊断，不改变原结果或晋升门。相关离线测试 24 项通过；详见 `pace-lexical-metric-audit.json`。

随后按题先对 claim 求均值、再做配对 bootstrap，保证与原实验的题级权重一致。保护继任来源候选时，原子串指标、精确词元并集和最佳单锚点的平均差分别为 +0.0039、+0.0029 和 +0.0050，95% 区间均包含 0；其余两种策略在三种指标下也均未通过 superiority 判定。最佳单锚点指标额外提示 PU-L2-028 从基线回落，而精确词元并集上升，说明聚合方式能改变题级判断，仍须原文语义核验。新脚本强制按问题、策略和 claim 内容配对；结果见 `pace-lexical-metric-sensitivity.json`。两份指标审计的本地测试 4 项通过，Ruff 与 diff 检查通过。

对 PU-L2-028 原文复核：LVOT/3VTV claim 的基线最佳词项匹配来自已替代的 `#297`，保护继任来源后相关词项分散于 `#538/#541`；这只解释指标分歧，不证明语义或孕周适用性。该题另一 gold 写“常规孕早期扫描不应使用 Doppler”，而已选 `#397` 称 11+0–14+0 周在特定临床指征下可常规使用相关 Doppler 模式。两者范围需临床专家裁决，不能把词面高分视为已支持，也不能仅凭此判定 gold 错误；gold 未修改。四个原文 span 与哈希见 `pace-pu-l2-028-metric-disagreement-review.json`。

## 已停止的实验

`frontier_head_reserve_judge_v1` 已在确认 `in_flight=null` 后停止，账本保留 17/48 个目标，13 次外部请求、4 次严格消息复用、无失败记录。其输入绑定的 preflight、generation、dataset 哈希在停止前一致。该探索性配对账本不完整，不能用于晋升 head-reserve 为生产默认策略。

冻结实验还发现：旧 preflight 的上下文标签沿用了重排前 `item.index`，而某些实验渲染器按列表位置重编号；已生成实际渲染映射和引用范围审计。后续实验必须在生成提示、Judge 和 verify 之间使用同一编号契约。

## 晋升门

任何检索或上下文策略变更都必须在冻结输入上完成：

- 配对答案生成和独立 claim/safety 评分完整；
- preflight、generation、dataset、代码哈希绑定一致；
- 证据引用按实际渲染编号可回指到锚点；
- 正确性、完整性、忠实性和安全性没有可接受性退化；
- 结果在独立或明确标注的探索性数据上复核；
- 通过前不得修改生产默认策略。

当前 `benchmark/results/pace_research/runtime/production-releases/` 不存在
reviewer release 登记，因此生产发布门仍然 fail-closed；停止的 head-reserve
账本不会被当作发布登记。

## 发布形态边界

`pyproject.toml` 已显式使用 setuptools，包发现范围限定为 `prenatal_rag*` 与 `reme_pace_adapter*`。在 `PIP_NO_INDEX=1`、`--no-deps`、`--no-build-isolation` 下构建的 wheel 已包含 `prenatal_rag/application/` 和 ReMe 适配器、排除 benchmark；安装到隔离 target 后，可从仓库目录外导入 `AnswerWorkflow` 与 `create_answer_workflow`。wheel SHA-256 与归档检查记录见 `pace-package-layout-validation.json`。这验证了本地 wheel 路径，不等同于生产发布批准。

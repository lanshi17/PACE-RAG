# ReMe+：基于 ReMe 的证据闭环架构

ReMe+ 保留 ReMe 的文件型长期记忆、来源锚点和多来源候选池，把 PACE 的选择与证据门禁放在答案生成之前。它不替换 ReMe 的存储层，也不把模型生成结果写回检索层。

```mermaid
flowchart LR
  Q[用户问题] --> F[问题分面]
  F --> R[ReMe 多来源检索]
  R --> X[分面 RRF 融合]
  X --> D[来源去冗余与版本门控]
  D --> J[PACE Joint Selector]
  J --> L[证据覆盖账本]
  L --> G{覆盖完整?}
  G -- 是 --> A[证据绑定生成]
  G -- 否 --> C[显式证据缺口合同]
  C --> A
  A --> V[引用与安全校验]
```

核心变化：

1. ReMe 负责持久化记忆和初始召回；候选片段保留 `source_id`、锚点和原始排序。
2. 问题被拆成整体问题与独立子问，每个子问单独做 BM25 排序，再用加权 RRF 融合（整体问题权重
   `0.5`，独立子问权重 `1.0`），减少一个长问题只召回其中一半的情况。
3. 主路径保留 ReMe 每个原生锚点的可回指代表片段；长原生片段可按句段切分并在预算内挑选，避免单个整篇 chunk 挤掉分面补证。逐片段保留比例与预算写入 trace。删减式 PACE Joint Selector 仍为可选实验支路。
4. 主路径继续执行 PACE 的角色、适用性、版本和安全门禁；覆盖不足时，生成合同要求明确写证据不足，不允许把题干前提当作事实，也不允许把相邻片段拼成阈值、诊断、比较或处置结论。
5. 生成后继续使用现有 Judge、安全检查和请求级账本。ReMe+ 的选择器不读取 gold，也不调用网络或模型。

当前实现位于 [`prenatal_rag/evidence/reme_plus.py`](/data/yangzs/Projects/01_Platform/06_PACE_RAG/prenatal_rag/evidence/reme_plus.py)，其中 `rerank_reme_context()` 是保留基线片段的主路径，`select_reme_plus()` 是可选删减支路。单元测试位于 [`tests/test_reme_plus.py`](/data/yangzs/Projects/01_Platform/06_PACE_RAG/tests/test_reme_plus.py)。

2026-11-16 在共享中转站完成了一次完整的单题端点诊断（PU-L3-024；生成
`gpt-4o-mini`、Judge `gpt-5`，两笔新请求，ReMe 侧复用同题且消息哈希完全匹配的已完成结果）。
PACE 相对 ReMe 的四轴差值为：faithfulness `+0.18`、answer correctness `+0.02`、
answer relevance `0.00`、completeness `-0.10`，四轴均值 `+0.025`。该结果证明新提示和
ReMe+ 编排可以在真实端点闭环，但只有一个题目，且完整性退化；它不满足晋升门禁，也不能
作为总体超过 ReMe 的结论。原始运行与 usage 记录见
[`reme-plus-endpoint-diagnostic-20261116.json`](reme-plus-endpoint-diagnostic-20261116.json)。

ReMe+ 目前是架构候选，尚未在独立题集上证明超过 ReMe；现有 v4 继续作为默认提示，直到完成更大规模、相同模型和 Judge 的配对验证。

## 可运行的 ReMe 适配层（2026-11-16）

根据 ReMe 当前文档，稳定的宿主边界是 `POST /search`（共享服务）或
`ReMe.run_job("search", ...)`（Python SDK）；workspace 仍由 ReMe 独占，ReMe+ 不写入
`metadata/`，也不把模型答案写回 `digest/`。新增
[`reme_plus_pipeline.py`](../../prenatal_rag/evidence/reme_plus_pipeline.py) 实现同一套编排：

1. `HttpReMeBackend` 只发送文档稳定的 `query`、`limit` 和可选过滤条件，支持 Bearer
   认证；不做隐式重试。`ReMeSdkBackend` 包装官方 Python SDK 的 `run_job("search", ...)`，
   生命周期仍由宿主管理，并调用 `run_async()`。`EvidenceStoreBackend` 可作为本地补充召回，
   将 PACE 真值层的 BM25 结果转成同一套 ReMe 锚点格式。
2. 查询先做整体问题检索，再对独立分面检索；差异诊断意图还会发出血供鉴别、混合/例外、风险阈值子查询。每路返回的 ReMe 结果按路径、行范围和文本
   指纹去重；标准 `# Evidence N` 片段走 PACE 锚点真值层，普通 ReMe Markdown 记为可回指
   workspace 路径的原生记忆。命中 `[Part x/y]` 时可对最多两个路径执行 `read` 补全，
   补全作为带路径锚点的候选，原生命中会按句段切分；读取失败只写入 trace。
3. 默认 `preserve_native=true`：先为每个原生锚点保留至少一个片段，再按分面与补充查询的 RRF
   次序装包；显式预留的剩余预算让定向证据进入生成上下文。完整原生片段保留率、来源覆盖与 token
   使用量均写入 trace。某一路
   超时不会吞掉原生结果，运行状态会变为 `degraded`，并在 trace 中记录失败原因。
4. ReMe watcher 尚未完成索引时，原生问题第一次空命中会由宿主显式调用一次 `reindex`，并
   对同一问题重试一次。该恢复无模型、次数有界且完整写入 trace；仍为空时才进入
   `native_empty/degraded`，分面检索不会再次触发重建。
5. 对显式来源比较，分面路由还会检查来源身份。只有来源 ID 命中对应来源的一侧才列为候选；
   仅有 ISUOG 片段时不会把它标成中国指南证据；中英文来源提示和中文独立子问都使用确定性的
   词面路由，缺失一侧会进入 `uncovered_facets` 和答案合同。生成合同还要求保留原文中的
   对象、动作、数值、条件及其关系，避免把相关片段拼成新结论。
6. 最终结果包含 `native_preserved`、token 预算、未覆盖分面、答案合同、逐阶段 trace 和
   fingerprint。答案生成层可据此强制引用、报告缺口，并禁止把题干前提或相邻片段拼成新事实。

7. 当分面仍未覆盖且 ReMe 提供 `traverse`/`read` 能力时，ReMe+ 只从已命中的 workspace
   路径做有界 wikilink 邻域扩展（默认一跳、最多 2 个种子、4 个路径）。关联 Markdown
   作为追加证据重新经过同一来源、去重、预算和分面路由；没有缺口时不发图请求，邻域失败
   会写入 `graph_traverse`/`graph_read` trace 并降级，不会替换原生上下文或漫游全库。
   长关联文档会按段落/句子在独立 token 上限内切分，并把 `# Evidence N` 头复制到每个片段，
   保留锚点身份和原文顺序，避免一份长读结果独占剩余预算。
   同一分片策略也用于 facet/read 的补充命中；每个片段都重新走来源、去重、预算和引用路由。
8. 单句差异诊断问题的检索子查询分别聚焦鉴别点、重叠例外和风险阈值，不扩大答案合同中的分面数量。相同证据被多个子查询命中时会合并查询身份，不重复占用上下文；默认每个查询优先保留一个来源代表，确需更宽来源覆盖时可显式提高配置值。

`coverage_repair=true` 是显式实验开关：它允许用查询相关性更高且 token 不更贵的补充片段
替换低相关原生片段，并记录被替换的 ID；默认关闭，避免未经端到端验证改变 ReMe 的上下文。

生成层新增候选提示 `pace-reme-plus-facet-contract`，要求模型逐项检查问题分面、把候选证据
当作路由提示而非支持证明；`audit_reme_plus_answer()` 可在生成后检查引用编号、分面引用覆盖
和缺口。`generation_messages()` 将合同、证据编号和消息哈希统一输出，避免预算计量与实际
发送内容分叉。历史 50 题回溯审计曾报告 PACE `45/50`、ReMe `43/50` 的引用路由完整率；
该统计已失效：审计曾重排证据后仍按原始编号解析引用，可能将引用绑定至错误片段。修复说明见
[2026-11-19 检查点](../2026-11-19/pace-v11-evaluation-checkpoint.md)。该指标也不等于语义正确性。
宿主可用 `finalize_answer(strict=True)` 在发布前拒绝无引用、分面缺口、
越界引用和降级检索结果。该候选尚未获得新的端到端 Judge 分数，当前默认仍保持 v4。

这使 ReMe+ 与 ReMe 的职责边界清晰：ReMe 继续负责文件化记忆、索引、写入和读取；ReMe+
负责循证问答的查询规划、候选扩展、证据预算、溯源和生成前后门禁。它是可部署的架构，不是
“换一个提示词”的离线指标包装。

项目统一中转站可只配置 `RAG_API_KEY` / `RAG_API_BASE`；配对评测与 Judge 在没有显式
`JUDGE_API_KEY` / `JUDGE_API_BASE` 时会复用这两个变量。显式 Judge 变量仍优先，以保持旧批次
可复现。密钥不会写入 trace 或 release 文件。

## 当前证据边界

ReMe+ 主路径的 50 题离线保留性审计显示片段集合、来源集合和 180 个词面覆盖项均未变化；
选择器审计的词面差为 `-0.0020`、来源召回持平 `0.94`。这证明了无回归边界，不能证明答案质量
提升。新增运行时审计进一步验证了 50 题原生上下文保留失败为 `0`，词面覆盖和来源召回均与
ReMe 持平；新版本审计还在 PU-L3-026 中把缺失中国指南的一侧明确记录为 `uncovered_facets`。
它证明了装包修复和来源缺口暴露有效，不构成质量提升。加权子分面 RRF 目前只作为可配置的
零模型路由策略，尚未用答案级配对实验单独归因。coverage repair 的离线诊断反而使词面覆盖
下降 `0.01366` 且丢失 30 题原生片段，因此保持关闭。`20261116-reme-plus-vs-reme-minimal-v1` 只有一题、四轴均值 `+0.0125`；
`20261116-reme-plus-vs-reme-micro-v2` 因生成/Judge 输出截断而没有完整配对，已封存且不重试。
在新的独立题集和完整模型/Judge 预算可用前，项目不发布“超过 ReMe”的总体结论。

本轮结构迭代的零请求审计见
[`reme-plus-pipeline-offline-audit-20261116-v14.json`](../../tmp/reme-plus-pipeline-offline-audit-20261116-v14.json)：
50 题平均词面覆盖从 `0.87770` 到 `0.88017`（`+0.00248`），来源召回从 `0.94` 到 `0.95`，
原生锚点保留失败 `0/50`，平均增加 `0.42` 个补充片段。PU-L3-024 的词面覆盖从 `0.8091`
到 `0.86364`，来源召回从 `0.50` 到 `1.00`；这些都是检索代理指标，不是答案正确性证明。
新的 gold-blind 配对输入位于
[`pace-reme-plus-pipeline-comparison-20261116-v3.json`](../../tmp/pace-reme-plus-pipeline-comparison-20261116-v3.json)，
构建器为 [`build_reme_plus_pipeline_comparison.py`](../../benchmark/pace_research/build_reme_plus_pipeline_comparison.py)。

本轮端点验证没有形成新的 Judge 分数：一次 PACE 生成请求在中转站 TLS 发送阶段返回
`EndOfStream/SSLEOFError`，无 HTTP 响应，按 unknown usage 预留 `$0.0045864` 并封存；随后新的
完整配对预检因剩余硬预算不足而在发送前拒绝，见
[`reme-plus-query-frame-retry-preflight-20261116-v2.json`](reme-plus-query-frame-retry-preflight-20261116-v2.json)。
因此本轮只更新了检索与装包架构，未改变“尚未证明总体超过 ReMe”的结论。

完整迭代发布记录见 [`reme-plus-query-frame-iteration-20261116.json`](reme-plus-query-frame-iteration-20261116.json)，其中同时记录了代码验证、gold-blind 快照、端点失败和预算封存状态。

主题一致性门控的后续记录见 [`reme-plus-topic-gate-iteration-20261116.json`](reme-plus-topic-gate-iteration-20261116.json)：
它在差异诊断补充检索前排除缺少 CPAM/CCAM、BPS/肺隔离主题词的通用影像片段；最新审计
[`reme-plus-pipeline-offline-audit-20261116-v19.json`](../../tmp/reme-plus-pipeline-offline-audit-20261116-v19.json)
最新审计 [`reme-plus-pipeline-offline-audit-20261116-v20.json`](../../tmp/reme-plus-pipeline-offline-audit-20261116-v20.json)
使用 CPAM/CCAM 与 BPS/肺隔离别名门控，共排除 `77` 个泛化候选；50 题平均词面覆盖为 `+0.00186`，
来源召回 `+0.01`，原生锚点保留失败 `0/50`。相较宽松关键词门控，词面收益略低，但 q024 的无关双胎 Doppler
候选被排除。该结果仍是检索代理信号，
没有新增答案级 Judge 分数。差异诊断的答案合同还会逐项检查首要鉴别征象、辅助影像特征、混合/重叠例外，
以及证据支持的风险阈值，并明确禁止把阈值推成干预结论；普通问题不增加这些额外清单。

分面去重和来源前提修复后的零请求回归见
[`reme-plus-pipeline-offline-audit-20261116-v8.json`](../../tmp/reme-plus-pipeline-offline-audit-20261116-v8.json)：
50 题分面数从重复计数后的 `104` 降为 `58`，原生片段保留失败仍为 `0`；PU-L3-026 的“中国
指南”缺口明确暴露为 2 个未覆盖分面，避免把 ISUOG 片段路由成中国指南证据。冻结 ReMe 池的
词面覆盖差从 `-0.00199` 改善为 `+0.00184`，这仍是检索代理指标，尚未证明答案四轴分数提升。

新增图邻域审计 [`reme-plus-graph-repair-offline-audit-20261116.json`](../../tmp/reme-plus-graph-repair-offline-audit-20261116.json)
检查冻结的 50 题、800 个 ReMe 命中：没有命中正文或元数据暴露 wikilink 种子（`0/800`）。
因此图补证能力不能计入这批医学题的质量收益；它只在真实 linked-workspace 场景中作为可部署
能力，并已通过独立 HTTP/SDK 运行时 fixture 验证。

固定 50 题、180 个必答命题的分面 RRF 重放把词面覆盖从 `0.8716` 提到 `0.8839`（差值
`+0.0123`），但有 20 个命题提升、10 个下降；这只是候选路由信号。当前实现保留了更严格的
分面去重和原生上下文保护，未因该指标单独宣称答案质量提升。

当前代码重建的 ReMe+ comparison 与运行时逐题重放见
[`reme-plus-current-runtime-replay-20261116-current-v3.json`](../../tmp/reme-plus-current-runtime-replay-20261116-current-v3.json)：
50/50 题的原生片段集合均保留，顺序与当前 comparison 完全一致，fingerprint 重放稳定，外部请求为 `0`。

配对执行器的 ReMe+ 绑定 preflight 见 [`reme-plus-paired-preflight.json`](reme-plus-paired-preflight.json)：
PACE 使用 `pace-reme-plus-facet-contract`，ReMe 使用冻结 `pace-v2`，生成模型/Judge 分别为
`gpt-4.1-mini`/`gpt-5`，同一题集与路由，`external_requests=0`。新增
`reme_plus_promotion_gate.py` 要求完整 50 题、四轴均不退化、综合 bootstrap 区间下界严格大于 0、
符号检验 `p≤0.05` 且安全违规不增加；未满足时只能返回 `promotion_rejected`。

答案门禁还区分“有候选但未引用”和“该分面没有任何候选”：前者继续拒绝，后者只有在答案
逐项点名该分面并明确承认当前证据不足时才允许发布；泛化的“证据不足”不会绕过门禁。
配对 preflight 还会拒绝低于 512 token 的 ReMe+ 生成/Judge 上限，避免必然截断的请求消耗预算。

新提示和同条件绑定的零请求 preflight 记录在
[`reme-plus-source-guard-preflight.json`](reme-plus-source-guard-preflight.json)：1 个诊断问题、
4 个预留请求、预算上界 `$0.06467`，`all_generation_prompts_exclude_gold=true`，没有执行模型请求。

## 2026-11-16 局部主题上下文与阈值分片修复

最新实现见 [`reme-plus-topic-context-iteration-20261116.md`](reme-plus-topic-context-iteration-20261116.md)，零请求审计见 [`../../tmp/reme-plus-pipeline-offline-audit-20261116-v46.json`](../../tmp/reme-plus-pipeline-offline-audit-20261116-v46.json)。补充长锚点被切分后，主题门控只读取分片及受断点约束的相邻命名病灶句；父锚点语境不会被复制到生成消息。`1.6` 等十进制阈值保持为一个句子。原生片段先按锚点选择分面 RRF/问题词面相关性最高的代表，代表集合必要时扩展原生预算，确保所有原生锚点至少有一个可回指片段。

该审计在 50 题中保持原生锚点保留失败 `0/50`，来源召回 `0.94 → 0.95`；加入受限动作与测量/影像细节探针后词面覆盖差为 `+0.004478`，仍只是检索代理信号。PU-L3-024 的词面覆盖为 `0.8091 → 0.86364`、来源召回 `0.50 → 1.00`，PU-L2-017 与 PU-L3-025 也获得提升；没有新增答案级 Judge 评分，项目仍不发布“总体超过 ReMe”的结论。

q024 的两次真实 PACE 重试均收到完整 HTTP `503`，没有形成新的答案 Judge 配对；重试账本见 [`reme-plus-v37-q024-endpoint-retry-accounting.json`](reme-plus-v37-q024-endpoint-retry-accounting.json)。

配对执行器现支持 protocol 级 `request_interval_seconds` 低速限流。本次 5 秒间隔的 q025 诊断完成 4/4 请求，PACE 与 ReMe 四轴均为 `1.0` 平局；它证明低速通道可完成一次配对，但不是总体超越证据。详细结果见 [`reme-plus-slow-rate-q025-diagnostic.json`](reme-plus-slow-rate-q025-diagnostic.json)。

q024 的第二次低速配对也完成 4/4 请求；两题汇总四轴差值为 `0.0`，2/2 平局。记录见 [`reme-plus-slow-rate-two-question-summary.json`](reme-plus-slow-rate-two-question-summary.json)。

ReMe+ 现在还提供 `ReMePlusPipelineResult.extractive_answer()` 和 `finalize_with_fallback()` 作为模型失败/截断时的证据原句降级路径。它不改写证据，只按分面抽取完整句、绑定 `[E#]`，并对无候选分面写出具体缺口；50 题回放 `50/50` 通过严格引用门禁。该结果不等价于语义答案质量证明，详见 [`../../tmp/reme-plus-v46-extractive-fallback-audit.json`](../../tmp/reme-plus-v46-extractive-fallback-audit.json)。

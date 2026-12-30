# PACE-RAG：产前超声条件化证据检索与可核验生成

**PACE**（Prenatal Applicability-Constrained Evidence，产前适用性约束证据）：
在孕周与检查条件约束下做证据集合检索与可核验生成——不只找语义相关片段，
而是找一组共同支持回答、条件适用、来源可定位、保留真实分歧的证据。

研究设计见 [docs/archive/2026-09-12/prenatal-ace-framework.md](docs/archive/2026-09-12/prenatal-ace-framework.md)
（主文档）及同日续记；实现进度见 [docs/archive/2026-09-14/](docs/archive/2026-09-14/) 与
[docs/archive/2026-09-15/](docs/archive/2026-09-15/) 的基础批次记录。

后续执行见 [PACE-RAG 研究计划（2026-10-10）](docs/archive/2026-10-10/pace-research-plan.md)。
当前评估只保留[最小闭环矩阵](#评估结果最小闭环矩阵)，历史四框架结果已退出当前主表。

当前状态：v9 隐藏集 60 族/180 题技术 gold 已按 `AGENTS.md` 金标质量与放行规则完成放行（见[最终放行报告](eval/reports/hidden-v9-gold-release-report.md)）；隐藏集技术评测完成（360/360 槽，H2 技术评测不支持，见[报告](eval/reports/hidden-v9-h2-h3-evaluation.md)）；H3 检错/拦截与反馈配对实验完成（见[报告](eval/reports/hidden-v9-h3-feedback.md)）；受控机制 E4/E5、E7 M1–M3 与 M4 拆分完成（见[E7 M4 报告](eval/reports/e7-m4-split.md)）。以下为历史协议与开发试标记录：
[论文实验范围](docs/2026-12-17/pace-paper-experiment-design.md)、
[修订方案 v5（历史）](docs/2026-12-21/pace-confirmatory-protocol-v5.md)、
[第八至十八轮复审](docs/2026-12-21/pace-experiment-design-review-v5.md)及[复现与审计](docs/2026-12-21/v5/README.md)、
[方案 v4](docs/2026-12-21/pace-confirmatory-protocol-v4.md)、
[方案 v3](docs/2026-12-20/pace-confirmatory-protocol-v3.md)、
[方案 v2](docs/2026-12-20/pace-confirmatory-protocol-v2.md)。
P 与强简单对照 S 按家族配对；早期项目 59/60 的独立双评流程记录保留为历史，当前放行与评测口径以 `AGENTS.md` 质量规则和 v9 报告为准。

R2 构建入口：[先例矩阵](docs/archive/2026-10-13/r2-prior-art-matrix.md)、
[挑战集与审核框架](docs/archive/2026-10-13/r2-challenge-framework.md)、
[结构化材料](eval/src/benchmark/qa/dataset/pace_conditions_v1/README.md)。历史开发草案与早期审核记录保留；v9 隐藏集 60 族/180 题已技术编写、冻结并通过质量放行。

## 框架：四层

1. **证据真值层**（`src/prenatal_rag/evidence_store/`）：来源身份（manifest `source_id`、
   PDF SHA-256）、页/span 锚点与 chunk 文本只有一份真值；图与向量库是可重建投影，
   span 级引用只能由本层承担。
2. **适用性判断**（`src/prenatal_rag/applicability/`）：孕周以天存储（`22+3 = 157` 天，
   不是 22.3 周），对证据输出 Applicable / Inapplicable / Unknown 三值判断，
   不做隐式区间模糊。
3. **双通道检索**（`src/prenatal_rag/retrieval/`）：生产路径必须同时执行 BM25 与向量检索，
   由 `rrf.py` 以固定 `k=60` 做倒数排序融合；图通道只保留为兼容/诊断附加信号，不能替代任一必需通道。
   缺少任一必需通道时 fail-closed，不返回单通道结果。BM25 注入索引和由证据库构建的 overlap bridge 在每次服务检索前都会核对锚点来源与正文 SHA-256；无指纹 bridge 返回 `overlap_bridge_unbound`，发现漂移时分别返回 `bm25_index_stale` 或 `overlap_bridge_stale`。默认每通道取 top-8，调用方可显式扩大候选池。
4. **条件过滤与受控生成**（`src/prenatal_rag/conditions/` + `src/prenatal_rag/application/`）：
   chunk 级条件抽取后，按题目查询条件丢弃明确 Inapplicable 的上下文（B1 显式过滤）；
   生成器使用 `[E1..En]` 编号证据与来源标识，并对版本引用做零 token 的一致性核验。

## 自研 QA 与类型安全决策

默认问答入口为 [`prenatal_rag.application.run_qa`](src/prenatal_rag/application/qa.py)。
宿主注入生成函数和针对实际答案的安全审核函数，入口同步执行检索、生成、核验与决策，不依赖 ReMe。
只有 `CheckedAnswer` 携带通过门禁的正文。其余结果分别为 `ReviewRequired`、`Abstained`、`Failed`。
模型无法支持整题时可逐项回答有依据的部分并明示缺口。系统至多纠正一次引用或缺口格式，每次都重新检查安全与证据。
通过机械核验仍需独立的医学语义评估。

```python
from prenatal_rag.application import CheckedAnswer, InProcessPaceKbClient, run_qa
from prenatal_rag.service import SearchRequest

kb = InProcessPaceKbClient(store, bridge=bridge, vectors=vectors,
                           embed_query=embed_query, source_roles=source_roles)
decision = run_qa(kb, SearchRequest(question=question),
                  generate=generate, check_safety=check_safety)
if isinstance(decision, CheckedAnswer):
    answer = decision.answer
```

患者上下文可选遵循 [GA4GH Phenopacket Schema v2](https://github.com/ga4gh/phenopacket-schema)：
`POST /v1/search` 请求体直接平铺 Phenopacket 标准顶层字段（`id`、`subject`、`diseases`、
`phenotypicFeatures`、`metaData` 等，不新增 `phenopacket` 子字段）；进程内
`SearchRequest(..., patient=parse_phenopacket(...))` 同样经官方 `phenopackets` protobuf 严格校验。
校验后把 `subject.timeAtLastEncounter.gestationalAge` 映射为孕周单点，
并从 `diseases[].term.label` / `phenotypicFeatures[].type.label` 复用确定性词表映射人群与强约束技术 token。
条件优先级为显式 `conditions` > Phenopacket 映射 > 未约束；未知/非法输入 fail-closed。
派生条件直接融入既有查询条件，患者上下文仅用于提示词中的适用性说明，不新增响应子字段；
患者上下文不是证据，不得作为 `[E#]` 引用或据此新增证据之外的医学结论。

### gRPC 服务适配器

`src/prenatal_rag/service/grpc_server.py` 提供 `upc.pace.v1.PaceKbService`（`Search` / `Verify` / `Read`），
复用与 HTTP adapter 相同的 `PaceKbHttpService` 参数校验、响应构造和核心 `search` / `verify` / `read`，
不改变 `pace-kb-v2` 字段与 fail-closed 行为：

- 缺少 BM25 或向量通道、索引过期/检索资源缺失 → `FAILED_PRECONDITION`
  （`ErrorInfo.reason=PACE_RETRIEVAL_UNCONFIGURED`）；参数错误 → `INVALID_ARGUMENT`；
  `Read` 未知锚点 → `NOT_FOUND`；不把 fail-closed 包装成空证据成功响应。
- 同时注册标准 `grpc.health.v1.Health` 与 reflection；`start_grpc_server(...)` 在 `port=0` 时返回实际
  监听端口。环境变量：`PACE_GRPC_HOST`（默认 `127.0.0.1`）、`PACE_GRPC_PORT`（默认 `8101`）、
  `PACE_GRPC_MAX_MESSAGE_BYTES`、`PACE_GRPC_REFLECTION_ENABLED`、`PACE_GRPC_TLS_ENABLED` /
  `PACE_GRPC_TLS_CERT` / `PACE_GRPC_TLS_KEY` / `PACE_GRPC_TLS_CLIENT_CA`。
- 请求的 `conditions`、`comparison`、`patient`（Phenopacket v2 顶层字段）由 adapter 展平为现有服务
  请求结构；`budget` / `trace` / 映射类诊断字段用 `google.protobuf.Struct` 承载。

公开考试评测通过 [NativeQA](eval/src/benchmark/medical/systems/ours.py) 使用独立决策类型。
`CitedChoice` 记录可定位引用，`ExamChoice` 仅用于选择题计分，二者均无临床发布权限。
见 [覆盖率、准确率与引用权衡](docs/2026-12-17/native-qa.md)。

上下文装包默认使用 `optimization_profile="baseline"`，保持历史选择目标。需要启用 gold-blind 的查询词项/分面覆盖与排名权重优化时，可设置
`SearchRequest(..., optimization_profile="facet_balanced_v1")`。
历史对照可设置 `RemePlusConfig(..., optimization_profile="facet_balanced_v1")` 或
`PACE_CONTEXT_OPTIMIZATION_PROFILE=facet_balanced_v1`。该开关不改变 BM25 + 向量 RRF、
适用性/版本门控、`[E#]` 编号、claim guard 或 `verify` 发布门禁。离线 A/B 复现：
`python eval/src/benchmark/pace_research/eval_rag_qa_optimization.py`。

### 历史实验兼容

以下 ReMe 适配器、旧协议与对照结果仅供复现。新入口无需安装 `reme` 可选依赖，也不执行工具历史压缩。

离线 benchmark 直接依赖的 `httpx`、`litellm`、`openai`、`python-dotenv` 与 `tiktoken` 已在 `benchmark` 可选依赖组中显式声明，避免依赖 GraphRAG 的传递安装；本机 `.venv` 已验证这些版本。完整 `uv lock --check --offline` 仍需要缓存中的 GraphRAG 包，当前环境缺少该缓存，未联网补齐。
历史 preflight 输入发生源码漂移时，使用 [`eval/src/benchmark/pace_research/rebind_preflight_inputs.py`](eval/src/benchmark/pace_research/rebind_preflight_inputs.py) 生成新的 task/revision；工具保留 `supersedes` 与源哈希、拒绝覆盖已有输出，不改写 R3/R4 历史清单。
生成后可用同一入口的 `--validate-source` 对新清单做只读验收：
`python -m benchmark.pace_research.rebind_preflight_inputs <new-manifest.json> --validate-source <superseded-manifest.json>`；验证器会报告当前可见文件、不可用外部快照和 lineage 状态，不会自动切换评测入口。
旧的 ReMe+ 原生上下文编排仍保留作兼容与实验用途，可用 `PaceKbSearchBackend` 把 PACE
证据接入 `ReMePlusPipeline`；`finalize_with_fallback()` 可处理生成失败或截断时的
抽取式引用降级。该旧管线的 `finalize_answer()` 只做本地引用/分面审计，不调用 PACE
`verify`，结果会标记 `publication_ready=false`；当前使用 `prenatal_rag.application.run_qa`。
分面缺口时还可对已命中文档执行有界 `traverse/read` 邻域补证，并对补充长片段自适应分片；
长原生片段按句段切分，在预算内保留每个原生锚点的可回指片段，并给定向查询预留候选名额。配对评测晋升门禁位于
[`eval/src/benchmark/pace_research/reme_plus_promotion_gate.py`](eval/src/benchmark/pace_research/reme_plus_promotion_gate.py)。
晋升门需要通过 `--question-ids` 和 `--l4-question-ids` 提供独立冻结的题目 ID JSON 数组，并通过 `--generation-model` 和 `--judge-model` 提供预期响应模型 ID；缺少参考、题目归类或逐题模型不一致、逐题记录不完整或重算汇总不一致时拒绝晋升。调用方须独立保护并核实参考题集和模型协议，门禁不会认证其来源。
配对结果保留既有的 `judge_input_sha256` payload 摘要，并新增 `judge_input_binding_sha256`：该绑定摘要可在不保存完整上下文原文的情况下独立重算，覆盖题目、答案、上下文摘要、实际 Judge system/user prompt 摘要、`messages_sha256` 与渲染版本。L4 safety Judge 使用同一绑定协议（`safety-v1`），不能只凭答案摘要通过安全门。门禁会核对绑定字段、题目归属、答案摘要和消息摘要；缺少新绑定的历史批次不能直接用于正式晋升。重点离线回归与冻结快照漂移记录见 [`docs/archive/2026-12-02/pace-judge-input-binding-contract-validation.json`](docs/archive/2026-12-02/pace-judge-input-binding-contract-validation.json) 和 [`docs/archive/2026-12-02/pace-nonbaseline-regression-venv.json`](docs/archive/2026-12-02/pace-nonbaseline-regression-venv.json)。
架构说明与当前评测边界见 [`docs/archive/2026-11-16/reme-plus-architecture.md`](docs/archive/2026-11-16/reme-plus-architecture.md)，
实现迭代与预算封存见 [`docs/archive/2026-11-16/reme-plus-iteration.md`](docs/archive/2026-11-16/reme-plus-iteration.md)，
查询规划、局部主题上下文、数值阈值分片与预算装包的分片上限扫掠和通用探针记录见
[`docs/archive/2026-11-16/reme-plus-topic-context-iteration-20261116.md`](docs/archive/2026-11-16/reme-plus-topic-context-iteration-20261116.md)。
历史 ReMe/PACE 的服务边界与代码拆分方案见
[`docs/archive/2026-11-23/reme-pace-service-boundary.md`](docs/archive/2026-11-23/reme-pace-service-boundary.md)；
代码已按该边界迁移：PACE 核心位于 `src/prenatal_rag/` + `src/prenatal_rag/service/`，
当前自研运行时框架的适配层位于 `src/pace_runtime/`；`prenatal_rag` 不再 import 运行时、`eval/src/benchmark` 或网络客户端。旧的 ReMe 适配目录已删除，不保留兼容路径。
真实中转站配对评分抽查见 [`docs/archive/2026-11-17/reme-plus-judge-reliability-review.md`](docs/archive/2026-11-17/reme-plus-judge-reliability-review.md)：
该轮实际完成 14 道双臂评分，逐条核对发现 Judge 的 claim verdict 与理由存在内部矛盾，
因此 14 题分数不足证明优于 ReMe，需独立强评分器或领域专家盲审。
逐条证据 JSON、审计输入和请求日志属于本地评测产物，按仓库约定只在本地保留（仓库只跟踪报告与 Markdown 摘要）。

最新配对评测状态见 [v11 检查点（2026-11-19）](docs/archive/2026-11-19/pace-v11-evaluation-checkpoint.md)：
v11 完成一次带门禁的离线核验，40/50 完整配对，PACE−ReMe 四轴均值 +0.0044，95% CI [−0.0224, 0.0356]，
符号检验 p=0.864166，相关性 −0.0120、完整性 −0.0023，安全违规两臂均为 0，晋升门槛拒绝；
v12 的多次续跑均在中转站 EOF/429 处按 fail-closed 封存，未形成可评分的完整生成集。
上述均为带缺失值的阶段性描述，不能作为超越结论。

固定 50 题开发回放的 RRF 深度扫描显示，在每通道深度 8 时，RRF 的来源召回
0.96、来源精度 0.31、词面召回 0.879，三个均值都高于 BM25 单通道的
0.95、0.2739、0.8771；向量单通道分别为 0.85、0.29、0.8304。这是描述性开发集
结果，不是 SOTA 证明：逐题配对 bootstrap 区间跨零，且没有独立 holdout、答案级
语义 Judge 或专家审阅。完整扫描见 [`pace-rrf-depth-sweep-v2.json`](docs/archive/2026-12-03/pace-rrf-depth-sweep-v2.json)。

当前离线实验状态与最新绑定见 [`docs/archive/2026-12-02/pace-current-experiment-state.md`](docs/archive/2026-12-02/pace-current-experiment-state.md)；当前索引可用 [`current_experiment_audit.py`](eval/src/benchmark/pace_research/current_experiment_audit.py) 只读复核索引哈希、目标审计证据哈希、验证报告、语义审阅门和状态文档引用。源码变化后可用 [`rebuild_current_experiment.py`](eval/src/benchmark/pace_research/rebuild_current_experiment.py) 先做只读预览，再显式 `--write --refresh-supplement` 重建当前绑定；候选深度扫掠不支持改变默认深度，语义审阅仍为 0/648，候选策略保持 exploratory，`production_ready=false`。

```mermaid
flowchart LR
    Q[问题 + 孕周/检查条件] --> BM25[BM25]
    Q --> VEC[向量检索]
    BM25 --> RRF[RRF 合并 k=60]
    VEC --> RRF
    RRF --> FILTER[条件过滤：丢弃明确不适用]
    FILTER --> PACE[PACE 证据包与引用/版本核验]
    PACE --> GEN[生成 [E1..En] 编号答案]
    GEN --> VERIFY[发布前 claim/引用/安全核验]
    VERIFY --> QA[类型安全决策]
```

## 实验驱动流程

所有候选策略都经过同一条离线、可追溯流程。协议先锁定固定策略和评分口径，再检查题集是否是真正的独立 holdout；执行门只生成计划，不在门禁阶段调用模型或网络。候选执行后，PACE 负责固定 BM25+向量 RRF 检索和证据核验，自研 QA 负责类型安全决策，最后才进入答案、引用和安全评测。

```mermaid
flowchart LR
    SPEC[预注册协议] --> HOLDOUT[独立题集预检]
    HOLDOUT --> GATE[执行门]
    GATE --> RETRIEVE[PACE：BM25 + 向量 RRF(k=60)]
    RETRIEVE --> QA[答案与安全评测]
    QA --> FRONTIER[前沿注册器]
    FRONTIER --> DECIDE{代理指标是否稳定}
    DECIDE -->|否| RETAIN[保留当前默认]
    DECIDE -->|是| REVIEW[独立 holdout + 语义/安全审阅]
    REVIEW --> PROMOTE[仍需通过生产门]
```

新协议固定 `qa_framework=pace_native`、`mandatory_reme=false` 和 `production_ready=false`。下列 v1 材料保留原先的冻结约束。

- [历史实验协议](docs/archive/2026-12-02/pace-experiment-protocol-contract-v1.json)：固定 `RRF(k=60)`、`candidate_limit=8`、ReMe 必选和 `production_ready=false`。
- [holdout 预检](docs/archive/2026-12-02/pace-independent-holdout-preflight-sample-v1.json)：拒绝历史题目、题干 NFKC 复用和非独立 split；当前本地 50 题不能冒充独立集。
- [执行门](docs/archive/2026-12-02/pace-experiment-execution-gate-independent-semantic-holdout-v1.json)：当前只允许规划，不允许执行。
- [当前索引只读审计](eval/src/benchmark/pace_research/current_experiment_audit.py)：校验哈希链、证据来源、验证账本和生产门状态。
- [更正后的实验前沿](docs/archive/2026-12-03/pace-experiment-frontier-corrected-v2.json)：撤回配置不一致的跨框架优势结论，并保留[历史记录及更正依据](docs/archive/2026-12-03/pace-cross-framework-comparison-correction.md)。

前沿注册器可以记录局部代理胜出，但不会把代理指标转换成整体 SOTA、语义质量或临床安全结论。 分面端点保留的当前代码重放也已明确拒绝三种保护策略，见 [`pace-facet-endpoint-reserve-frontier-note-v1.json`](docs/archive/2026-12-03/pace-facet-endpoint-reserve-frontier-note-v1.json)。当前推荐的统一快照是 [`pace-experiment-frontier-registry-v10.json`](docs/archive/2026-12-03/pace-experiment-frontier-registry-v10.json)，它按无环哈希策略绑定 v151/v141 实验账本；当前 v152 索引引用该快照并保留真实 service 三臂 BM25/向量/RRF 配对代理。历史 v1-v5 注册器仍保留用于追溯。真实资源分面回放的默认 cache 与当前 cases SHA 对齐，并在建索引前校验规划分面完整性；50/50 回放见 [`pace-service-facet-replay-current-v4.json`](docs/archive/2026-12-03/pace-service-facet-replay-current-v4.json)。只有独立题集、答案级语义评分、安全评估和授权审阅都完成后，候选才有资格进入生产晋升评估。

关键实验设计：**B0 冻结上下文 + B1 单变量对照**——B1 复用 B0 检索上下文，
只隔离"是否条件过滤"一个变量；任何检索侧改动都必须走运行时重检索臂才能被观测到
（见[批次十二](docs/archive/2026-09-15/pace-foundation-batch-12.md) §1）。

## 评估结果（最小闭环矩阵）

当前只保留支撑论文主结论所需的最小闭环矩阵；完整 E1–E7 其余面板、历史表格与旧协议版本已移出 README 和当前报告，原始产物仍保留在 `eval/src/benchmark/medical/results/`、`COVERAGE.json` 与 git 历史中，不再作为当前评估入口。

| 闭环环节 | 必要矩阵 | 当前状态 | 关键证据 |
|---|---|---|---|
| 领域主实验（H2、五项护栏与 H3） | 产前独立隐藏题集 P vs S；21 题开发试标签核 | **技术评测闭环（H2 不支持）**：v9 隐藏集 60 族/180 题 P vs S 技术评测已完成（360/360 槽，safety judge 接入；P checked 15 / S checked 4），六终点模型辅助判读 180 对：misuse 0.0722 vs 0.0778（配对差 -0.0056，95% CI [-0.0389, 0.0278]），task_success -0.0278 [-0.0722, 0.0167]，faithfulness +0.0639 [0.0172, 0.1117]，completeness +0.0109 [-0.0313, 0.0514]，required_statement_coverage +0.0052 [-0.0366, 0.0464]，valid_answer_coverage +0.0611 [0.0111, 0.1111]；H2 联合标准未满足（单 repeat、模型辅助、非独立人类盲评）。此前开发阶段记录：126 槽执行完成（9 `checked_answer`、33 `review_required`、84 `abstained`，生成调用 62/252）；42 个有正文槽位完成阶段一/二/仲裁盲评；7 族/21 题 gold 21/21、签核 true；补充开发批 21 族/63 题 gold 已冻结（VC-08/VC-09 gold 复核 6/6 通过，gold v2 23 族/69 题候选已组装待临床签核）；v8 语料 74 篇可用、容量满足 58/62，48 篇新增 PDF 自动文档预审完成（许可/相关性信号，独立签核待补）；v9 隐藏配额记录已回填 60 族/180 题；v9 技术编写 60 族/180 题已校验、技术 gold 已冻结并按 AGENTS.md 金标质量规则完成放行（SHA256 `427bba67701301593f8d08937c38cd9320b89dd25a9a505bd6d8dc151cc0bf49`；无有效异议；不以人类签核、标注来源或形式双盲阻塞）；暴露洁净语料筛查 0 组高置信新真冲突（2 组低置信候选 C1/C2 复核均 reject、0 确认；另筛选 4 组新来源暴露洁净真冲突候选 N1–N4，独立模型辅助复核确认 4/4，并已完成 v9 数据级语料/时间视图冻结（82 篇 = v8 74 + N1–N4 8 篇）、暴露锁与预注册草稿；按 AGENTS.md 金标质量与放行规则已完成质量放行；最终放行报告见 `eval/reports/hidden-v9-gold-release-report.md`；模型辅助证据复核，非独立人类临床签核）；`hidden_execution_allowed=false`、`confirmed_N=null` | 见 `eval/reports/development-pilot-results.md`、`eval/reports/development-pilot-plan.md`、`eval/reports/hidden-set-preregistration-preflight-v9/README.md` |
| 受控机制（E4/E5 + E7 检索消融） | E4：7 系统 × 4 事件 × 3 比例 × 3 cutoff（252 单元格）；E5：5 系统 × 20 冲突 + 10 对照（15 单元格）；E7 M1/M2/M3 检索消融 + M4 拆分（MedQA top-5 500 题 × 3 repeat） | **闭环** | E4 10%/top-10：Ours 撤回陈旧知识率 0.000 vs 全部基线 1.000，冲突目标 F1 1.000 vs 基线 0.000；E5 版本准确率 0.750 vs 0.500（配对 +0.25，95% CI [0.15, 0.35]）；M4 拆分：plain no-gate 覆盖 100.0%/准确率 95.1%，citation prompt no-gate 覆盖 33.6%/准确率 32.5%，citation prompt+gate 覆盖 27.1%/准确率 26.1%，Full bundled 覆盖 2.4%/准确率 2.3%；主要覆盖率收缩来自引用指令与 Full 的 insufficient-evidence 提示，门控与指令强耦合（历史本地 MedCPT 技术分解） |
| 外部问答泛化（E1 MedQA top-5） | 共享 3-repeat：Ours、BM25、Dense、Hybrid、MedRAG、LightRAG（500 题 × 3 次） | **闭环**；结论是覆盖率瓶颈，不宣称优越性 | Ours 0.0493 [0.0327, 0.0667]、覆盖率 5.27%（1,421/1,500 弃答）；基线 0.942–0.956、覆盖率 100%；五项配对差均 <0（p<0.001） |
| 外部检索（E2） | TREC-COVID 5 系统面板（35 单元格）；BioASQ 共享 API 面板（45 单元格，补充） | **闭环** | TREC-COVID：Hybrid 领先 Recall@20 与 nDCG@10，Ours 领先 MRR@20；BioASQ Recall@20：Hybrid 0.951、Ours 0.926、BM25 0.918、Dense 0.886、MedCPT 0.848 |
| 多跳基线表（E3 MedHopQA top-5） | 共享 3-repeat 协议下 7 个基线（BM25、Dense、Hybrid+重排、LightRAG、HippoRAG 2、BG-RAG、i-MedRAG） | **作为基线表闭环**；无共享 Ours 配对，按设计不将 Ours 放入配对比较；CER@5/10 结构上不可达（0；仅 top-20 的 6/342 题可能达到） | 7/7 单元格完成，342 题 × 3 次重复 = 1,026 条有效回答/系统；准确率 0.2641–0.3314，ER@5 0.00036–0.02471 |
| 可靠性与引用（E6，H3 随主实验） | E6 LLM Judge 抽样（≤50 组/系统）；双审与产前 H3 | **E6 双账号复评完成；H3 检错/拦截与反馈配对技术审计完成（模型辅助）** | LLM 判定 1,435 次、608 个唯一输入；Ours faithfulness 0.902 [0.844, 0.953]；平台账号 `labelstudio:1`/`labelstudio:7` 完成 259 条可回答性与 64 个引用位置双审并产出共识（模型辅助，非独立人工签核）（可回答性 227/259、引用 33/50）；Ours 弃答准确率 0.933（n=25）vs 基线 0.308–0.500，引用支持 0.983（n=10）vs 基线 0.000；H3 检错/拦截 P 灵敏度 0.948/特异度 0.119、S 0.989/0.032；H3 反馈配对实验 feedback checked 8/69 vs control 5/69（McNemar p=0.5488），endpoint task_success 25/69 vs 25/69，无显著语义提升；平台账号独立人类身份未核验，小样本描述性 |

**已移出最小闭环、不再追的面板：** E1 的 MedMCQA、MMLU-Med、PubMedQA、BioASQ QA（2026-12-18 移出活动范围）；E1/E3 的 top-10/top-20 宽 cutoff 单元格（含停在 HTTP 403、0/3,500 行的 MedQA top-20 基线面板及只完成 497/500 的 i-MedRAG MedQA top-5）；P1 GraphRAG/PathRAG 原生索引与正式结果（可选项，无正式结果）；历史表 3/4、架构分型与成本表等已被取代的描述性面板。

### 数据约束

- 现有 50/62 题为 `development_reuse` 开发复用集，不能冒充独立 holdout 或确认性主表。
- 21 题开发试标只覆盖 7 族 / 5 个任务族层，其中仅 3 族、7 题在冻结检索下产生正文答案；它是开发面板描述，不是独立 holdout 或确认性主表。
- gold v2 已完成 6 家族 `invariant_control` 义务分母对齐（项目 117），`roster_index` 与开发面板 `pilot.describe` 均通过；但 16 配额层缺失/单例层使 `pilot_simulation` 不可运行，`confirmed_N=null`，容量与真冲突停止规则不变。
- 公开问答中安全题仅 3 题、跨指南题仅 1 题；L3/L4 与新增安全草案仍待医学专家复核。
- 原语料覆盖 50 题中的 45 题（缺 `FDA-ultrasound-imaging`、`PMC-3410507`、`PubMed-24258515`），对应 recall 上限被语料锁定。

最小闭环报告同步入口：[医学最小闭环矩阵报告](eval/src/benchmark/medical/results/BENCHMARK_REPORT.md)、[三层证据](eval/src/benchmark/medical/results/THREE_TIER_EVALUATION.md)、[效果分析报告](docs/2026-12-17/pace-effect-analysis/REPORT.md)、[开发试标与答案盲评汇总](eval/reports/development-pilot-results.md)、[正式分析可行性审计](eval/reports/development-pilot-feasibility.md)。

## 代码架构

```
src/prenatal_rag/             # PACE 研究包（不依赖 benchmark.*）
├── evidence_store/       # 证据真值层：来源身份、页/span 锚点、chunk 文本（SQLite）
├── applicability/        # 孕周以天解析与三值适用性判断
├── retrieval/            # BM25/向量固定 RRF（图通道仅兼容/诊断附加）
├── conditions/           # chunk 级条件抽取、GaWindow、三值分类与 B1 过滤
├── evidence/             # 证据选择、版本引用核验与 supersession
tests/                    # pytest 测试（与源码结构对应）
docs/                     # 研究设计（2026-09-12）与基础批次进度（09-14/09-15）
```

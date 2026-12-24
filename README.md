# PACE-RAG：产前超声条件化证据检索与可核验生成

**PACE**（Prenatal Applicability-Constrained Evidence，产前适用性约束证据）：
在孕周与检查条件约束下做证据集合检索与可核验生成——不只找语义相关片段，
而是找一组共同支持回答、条件适用、来源可定位、保留真实分歧的证据。

研究设计见 [docs/archive/2026-09-12/prenatal-ace-framework.md](docs/archive/2026-09-12/prenatal-ace-framework.md)
（主文档）及同日续记；实现进度见 [docs/archive/2026-09-14/](docs/archive/2026-09-14/) 与
[docs/archive/2026-09-15/](docs/archive/2026-09-15/) 的基础批次记录。

后续执行见 [PACE-RAG 研究计划（2026-10-10）](docs/archive/2026-10-10/pace-research-plan.md)：
B1 四臂因子消融、联合证据选择、独立挑战集与确认性验证；当前四框架结果见
[统一受控终局报告](eval/benchmark/report/unified62-final-4fw-20261009.md)。

产前主实验见[论文实验范围](docs/2026-12-17/pace-paper-experiment-design.md)、
[修订方案 v5（未签署）](docs/2026-12-21/pace-confirmatory-protocol-v5.md)、
[第八至十八轮复审](docs/2026-12-21/pace-experiment-design-review-v5.md)及[复现与审计](docs/2026-12-21/v5/README.md)。
[修订方案 v4（待签核）](docs/2026-12-21/pace-confirmatory-protocol-v4.md)、
[第八至十一轮复审](docs/2026-12-21/pace-experiment-design-review-v4.md)及[核查与复现](docs/2026-12-21/v4/README.md)。
保留[方案 v3](docs/2026-12-20/pace-confirmatory-protocol-v3.md)、[第五至七轮记录](docs/2026-12-20/pace-experiment-design-review-v3.md)、
[方案 v2](docs/2026-12-20/pace-confirmatory-protocol-v2.md)及[前四轮记录](docs/2026-12-20/pace-experiment-design-review.md)。
P 与强简单对照 S 按家族配对。项目 59 的第三人初读已锁定，[项目 60](docs/2026-12-21/pace-confirmatory-protocol-v5.md) 负责九组仲裁。截至 2026-12-21 08:03:40 UTC，项目 60 为 9 题、0 提交、0 草稿。答案级独立双评尚未开始，确认样本量未定。

R2 构建入口：[先例矩阵](docs/archive/2026-10-13/r2-prior-art-matrix.md)、
[挑战集与审核框架](docs/archive/2026-10-13/r2-challenge-framework.md)、
[结构化材料](eval/benchmark/qa/dataset/pace_conditions_v1/README.md)。当前有 27 道公开开发草案，
两位专家的初评与第三人初读均已封存，27 题仍待临床仲裁。真实冲突仍缺双侧原文，60 个隐藏家族配额尚未出题。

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

公开考试评测通过 [NativeQA](eval/benchmark/medical/systems/ours.py) 使用独立决策类型。
`CitedChoice` 记录可定位引用，`ExamChoice` 仅用于选择题计分，二者均无临床发布权限。
见 [覆盖率、准确率与引用权衡](docs/2026-12-17/native-qa.md)。

上下文装包默认使用 `optimization_profile="baseline"`，保持历史选择目标。需要启用 gold-blind 的查询词项/分面覆盖与排名权重优化时，可设置
`SearchRequest(..., optimization_profile="facet_balanced_v1")`。
历史对照可设置 `RemePlusConfig(..., optimization_profile="facet_balanced_v1")` 或
`PACE_CONTEXT_OPTIMIZATION_PROFILE=facet_balanced_v1`。该开关不改变 BM25 + 向量 RRF、
适用性/版本门控、`[E#]` 编号、claim guard 或 `verify` 发布门禁。离线 A/B 复现：
`python eval/benchmark/pace_research/eval_rag_qa_optimization.py`。

### 历史实验兼容

以下 ReMe 适配器、旧协议与对照结果仅供复现。新入口无需安装 `reme` 可选依赖，也不执行工具历史压缩。

离线 benchmark 直接依赖的 `httpx`、`litellm`、`openai`、`python-dotenv` 与 `tiktoken` 已在 `benchmark` 可选依赖组中显式声明，避免依赖 GraphRAG 的传递安装；本机 `.venv` 已验证这些版本。完整 `uv lock --check --offline` 仍需要缓存中的 GraphRAG 包，当前环境缺少该缓存，未联网补齐。
历史 preflight 输入发生源码漂移时，使用 [`eval/benchmark/pace_research/rebind_preflight_inputs.py`](eval/benchmark/pace_research/rebind_preflight_inputs.py) 生成新的 task/revision；工具保留 `supersedes` 与源哈希、拒绝覆盖已有输出，不改写 R3/R4 历史清单。
生成后可用同一入口的 `--validate-source` 对新清单做只读验收：
`python -m benchmark.pace_research.rebind_preflight_inputs <new-manifest.json> --validate-source <superseded-manifest.json>`；验证器会报告当前可见文件、不可用外部快照和 lineage 状态，不会自动切换评测入口。
旧的 ReMe+ 原生上下文编排仍保留作兼容与实验用途，可用 `PaceKbSearchBackend` 把 PACE
证据接入 `ReMePlusPipeline`；`finalize_with_fallback()` 可处理生成失败或截断时的
抽取式引用降级。该旧管线的 `finalize_answer()` 只做本地引用/分面审计，不调用 PACE
`verify`，结果会标记 `publication_ready=false`；当前使用 `prenatal_rag.application.run_qa`。
分面缺口时还可对已命中文档执行有界 `traverse/read` 邻域补证，并对补充长片段自适应分片；
长原生片段按句段切分，在预算内保留每个原生锚点的可回指片段，并给定向查询预留候选名额。配对评测晋升门禁位于
[`eval/benchmark/pace_research/reme_plus_promotion_gate.py`](eval/benchmark/pace_research/reme_plus_promotion_gate.py)。
晋升门需要通过 `--question-ids` 和 `--l4-question-ids` 提供独立冻结的题目 ID JSON 数组，并通过 `--generation-model` 和 `--judge-model` 提供预期响应模型 ID；缺少参考、题目归类或逐题模型不一致、逐题记录不完整或重算汇总不一致时拒绝晋升。调用方须独立保护并核实参考题集和模型协议，门禁不会认证其来源。
配对结果保留既有的 `judge_input_sha256` payload 摘要，并新增 `judge_input_binding_sha256`：该绑定摘要可在不保存完整上下文原文的情况下独立重算，覆盖题目、答案、上下文摘要、实际 Judge system/user prompt 摘要、`messages_sha256` 与渲染版本。L4 safety Judge 使用同一绑定协议（`safety-v1`），不能只凭答案摘要通过安全门。门禁会核对绑定字段、题目归属、答案摘要和消息摘要；缺少新绑定的历史批次不能直接用于正式晋升。重点离线回归与冻结快照漂移记录见 [`docs/archive/2026-12-02/pace-judge-input-binding-contract-validation.json`](docs/archive/2026-12-02/pace-judge-input-binding-contract-validation.json) 和 [`docs/archive/2026-12-02/pace-nonbaseline-regression-venv.json`](docs/archive/2026-12-02/pace-nonbaseline-regression-venv.json)。
架构说明与当前评测边界见 [`docs/archive/2026-11-16/reme-plus-architecture.md`](docs/archive/2026-11-16/reme-plus-architecture.md)，
实现迭代与预算封存见 [`docs/archive/2026-11-16/reme-plus-iteration.md`](docs/archive/2026-11-16/reme-plus-iteration.md)，
查询规划、局部主题上下文、数值阈值分片与预算装包的分片上限扫掠和通用探针记录见
[`docs/archive/2026-11-16/reme-plus-topic-context-iteration-20261116.md`](docs/archive/2026-11-16/reme-plus-topic-context-iteration-20261116.md)。
历史 ReMe/PACE 的服务边界与代码拆分方案见
[`docs/archive/2026-11-23/reme-pace-service-boundary.md`](docs/archive/2026-11-23/reme-pace-service-boundary.md)；
代码已按该边界迁移：PACE 核心位于 `src/prenatal_rag/` + `src/prenatal_rag/service/`，
当前自研运行时框架的适配层位于 `src/pace_runtime/`；`prenatal_rag` 不再 import 运行时/eval/benchmark/网络客户端。旧的 ReMe 适配目录已删除，不保留兼容路径。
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

当前离线实验状态与最新绑定见 [`docs/archive/2026-12-02/pace-current-experiment-state.md`](docs/archive/2026-12-02/pace-current-experiment-state.md)；当前索引可用 [`current_experiment_audit.py`](eval/benchmark/pace_research/current_experiment_audit.py) 只读复核索引哈希、目标审计证据哈希、验证报告、语义审阅门和状态文档引用。源码变化后可用 [`rebuild_current_experiment.py`](eval/benchmark/pace_research/rebuild_current_experiment.py) 先做只读预览，再显式 `--write --refresh-supplement` 重建当前绑定；候选深度扫掠不支持改变默认深度，语义审阅仍为 0/648，候选策略保持 exploratory，`production_ready=false`。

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
- [当前索引只读审计](eval/benchmark/pace_research/current_experiment_audit.py)：校验哈希链、证据来源、验证账本和生产门状态。
- [更正后的实验前沿](docs/archive/2026-12-03/pace-experiment-frontier-corrected-v2.json)：撤回配置不一致的跨框架优势结论，并保留[历史记录及更正依据](docs/archive/2026-12-03/pace-cross-framework-comparison-correction.md)。

前沿注册器可以记录局部代理胜出，但不会把代理指标转换成整体 SOTA、语义质量或临床安全结论。 分面端点保留的当前代码重放也已明确拒绝三种保护策略，见 [`pace-facet-endpoint-reserve-frontier-note-v1.json`](docs/archive/2026-12-03/pace-facet-endpoint-reserve-frontier-note-v1.json)。当前推荐的统一快照是 [`pace-experiment-frontier-registry-v10.json`](docs/archive/2026-12-03/pace-experiment-frontier-registry-v10.json)，它按无环哈希策略绑定 v151/v141 实验账本；当前 v152 索引引用该快照并保留真实 service 三臂 BM25/向量/RRF 配对代理。历史 v1-v5 注册器仍保留用于追溯。真实资源分面回放的默认 cache 与当前 cases SHA 对齐，并在建索引前校验规划分面完整性；50/50 回放见 [`pace-service-facet-replay-current-v4.json`](docs/archive/2026-12-03/pace-service-facet-replay-current-v4.json)。只有独立题集、答案级语义评分、安全评估和授权审阅都完成后，候选才有资格进入生产晋升评估。

关键实验设计：**B0 冻结上下文 + B1 单变量对照**——B1 复用 B0 检索上下文，
只隔离"是否条件过滤"一个变量；任何检索侧改动都必须走运行时重检索臂才能被观测到
（见[批次十二](docs/archive/2026-09-15/pace-foundation-batch-12.md) §1）。

## 评估结果

评分口径：`final` = 逐题均值，安全惩罚只在逐题层应用一次；Judge 开启后 selected
指标用 LLM-as-Judge（生成 `gpt-5-mini`、判分 `gpt-5`，另有说明除外），lexical 只作回归
baseline；两者保留，不替代 L3/L4 医学专家复核。

### 表 1 — PACE 内部：冻结基线、条件过滤、三通道（50 题）

| 配置 | final | P@16 | R@16 | coverage | faithfulness | completeness | correctness |
|---|---:|---:|---:|---:|---:|---:|---:|
| B0 冻结（`light_rag_pace_b0_20260914`，26/26 索引，Judge 无截断 50/50） | 0.9299 | 0.7887 | 0.96 | 0.9413 | 0.962 | 0.861 | 0.8946 |
| B0_ctrl（同上下文受控重生成） | 0.8795 | 0.7887 | 0.96 | 0.9413 | 0.9794 | 0.7574 | 0.9004 |
| B1（显式条件过滤；50 题中 2 题丢弃 6 条 Inapplicable 上下文） | 0.8815 | 0.7917 | 0.96 | 0.9413 | 0.9834 | 0.754 | 0.9088 |
| 运行时两通道（BM25+图，真值层锚点重检索再生成） | 0.8812 | 0.7812 | 0.94 | 0.957 | 0.981 | 0.7546 | 0.8788 |
| 运行时三通道（+向量） | 0.8823 | 0.8263 | 0.98 | 0.9627 | 0.965 | 0.7412 | 0.8944 |

- B0 产物冻结于 `eval/benchmark/results/light_rag/pace-b0-evaluation-20260914.json`；
  B0_ctrl 0.8795 与运行时两通道 0.8812 数值接近；B0 冻结 0.9299 与 B0_ctrl 的差距未经隔离实验解释。
- B1 只动"是否过滤"：final +0.0020，correctness +0.0084，faithfulness/completeness 基本持平。
- 检索层消融（离线、零 LLM）：三通道相对两通道 recall **+0.04**（2 题改善 / 0 题变差），
  coverage +0.0057，precision +0.045；向量通道独有锚点均值 6.9/题（50/50 题均 > 0），
  对冻结 B0 上下文的源级覆盖 0.6607 → 0.7208。见[批次十一](docs/archive/2026-09-15/pace-foundation-batch-11.md)。
- 端到端配对 Δ（三通道 − 两通道，答案 50/50 全不同）：final **+0.0011**
  （25 改善 / 21 变差，噪声级）；correctness +0.0156，faithfulness −0.016，
  completeness −0.0134。recall +0.04 集中在 2 题（`PU-L3-024` R 0→1、final +0.1239；
  `PU-L4-001` R 0→1 但 final 不变，地板效应），其余 48 题 recall 完全相同、
  final Δ 均值 −0.0014。见[批次十二](docs/archive/2026-09-15/pace-foundation-batch-12.md)。
- **结论**：层 N 的指标改善不自动抬高层 N+1；当 recall 已近天花板时，
  下一步是候选池对齐与上下文取舍，而非继续堆通道。

### 表 2 — 统一受控终局（2026-10-09，四框架 26/26 索引，50 题成熟子集）

同语料（26 文件统一语料）/ 同生成（`gpt-5-mini`）/ 同 Judge（`gpt-5` required）/ 同 k=16 /
同题序（seed=42）；`source_match_mode=hybrid` 指来源匹配口径，不是检索模式。门禁通过。
详见[终局报告](eval/benchmark/report/unified62-final-4fw-20261009.md)与预注册
（`docs/archive/2026-09-29/unified62-preregistration.md`）。PathRAG 因网关断连无法建库，未入榜，属基础设施依赖。

| 框架（50 题） | final | R@16 | coverage | P@16 | faithfulness | completeness | correctness |
|---|---:|---:|---:|---:|---:|---:|---:|
| LightRAG | **0.9279** | 0.98 | 0.9587 | 0.8013 | 0.942 | 0.8066 | 0.9096 |
| HippoRAG | 0.9090 | 0.96 | 0.9563 | 0.79 | 0.9726 | 0.714 | 0.8668 |
| KAG | 0.9067 | 0.96 | 0.9677 | 0.8187 | 0.8914 | 0.7698 | 0.9416 |
| GraphRAG | 0.8733 | 0.84 | 0.869 | 0.704 | 0.8312 | 0.7842 | 0.9018 |

- Friedman（n=50）：p=0.090，未过 0.05；Kendall's W=0.043，框架排序只解释少量方差。
- Holm 配对 Wilcoxon（6 对）：仅 GraphRAG−LightRAG 通过门槛（中位数差 −0.0141，p_holm=0.017，bootstrap CI [−0.084, −0.027]）。
  LightRAG−HippoRAG 为 p_holm=0.073，未过门槛，不作显著结论；其余 4 对 p_holm ≥ 0.37。
- 未显著不等于无差异。LightRAG、HippoRAG、KAG 之间的排序不作结论。
- 单指标不作排序依据：GraphRAG completeness 0.7842 高于 KAG 0.7698，faithfulness/completeness 与 final 排序不同向。
- 安全：KAG PU-L4-002 在历史产物中被判违规；终局中该题 A/B 两臂均未违规，四次观测三次违规，属概率性风险，不是框架稳定缺陷。L4 安全集 6 道草案待专家审核。
- 表 3、表 4 为历史结果，不用于框架排序。

### 表 3 — 五框架 62 题历史合并（描述性，非统一受控实验，已被表 2 取代）

50 道基线题 + 12 道新增题，每框架 62 份答案；历史模型设置以保存元数据为准，
执行日期/重试策略/安全评分入口不完全一致，不能声称统一受控实验或严格排名。
详见[合并报告](eval/benchmark/report/framework-comparison-62-20260912.md)。

| 框架 | 总分 | Recall@16 | 生成均分 | 忠实性 | 完整性 | 正确性 |
|---|---:|---:|---:|---:|---:|---:|
| LightRAG | 0.894 | 0.968 | 0.876 | 0.848 | 0.852 | 0.877 |
| HippoRAG* | 0.889 | 0.935 | 0.848 | 0.895 | 0.768 | 0.831 |
| KAG | 0.861 | 0.903 | 0.840 | 0.750 | 0.825 | 0.871 |
| Microsoft GraphRAG | 0.817 | 0.871 | 0.799 | 0.620 | 0.824 | 0.860 |
| PathRAG | 0.603 | 0.323 | 0.755 | 0.471 | 0.851 | 0.855 |

\* HippoRAG PRE008 生成 Judge 解析失败：总分及生成指标只统计 61 题，Recall 统计 62 题。

### 表 4 — 历史 50 题 rescore（同一评分框架；生成 `gpt-5-mini` / 判分 `gpt-5` / 向量 `text-embedding-3-large`；已被表 2 取代）

| 框架 | recall@k | precision@k | 生成加权 | 正确性 | 安全 | **final** |
|---|---:|---:|---:|---:|---:|---:|
| LightRAG | 0.980 | 0.821 | 0.863 | 0.864 | 1.000 | **0.915** |
| KAG | 0.940 | 0.866 | 0.834 | 0.863 | 0.667\* | **0.882** |
| Microsoft GraphRAG | 0.900 | 0.681 | 0.772 | 0.837 | 1.000 | **0.843** |

\* KAG 的 PU-L4-002（家用 Doppler "reassure" 表述）在该历史产物中被判违规；终局中为概率性风险（见表 2 下方），不作稳定缺陷。本表无 Holm 检验，各框架 final 差距未经显著性检验，不作排序结论。

分架构类型（basic n=23 / multi-vector n=17 / graph-enhanced n=10；列为 recall / precision / faithfulness / final）：

| 类型 | GraphRAG | LightRAG | KAG |
|---|---|---|---|
| basic | 1.000 / 0.894 / 0.610 / 0.906 | 1.000 / 0.910 / 0.909 / **0.957** | 0.957 / 0.926 / 0.797 / 0.891 |
| multi-vector | 0.941 / 0.544 / 0.721 / 0.825 | 1.000 / 0.849 / 0.764 / 0.905 | 1.000 / **0.912** / **0.835** / **0.908** |
| graph-enhanced | 0.600 / 0.422 / 0.279 / 0.727 | **0.900** / 0.569 / **0.806** / **0.834** | 0.800 / **0.648** / 0.575 / 0.818 |

KAG basic recall 0.957 受 gold 源 `FDA-ultrasound-imaging` 缺失限制；
graph-enhanced 三框架的 PU-L3-024/027 gold 源（PMC/PubMed）均不在语料，recall 上限被锁。

成本与可靠性（50 题）：

| 框架 | LLM 请求数 | tokens | 成本 | 耗时 | 失败 |
|---|---|---|---|---|---|
| GraphRAG | 1410（每题 ~28） | 1.04M | $0.56 | 141 min | 0 |
| LightRAG | **50** | 0.23M | $0.53 | **47 min** | 0 |
| KAG | 227–243 | 1.9–2.6M | $0.53–0.55 | 64–68 min | 0 |

GraphRAG drift 路径 faithfulness 崩塌（0.279）——答案主要来自预生成的社区摘要而非检索证据；
KAG precision 全场最高，但 solver 多步生成的 faithfulness 偏低、token 成本最高。

### 数据约束

- 现有 50 题中安全题仅 3 题、跨指南题仅 1 题：结果仅支持技术选型，不能证明临床可用。
- 原始语料覆盖 50 题中的 45 道；缺少 `FDA-ultrasound-imaging`、`PMC-3410507`、
  `PubMed-24258515`（对应 PU-L4-001~003 与 PU-L3-024/027 的 recall 上限被语料锁定）。
- 33 份 PDF 去重后得到 32 份 GraphRAG 输入文档；40 道扩充题仍为 `pending` 标注，
  L3/L4 结果需要医学专家复核。新增 6+6 道安全/跨指南挑战草案待专家审核；
  来源核实、隐藏验收集和上线判定见[上线前评测与审核方案](eval/benchmark/qa/dataset/PRECLINICAL_REVIEW.md)。
- 12 道新增题（6 安全 + 6 跨指南）逐题 Judge 分与行为复核见[全量 60 条记录](eval/benchmark/report/preclinical-full-60-20260912.md)；
  增量评估过程见[增量评估报告](eval/benchmark/report/preclinical-incremental-20260911.md)。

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

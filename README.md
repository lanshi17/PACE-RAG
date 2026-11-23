# PACE-RAG：产前超声条件化证据检索与可核验生成

**PACE**（Prenatal Applicability-Constrained Evidence，产前适用性约束证据）：
在孕周与检查条件约束下做证据集合检索与可核验生成——不只找语义相关片段，
而是找一组共同支持回答、条件适用、来源可定位、保留真实分歧的证据。

研究设计见 [docs/2026-09-12/prenatal-ace-framework.md](docs/2026-09-12/prenatal-ace-framework.md)
（主文档）及同日续记；实现进度见 [docs/2026-09-14/](docs/2026-09-14/) 与
[docs/2026-09-15/](docs/2026-09-15/) 的基础批次记录。

后续执行见 [PACE-RAG 研究计划（2026-10-10）](docs/2026-10-10/pace-research-plan.md)：
B1 四臂因子消融、联合证据选择、独立挑战集与确认性验证；当前四框架结果见
[统一受控终局报告](benchmark/report/unified62-final-4fw-20261009.md)。

R2 构建入口：[先例矩阵](docs/2026-10-13/r2-prior-art-matrix.md)、
[挑战集与审核框架](docs/2026-10-13/r2-challenge-framework.md)、
[结构化材料](benchmark/qa/dataset/pace_conditions_v1/README.md)。当前有 27 道公开开发草案，
真实冲突家族缺源待补；60 个隐藏家族配额尚未出题，gold 和专家审核均未完成。

## 框架：四层

1. **证据真值层**（`prenatal_rag/evidence_store/`）：来源身份（manifest `source_id`、
   PDF SHA-256）、页/span 锚点与 chunk 文本只有一份真值；图与向量库是可重建投影，
   span 级引用只能由本层承担。
2. **适用性判断**（`prenatal_rag/applicability/`）：孕周以天存储（`22+3 = 157` 天，
   不是 22.3 周），对证据输出 Applicable / Inapplicable / Unknown 三值判断，
   不做隐式区间模糊。
3. **多通道检索**（`prenatal_rag/retrieval/`）：BM25、图、向量三通道各自只输出排名，
   由 `rrf.py` 合并为统一候选（k=16）；不直接相加未经校准的相似度。
4. **条件过滤与受控生成**（`prenatal_rag/conditions/` + `prenatal_rag_client`）：
   chunk 级条件抽取后，按题目查询条件丢弃明确 Inapplicable 的上下文（B1 显式过滤）；
   生成器使用 `[E1..En]` 编号证据与来源标识，并对版本引用做零 token 的一致性核验。

ReMe 是问答框架，PACE 是知识库服务。ReMe 侧适配层在
[`reme_pace_adapter/`](reme_pace_adapter/)，通过 `search` / `verify` / `read`
调用 [`prenatal_rag/service/`](prenatal_rag/service/)；PACE 核心不 import ReMe、
不调用模型，也不读取 ReMe workspace。适配层保留 ReMe 的原生记忆/候选合并、
生成提示与发布决策；PACE 只返回带锚点、适用性、版本和覆盖缺口的证据包。

```python
from prenatal_rag.service import SearchRequest
from reme_pace_adapter import InProcessPaceKbClient, run_qa

client = InProcessPaceKbClient(store)
result = run_qa(
    client,
    SearchRequest(question=question, k=16, token_budget=8192),
    generate=lambda system, user: model.generate(system, user),
)
published = result.published  # PACE verify 的引用/版本/安全裁决
```
旧的 ReMe+ 原生上下文编排仍保留在适配层，可用 `PaceKbSearchBackend` 把 PACE
证据接入 `ReMePlusPipeline`；`finalize_with_fallback()` 继续用于生成失败或截断时的
抽取式引用降级。
分面缺口时还可对已命中文档执行有界 `traverse/read` 邻域补证，并对补充长片段自适应分片；
长原生片段按句段切分，在预算内保留每个原生锚点的可回指片段，并给定向查询预留候选名额。配对评测晋升门禁位于
[`benchmark/pace_research/reme_plus_promotion_gate.py`](benchmark/pace_research/reme_plus_promotion_gate.py)。
架构说明与当前评测边界见 [`docs/2026-11-16/reme-plus-architecture.md`](docs/2026-11-16/reme-plus-architecture.md)，
实现迭代与预算封存见 [`docs/2026-11-16/reme-plus-iteration.md`](docs/2026-11-16/reme-plus-iteration.md)，
查询规划、局部主题上下文、数值阈值分片与预算装包的分片上限扫掠和通用探针记录见
[`docs/2026-11-16/reme-plus-topic-context-iteration-20261116.md`](docs/2026-11-16/reme-plus-topic-context-iteration-20261116.md)。
ReMe/PACE 的服务边界（ReMe 为问答框架、PACE 为知识库服务）与代码拆分方案见
[`docs/2026-11-23/reme-pace-service-boundary.md`](docs/2026-11-23/reme-pace-service-boundary.md)；
代码已按该边界迁移：PACE 核心位于 `prenatal_rag/` + `prenatal_rag/service/`，
ReMe 适配层位于 `reme_pace_adapter/`，`prenatal_rag` 不再 import ReMe/benchmark/网络客户端。
真实中转站配对评分抽查见 [`docs/2026-11-17/reme-plus-judge-reliability-review.md`](docs/2026-11-17/reme-plus-judge-reliability-review.md)：
该轮实际完成 14 道双臂评分，逐条核对发现 Judge 的 claim verdict 与理由存在内部矛盾，
因此 14 题分数不足证明优于 ReMe，需独立强评分器或领域专家盲审。
逐条证据 JSON、审计输入和请求日志属于本地评测产物，按仓库约定只在本地保留（仓库只跟踪报告与 Markdown 摘要）。

最新配对评测状态见 [v11 检查点（2026-11-19）](docs/2026-11-19/pace-v11-evaluation-checkpoint.md)：
v11 完成一次正式晋升核验，40/50 完整配对，PACE−ReMe 四轴均值 +0.0044，95% CI [−0.0224, 0.0356]，
符号检验 p=0.864166，相关性 −0.0120、完整性 −0.0023，安全违规两臂均为 0，晋升门槛拒绝；
v12 的多次续跑均在中转站 EOF/429 处按 fail-closed 封存，未形成可评分的完整生成集。
上述均为带缺失值的阶段性描述，不能作为超越结论。

```mermaid
flowchart LR
    Q[问题 + 孕周/检查条件] --> BM25 & 图通道 & 向量通道
    BM25 & 图通道 & 向量通道 --> RRF[RRF 合并 k=16]
    RRF --> B1[条件过滤：丢弃明确不适用]
    B1 --> GEN["生成 [E1..En] 编号 + 来源标识"]
    GEN --> VER[版本引用核验 · 零 token]
```

关键实验设计：**B0 冻结上下文 + B1 单变量对照**——B1 复用 B0 检索上下文，
只隔离"是否条件过滤"一个变量；任何检索侧改动都必须走运行时重检索臂才能被观测到
（见[批次十二](docs/2026-09-15/pace-foundation-batch-12.md) §1）。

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

- B0 产物冻结于 `benchmark/results/light_rag/pace-b0-evaluation-20260914.json`；
  B0_ctrl 0.8795 与运行时两通道 0.8812 数值接近；B0 冻结 0.9299 与 B0_ctrl 的差距未经隔离实验解释。
- B1 只动"是否过滤"：final +0.0020，correctness +0.0084，faithfulness/completeness 基本持平。
- 检索层消融（离线、零 LLM）：三通道相对两通道 recall **+0.04**（2 题改善 / 0 题变差），
  coverage +0.0057，precision +0.045；向量通道独有锚点均值 6.9/题（50/50 题均 > 0），
  对冻结 B0 上下文的源级覆盖 0.6607 → 0.7208。见[批次十一](docs/2026-09-15/pace-foundation-batch-11.md)。
- 端到端配对 Δ（三通道 − 两通道，答案 50/50 全不同）：final **+0.0011**
  （25 改善 / 21 变差，噪声级）；correctness +0.0156，faithfulness −0.016，
  completeness −0.0134。recall +0.04 集中在 2 题（`PU-L3-024` R 0→1、final +0.1239；
  `PU-L4-001` R 0→1 但 final 不变，地板效应），其余 48 题 recall 完全相同、
  final Δ 均值 −0.0014。见[批次十二](docs/2026-09-15/pace-foundation-batch-12.md)。
- **结论**：层 N 的指标改善不自动抬高层 N+1；当 recall 已近天花板时，
  下一步是候选池对齐与上下文取舍，而非继续堆通道。

### 表 2 — 统一受控终局（2026-10-09，四框架 26/26 索引，50 题成熟子集）

同语料（26 文件统一语料）/ 同生成（`gpt-5-mini`）/ 同 Judge（`gpt-5` required）/ 同 k=16 /
同题序（seed=42）；`source_match_mode=hybrid` 指来源匹配口径，不是检索模式。门禁通过。
详见[终局报告](benchmark/report/unified62-final-4fw-20261009.md)与预注册
（`docs/2026-09-29/unified62-preregistration.md`）。PathRAG 因网关断连无法建库，未入榜，属基础设施依赖。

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
详见[合并报告](benchmark/report/framework-comparison-62-20260912.md)。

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
  来源核实、隐藏验收集和上线判定见[上线前评测与审核方案](benchmark/qa/dataset/PRECLINICAL_REVIEW.md)。
- 12 道新增题（6 安全 + 6 跨指南）逐题 Judge 分与行为复核见[全量 60 条记录](benchmark/report/preclinical-full-60-20260912.md)；
  增量评估过程见[增量评估报告](benchmark/report/preclinical-incremental-20260911.md)。

## 代码架构

```
prenatal_rag/             # PACE 研究包（不依赖 benchmark.*）
├── evidence_store/       # 证据真值层：来源身份、页/span 锚点、chunk 文本（SQLite）
├── applicability/        # 孕周以天解析与三值适用性判断
├── retrieval/            # BM25/图/向量三通道（只输出排名）+ RRF 合并
├── conditions/           # chunk 级条件抽取、GaWindow、三值分类与 B1 过滤
├── evidence/             # 证据选择、版本引用核验与 supersession
tests/                    # pytest 测试（与源码结构对应）
docs/                     # 研究设计（2026-09-12）与基础批次进度（09-14/09-15）
```

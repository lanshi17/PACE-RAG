# PACE-RAG 工作数据分析报告（组会汇报版）

> 数据冻结日期：2026-12-22 ｜ 数据集：`prenatal-qa-unified62-seed42`（62 题，`development_reuse`）
> 结论性质：**开发复用集与受控机制实验的探索性/描述性分析，不构成确认性、临床安全或 SOTA 声明。**

---

## 摘要：可以带上组会讲的四组结论

| 模块 | 核心数据 | 结论口径 |
|---|---|---|
| **EvalKit S1 2×2 因子实验** | A00 / A10 / A01 / A11 的 `gold_source_recall` 为 0.6371 / 0.6371 / 0.6532 / 0.6532；去重主效应 +0.0161（95% CI [-0.0323, 0.0806]，p_Holm=1.0） | 前置过滤主效应为 0；去重方向为正但不显著；`S1_to_S2_signal` 门控未通过 |
| **EvalKit S2 预算/来源限额敏感性** | `k=8` 对比 +0.0161（CI 跨零）；`max_per_source=1` 时 A11 达 **0.7823**，对比 +0.1452（95% CI [0.0645, 0.2339]，p_Holm=0.0032） | 仅在来源限额=1 时出现正信号，标记为候选假设，**非确认性发现** |
| **EvalKit S3 MMR 对照** | `S_mmr` 0.6210 vs A11 0.6532，差 −0.0323（95% CI [-0.0968, 0.0323]，p_Holm=0.4436） | MMR 未超过 A11；保留 A11 为默认开发选择器 |
| **项目整体证据** | 四框架统一受控终局、内部消融、E4 受控机制、外部公开基准与 Native QA 权衡 | 可讲“机制显著 + 端到端覆盖率瓶颈 + 检索代理收益不传导”，不可讲 SOTA 或临床可用 |

---

## 1. EvalKit 离线证据选择实验：S1–S3

![图 1 EvalKit S1–S3 总览](figures/fig01_evalkit_s1_s3.png)

> 图 1A–C：S1 四臂与因子对比、六指标热图；图 1D–E：S2 预算/来源限额敏感性；图 1F：S3 MMR vs A11 各指标差值。
> 所有指标基于 62 题 `development_reuse` 开发集，`k=16`、`token_budget=8192`（除非单独注明）。差值使用配对 bootstrap 95% CI，p 值在阶段×指标族内做 Holm 校正。

### 1.1 S1：前置过滤位置 × 来源去重（2×2 因子）

**四臂均值**

| 实验 | 臂配置 | gold_source_recall | context_precision | context_recall | coverage@k | miss@k | budget_compliance |
|---|---|---:|---:|---:|---:|---:|---:|
| A00 | 无前置过滤 + 无去重（基线） | 0.6371 | 0.6743 | 0.7742 | 0.8003 | 0.0484 | 1.0000 |
| A10 | 前置过滤 + 无去重 | 0.6371 | 0.6752 | 0.7742 | 0.8003 | 0.0484 | 1.0000 |
| A01 | 无前置过滤 + 去重 | 0.6532 | 0.6682 | 0.7903 | 0.7981 | 0.0484 | 1.0000 |
| A11 | 前置过滤 + 去重 | 0.6532 | 0.6693 | 0.7903 | 0.7981 | 0.0484 | 1.0000 |

**因子对比（主指标 gold_source_recall）**

| 对比 | 系数含义 | n | 均值差 | 95% CI | p_raw | p_Holm |
|---|---|---:|---:|---|---:|---:|
| `prefilter_main` | 前置过滤主效应 | 62 | +0.0000 | [0.0000, 0.0000] | 1.0 | 1.0 |
| `dedup_main` | 去重主效应 | 62 | +0.0161 | [-0.0323, 0.0806] | 0.7664 | 1.0 |
| `prefilter_x_dedup` | 交互效应 | 62 | +0.0000 | [0.0000, 0.0000] | 1.0 | 1.0 |
| `A11_vs_A00` | 完整策略 vs 基线 | 62 | +0.0161 | [-0.0323, 0.0806] | 0.7664 | 1.0 |

**解读**

- 前置过滤在本口径下**主效应为 0**：A10 与 A00 的逐题 recall 完全相同；仅 2/62 题选中锚点顺序有差异。
- 去重带来 +0.0161 的均值差，来自 3 题变化（+1、+1、−1，净 +1 题），区间跨零且 Holm 校正后不显著。
- 门控 `S1_to_S2_signal = false`：按计划保持 S2 为探索性可行性筛查，**不升级 H1 主张**。

### 1.2 S2：选择预算与来源限额敏感性（探索性）

**实验配置与主指标**

| 实验 | 臂 | k | max_per_source | gold_source_recall | context_precision | context_recall | coverage@k |
|---|---|---:|---:|---:|---:|---:|---:|
| A00_k8 | A00 | 8 | 2 | 0.6371 | 0.6757 | 0.7742 | 0.8003 |
| A11_k8 | A11 | 8 | 2 | 0.6532 | 0.6691 | 0.7903 | 0.7981 |
| A00_src1 | A00 | 16 | 1 | 0.6371 | 0.6743 | 0.7742 | 0.8003 |
| A11_src1 | A11 | 16 | 1 | **0.7823** | 0.6665 | **0.8871** | 0.7995 |

**对比与门控**

| 对比 | 指标 | n | 均值差 | 95% CI | p_raw | p_Holm | 门控结果 |
|---|---|---:|---:|---|---:|---:|---|
| `A11_vs_A00_at_k8` | gold_source_recall | 62 | +0.0161 | [-0.0323, 0.0806] | 0.7664 | 0.7664 | `S2_k8_direction_check = false` |
| `A11_vs_A00_at_src1` | gold_source_recall | 62 | **+0.1452** | [0.0645, 0.2339] | 0.0016 | **0.0032** | `S2_src1_direction_check = true` |
| `A11_vs_A00_at_src1` | context_recall | 62 | +0.1129 | [0.0484, 0.1935] | 0.0083 | 0.0166 | — |
| `A11_vs_A00_at_src1` | context_precision | 62 | −0.0078 | [-0.0527, 0.0358] | 0.7262 | 1.0 | — |

**解读**

- `k=8` 下对比方向与 `k=16` 相同（+0.0161），区间跨零，预算稳定性未获支持。
- `max_per_source=1` 时 A11 提升到 0.7823，A11−A00 差 +0.1452（CI 不含零）；context_recall 同步 +0.1129，precision 轻微下降但不显著。
- 门控 `S2_src1_direction_check` 仅允许将“更严格来源限额下 A11 优于 A00”**交接近期候选假设**，不能作为确认性结论；完整敏感性分析需另行冻结协议。

### 1.3 S3：MMR vs 适用性过滤 + 去重（A11）

| 实验 | arm | gold_source_recall | context_precision | context_recall | coverage@k | miss@k | budget_compliance |
|---|---|---:|---:|---:|---:|---:|---:|
| A11 | A11 | 0.6532 | 0.6693 | 0.7903 | 0.7981 | 0.0484 | 1.0000 |
| S_mmr | S_mmr | 0.6210 | 0.6419 | 0.7742 | 0.8056 | 0.0484 | 1.0000 |

| 指标 | 差值（S_mmr − A11） | 95% CI | p_raw | p_Holm |
|---|---:|---|---:|---:|
| gold_source_recall | −0.0323 | [-0.0968, 0.0323] | 0.4436 | 0.4436 |
| context_precision | −0.0274 | [-0.0579, 0.0028] | 0.0823 | 0.0823 |
| context_recall | −0.0161 | [-0.0806, 0.0323] | 0.7664 | 0.7664 |
| coverage@k | +0.0075 | [-0.0161, 0.0323] | 0.5582 | 0.5582 |
| miss@k / budget_compliance | 0 / 0 | [0, 0] | 1.0 | 1.0 |

- 门控 `S3_mmr_vs_A11_direction = false`：MMR 未给出正向 CI，按计划保留 A11 为默认开发选择器。

### 1.4 口径提醒：不要混用旧表

旧产物 `eval/benchmark/results/pace_research/offline_compare/offline-compare.json` 中 `A00=0.8226 / A11=0.8468` 对应 `mean_selected≈15.9`（未施加 8192 预算上限）。本报告采用冻结协议的 `token_budget=8192`，`mean_selected≈6.5`，结果与既有 `source_cap_mps2-20261019-v2-B8192.json` 一致（A00 0.6371 / A11 0.6532）。**组会引用请以 8192 口径为准。**

---

## 2. 探索性分层与逐题变化

![图 2 探索性分层与逐题变化](figures/fig02_slices_per_question.png)

> 图 2A–C：`A11_src1 − A00_src1` 按难度/架构类型/题型的描述性切片（仅描述，不做显著性检验）；图 2D：三个主要对比的逐题差值题数分布。

### 2.1 S2 src-cap=1 对比的分层均值（描述性）

**按难度**

| 难度 | n | 均值差 | 95% CI（描述性） |
|---|---:|---:|---|
| L1 | 20 | +0.0000 | [0.0000, 0.0000] |
| L2 | 17 | +0.3529 | [0.1176, 0.5882] |
| L3 | 16 | +0.0625 | [0.0000, 0.1563] |
| L4 | 9 | +0.2222 | [0.0000, 0.5556] |

**按架构类型**

| rag_arch_type | n | 均值差 | 95% CI（描述性） |
|---|---:|---:|---|
| basic | 29 | +0.0690 | [0.0000, 0.1724] |
| graph-enhanced | 16 | +0.0625 | [0.0000, 0.1563] |
| multi-vector | 17 | +0.3529 | [0.1176, 0.5882] |

**按题型（节选全 8 类）**

| question_type | n | 均值差 | 95% CI（描述性） |
|---|---:|---:|---|
| cross_guideline | 7 | +0.0714 | [0.0000, 0.2143] |
| differential_diagnosis | 4 | +0.1250 | [0.0000, 0.3750] |
| genetic_counseling | 2 | +0.0000 | [0.0000, 0.0000] |
| measurement_standard | 12 | +0.0000 | [0.0000, 0.0000] |
| plane_identification | 6 | +0.0000 | [0.0000, 0.0000] |
| safety | 9 | +0.2222 | [0.0000, 0.5556] |
| structural_anomaly | 9 | +0.5556 | [0.2222, 0.8889] |
| workflow_decision | 13 | +0.0769 | [0.0000, 0.2308] |

> 以上切片均为 `exploratory_descriptive_only`；样本量小的类别（如 genetic_counseling n=2）仅作展示，不可作推断。

### 2.2 逐题变化

| 对比 | 变化题数 | 变化明细（gold_source_recall 差值） |
|---|---:|---|
| A11 − A00 | 3 / 62 | `PU-L2-018` +1、`PU-L2-030` +1、`PU-L3-032` −1 |
| A11_src1 − A00_src1 | 10 / 62 | 8 题 +1；`PU-L3-028`、`PU-L3-PRE009` 各 +0.5；无负向变化 |
| S_mmr − A11 | 4 / 62 | `PU-L3-032` +1；`PU-L2-018`、`PU-L2-030`、`PU-L3-031` 各 −1 |

---

## 3. 项目整体证据图谱

![图 3 项目整体证据图谱](figures/fig03_evidence_landscape.png)

> 图 3A：四框架统一受控终局热图；图 3B：PACE 内部消融；图 3C：E4 受控动态知识库（10%，top-10）；图 3D：外部问答覆盖率瓶颈；图 3E：MedQA 共享协议 top-5；图 3F：BioASQ 检索；图 3G：Native QA 补答权衡；图 3H：RRF 深度 8 检索对照。

### 3.1 四框架统一受控终局（50 题成熟子集）

同语料（26 文件）/ 同生成（`gpt-5-mini`）/ 同 Judge（`gpt-5`）/ 同 `k=16` / 同题序（seed=42）。
来源：`eval/benchmark/results/unified62/summary.json`、`eval/benchmark/report/unified62-final-4fw-20261009.md`。

| 框架 | final | R@16 | coverage | P@16 | faithfulness | completeness | correctness |
|---|---:|---:|---:|---:|---:|---:|---:|
| LightRAG | **0.9279** | 0.98 | 0.9587 | 0.8013 | 0.9420 | 0.8066 | 0.9096 |
| HippoRAG | 0.9090 | 0.96 | 0.9563 | 0.7900 | 0.9726 | 0.7140 | 0.8668 |
| KAG | 0.9067 | 0.96 | 0.9677 | 0.8188 | 0.8914 | 0.7698 | 0.9416 |
| GraphRAG | 0.8733 | 0.84 | 0.8690 | 0.7040 | 0.8312 | 0.7842 | 0.9018 |

**显著性**：Friedman（n=50）统计量 6.489，p=0.0901，Kendall's W=0.0433（未过 0.05）；Holm 配对 Wilcoxon（6 对）中仅 GraphRAG−LightRAG 通过门控（median diff −0.0141，p_holm=0.0168；bootstrap CI [−0.0843, −0.0266]）。**LightRAG/HippoRAG/KAG 之间不作排序结论。**

### 3.2 PACE 内部消融（50 题）

来源：`eval/benchmark/results/light_rag/pace-b0-evaluation-20260914.json`、`eval/benchmark/results/corpus-condition-20260915/b1_end_to_end_ctrl.json`、`three_channel_end_to_end.json`。

| 配置 | final | P@16 | R@16 | coverage | faithfulness | completeness | correctness |
|---|---:|---:|---:|---:|---:|---:|---:|
| B0 冻结 | 0.9299 | 0.7887 | 0.9600 | 0.9413 | 0.9620 | 0.8610 | 0.8946 |
| B0_ctrl 同上下文重生成 | 0.8795 | 0.7887 | 0.9600 | 0.9413 | 0.9794 | 0.7574 | 0.9004 |
| B1 显式条件过滤 | 0.8815 | 0.7917 | 0.9600 | 0.9413 | 0.9834 | 0.7540 | 0.9088 |
| 运行时 2 通道（BM25+图） | 0.8812 | 0.7812 | 0.9400 | 0.9570 | 0.9810 | 0.7546 | 0.8788 |
| 运行时 3 通道（+向量） | 0.8823 | 0.8263 | 0.9800 | 0.9627 | 0.9650 | 0.7412 | 0.8944 |

- B1 仅改变“是否条件过滤”：final +0.0020、correctness +0.0084；50 题中仅 2 题丢弃 6 条 Inapplicable 上下文。
- 三通道 vs 两通道：检索层 recall +0.04（仅 2 题改善 / 0 题变差），端到端 final +0.0011（25 改善 / 21 变差，噪声级）；faithfulness −0.016、completeness −0.0134。
- 结论：**层 N 的检索指标改善不自动抬高层 N+1 的生成指标**。

### 3.3 受控机制实验：E4 动态知识库与 E5 版本冲突

来源：`eval/benchmark/medical/results/e4/generation/summary.json`、`eval/benchmark/medical/results/e5/e5_summary.json`、`docs/2026-12-17/pace-effect-analysis/REPORT.md`。

E4（30 个合成主题、120 事件题、3 重复；10% 事件比例、top-10）：

| 事件 | 指标 | Ours Full | 6 个本地基线 |
|---|---|---:|---|
| Insert | 新知识召回 / Freshness Accuracy | 1.000 / 1.000 | 全部 1.000 |
| Update | 版本准确率 | 1.000 | Dense、Hybrid 0.667，其余 1.000 |
| Retract | 陈旧知识率（越低越好） | **0.000** | 全部 1.000 |
| Conflict | 目标冲突检测 F1 | **1.000** | 全部 0.000 |

- 撤回配对差 −1.000（CI [−1,−1]）；冲突检测 +1.000（CI [1,1]），p<0.001。
- 边界：合成知识库、固定事件前缀，每个比例仅 1/2/3 个事件，不能外推新主题总体置信度或临床安全。

E5（独立指南版本冲突集，20 冲突题 + 10 对照题，top-5；报告另有 top-10 检测 F1≈0.17）：

| 系统 | 解决准确率 | 版本准确率 | 冲突检测 precision | recall | F1 |
|---|---:|---:|---:|---:|---:|
| Ours | 1.000 | 0.667 | 0.75 | 0.15 | 0.250 |
| BM25 | 1.000 | 0.500 | 0.00 | 0.00 | 0.000 |

### 3.4 外部泛化与公共基线

来源：`eval/benchmark/medical/results/THREE_TIER_MATCHED.json`、`THREE_TIER_EVALUATION.md`、`BENCHMARK_REPORT.md`。

**MedQA top-5 共享协议（500 题 × 3 次重复）**

| 系统 | Accuracy [95% CI] | 回答覆盖率 | 弃答/1,500 |
|---|---:|---:|---:|
| **Ours Full** | **0.0493** [0.0327, 0.0667] | 5.27% | 1,421 |
| BM25 | 0.9560 [0.9387, 0.9713] | 100% | 0 |
| Dense | 0.9420 [0.9213, 0.9613] | 100% | 0 |
| Hybrid+重排 | 0.9527 [0.9340, 0.9707] | 100% | 0 |
| MedRAG | 0.9520 | 100% | 0 |
| LightRAG | 0.9513 [0.9327, 0.9680] | 100% | 0 |

**MMLU-Med 与 MedHopQA（本地 MedCPT 历史协议）**

| 数据集 | 指标 | Ours Full | 基线范围（最佳） |
|---|---|---:|---|
| MMLU-Med（1,079 题共同面板） | Accuracy / 覆盖率 / 已答正确率 | 0.0658 / 6.92% / 95.09% | 0.9512–0.9561（HippoRAG2 0.9561） |
| MedHopQA（342 题） | Accuracy / 覆盖率 / 已答正确率 | 0.0010 / 0.58% / 16.67%（1/6） | 0.2183–0.3363（MedRAG 0.3363） |

**BioASQ 检索（618 题）**

| 系统 | Recall@5 | Recall@10 | Recall@20 | MRR@10 |
|---|---:|---:|---:|---:|
| BM25 | 0.7601 | 0.8717 | 0.9183 | 0.9258 |
| Dense / MedCPT | 0.6803 | 0.7931 | 0.8867 | 0.8452 |
| Hybrid RRF / Ours | 0.7553 | 0.8749 | 0.9520 | 0.9101 |

> 该检索表 Hybrid 与 Ours 数值相同；不将其解释为生成质量优势。外部 QA 的低全题准确率主要来自门控/弃答导致的覆盖率不足，**已答样本正确率不能与基线全题准确率混比**。

### 3.5 Native QA 补答权衡（E7 历史同题回放，top-5）

来源：`eval/benchmark/medical/results/native_qa/replay.json`、`docs/2026-12-17/native-qa.md`。

| 数据集（top-5） | Full 覆盖率 | Full 全题准确率 | 两次一致覆盖率 | 两次一致全题准确率 |
|---|---:|---:|---:|---:|
| MMLU-Med | 6.86% | 6.52% | 98.10% | 94.28% |
| MedQA | 2.40% | 2.27% | 98.13% | 94.20% |
| MedMCQA | 2.60% | 2.13% | 91.73% | 77.93% |
| MedHopQA | 0.58% | 0.10% | 43.27% | 16.76% |
| BioASQ | 8.95% | 8.63% | 95.42% | 82.96% |
| PubMedQA | 94.07% | 73.93% | 99.33% | 77.47% |

- 补答把 MMLU-Med 覆盖率从 6.86% 提到 98.10%，但**有引用回答的覆盖率仍为 6.99%**。
- 该回放为事后探索性分析，历史日志不能核验逐字提示；不可外推为知识库支持能力或临床发布率。

### 3.6 RRF 深度 8 检索对照（50 题开发集，描述性）

来源：`docs/archive/2026-12-03/pace-rrf-depth-sweep-v2.json`。

| 系统 | 来源召回 | 来源精度 | 词面召回 |
|---|---:|---:|---:|
| BM25 | 0.950 | 0.2739 | 0.8771 |
| Vector | 0.850 | 0.2900 | 0.8304 |
| RRF（每通道深度 8） | **0.960** | **0.3100** | **0.8790** |

- RRF 相对逐题最佳单通道：召回差 +0.01（95% CI [-0.02, 0.04]，2 胜/47 平/1 负），superiority 不成立；仅作开发集描述，非 SOTA 证明。

---

## 4. 研究协议进展与汇报边界

来源：`docs/2026-12-22/pace-confirmatory-protocol-v7.md`、`docs/2026-12-22/v7/freeze.json`。

| 项目 | 当前状态（截至 2026-12-22） |
|---|---|
| 确认性问题 H2 | 设计已冻结（v7），尚未检验 |
| 独立隐藏题集 | 规划 60 家族×3 变体；实际隐藏分配 **0/60 家族、0 题**，gold 未冻结 |
| 开发题审核 | 27 题（9 家族×3 变体）双人初评已交；9/9 组仲裁建议已交；`gold_draft.json` 为 0 |
| 临床/统计签核 | 未签核；冻结清单中 `clinical_signoff=false`、`statistical_signoff=false`、`registered=false` |
| 确认性样本量 N | `confirmed_N=null`（需试标后做联合样本量模拟） |
| 隐藏执行许可 | `hidden_execution_allowed=false` |
| v11 PACE−ReMe 配对 | 四轴均值差 +0.0044，95% CI [-0.0224, 0.0356]，符号检验 p=0.864，晋升门拒绝 |

**组会明确不能讲：**
- 不能宣称超越 LightRAG/HippoRAG/KAG/GraphRAG、SOTA 或生产就绪；
- 不能把 50/62 题开发复用集包装成独立验证或确认性主表；
- 不能把 Full 的低全题准确率替代为“已答正确率”；
- 不能把检索代理提升（如三通道 recall +0.04）外推为生成层收益；
- 不能把 S2 `src-cap=1` 正信号写成已证实的敏感性发现（仅候选假设）。

---

## 5. 组会汇报建议（约 12 分钟）

1. **问题与框架**：产前超声条件化证据检索；四层架构（证据真值 → 适用性三值 → BM25+向量 RRF → 条件过滤与核验）。
2. **新增 EvalKit 证据**（图 1）：S1 因子实验无显著主效应；S2 仅在 `max_per_source=1` 出现正向探索性信号；S3 MMR 不敌 A11。
3. **分层解释**（图 2）：提升集中在 L2、multi-vector、structural_anomaly；逐题变化稀疏（3–10/62 题）。
4. **项目整体结果**（图 3）：四框架统一终局仅 GraphRAG−LightRAG 显著；内部消融显示检索收益不传导；E4 受控机制三项显著（撤回/冲突/版本）；外部 QA 覆盖率瓶颈与 Native QA 权衡。
5. **边界与下一步**：v7 设计已冻结但确认性 H2 未开跑；缺独立隐藏题、双审终裁、签核与样本量；后续按冻结协议推进。

---

## 6. 产物与复现

**核心产物**

| 路径 | 说明 |
|---|---|
| `eval/reports/experiment-program-s1-s3.json/.md` | S1–S3 合并结构化/可读报告 |
| `eval/reports/experiment-program-s2-s3.json/.md` | S2/S3 分阶段报告 |
| `eval/reports/figures/fig01_evalkit_s1_s3.png` | 图 1（S1–S3 总览） |
| `eval/reports/figures/fig02_slices_per_question.png` | 图 2（分层与逐题变化） |
| `eval/reports/figures/fig03_evidence_landscape.png` | 图 3（整体证据图谱） |
| `eval/.evalkit/runs/exp-*/` | EvalKit 各臂运行产物（gitignored） |

**复现命令（在 `eval/` 目录）**

```bash
# S1
../.venv/bin/python src/pace_rag_eval/experiment_plan.py \
  --plan experiments/plan.yaml --stages S1_H1_factorial \
  --runs-dir .evalkit/runs --report reports/experiment-program-s1.json

# S2 + S3
../.venv/bin/python src/pace_rag_eval/experiment_plan.py \
  --plan experiments/plan.yaml --stages S2_budget_screen,S3_mmr_comparison \
  --runs-dir .evalkit/runs --report reports/experiment-program-s2-s3.json

# S1–S3 合并（含共享 A11 基线与耦合校验）
../.venv/bin/python src/pace_rag_eval/experiment_plan.py \
  --plan experiments/plan.yaml --stages S1_H1_factorial,S2_budget_screen,S3_mmr_comparison \
  --runs-dir .evalkit/runs --report reports/experiment-program-s1-s3.json
```

**验证记录**：S1、S2+S3 均在临时目录从头重跑通过，9 个 run 均为 62/62 `status=ok`，重跑结果与落盘报告逐项一致。

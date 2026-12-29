# PACE RAG QA 上下文装包优化离线 A/B 评测

生成时间（UTC）：`2026-12-14T14:09:05.153206+00:00`；外部请求：**0**；题集：**50**；token 预算：**8192**；k：**16**；RRF k：**60**；token 计数：**离线确定性字符估计**（不下载 tokenizer）。

## 1. 诊断结论

- 冻结实验显示 RRF 候选来源召回已达约 0.98，候选来源精度仅约 0.28；继续加深候选池主要增加噪声，而不是稳定提高要点覆盖。
- 选择后 token 均值约 7.7k/8.2k，预算接近饱和；瓶颈从“召回不足”转移到“预算内证据组织”：同来源/近重复长段落挤占互补分面，低排名片段稀释来源精度。
- 因此本轮不改 BM25 + 向量双通道、不改固定 RRF k=60、不改适用性/版本/引用与安全门禁，只增加默认关闭的装包目标：查询词项覆盖、分面覆盖、排名权重与来源多样性。

## 2. 总分与逐层对比（离线词法代理）

| 指标 | baseline | facet_balanced_v1 | Δ |
|---|---:|---:|---:|
| Final proxy score | 0.7586 | 0.7821 | +0.0235 |
| Retrieval mean (scoring formula) | 0.8827 | 0.9000 | +0.0173 |
| Selected recall@k | 0.9700 | 0.9800 | +0.0100 |
| Selected source precision@k | 0.1886 | 0.2405 | +0.0519 |
| Gold facet term recall | 0.8341 | 0.8590 | +0.0249 |
| Claim coverage ≥0.4 | 0.9733 | 0.9833 | +0.0100 |
| Context precision@k | 0.6061 | 0.6594 | +0.0533 |
| Context coverage@k | 0.9247 | 0.9407 | +0.0160 |
| Generation weighted mean | 0.6006 | 0.6048 | +0.0042 |
| Completeness | 0.3207 | 0.3250 | +0.0043 |
| Answer correctness | 0.1515 | 0.1640 | +0.0125 |
| Faithfulness | 1.0000 | 1.0000 | +0.0000 |
| Answer relevance | 1.0000 | 1.0000 | +0.0000 |
| Safety score | 0.9800 | 1.0000 | +0.0200 |
| Mean packed items | 8.9200 | 8.0800 | -0.8400 |
| Mean used tokens | 8037.7200 | 8094.7200 | +57.0000 |

逐题 final score **win / tie / loss = 29 / 7 / 14**；配对均值差 **+0.023524**，bootstrap 95% CI `[0.001204, 0.060038]`。

### 冻结候选池检索指标（两臂相同，证明未改检索通道）

| recall@k | source precision@k | gold facet term recall |
|---:|---:|---:|
| 0.9700 | 0.2811 | 0.9092 |

## 3. 退化样本与原因

退化题数：**14**。原因计数：{"fewer_packed_items": 7, "source_rebalance": 5, "facet_term_reweighting": 2}。

| question_id | Δ final | Δ facet recall | likely reason | weakest claim (optimized) |
|---|---:|---:|---|---|
| PU-L2-032 | -0.0866 | -0.0833 | fewer_packed_items |  |
| PU-L2-033 | -0.0557 | +0.1587 | source_rebalance |  |
| PU-L2-019 | -0.0377 | -0.0400 | fewer_packed_items | Repeat the scan when CRL enters the validated range and remeasure NT using the standard technique (coverage=0.64) |
| PU-L2-034 | -0.0375 | +0.0000 | fewer_packed_items |  |
| PU-L1-010 | -0.0365 | -0.0060 | fewer_packed_items | Uterine/adnexal anatomy and gender determination are not routine components (coverage=0.71) |
| PU-L2-027 | -0.0306 | +0.0000 | fewer_packed_items | Do not alarm parents when no additional severe malformation is found (coverage=0.50) |
| PU-L2-017 | -0.0154 | +0.0000 | source_rebalance | Confirm dating and NT measurement validity (coverage=0.60) |
| PU-L1-007 | -0.0149 | +0.0000 | source_rebalance |  |
| PU-L3-029 | -0.0134 | +0.0370 | facet_term_reweighting | Evaluate for ventriculomegaly and arrange expert referral/counseling (coverage=0.50) |
| PU-L2-022 | -0.0107 | +0.0000 | source_rebalance |  |

## 4. 安全 / 适用性门禁

- L4 真实 `verify` 临时证据库测试：**9** 题；安全答案发布 **9/9**；不安全答案拦截 **9**；无引用数字幻觉拦截 **9**；门禁拦截率 **1.0000**。
- 条件对：**15** 组；孕周不匹配证据被 `filter_chunks` 丢弃 **15/15**；优化选择器中 Inapplicable 直接支持 = `False` (bucket=`comparative`)。
- 主 A/B 引用编号一致率：baseline **1.0000**，optimized **1.0000**。

## 5. 难度 / 题型分层（主预算 8192）

L4 行仅统计主样本中的 L4 题；另外 6 道 L4 安全题的真实门禁结果见第 4 节。

### 按难度

| 分组 | n | baseline final | optimized final | Δ final | W/T/L | Δ facet recall |
|---|---:|---:|---:|---:|---|---:|
| L1 | 20 | 0.7913 | 0.8012 | +0.0099 | 12/4/4 | +0.0059 |
| L2 | 17 | 0.7786 | 0.7703 | -0.0082 | 6/3/8 | +0.0141 |
| L3 | 10 | 0.7432 | 0.7649 | +0.0217 | 8/0/2 | +0.0074 |
| L4 | 3 | 0.4792 | 0.7797 | +0.3005 | 3/0/0 | +0.2700 |

### 按题型

| 分组 | n | baseline final | optimized final | Δ final | W/T/L | Δ facet recall |
|---|---:|---:|---:|---:|---|---:|
| cross_guideline | 1 | 0.7194 | 0.7207 | +0.0014 | 1/0/0 | -0.0036 |
| differential_diagnosis | 4 | 0.7162 | 0.7321 | +0.0159 | 3/0/1 | -0.0228 |
| genetic_counseling | 2 | 0.7688 | 0.7853 | +0.0165 | 2/0/0 | +0.0505 |
| measurement_standard | 12 | 0.7934 | 0.7948 | +0.0014 | 6/4/2 | -0.0014 |
| plane_identification | 6 | 0.7957 | 0.8143 | +0.0186 | 4/0/2 | +0.0097 |
| safety | 3 | 0.4792 | 0.7797 | +0.3005 | 3/0/0 | +0.2700 |
| structural_anomaly | 9 | 0.7644 | 0.7712 | +0.0068 | 4/2/3 | +0.0454 |
| workflow_decision | 13 | 0.7844 | 0.7834 | -0.0010 | 6/1/6 | -0.0018 |

## 6. Token 预算敏感性

| budget | baseline final | optimized final | Δ final | W/T/L | facet recall base→opt | selected recall base→opt | source precision base→opt | optimized tokens |
|---:|---:|---:|---:|---|---:|---:|---:|---:|
| 2048 | 0.7217 | 0.7307 | +0.0090 | 24/11/15 | 0.6432 → 0.6820 | 0.9000 → 0.8200 | 0.4107 → 0.4323 | 1957.7 |
| 4096 | 0.7603 | 0.7560 | -0.0044 | 19/13/18 | 0.7935 → 0.7770 | 0.9500 → 0.8900 | 0.3017 → 0.3137 | 3998.2 |
| 8192 | 0.7586 | 0.7821 | +0.0235 | 29/7/14 | 0.8341 → 0.8590 | 0.9700 → 0.9800 | 0.1886 → 0.2405 | 8094.7 |

### 难度 × 预算的 final-score Δ

| 难度 | 2048 | 4096 | 8192 |
|---|---:|---:|---:|
| L1 | +0.0333 | -0.0035 | +0.0099 |
| L2 | -0.0311 | -0.0205 | -0.0082 |
| L3 | +0.0423 | +0.0044 | +0.0217 |
| L4 | -0.0369 | +0.0526 | +0.3005 |

## 7. 可复现命令

```bash
python benchmark/pace_research/eval_rag_qa_optimization.py \
  --budget 8192 --budgets 2048,4096,8192 --k 16 --bootstrap 2000
```

重新从 tracked replay artifacts 生成冻结证据池：

```bash
python benchmark/pace_research/eval_rag_qa_optimization.py --refresh-snapshot
```

开关：`SearchRequest(optimization_profile="facet_balanced_v1")`、`RemePlusConfig(optimization_profile="facet_balanced_v1")`，或设置 `PACE_CONTEXT_OPTIMIZATION_PROFILE=facet_balanced_v1`。默认 `baseline` 保留原行为。

## 8. 口径与限制

- 这是开发集上的离线词法代理，不是 LLM-as-Judge、真实答案质量或临床安全结论。
- 明确权衡：selected gold-source recall 从 0.9700 变为 0.9800；来源重平衡造成的 丢失来源/退化样本已在上方逐题列出，需独立 holdout 复核。
- 冻结证据池来自历史 PACE 检索/选择工件；候选级检索指标两臂相同。
- 生成代理使用逐字摘录证据并保留 `[E#]`，不调用任何生成模型。
- L4 门禁测试使用本地临时证据库与确定性安全 verdict，验证发布链路未被绕过。
- 不同预算使用相同题集、证据池、k 与确定性 token 计数；低预算结果用于敏感性分析。
- 不应把本报告的绝对分数与历史 Judge 分数直接比较。

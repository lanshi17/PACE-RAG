# Medical RAG Benchmark — 最小闭环矩阵报告

**范围：** 仅保留支撑论文主结论所必需的最小闭环矩阵。E1–E7 的其余面板、宽 cutoff、重复协议扩展与历史表格已移出本报告和当前文档；冻结产物仍在 `eval/benchmark/medical/results/`、`COVERAGE.json` 与 git 历史中，不再作为当前评估入口。

**数据截止：** 2026-12-29（基线 + E6 双审共识 + v8 语料/时间视图状态）；矩阵状态同步自 `COVERAGE.json`、`eval/reports/development-pilot-next-plan.md` 与 `eval/reports/hidden-set-preregistration-preflight-v8/README.md`。当前无运行中的评估任务。

## 最小闭环矩阵

| 闭环环节 | 必要单元格 | 当前状态 | 关键证据 |
|---|---|---|---|
| 领域主实验（H2、五项护栏、H3） | 产前独立隐藏集 P vs S；21 题开发试标签核 | **开发试标与盲评已完成；确认性隐藏主实验未闭环** | 126 槽执行完成（9 `checked_answer` / 33 `review_required` / 84 `abstained`）；42 有正文槽位完成三阶段盲评；gold 21/21、签核 true；补充开发批 21 族/63 题 gold 已冻结（VC-08/VC-09 gold 复核 6/6 通过，gold v2 23 族/69 题候选待签核）；v8 语料 74 篇可用、容量满足 58/62，48 篇新增 PDF 自动文档预审完成（独立签核待补）；v9 隐藏配额记录已回填 60 族/180 题；v9 技术编写 60 族/180 题已校验、技术 gold 已冻结（模型辅助，独立人类临床签核未完成）；暴露洁净语料筛查 0 组高置信新真冲突（2 组低置信候选 C1/C2 复核均 reject、0 确认；另筛选 4 组新来源暴露洁净真冲突候选 N1–N4，独立模型辅助复核确认 4/4，并已完成 v9 数据级语料/时间视图冻结（82 篇 = v8 74 + N1–N4 8 篇）、暴露锁与预注册草稿；仍需独立人类冻结批准、人类临床确认与签核；模型辅助证据复核，非独立人类签核）；`hidden_execution_allowed=false`、`confirmed_N=null` |
| 受控机制（E4、E5、E7 检索消融） | E4 7 系统 × 4 事件 × 3 比例 × 3 cutoff；E5 5 系统 × 20 冲突 + 10 对照；E7 M1/M2/M3 检索消融 | **闭环** | E4 252 单元格、E5 15 单元格完成；撤回陈旧率 0.000 vs 1.000，冲突目标 F1 1.000 vs 0.000，E5 版本准确率 0.750 vs 0.500 |
| 外部问答泛化（E1 MedQA top-5） | 共享 3-repeat 六系统：Ours、BM25、Dense、Hybrid、MedRAG、LightRAG | **闭环** | 六系统各 500 题 × 3 次重复；Ours 0.0493、覆盖率 5.27%，基线 0.942–0.956、覆盖率 100% |
| 外部检索（E2） | TREC-COVID 5 系统面板；BioASQ 共享 API 面板（补充） | **闭环** | TREC-COVID 35 单元格、28 项配对比较；BioASQ 45 单元格、36 项配对比较 |
| 多跳基线表（E3 MedHopQA top-5） | 共享 3-repeat 七基线：BM25、Dense、Hybrid+重排、LightRAG、HippoRAG 2、BG-RAG、i-MedRAG | **作为基线表闭环**；无共享 Ours 配对，不将 Ours 放入配对比较 | 7/7 单元格、每系统 342 题 × 3 次重复 = 1,026 条有效回答；CER@5/10 结构上不可达 |
| 可靠性与引用（E6、H3） | E6 LLM Judge 抽样；双审与产前 H3 | **E6 双账号复评完成；H3 随主实验未闭环** | LLM 判定 1,435 次、608 个唯一输入完成；平台账号 `labelstudio:1`/`labelstudio:7`（模型辅助，非独立人工签核）完成 259 条可回答性与 64 个引用位置双审，共识 227/259 与 33/50；Ours 弃答准确率 0.933（n=25）vs 基线 0.308–0.500，引用支持 0.983（n=10）vs 基线 0.000；平台账号独立人类身份未核验 |

## 1. 领域主实验：开发试标已完成，确认性隐藏主实验未闭环

唯一阻塞确认性主表的是产前主实验。冻结的 v7 开发试标已完成执行与答案盲评：

- 计划状态：`planned_ready_for_execution`；`dev_pilot_gold_v1.json`、`dev_pilot_signoff_v1.json` 已存在；gold 21/21、`clinical_signoff=true`。
- 合格开发族 7 个（`R2-DEV-GA-02`、`R2-DEV-PM-01/02`、`R2-DEV-UN-01/02`、`R2-DEV-VC-01`、`R2-DEV-CE-01`），21 题，63 组 P/S 配对，126 个排定槽位。
- 执行：126/126 槽（P 63、S 63）；`checked_answer` 9、`review_required` 33、`abstained` 84；生成调用 62/252、安全 Judge 调用 62、外部请求 124。
- 盲评：项目 113（阶段一断言）、114/115（阶段二证据与义务）、116（仲裁丙）全部完成；42 个有正文槽位完成最终裁定；84 个无正文槽位按边界保留。
- 仍阻塞确认性隐藏主实验：`hidden_execution_allowed=false`、`confirmed_N=null`；无独立 holdout；v8 语料/时间视图 74 篇可用、容量满足 58/62，但v9 隐藏配额记录已回填 60 族/180 题；v9 技术编写 60 族/180 题已校验、技术 gold 已冻结（模型辅助，独立人类临床签核未完成）；已登记 4 组同范围真冲突均因开发来源暴露不可复用；暴露洁净语料筛查 0 组高置信新真冲突；2 组低置信候选 C1/C2 已按 `development-pilot-true-conflict-v2-clinical-review-checklist.md` 完成证据复核并均 reject（0 确认）；另筛选 4 组新来源暴露洁净真冲突候选 N1–N4，独立模型辅助复核确认 4/4，并已完成 v9 数据级语料/时间视图冻结（82 篇 = v8 74 + N1–N4 8 篇）、结构暴露锁与预注册草稿；仍需独立人类冻结批准、独立人类临床确认与签核（模型辅助、非独立人类临床签核）；v9 预检仍为 `blocked_pre_hidden_set`。
- 自动文档预审与候选准备已完成：48 篇新增 PDF 的许可/相关性信号提取完成（`development-pilot-corpus-expansion-v8-pdf-review.json`）；补充 gold v2 23 族/69 题候选已组装（`dev_pilot_supplementary_gold_v2_candidate.json`）；v9 隐藏题技术编写校验通过 60 族/180 题（`hidden-authoring-validation-v9.json`），技术 gold 已冻结（`hidden_v9_gold_frozen.json`，模型辅助；独立人类临床签核未完成）。
- 独立隐藏题集、预注册、临床/统计签核与样本量冻结均未完成，当前不能生成确认性 H2 结果。

证据：`eval/reports/development-pilot-results.md`、`eval/reports/development-pilot-results.json`、`eval/reports/development-pilot-plan.md`、`eval/reports/development-pilot-plan.json`、`docs/2026-12-22/pace-confirmatory-protocol-v7.md`。

## 2. 受控机制：闭环

### E4 动态医学知识库

- 7 个系统（BM25、Dense、Hybrid+重排、LightRAG、HippoRAG 2、BG-RAG、Ours）在 30 个合成主题、120 个事件题上运行；top-5/10/20 × 3 次重复，共 **252 个完整单元格**、1,890 条有效尝试。
- 10% / top-10 关键结果：Insert 全系统新知识召回与 freshness 为 1.000；Update 全系统更新准确率 1.000，版本准确率 Ours 1.000、Dense/Hybrid 0.667、其余基线 1.000；Retract 陈旧知识率 Ours **0.000**、全部基线 **1.000**；Conflict 目标冲突检测 F1 Ours **1.000**、全部基线 **0.000**，解决准确率全系统 1.000。
- 边界：每比例每类只有 1–3 个正例事件，固定前缀与合成知识库，不代表新主题总体置信度或生成质量。

### E5 版本冲突集

- 5 个系统（BM25、MedRAG、LightRAG、BG-RAG、Ours）在 20 个冲突题 + 10 个对照题、top-5/10/20 × 3 次重复上运行；**15 个完整单元格**、1,350 条有效尝试。
- 20 个冲突题的解决准确率全系统、全 cutoff 均为 1.000。
- 版本准确率：Ours 在 k=5/10/20 均为 **0.750** [0.650, 0.850]，全部基线 **0.500**；配对增益 +25.0 个百分点（95% CI [15.0, 35.0]，p<0.001，n=20）。
- 目标对冲突检测 F1：Ours 0.182 / 0.174 / 0.154（k=5/10/20），基线 0.000；配对 F1 区间均包含零（p=0.158–0.171）。

### E7 机制检索消融

- 受控检索消融完成：195 个单元格、900 次观察、156 项配对比较，只用检索、无生成调用。
- 10% / top-10 撤回：Ours Full 陈旧上下文率 0.000，`ours_no_m2` 为 1.000；去掉 M2 后版本准确率退化为基线水平。
- M1：MedHopQA 检索 ER@20 从 Full 的 0.0262 降至 `ours_no_m1` 的 0.0022。
- M3：在静态语料上不改排序，只给 160/342 题标注冲突信号（top-20 内平均 0.91 对）；冲突行为主证据是 E4/E5 的生成面板。
- M4 尚未拆分：历史 M4 同时改变引用指令与弃答/发布门控，不能归因为单一 faithfulness 或拒答正确性；本最小闭环不宣称 M4 单模块因果。

证据：`e4/generation/summary.json`、`e5/generation/e5_summary.json`、`e7/controlled_retrieval/summary.json`、`e7/e7_summary.json`（仅作为失败与边界记录）。

## 3. 外部泛化：闭环

### E1 MedQA top-5（共享 API 协议，3 次重复）

500 题 × 3 次重复 = 1,500 条有效尝试/系统；六个任务行系统均完成：

| 系统 | Accuracy [95% CI] | 覆盖率 | 弃答/1,500 |
|---|---:|---:|---:|
| Ours Full | **0.0493** [0.0327, 0.0667] | 5.27% | 1,421 |
| BM25 | 0.9560 [0.9387, 0.9713] | 100% | 0 |
| Dense | 0.9420 [0.9213, 0.9613] | 100% | 0 |
| Hybrid+重排 | 0.9527 [0.9340, 0.9707] | 100% | 0 |
| MedRAG | 0.9520 [0.9340, 0.9687] | 100% | 0 |
| LightRAG | 0.9513 [0.9327, 0.9680] | 100% | 0 |

Ours 与五个基线的配对准确率差为 −0.9067 / −0.8927 / −0.9033 / −0.9027 / −0.9020，全部 p<0.001。结论是覆盖率瓶颈：Ours 已答样本正确率 93.67% 仅作描述，不能与基线全题准确率混比，也不能宣称优越性。

### E2 外部检索

- **TREC-COVID Complete**：50 topics、324,129 chunks 的 CORD-19 语料，5 系统面板完成（35 单元格、28 项配对比较）；Hybrid 领先 Recall@20 与 nDCG@10，Ours 领先 MRR@20。
- **BioASQ 共享 API**：618 题、9,270 次观察，45 单元格、36 项配对比较完成；Recall@20 为 Hybrid 0.951、Ours 0.926、BM25 0.918、Dense 0.886、MedCPT 0.848。

证据：`shared_api_qa/b007e264.../e1/medqa_baseline_extension/e1_summary.json`、`e2/trec_covid_complete/summary.json`、`e2/bioasq_shared_api/summary.json`。

### E3 MedHopQA top-5 基线表（共享协议，3 次重复）

342 题 × 3 次重复 = 1,026 条有效回答/系统；7/7 基线单元格完成，无共享 Ours 配对：

| 系统 | Answer Accuracy | Evidence Recall@5 |
|---|---:|---:|
| BM25 | 0.3177 | 0.02021 |
| Dense | 0.2641 | 0.00036 |
| Hybrid+重排 | 0.3314 | 0.02471 |
| LightRAG | 0.3109 | 0.00976 |
| HippoRAG 2 | 0.3021 | 0.01908 |
| BG-RAG | 0.2875 | 0.00740 |
| i-MedRAG | 0.3138 | 0.01668 |

- 本表只作多跳基线表；设计明确若没有共享 Ours 配对，就不将 Ours 放入该表配对比较。
- CER@5/10 目标在当前文档 ID gold 映射下结构上不可达：342 题中 13 题无映射 gold，其余题在 5/10/20 个块内可找齐的题数为 0/0/6；实测 CER=0 不能解释为所有系统都未检索到证据。

证据：`shared_api_qa/b007e264.../e3/e3_summary.json`、`e3/logged_gold_ceiling.json`。

## 4. 可靠性与引用（E6 / H3）

- E6 LLM Judge 抽样完成：`judge_status=complete`，608 个唯一输入、1,435 次判定；Ours 140 次判定，faithfulness 0.902 [0.844, 0.953]。
- 双审共识评分已完成：平台账号 `labelstudio:1` 与 `labelstudio:7` 各提交 259 条可回答性评分和 100 条引用支持评分（64 个引用位置、50 份含引用答案），无重复/无效行；可回答性共识 227/259，引用支持共识 33/50。
- 共识后系统指标为小样本描述：Ours 弃答准确率 0.933（n=25），其余系统 0.308–0.500；Ours 语义引用支持率 0.983（n=10），其余系统最高 0.000。平台账号独立人类身份未核验，E6 不能替代产前双审或作为确认性人类可靠性结论。
- H3（引用/版本核验）随产前主实验审计，当前无独立隐藏题结果。

证据：`e6/e6_summary.json`、`e6/e6_audit_summary.json`、`e6/paired_review/scores.json`、`e6/paired_review/validation_two_reviewer.json`、`COVERAGE.json`。

## 5. 已移出范围（不再追）

- E1 的 MedMCQA、MMLU-Med、PubMedQA、BioASQ QA（2026-12-18 移出活动范围，归档保留）。
- E1/E3 的 top-10/top-20 宽 cutoff 单元格；包括停在 HTTP 403、0/3,500 条有效行的 MedQA top-20 基线面板，以及仅 497/500 的 i-MedRAG MedQA top-5（3 题被供应商过滤）。
- P1 GraphRAG/PathRAG 原生索引与正式结果（可选项；PathRAG 提取到 5,515/20,037 后因配额停止，后测得约 0.3 chunk/s，未再继续；GraphRAG 在配额 403 处未建索引）；MedHopper 无同协议医疗运行。
- 重复面板与历史表：repeat-1 的 MedHopQA top-10/top-20、MedQA top-10 等已完成扩展面板，以及历史 50/62 题四框架、架构分型、成本表；产物保留在 `COVERAGE.json` 与冻结目录，不进入当前最小闭环。
- Ours 生成自 2026-12-17 起按要求暂停，未授权未补的 Ours 单元格不追。

## 口径与复现

- 本地 MedCPT 协议、共享 `text-embedding-3-large` 协议与 repeat-1 协议分别标记，不合并成同一结果；单指标不作排序依据。
- 本文数值来自冻结摘要 JSON 与 `COVERAGE.json`；完整历史记录可从 git 历史与该文件追溯。

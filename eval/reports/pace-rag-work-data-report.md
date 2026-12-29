# PACE-RAG 工作数据报告（最小闭环矩阵版）

> **数据截止：** 2026-12-29（基线 + E6 双审共识 + v8 语料/时间视图状态；矩阵状态同步自当前报告与预检）
> **结论性质：** 只保留支撑论文主结论的最小闭环矩阵；不构成确认性、临床安全或 SOTA 声明。
> **已移出：** E1–E7 其余面板、宽 cutoff、历史四框架/内部消融、EvalKit S1–S3 离线选择筛选、Native QA 补答、RRF 深度扫掠与架构/成本表。原始产物与 git 历史仍可追溯，但不再进入当前报告。

---

## 摘要：最小闭环矩阵状态

| 闭环环节 | 必要矩阵 | 当前状态 | 关键结论 |
|---|---|---|---|
| 领域主实验（H2、五项护栏、H3） | 产前独立隐藏题集 P vs S；21 题开发试标签核 | **开发试标与盲评完成；确认性隐藏主实验未闭环（唯一主阻塞）** | 7 族/21 题/63 对/126 槽执行完成（9 checked_answer / 33 review_required / 84 abstained；42 有正文槽位完成三阶段盲评）；gold v2 21/21、临床签核 true；补充开发批 21 族/63 题 gold 已冻结，gold v2 23 族/69 题候选已组装待签核；v8 语料 74 篇可用、容量满足 58/62，48 篇新增 PDF 自动文档预审完成（独立签核待补）；v9 隐藏配额记录已回填 60 族/180 题；v9 技术编写 60 族/180 题已校验、技术 gold 已冻结（模型辅助，独立人类临床签核未完成）；暴露洁净语料筛查 0 组高置信新真冲突（2 组低置信候选 C1/C2 复核均 reject、0 确认；另筛选 4 组新来源暴露洁净真冲突候选 N1–N4，独立模型辅助复核确认 4/4，并已完成 v9 数据级语料/时间视图冻结（82 篇 = v8 74 + N1–N4 8 篇）、暴露锁与预注册草稿；仍需独立人类冻结批准、人类临床确认与签核；模型辅助证据复核，非独立人类签核）；`hidden_execution_allowed=false`、`confirmed_N=null` |
| 受控机制（E4/E5 + E7 检索消融） | E4 7 系统 × 4 事件 × 3 比例 × 3 cutoff；E5 5 系统 × 20 冲突 + 10 对照；E7 机制检索消融 | **闭环** | E4 10%/top-10：撤回陈旧率 0.000 vs 基线 1.000，冲突目标 F1 1.000 vs 0.000；E5 版本准确率 0.750 vs 0.500；M4 尚未拆分，不作单模块因果 |
| 外部问答泛化（E1 MedQA top-5） | 共享 3-repeat：Ours、BM25、Dense、Hybrid、MedRAG、LightRAG | **闭环** | Ours 0.0493、覆盖率 5.27%；基线 0.942–0.956、覆盖率 100%；结论是覆盖率瓶颈 |
| 外部检索（E2） | TREC-COVID 5 系统面板；BioASQ 共享 API 面板（补充） | **闭环** | TREC-COVID 35 单元格；BioASQ 45 单元格；Recall@20：Hybrid 0.951、Ours 0.926、BM25 0.918、Dense 0.886、MedCPT 0.848 |
| 多跳基线表（E3 MedHopQA top-5） | 共享 3-repeat 七基线：BM25、Dense、Hybrid+重排、LightRAG、HippoRAG 2、BG-RAG、i-MedRAG | **作为基线表闭环** | 7/7 单元格完成；无共享 Ours 配对，按设计不比较；CER@5/10 结构上不可达（0；仅 top-20 6/342 可达） |
| 可靠性与引用（E6、H3） | E6 LLM Judge 抽样；双审与产前 H3 | **E6 双账号复评完成；H3 随主实验未闭环** | LLM 判定 1,435 次、608 个唯一输入完成；平台账号（模型辅助，非独立人工签核） `labelstudio:1`/`labelstudio:7` 双审完成并产出共识（可回答性 227/259、引用 33/50）；Ours 弃答准确率 0.933（n=25）vs 基线 0.308–0.500，引用支持 0.983（n=10）vs 基线 0.000；独立人类身份未核验、小样本描述性 |

---

## 1. 领域主实验：开发试标与盲评完成，确认性隐藏主实验未闭环（P0）

- v7 开发试标计划：7 个合格开发族、21 题、63 组 P/S 配对、126 个排定槽位；计划 `planned_ready_for_execution`，gold v2 21/21、临床签核 true、可执行。
- 执行与盲评：126/126 槽执行完成（P 63、S 63）；判定 `checked_answer` 9、`review_required` 33、`abstained` 84；生成调用 62/252、外部请求 124；42 个有正文槽位（7 题/3 族）完成阶段一/二/仲裁/增量复核；其余 84 个无正文槽位按边界保留。
- 补充开发批：21 个已解析补充族 / 63 题 gold 已复核并冻结（平台模型辅助复核 + 会话内用户指示签核，独立人类签核身份未记录）；VC-08/VC-09 缺源行为族双审 A/B（项目 167/168）已整合，gold 复核项目 170 通过 6/6，待临床签核与 supplementary gold v2 re-freeze。
- 隐藏确认框：v9 数据级语料/时间视图冻结完成（82 篇 = v8 74 + N1–N4 8 篇；未知年份 0），结构暴露锁与 60 族预声明/预注册草稿完成；v9 隐藏配额记录已回填 60 族/180 题；v9 技术编写 60 族/180 题已校验、技术 gold 已冻结（模型辅助，独立人类临床签核未完成）；已登记 4 组同范围真冲突均因开发来源暴露不可复用；暴露洁净语料筛查 0 组高置信新真冲突、2 组低置信候选 C1/C2 复核均 reject（0 确认）；另筛选 4 组新来源暴露洁净真冲突候选 N1–N4，独立模型辅助复核确认 4/4，但 N1–N4 仍缺独立人类临床确认与签核，v9 数据冻结仍缺独立人类冻结批准、8 篇新来源独立临床/许可审查与临床/统计签核（模型辅助证据复核，非独立人类签核）；`confirmed_N=null`、`hidden_execution_allowed=false`。
- 自动推进产物：48 篇新增 PDF 自动文档预审（许可/相关性信号，`development-pilot-corpus-expansion-v8-pdf-review.json`）；补充 gold v2 23 族/69 题候选与签核模板；v9 隐藏题编写校验（`hidden-authoring-validation-v9.json`，60 族/180 题通过；模型辅助）与技术 gold 冻结（`hidden_v9_gold_frozen.json`，模型辅助，独立人类临床签核未完成）；新真冲突候选筛查报告、2 组低置信候选临床复核清单与复核结果（`development-pilot-true-conflict-v2-clinical-review-checklist.json/.md`、`development-pilot-true-conflict-v2-clinical-review-result.json/.md`：C1/C2 均 reject）；4 组新候选 N1–N4、其临床复核清单与复核结果（`development-pilot-true-conflict-v2-candidates.json/.md`、`development-pilot-true-conflict-v2-candidates-clinical-review-checklist.json/.md`、`development-pilot-true-conflict-v2-candidates-clinical-review-result.json/.md`：模型辅助复核确认 4/4）；v9 语料/时间视图冻结（`development-pilot-corpus-expansion-v9-time-view-freeze.json/.md`）、v9 隐藏候选框/roster（`hidden-candidate-frame-v9.json`、`hidden-roster-predeclaration-v9.json`）、v9 暴露锁（`hidden-candidate-frame-exposure-lock-v9.json/.md`）与预注册草稿/预检（`hidden-set-preregistration-v9.json/.md`、`hidden-set-preregistration-preflight-v9/README.md`：数据冻结/暴露锁结构完成，仍待独立人类冻结批准、临床确认与签核）。上述均为自动文档预审/候选准备/预注册草稿，不构成独立临床或许可签核。
- 不存在独立隐藏题集；现有 50/62 题与开发/补充族均为 `development_reuse`，不能作为确认性主表。

证据：`eval/reports/development-pilot-results.md`、`eval/reports/development-pilot-plan.md`、`eval/reports/hidden-set-preregistration-preflight-v8/README.md`、`docs/2026-12-22/pace-confirmatory-protocol-v7.md`。

## 2. 受控机制：闭环

### E4 动态医学知识库

7 个系统（BM25、Dense、Hybrid+重排、LightRAG、HippoRAG 2、BG-RAG、Ours）在 30 个合成主题、120 个事件题上运行，top-5/10/20 × 3 次重复：**252 个完整单元格**、1,890 条有效尝试、216 组配对比较。

10% / top-10 关键结果：

| 事件 | 指标 | Ours Full | 六个本地基线 |
|---|---|---:|---|
| Insert | 新知识召回 / Freshness | 1.000 / 1.000 | 全部 1.000 / 1.000 |
| Update | 更新准确率 / 版本准确率 | 1.000 / 1.000 | 更新准确率均 1.000；Dense、Hybrid 版本准确率 0.667，其余 1.000 |
| Retract | 陈旧知识率 | **0.000** | 全部 **1.000** |
| Conflict | 解决准确率 / 目标冲突检测 F1 | 1.000 / **1.000** | 全部 1.000 / **0.000** |

撤回与冲突检测的配对差为 −1.000（95% CI [−1, −1]）与 +1.000（[1, 1]），p<0.001。每比例每类仅 1–3 个正例事件，固定前缀与合成知识库，不代表新主题总体置信度。

### E5 版本冲突集

5 个系统（BM25、MedRAG、LightRAG、BG-RAG、Ours）在 20 个冲突题 + 10 个对照题上运行，top-5/10/20 × 3 次重复：**15 个完整单元格**、1,350 条有效尝试。

- 解决准确率全系统、全 cutoff 为 1.000。
- 版本准确率：Ours **0.750** [0.650, 0.850]，全部基线 **0.500**；配对增益 +25.0 个百分点（95% CI [15.0, 35.0]，p<0.001，n=20）。
- 目标冲突检测 F1：Ours k=5/10/20 为 0.182 / 0.174 / 0.154，基线 0.000；配对 F1 区间均含零（p=0.158–0.171）。

### E7 机制检索消融

- 受控检索消融完成：195 单元格、900 次观察、156 项配对比较（无生成调用）。
- 10% / top-10 撤回：Ours Full 陈旧上下文率 0.000，`ours_no_m2` 为 1.000。
- M1：MedHopQA ER@20 从 0.0262 降至 0.0022；M3 在静态语料上不改排序，只标注冲突信号。
- M4 未拆分：历史 M4 同时改变引用指令与弃答/发布门控，不能归因为单一 faithfulness 或拒答正确性。

证据：`e4/generation/summary.json`、`e5/generation/e5_summary.json`、`e7/controlled_retrieval/summary.json`。

## 3. 外部泛化：闭环

### E1 MedQA top-5（共享 API，3 次重复）

| 系统 | Accuracy [95% CI] | 覆盖率 | 弃答/1,500 |
|---|---:|---:|---:|
| Ours Full | **0.0493** [0.0327, 0.0667] | 5.27% | 1,421 |
| BM25 | 0.9560 [0.9387, 0.9713] | 100% | 0 |
| Dense | 0.9420 [0.9213, 0.9613] | 100% | 0 |
| Hybrid+重排 | 0.9527 [0.9340, 0.9707] | 100% | 0 |
| MedRAG | 0.9520 [0.9340, 0.9687] | 100% | 0 |
| LightRAG | 0.9513 [0.9327, 0.9680] | 100% | 0 |

Ours−各基线配对准确率差 −0.9067 / −0.8927 / −0.9033 / −0.9027 / −0.9020，全部 p<0.001；已答样本正确率 93.67% 仅描述，不替代全题准确率。

### E2 外部检索

- **TREC-COVID Complete**：50 topics、324,129 chunks，5 系统面板完成（35 单元格、28 项配对比较）；Hybrid 领先 Recall@20 与 nDCG@10，Ours 领先 MRR@20。
- **BioASQ 共享 API**：618 题、9,270 次观察，45 单元格、36 项配对比较完成；Recall@20：Hybrid 0.951、Ours 0.926、BM25 0.918、Dense 0.886、MedCPT 0.848。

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

CER@5/10 在文档 ID gold 映射下结构上不可达（342 题中 13 题无映射 gold；5/10/20 可找齐题数 0/0/6），CER=0 不能解释为所有系统都没检索到证据；本表不作 Ours 配对比较。

## 4. 可靠性与引用（E6 / H3）

- E6 LLM Judge 抽样完成（`judge_status=complete`）：608 个唯一输入、1,435 次判定；Ours 140 次判定，faithfulness 0.902 [0.844, 0.953]。
- 双审共识评分已完成：平台账号 `labelstudio:1` 与 `labelstudio:7`（模型辅助标注，非独立人工签核）对 259 条可回答性输入各提交评分（518 条），对 50 份含引用答案的 64 个引用位置各提交支持判断（100 条）；无重复、无无效行。可回答性共识 227/259，引用支持共识 33/50（双方不一致条目按规则不进入共识）。
- 共识后系统指标为描述性小样本：Ours 弃答准确率 0.933（n=25）vs 其余系统 0.308–0.500；Ours 语义引用支持率 0.983（n=10）vs 其余系统最高 0.000。平台账号独立人类身份未核验；E6 不能替代产前双审或作为确认性人类可靠性结论；H3 随产前主实验审计。

## 5. 组会口径与下一步

**可以讲：**
1. 受控动态医学知识库中，版本/撤回/冲突机制可复现地优于全部本地基线；
2. M1/M2/M3 检索消融给出机制因果证据（M4 尚未拆分）；
3. 外部问答 MedQA top-5 的低全题准确率主要由弃答/覆盖门控造成；外部检索与多跳基线表已完成且边界清楚。

**不能讲：**
- 不能宣称超越 LightRAG/HippoRAG/KAG/GraphRAG、SOTA 或生产就绪；
- 不能把 50/62 题开发复用集包装成独立验证或确认性主表；
- 不能把已答样本正确率替代全题准确率；
- 不能把 CER=0 当证据不足，或把 E4/E5 小样本外推为总体置信度；
- 不能把平台账号级双审等同于经身份核验的独立人工可靠性，也不能宣称 M4 单模块因果。

**剩余闭环（唯一 P0 主阻塞）：**
1. 完成 23 族/69 题 supplementary gold v2 候选的临床签核与 re-freeze（A/B 与 VC-08/VC-09 gold 复核 6/6 已通过）；
2. 为已完成的 v9 N1–N4 语料/时间视图冻结、暴露锁与预注册草稿取得独立人类冻结批准与人类临床确认/签核；
3. 完成 48 篇新增 PDF 的独立临床/许可签核与新协议临床/统计签核（自动文档预审已完成）；
4. v9 60 族/180 题技术编写与文本键暴露校验已完成，技术 gold 已冻结，v9 隐藏配额记录已回填 60 族/180 题；来源自动预审/人类复核包/统计规划包已就绪，待独立人类复核与临床签核；
5. 在 v7/v8 解释规则下签核 `confirmed_N`、资源上限与情景网格，冻结预注册后再执行隐藏 P vs S 最小面板。

## 6. 产物与复现

| 路径 | 说明 |
|---|---|
| `eval/src/benchmark/medical/results/BENCHMARK_REPORT.md` | 医学最小闭环矩阵报告 |
| `eval/src/benchmark/medical/results/THREE_TIER_EVALUATION.md` | 三层证据（MedQA / MedHopQA / E4-E5） |
| `docs/2026-12-17/pace-effect-analysis/REPORT.md` | 效果分析报告（由 `render_report.py` 从冻结 JSON 生成） |
| `eval/reports/development-pilot-plan.json/.md` | 产前 v7 开发试标冻结计划（`planned_ready_for_execution`） |
| `eval/reports/development-pilot-signoff-checklist.md` | 7 族签核清单与空白模板 |

说明：EvalKit S1–S3 离线开发筛选报告与图表不属于最小闭环矩阵，已从当前报告移除；对应代码、计划与测试保留在 `eval/`，可按需在开发诊断中重跑，不进入论文主表或当前评估矩阵。

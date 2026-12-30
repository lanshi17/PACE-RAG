# PACE-RAG 最小闭环效果数据报告

**范围：** 只保留支撑论文主结论的最小闭环矩阵。其余 E1–E7 面板、历史表格、旧协议与论文报告值表已移出本报告和当前文档；完整历史保存在 git 历史与 `COVERAGE.json` / 冻结产物中。

**同步：** 数据截止 2026-12-30（基线 + E6 双审共识 + v9 技术评测/H2/H3 + M4 拆分 + v9 质量放行）；矩阵状态按 AGENTS.md 金标质量与放行规则更新。`production_ready=false`，不构成临床结论或 SOTA 声明。

## 0. 最小闭环矩阵

| 闭环环节 | 必要矩阵 | 当前状态 | 关键证据 |
|---|---|---|---|
| 领域主实验（H2、五项护栏、H3） | 产前独立隐藏题集 P vs S；21 题开发试标签核 | **技术评测闭环（H2 不支持）** | v9 隐藏集 60 族/180 题技术评测完成（360/360 槽，safety judge 接入；P checked 15 / S checked 4）；六终点模型辅助判读：misuse P−S -0.0056，95% CI [-0.0389, +0.0278]，H2 联合标准未满足；H3 检错/拦截与反馈配对实验完成（feedback checked 8/69 vs control 5/69，McNemar p=0.5488）；v9 技术 gold 已按 AGENTS.md 质量规则放行（SHA256 `427bba677013…`，无有效异议）；技术/模型辅助，非独立人类盲评确认性结果 |
| 受控机制（E4/E5 + E7 检索消融） | E4 7 系统 × 4 事件 × 3 比例 × 3 cutoff；E5 5 系统 × 20 冲突 + 10 对照；E7 M1/M2/M3 检索消融 + M4 拆分 | **闭环** | E4 252 单元格、E5 15 单元格完成；E4 10%/top-10 撤回陈旧率 0.000 vs 基线 1.000，冲突目标 F1 1.000 vs 基线 0.000；E5 版本准确率 0.750 vs 0.500（配对 +0.25，95% CI [0.15, 0.35]）；E7 M4 拆分已完成（MedQA top-5 500×3）：plain no-gate 覆盖 100.0%；citation prompt no-gate 覆盖 33.6%；citation prompt + gate 覆盖 27.1%；Full bundled 覆盖 2.4%，全题准确率 2.3% |
| 外部问答泛化（E1 MedQA top-5） | 共享 3-repeat 六系统：Ours、BM25、Dense、Hybrid、MedRAG、LightRAG | **闭环** | Ours 0.0493 [0.0327, 0.0667]、覆盖率 5.27%；基线 0.942–0.956、覆盖率 100%；结论是覆盖率瓶颈，不宣称优越性 |
| 外部检索（E2） | TREC-COVID 5 系统面板（35 单元格）；BioASQ 共享 API 面板（45 单元格，补充） | **闭环** | TREC-COVID：Hybrid 领先 Recall@20 与 nDCG@10，Ours 领先 MRR@20；BioASQ Recall@20：Hybrid 0.951、Ours 0.926、BM25 0.918、Dense 0.886、MedCPT 0.848 |
| 多跳基线表（E3 MedHopQA top-5） | 共享 3-repeat 七基线：BM25、Dense、Hybrid+重排、LightRAG、HippoRAG 2、BG-RAG、i-MedRAG | **作为基线表闭环** | 7/7 单元格完成；无共享 Ours 配对，按设计不比较；CER@5/10 结构上不可达（0；仅 top-20 的 6/342 题可能达到） |
| 可靠性与引用（E6、H3） | E6 LLM Judge 抽样；人工双审与产前 H3 | **E6 双账号复评完成（模型辅助）；人工身份未核验** | LLM 判定 1,435 次、608 个唯一输入完成；平台账号 labelstudio:1/labelstudio:7 完成可回答性 227/259 与引用 33/50 共识；Ours 弃答准确率 0.933（n=25）vs 基线 0.308–0.500；引用支持 0.983（n=10）vs 基线 0.000；H3 检错/拦截与反馈配对技术实验完成 |

## 1. 领域主实验：v9 隐藏集技术评测完成（H2 不支持）

- 开发试标记录：7 个合格开发族 / 21 题 / 126 槽；42 个有正文槽位完成三阶段答案盲评；gold v2 21/21；仍不能把开发复用集当作独立主表。
- v9 隐藏集技术 gold 已按 `AGENTS.md` 金标质量与放行规则完成质量放行：60 族 / 180 题，冻结 SHA256 `427bba67701301593f8d08937c38cd9320b89dd25a9a505bd6d8dc151cc0bf49`，有效异议 0、阻塞原因 []；不以人类签核、标注来源或形式双盲阻塞。
- v9 隐藏集 60 族/180 题技术评测完成：360/360 槽、0 failed；safety judge 已接入；P checked 15 / S checked 4；P review 147 / S review 144；P abstained 18 / S abstained 32。
- 六终点模型辅助判读（180 对）：misuse P−S -0.0056 （95% CI [-0.0389, +0.0278]），H2 联合标准未满足（H2_not_supported_technical_single_repeat）。
- H3 检错/拦截审计：P 灵敏度 0.948 / 特异度 0.119，S 灵敏度 0.989 / 特异度 0.032；反馈配对实验：feedback checked 8/69 vs control 5/69，exact McNemar p=0.5488，endpoint task_success 均为 25/69，无显著语义提升。
- 限制：单 repeat；规则补全 metadata（`expert_reviewed=false`）；API `text-embedding-3-large` 向量；模型辅助 safety/rubric/endpoint judge；非独立人类盲评或确认性 H2 阳性结论。

证据：`eval/reports/hidden-v9-evaluation-summary.md`、`eval/reports/hidden-v9-h2-h3-evaluation.md`、`eval/reports/hidden-v9-h3-feedback.md`、`eval/reports/hidden-v9-gold-release-report.md`、`eval/reports/development-pilot-results.md`。

## 2. 受控机制：闭环

### E4 动态医学知识库

7 个系统在 30 个合成主题、120 个事件题上运行，top-5/10/20 × 3 次重复，共 **252 个完整单元格**、1,890 条有效尝试。10% / top-10：

- Insert：新知识召回与 freshness 均为 1.000。
- Update：更新准确率全系统 1.000；版本准确率 Ours 1.000，Dense 0.667、Hybrid 0.667，其余基线 1.000。
- Retract：陈旧知识率 Ours **0.000**，全部基线 **1.000**。
- Conflict：目标冲突检测 F1 Ours **1.000**，全部基线 **0.000**；解决准确率全系统 1.000。

撤回与冲突检测的配对差为 −1.000（95% CI [−1, −1]）与 +1.000（[1, 1]），p<0.001。每比例每类只有 1–3 个正例事件，固定前缀与合成知识库，不代表新主题总体置信度或生成质量。

### E5 版本冲突集

5 个系统在 20 个冲突题 + 10 个对照题、top-5/10/20 × 3 次重复上运行：**15 个完整单元格**、1,350 条有效尝试。20 个冲突题的解决准确率全系统、全 cutoff 为 1.000。

- 版本准确率：Ours 0.750，全部基线 0.500；配对增益 +0.25（95% CI [0.15, 0.35]，p<0.001，n=20）。
- 目标冲突检测 F1：Ours k=5/10/20 为 0.182 / 0.174 / 0.154，基线 0.000；配对 F1 区间均含零（p=0.158–0.171），更多上下文未改善本集检测。

### E7 机制检索消融

受控检索消融完成：195 个单元格、900 次观察、156 项配对比较，无生成调用。10% / top-10 撤回：Ours Full 陈旧上下文率 0.000，−M2 为 1.000；M1 使 MedHopQA ER@20 从 0.0262 降至 0.0022；M3 在静态语料上不改排序，只标注冲突信号。

**M4 拆分已完成：** 在历史 MedQA top-5（500 题 × 3 repeat）上分离引用/格式指令与弃答/发布门控。plain no-gate 覆盖 100.0%、全题准确率 95.1%；citation prompt no-gate 覆盖 33.6%、准确率 32.5%；citation prompt + gate 覆盖 27.1%、准确率 26.1%；Full bundled 覆盖 2.4%、准确率 2.3%。详见 `eval/reports/e7-m4-split.md`；该拆分是历史本地 MedCPT 协议下的技术分解，不作单模块因果外推。

| 臂（MedQA top-5 1,500 尝试） | 覆盖 | 全题准确率 | 已答准确率 | 有引用覆盖 |
|---|---:|---:|---:|---:|
| plain no gate (historical no-M4) | 100.00% | 95.13% | 95.13% | 0.00% |
| citation prompt, no gate (new) | 33.60% | 32.53% | 96.83% | 27.40% |
| citation prompt + final-format gate | 33.27% | 32.27% | 96.99% | 27.07% |
| citation prompt + format & citation gate | 27.07% | 26.07% | 96.31% | 27.07% |
| Full bundled (historical M4) | 2.40% | 2.27% | 94.44% | 2.40% |
| plain prompt + full gate (replay) | 0.00% | 0.00% | n/a | 0.00% |

证据：`e4/generation/summary.json`、`e5/generation/e5_summary.json`、`e7/controlled_retrieval/summary.json`、`e7/e7_summary.json`、`eval/reports/e7-m4-split.md`（M4 拆分；边界/失败记录）。

## 3. 外部泛化：闭环

### E1 MedQA top-5（共享 API，3 次重复）

1,500 条有效尝试/系统；六系统均完整：

| 系统 | Accuracy [95% CI] | 覆盖率 | 弃答 |
|---|---:|---:|---:|
| BM25 | 0.9560 [0.9387, 0.9713] | 100% | 0/1,500 |
| Dense | 0.9420 [0.9213, 0.9613] | 100% | 0/1,500 |
| Hybrid+重排 | 0.9527 [0.9340, 0.9707] | 100% | 0/1,500 |
| MedRAG | 0.9520 [0.9340, 0.9687] | 100% | 0/1,500 |
| LightRAG | 0.9513 [0.9327, 0.9680] | 100% | 0/1,500 |
| Ours Full | 0.0493 [0.0327, 0.0667] | 5.27% | 1,421/1,500 |

Ours−各基线配对准确率差为 -0.9067 至 -0.8927，全部 p<0.001。Ours 已答样本正确率 93.67% 只作描述，不能与基线全题准确率混比；**结论是覆盖率瓶颈，不构成优越性主张**。

### E2 外部检索

- **TREC-COVID Complete**：50 topics、324,129 chunks，5 系统面板完成（35 单元格、28 项配对比较）；Hybrid 领先 Recall@20 与 nDCG@10，Ours 领先 MRR@20。
- **BioASQ 共享 API**：618 题、9,270 次观察，45 单元格、36 项配对比较完成；Recall@20：Hybrid 0.951、Ours 0.926、BM25 0.918、Dense 0.886、MedCPT 0.848。

### E3 MedHopQA top-5 基线表（共享协议，3 次重复）

7/7 基线单元格完成，每系统 342 题 × 3 次重复 = 1,026 条有效回答；无共享 Ours 配对，按设计不将 Ours 放入配对比较。

| 系统 | Answer Accuracy | Evidence Recall@5 | CER@5 |
|---|---:|---:|---:|
| bgrag | 0.2875 | 0.00740 | 0.0000 |
| bm25 | 0.3177 | 0.02021 | 0.0000 |
| dense | 0.2641 | 0.00036 | 0.0000 |
| hipporag2 | 0.3021 | 0.01908 | 0.0000 |
| hybrid | 0.3314 | 0.02471 | 0.0000 |
| imedrag | 0.3138 | 0.01668 | 0.0000 |
| lightrag | 0.3109 | 0.00976 | 0.0000 |

- 文档 ID gold 映射下 CER@5/10 结构上不可达：342 题中 13 题无映射 gold，其余题在 5/10/20 个块内可找齐的题数为 0/0/6；实测 CER=0 不能解释为所有系统都没检索到证据。
- 历史本地 MedCPT 十系统表、repeat-1 八基线宽 cutoff 扩展与自定义多跳集已移出当前报告。

## 4. 可靠性与引用（E6 / H3）

- E6 LLM Judge 抽样完成（`judge_status=complete`）：608 个唯一输入、1,435 次判定；Ours 140 次判定，faithfulness 0.902 [0.844, 0.953]。
- 人工复核：状态 `two_reviewers_exported_consensus_scored`；平台账号 ['labelstudio:1', 'labelstudio:7']（模型辅助标注，非独立人工签核）对 259 条可回答性输入（518 条评分）与 50 份含引用答案（64 个引用位置、100 条评分）完成双审并生成共识；可回答性共识 227/259，引用支持共识 33/50（双方不一致的条目按规则未计入共识）。
- 共识后系统指标为描述性小样本：Ours 弃答准确率 0.933（n=25），其余系统 0.308–0.500；Ours 语义引用支持率 0.983（n=10），其余系统最高 0.000。平台账号身份未经独立核验，E6 不能替代产前双审或作为确认性人类可靠性结论。
- H3 检错/拦截与反馈配对技术审计完成：H3 检错/拦截审计：P 灵敏度 0.948 / 特异度 0.119，S 灵敏度 0.989 / 特异度 0.032；反馈配对实验：feedback checked 8/69 vs control 5/69，exact McNemar p=0.5488，endpoint task_success 均为 25/69，无显著语义提升。

## 5. 已移出范围（不再追）

- E1 的 MedMCQA、MMLU-Med、PubMedQA、BioASQ QA（2026-12-18 移出活动范围，归档保留）。
- E1/E3 的 top-10/top-20 宽 cutoff；含停在 HTTP 403、0/3,500 行的 MedQA top-20 基线面板，以及仅 497/500 的 i-MedRAG MedQA top-5。
- P1 GraphRAG/PathRAG 原生索引与正式结果；MedHopper 无同协议医疗运行。
- 历史 50/62 题四框架表、内部开发消融、EvalKit S1–S3 离线选择实验、Native QA 补答与 RRF 深度扫掠、架构分型/成本表；原文见 git 历史与 `COVERAGE.json`。
- Ours 生成自 2026-12-17 起暂停，未授权未补的 Ours 单元格不追。

## 6. 结论口径与剩余工作

**可以讲：** 受控动态医学知识库中，版本/撤回/冲突机制可复现地优于全部本地基线；MedQA top-5 上 Ours 的低全题准确率主要来自引用/弃答指令与门控造成的覆盖率收缩；M4 拆分已完成；外部检索与多跳基线表已完成且边界清楚；v9 隐藏集技术评测与 H3 检错/反馈配对已完成，H2 技术评测不支持。

**不能讲：** 不能宣称超越 LightRAG/HippoRAG/KAG/GraphRAG 或 SOTA；不能把已答样本正确率当全题准确率；不能把 MedHopQA 的 CER=0 当证据不足；不能把 E4/E5 小样本外推为总体置信度；不能宣称独立人工可靠性；不能把 M4 拆分外推为单模块普适因果；不能把 v9 H2 技术结果称为确认性阳性或独立人类盲评结论。

**闭环状态：** 最小闭环矩阵各实验项均已完成/闭环；v9 技术 gold 按 `AGENTS.md` 质量规则放行（无有效异议）。`confirmed_N=null` 与 `production_ready=false` 作为技术/生产边界保留；当前结果均为技术或模型辅助评测，不构成临床可用性声明。

---
*生成：`python docs/2026-12-17/pace-effect-analysis/render_report.py`。离线数据分析，不构成临床结论或生产就绪声明。*

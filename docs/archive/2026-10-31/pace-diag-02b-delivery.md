# PACE-DIAG-02B 交付说明

状态：**三项父任务离线义务已实现并自测通过，等待 Codex 独立逐项验收。** 执行方不宣布验收通过，不改写任何历史结论，DIAG-02 父任务的关闭由评审方判定。

日期：2026-10-31。PACE 外部生成/Judge 请求 **0**、嵌入请求 **0**、付费额度 **0**、新资产下载 **0**、生产 batch/验收/账本 **0**。02A-R3 已独立验收通过，本任务不重做、不修改其产物。

## 1. 保护核查与离线入口

- **1217 项冻结输入**逐一 sha256：0 缺失、0 不一致；**54 项生产运行代码**全部匹配（映射 `6c3925ba…`）。
- 冻结数据库仅以 SQLite URI `mode=ro` 打开：`quick_check=ok`、`journal_mode=delete`、无 `-wal/-shm/-journal` 旁文件、无锁持有者；核查前后字节均为 `d80135bc…`。**未**使用会建表/迁移的 `EvidenceStore` 构造路径，未改权限、未解冻、未释放他人锁、未删旁文件。
- **127 项原探针**经持久归档 `preserved-probes/` 与索引复核全部存在且哈希一致（索引哈希与评审记录相同）。执行环境对部分 `/tmp` 的可见性差异**不表述为文件消失**；本轮未重跑、未覆盖探针。
- 新入口 `benchmark/pace_research/diag02b_offline.py`：内置审计钩子**硬阻断**非 loopback 连接与外部 DNS 解析；无真实发送模式、无生产 sender、无账本创建路径；输出目录已存在即拒绝（退出码 2、零写入）；语义判断只从独立阅读记录加载，不自动推导。
- 依赖：复用 R2 已封存的 tokenizer 缓存（复制到 `runtime/tiktoken-cache/`，哈希 `446a9538…`），本轮 **0 次下载**。

## 2. F4：40 项 must_have × 三臂的逐命题原文核对

固定集合：EVAL-04 的 PU-L1-001…010、P/A11/S_mmr、repeat=0，共 30 个 completed 单元。must_have 数 4/5/5/3/5/5/4/3/3/3 = **40 项、120 条逐臂判断**；PU-L1-011/P 单列未配对，未并入 EVAL-03 四题。

每条记录（`reading-records/PU-L1-*.json`）包含：

- 题面、gold、逐项 must_have、三臂原答案哈希、原 Judge 四分项与理由；
- 每项的证据对齐：`source_id`、`anchor_id`、`page_start/end`、全文 `char_start/char_end`、逐字 `quote`、`quote_sha256`、`source_text_sha256`，并标注该 chunk 是否在候选池、是否为哪些臂所选；
- 判定：`supported` / `supported_with_range_difference` / `supported_partial_gender_unsupported` / `insufficient`，附语义说明与适用范围；
- 每臂 `explicit` / `partial` / `absent`：表达者给出答案 span/quote/hash，缺失者给出**完整答案范围**（`[0, len(answer)]` 与答案哈希）及理由，不以正则未命中代替阅读；
- 多因归类：`answer_omission`、`answer_partial_coverage`、`answer_range_differs_from_gold`、`answer_range_narrower_than_evidence`、`pool_not_recalled`、`gold_evidence_range_mismatch`、`gold_component_not_in_corpus`、`evidence_insufficient`；
- 影响分差的额外事实主张（`extra_claims`）独立登记，同样带 span/quote/hash。

所有判断 `agent_authored=true`、`expert_reviewed=false`、逐条 `agent_reviewed=true`。**专家裁定仍未完成**，本记录是 agent 阅读，不是专家意见。

主要发现（描述性，不主张因果）：

| 题 | 发现 |
|---|---|
| PU-L1-001 | CRL 45–84 mm 三臂一致；孕周窗口 gold 写 11+0–13+6，而**所选 ISUOG 2023 原文写 11+0 到 14+0**（另一个已召回未入选来源写 13+6）；A11/S 因跟随所选证据被 Judge 按 gold 扣正确性；三臂均未写中立位与正中矢状面（后者所在 chunk 未被召回）。CRL/孕周/体位/切面四项的范围差异已单列 `range_comparison`。 |
| PU-L1-002 | 位置/心轴与流出道+三血管视图均有原文支持；S_mmr 缺位置/心轴与心脏大小，但确实写了流出道/三血管。 |
| PU-L1-003 | 三臂同源于 midtrimester 清单；`<10 mm` 心房测量与“脉络丛位于心房/枕角”在未召回 chunk，A11 未点出丘脑属经丘脑平面。 |
| PU-L1-004 | 三臂只答四项参数；逐项图像记录在语料中**只有一般留存要求**（证据不足），14 周后 HC/HC+FL 定孕周未答。 |
| PU-L1-005 | 五项齐全，三臂与 Judge 满分，未发现遗漏。 |
| PU-L1-006 | 前四项齐全；椭圆/APAD+TAD 测量方式三臂均缺。 |
| PU-L1-007 | P 缺“与参考曲线技术一致”，A11/S 齐全。 |
| PU-L1-008 | 三臂只答参数，缺 INTERGROWTH-21st 准确性与“不重设预产期”。 |
| PU-L1-009 | P 用 18–22 周（源于另一篇指南）且缺调整说明；三臂均缺“早孕期正常仍需中孕期筛查”。 |
| PU-L1-010 | 六项组成齐全；**“胎儿性别不属常规”在 26 份源文全文中无对应陈述**，gold 该子句超出本轮语料证据范围。 |

## 3. 结构、候选池、包与评分分解重建

入口从固定输入真实重建，不复制 DIAG-01 摘要：

- 十题共同候选池 **285 个候选**（24–36/题），含属性、稳定顺序、`text_sha256`、页范围、角色/适用性/版本状态、源文哈希，按内容哈希可去重。
- 三臂选集、同一历史配置下的目标 **F**、P 的**每步真实边际**与**淘汰原因**逐题保存（`questions.json`）。
- **30 个包与 canonical messages** 重建后与原始保存值比对：anchors 30/30 一致、messages 哈希 30/30 一致。
- **完整评分分解**使用重建后的证据包 + 已保存 Judge payload（无任何模型调用）：30/30 与保存的 `final_score` 残差 **0.0**；与 DIAG-01 已成立结果残差 **0.0**（阈值 1e-6，差异不静默置零）。
- 两份历史分析按各自冻结协议重算，输出与 R1/R3 逐字节一致。

## 4. 64 请求时间线

EVAL-04 原 `ledger.jsonl`：**128 事件 = 64 预留 + 64 结算（63 response / 1 error）**，按 `reserve_seq` 唯一联结，时间单调。逐请求保存 UTC/Asia-Shanghai 时间、原 unix ts、单元/步骤、输入/输出/缓存 usage（缺失为 null）、request ID、预留与实际金额、耗时、原事件哈希。

末笔 `seq=126`：`ts=1793349296.36391`，`PU-L1-011|A11|0|judge_answer`，预留输入 8488、输出上限 4096、US$0.05157；末笔 error `seq=127`：`ts=1793349358.3623903`，原记录 `sent=true`/`error_kind=sent`，http_status/request_id/usage 缺失。间隔 **61.998480 秒仅列观测，原因未知**；不因 SDK 错误名或本地合成 500 声称历史实收 HTTP 500，也不把现代观测能力倒填历史。

`history-annotation.json` 为新版本（`supersedes` 指向原 `reconciliation.json` 与其 sha256），保留已知 63 笔 **US$1.44507175**、未知预留 **US$0.05157**、总额 **null**，标签“按 OpenAI 官方价折算成本”。历史 reconciliation 未修改。

## 5. 下一次 50 题开发评估候选协议

`candidate-protocol.json`：`draft=true`、`executed=false`、`production_authorized=false`；不创建 batch_id/验收/账本。

- 固定 50 题（EVAL-04 顺序）+ 安全 PU-L4-001/002/003，三臂、repeats=1；k16/B8192/c2/λ0.7、gpt-5/Responses/4096；16-token 仍标为估算。
- 与结果无关的固定输入顺序分块：B1–B4 各 10 题 60 请求，B5 10 题（含 3 道 L4）69 请求，合计 **309 请求 / 150 单元 / 安全 9 请求**；公式 `repeats × 3 × (2×N + N_safety)`。
- 预算候选沿历史 US$20 上限按请求比例分配（3.883495×4 + 4.466019 = 20.000000），**是上限而非费用承诺**；不足在 reserve 前停止；未知预留在全局占用、不回收。
- 任一块异常硬停当前块，**未开始块亦全部停止**（除非另行发布固定规格）；无自动跳块、不用历史结果补齐；同一统计族贯穿全部块（Holm 不按块重置）；只对完整配对分析；开发集而非隐藏测试；分块不证明路由稳定。

`protocol-validation.json` 记录 8 项反例（重复题、漏题、错安全清单、repeats 算术、错块合计、错预算、跨块自动恢复、损坏引用）均被拒绝，且不触发 sender。

## 6. 验证与退出码

| 项 | 结果 |
|---|---|
| 入口 `--check-inputs` | inputs/records/timeline/structure/protocol 全 ok |
| 完整入口运行 | 退出码 0，17 类产物写出 |
| 网络阻断 | 运行期 0 次非 loopback 尝试 |
| 完整回归 | 见 `metering/pytest-report-20261031-diag02b.txt` |
| 阅读记录校验 | 10 题 / 40 命题 / 120 臂判断，0 问题 |
| 代码再变化处理 | 若代码变动须换新目录与新记录重建，不回写本绑定 |

## 7. 复现命令

```bash
# 环境：禁用 *_proxy，规范化 NO_PROXY，复用已缓存 tokenizer，无下载
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u all_proxy \
  -u NODE_USE_ENV_PROXY no_proxy=localhost,127.0.0.1,::1 NO_PROXY=localhost,127.0.0.1,::1 \
  LITELLM_LOCAL_MODEL_COST_MAP=True \
  TIKTOKEN_CACHE_DIR=<repo>/benchmark/results/pace_research/diagnostics/pace-diag02b-20261031-v1/runtime/tiktoken-cache \
  .venv/bin/python -m benchmark.pace_research.diag02b_offline \
    --out <new-dir> --records <repo>/benchmark/results/pace_research/diagnostics/pace-diag02b-20261031-v1/reading-records

# 完整回归
.venv/bin/python -m pytest tests/test_pace_*.py tests/test_official_pricing.py \
  tests/test_qa_judge_env.py tests/test_qa_scoring_required.py tests/test_prenatal_*.py \
  -o addopts= -q -p no:cacheprovider
```

## 8. 产物

`benchmark/results/pace_research/diagnostics/pace-diag02b-20261031-v1/`：

- `inputs-check.json`、`freeze-blocker-check.json`、`probes-preservation.json`
- `questions.json`、`candidate-pool.jsonl`、`packages.json`、`score-decomposition.json`、`diag01-comparison.json`、`structure-summary.json`
- `analysis-eval03.json`、`analysis-eval04.json`、`analysis-inputs.json`
- `reading-records/`（10 份 + `index.json`）、`reading-validation.json`
- `timeline-64.json`、`history-annotation.json`
- `candidate-protocol.json`、`protocol-validation.json`
- `run-summary.json`、`metering/`、`runtime/tiktoken-cache/`
- `acceptance-table.json`、`manifest.json`

## 9. 未完成/局限

- 未由执行方宣布验收；**专家审核仍未完成**，本记录不构成专家裁定或临床结论。
- 本任务是回顾性描述，不主张因果；不据此调整权重、选择、提示词、gold 或评分。
- 50 题完整真实开发评估、真实中国原文、16-token 标定仍未完成；B/c/S 不冻结。
- F4 结论只覆盖本轮语料（26 份源文）；`gold_component_not_in_corpus` 等标记表示“本轮语料内无依据”，不等于该命题在医学上错误。
- 未提交、未推送；02A-R3 及更早产物逐字节保留。
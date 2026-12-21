# PACE-DIAG-02B-R1 交付说明与更正记录

状态：**R1 限定返修已实现并自测通过，等待 Codex 独立逐项验收。** 执行方不宣布验收通过；初次 DIAG-02B 的“不通过”记录与产物保持原样，本文件只做更正说明。

日期：2026-11-01。PACE 外部生成/Judge 请求 **0**、嵌入请求 **0**、付费额度 **0**、新资产下载 **0**、生产 batch/验收/账本 **0**。

## 1. 对初次交付的更正（supersedes）

新阅读记录版本 `pace-f4-reading-2.0.0`，每份记录 `supersedes` 指向 `pace-diag02b-20261031-v1/reading-records/PU-L1-00X.json` 及其 sha256；旧文件未改。

| 项 | 初次结论（错误/不足） | 本轮更正 |
|---|---|---|
| PU-L1-004 第 2 项 | 称语料只有一般留存要求、无“逐项测量存图”，判为证据不足 | **原文存在**：`image should be obtained to document each measurement.`，ISUOG-midtrimester-2022，anchor 264，page 3，span `[13553,13607)`；该 chunk 在 A11/S 选集中、不在 P 选集。support 改为 `supported`，三臂仍为 absent（`answer_omission`）。 |
| PU-L1-010 第 3 项 | 称 26 份全文均无“性别判定非常规” | **原文存在**：`Characterization of external genitalia to determine fetal gender is not considered part of the routine mid-trimester scan.`，anchor 273，page 12，span `[46270,46392)`，**未进入本题候选池**。support 改为 `supported`；三臂 partial（写了子宫/附件非常规，未写性别）。v1 的“全文没有”是检索假阴性，已作废。 |
| PU-L1-001 第 2 项 | 称 P “完全未给孕周窗口”；把图注窗口当 NT 精确窗口 | P 实际写了 `11–14-week scan`（粗略扫描名称，非精确窗口）→ 改判 `partial` 并引用该串；分开记录 **图注常规扫描窗口（11+0–14+0）**、**NT/CRL 正文窗口（11+0–14+0）**、**研究入组时窗（11+0–13+6）**；不对 gold 或 14+0 的临床正确性作判断。 |
| PU-L1-001 第 3/4 项 | 只查一个 chunk 即断言无依据 | 中立位分别核对 **CRL 章节**（anchor 398）与 **NT 专门段落**（anchor 404，未入选）；正中矢状面引用 NT 专门段落（anchor 404）并把所选图注的 “Midsagittal view of fetal face” 标为 `related_context`，证据强度不同。 |
| PU-L1-003 第 2 项 | 把“列出 midline falx”记为明确表达“居中” | 改为 `partial`：原文只把 `midline falx` 列入结构清单/“外观正常”，没有“居中”表述；三臂也只列名称。判断与理由一致。 |
| PU-L1-009 第 1 项 | 只记“P 数值较窄” | 对齐 P 的 [E6] **双胎指南**原句 `a routine second-trimester (anomaly) scan should be performed at around 20 (18–22) weeks' gestation` 与适用人群（twin pregnancy），再对照常规中孕期 18–24 周；P 记为 `answer_scope_overreach`（双胎范围外推到一般问题），不评价两指南临床对错。 |
| 额外主张 | 多为空清单 | 补充 8 条带答案/源文 quote/span/hash 的额外主张：P 001 的 84 mm 上限、A11 001 的 14+0、S 002 的视图组合、P 004 的 EFW、A11 006 的早孕期肋骨提示（含适用范围）、A11 007 的入射角、S 007 的近期曲线高估、P 009 的双胎时窗、P 010 的条件性宫颈长度。每条含引用标签与使用归属。 |
| 理由文字 | 多处答案长度写错 | 全部改为逐臂实际长度（如 PU-L1-001：P 418 / A11 197 / S_mmr 126；PU-L1-009：48/59/344），并在每条 absent 判断中给出完整答案范围与哈希。 |

## 2. 验证器加固（评审 12 例 + 扩充）

- 评审 `validator-probes.py` 的 **12 例**全部用**当前实际验证器**重放并被拒绝：改安全题身份（同数量）、改组件预算（保持旧 sum）、预算 NaN、改块臂、改块 repeats、一致替换固定题号、删除全部证据、伪造入池/入选、repeat=999、错答案哈希、错 Judge 分数、额外主张未阅读。
- 新增有意义的反例：答案 span 篡改、证据 quote hash/越界 span、伪造 `selected_in`、`expert_reviewed=true`、臂未阅读、`used_anchors` 伪造、`support_target` 非法、`supersedes` 哈希错、命题文本篡改、Judge rationale 哈希错、重复命题、absent 检查范围过短；协议侧另加重复/漏题/块合计/跨块恢复/损坏引用/Judge 预留语义/负预算/Inf。
- 结果：**33/33 被拒绝，0 个损坏输入被接受**，其中评审 12/12（`validator-replay.json`、`metering/validator-replay.log`）。
- 验证器不是语义裁判：它绑定可验证事实——固定题号/臂/repeat=0、40 命题/120 判断、源文与答案身份、原 Judge 四分项/理由/payload 哈希、`in_pool`/`selected_in`/`used_anchors` 由实际候选与 citation 重建（不信任作者填写）、全部阅读标记一致。
- 损坏输入下 CLI 退出码 1 且**不创建输出目录**；已有不同输出退出码 2、零写入。

## 3. 重建、候选池与配对分解

- 十题共同候选 **285 个**（去重正文 79 份），逐候选保存：source/anchor/页、DB 全文 `char_start/char_end`、源文与 body 哈希、检索序、relevance、角色/角色状态、适用性、版本状态与 basis、比较组/侧、superseded_by。
- **30 个包**重建：anchors 30/30 一致；canonical messages 的 **system/user/evidence_block/messages 四个哈希全部逐一匹配**。
- 原答案/原 Judge 强绑定：`answers.json` 逐单元给出 `unit_key`、`json_pointer`、答案与 Judge 分数、rationale 哈希、payload 哈希、消息哈希；记录侧 `source_binding` 指向 `units.json` 及其 sha256。
- **配对分解**：逐题逐比较计算 `Δfinal = .40Δretrieval + .45Δgeneration + .15Δsafety`，最大恒等式残差 **4.24e-07**；与 DIAG-01 `per-question-diagnosis.json` 的三分量逐项核对，最大残差 **0.0**。均值与 EVAL-04 一致（P−A11 −0.031039356；P−S_mmr −0.030332026）。
- 单元 final 复算残差 0.0；EVAL-03/04 分析按冻结协议重算，与既有输出逐字节一致。

## 4. 64 请求时间线修正

- **128 事件全序列**校验：`seq` 0..127 连续、时间单调、reserve 唯一、每笔结算唯一对应、结算不早于预留；64 预留 + 64 结算（63 response / 1 error）。
- 每笔同时保存 reserve 与 settlement 的 **原 ts / UTC / Asia-Shanghai**、金额、usage、事件 sha256；`logical_request_key`（本地单元键）与 `saved_request_id` 分开。
- 末笔：reserve 126 @ `2026-10-30T08:34:56.363910+00:00`（local 16:34:56.363910+08:00），settlement 127 @ `08:35:58.362390+00:00`；间隔 **61.9984803 s 仅作观测**；`saved_request_id=null`、`usage_object_present=true` 而 **`usage_missing=true`**（token 全 null，不误记计量存在）；raw `sent=true`/`error_kind=sent`、`http_status=null`；不据此声称历史实收 HTTP 500。
- 历史设置逐项标注来源（EVAL-04 spec 路径/哈希）；`timeout_seconds`、`retry_policy`、`judge_reserve_timing` 因无历史记录标 `unknown`，不用当前默认值倒填。
- 金额不变：已知 **US$1.44507175**、未知预留 **US$0.05157**、总额 **null**，标签“按 OpenAI 官方价折算成本”；新注释 `supersedes` 原 `reconciliation.json` 及哈希。

## 5. 候选协议补全

`draft=true`、`executed=false`、`production_authorized=false`；50 题与 3 道 L4 安全题**逐项等于冻结 spec**；块 B1–B4=60、B5=69，合计 **309 请求 / 150 单元 / 安全 9**；块内题序、安全子集、arms、repeats、单元/请求数均由 `plan_requests` 重算并校验；每块预算为有限正数且按请求比例重算，块预算重算合计 = 全局 US$20（不信任作者填写的 sum）。

新增 `judge_reservation`：**生成完成后、Judge 发送前**，按实际 question/context/gold/answer 完整消息与 4096 输出上限预留；离线下界不得当作 reserve；未知预留计入全局占用且不回收；任一块异常停全部未开始块。

## 6. 保护与零网络

- **1331 项冻结输入** 0 缺失 0 不一致；**54 项生产运行代码**全部匹配（未改）；数据库仅 `mode=ro`、`quick_check=ok`、无旁文件、字节不变、未改权限/未解冻/未释放锁。
- **127 项原探针**经持久归档复核全部哈希一致；`/tmp` 不可见只是可见性差异，不称文件消失。
- 入口内置硬网络阻断（拒绝非 loopback 连接与外部 DNS）；无 sender、无账本创建；tokenizer 复用 R2 缓存，零下载。
- 初次交付目录 `pace-diag02b-20261031-v1/`、评审目录与 `initial-source/` 全部未改。

## 7. 验证与退出码

| 项 | 结果 |
|---|---|
| 完整回归 | **776 passed / 0 failed / 0 skipped，退出码 0**（`metering/pytest-report-20261101-diag02br1.txt`） |
| 入口全量运行 | 退出码 0；`inputs/records/timeline/structure/protocol` 全 ok |
| 阅读记录 | 10 题 / 40 命题 / 120 臂判断，0 问题 |
| 反例重放 | 33/33 拒绝（评审 12/12） |
| 网络 | 运行期非 loopback 尝试 0 |

## 8. 复现命令

```bash
# 环境：禁用 *_proxy、规范化 NO_PROXY、复用已缓存 tokenizer
env -u http_proxy -u https_proxy -u HTTP_PROXY -u HTTPS_PROXY -u ALL_PROXY -u all_proxy \
  -u NODE_USE_ENV_PROXY no_proxy=localhost,127.0.0.1,::1 NO_PROXY=localhost,127.0.0.1,::1 \
  LITELLM_LOCAL_MODEL_COST_MAP=True \
  TIKTOKEN_CACHE_DIR=<repo>/benchmark/results/pace_research/diagnostics/pace-diag02br1-20261101-v1/runtime/tiktoken-cache \
  .venv/bin/python -m benchmark.pace_research.diag02b_offline \
    --out <new-dir> --records <repo>/benchmark/results/pace_research/diagnostics/pace-diag02br1-20261101-v1/reading-records

# 反例重放
.venv/bin/python -m benchmark.pace_research.diag02b_r1_probes \
  --records <delivery>/reading-records --out <report.json>

# 完整回归
.venv/bin/python -m pytest tests/test_pace_*.py tests/test_official_pricing.py \
  tests/test_qa_judge_env.py tests/test_qa_scoring_required.py tests/test_prenatal_*.py \
  -o addopts= -q -p no:cacheprovider
```

## 9. 产物

`benchmark/results/pace_research/diagnostics/pace-diag02br1-20261101-v1/`：`inputs-check.json`、`freeze-blocker-check.json`、`probes-preservation.json`、`questions.json`、`candidate-pool.jsonl`、`candidate-texts.jsonl`、`packages.json`、`answers.json`、`score-decomposition.json`、`paired-decomposition.json`、`diag01-comparison.json`、`analysis-eval03/04.json`、`analysis-inputs.json`、`reading-records/`（含 index）、`reading-validation.json`、`timeline-64.json`、`history-annotation.json`、`candidate-protocol.json`、`protocol-validation.json`、`validator-replay.json`、`run-summary.json`、`metering/`、`runtime/tiktoken-cache/`、`acceptance-table.json`、`manifest.json`。

代码：`benchmark/pace_research/diag02b_offline.py`（修订）、`benchmark/pace_research/diag02b_r1_probes.py`（新增）、`tests/test_pace_diag_02b.py`（修订）。

## 10. 局限

- 未由执行方宣布验收；**专家裁定仍未完成**，120 条判断是 agent 阅读。
- 本任务是回顾性描述，不主张因果，不调整权重/选择/提示词/gold/评分。
- 结论只覆盖本轮语料；`pool_not_recalled` 表示未进入候选池，不等于文本不存在。
- 50 题完整真实开发评估、真实中国原文、16-token 标定仍未完成；B/c/S 不冻结。
- 未提交、未推送。
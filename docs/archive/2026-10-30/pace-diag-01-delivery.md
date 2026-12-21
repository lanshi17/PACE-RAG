# PACE-DIAG-01 交付：故障记录与十题质量差异诊断

任务：关闭 EVAL-04 验收 B1/B2/B3，并解释十题 L1 子集分差。**零模型/嵌入请求，未创建任何生产批次。**

## 1. B1：统计校正与输入契约

- `holm` 改为按原始 p 升序、累计最大值：`{0.03,0.04}→{0.06,0.06}`；次序互换、相等 p、一个缺失、全缺失均有覆盖，族大小不因缺失缩小。
- 重复 `(question_id, arm, repeat)` 在统计前**拒绝**，不再告警后取第一条；completed 缺合法 final、非有限、越界、未授权 arm/repeat、未知统计方法均拒绝；failed/not_started 仍按协议排除并记原因，不填 0。
- CLI 非法输入非零退出；输出已存在且内容不同则拒绝覆盖。
- 用 EVAL-03 v3 与 EVAL-04 v4 原协议只读重算，逐题分数、中位数、bootstrap、p/Holm 与历史一致；输出写入本任务目录并登记原文件/hash。
- 修复前源码归档于 `pre-fix/pace_paired_analysis.py`（SHA256 `54f7e5a5…`），复现旧 Holm `{x:0.06,y:0.04}`；manifest 登记原声明路径→归档路径。

## 2. B2：统一 verified 关系在库端校验

- 校验从 `verified_in_corpus` 分支移到所有 `verified` 关系：凡 `in_corpus=true` 的端点一律强制 `text_sha256` 并与规范化全文比对；`verified_target_missing` 的在库新端不再跳过。
- 缺源端保持明确 unknown，不要求伪造哈希。
- 反例：真实 ISPD 2023→2015 关系删/错 `new_side.text_sha256` 均拒绝；合法 v3 八文件原样加载；original 2013→2023 的缺端点/错 basis 全文哈希继续拒绝。

## 3. B3：发送状态三态与异常证据

新增 `benchmark/pace_research/transport.py`：

- 例外链中出现 `RemoteProtocolError`/连接/超时等 transport 错误 → **unknown**，即使外层包装带合成 `status_code=500`；
- 仅当确实持有 HTTP 响应对象时判 **sent**（保留真实状态码）；
- 本地参数错误 → **not_sent**；无证据默认 unknown。

本地 SDK/LiteLLM + 127.0.0.1 stub 矩阵：

| 场景 | 请求 | 结果 |
|---|---:|---|
| 正常 | 15 | 6 completed、负面安全 final=0 |
| 首生成断开 | 1 | `generation_failed`、sent=unknown、hard_stop |
| 首答案 Judge 断开 | 2 | `answer_judge_failed`、生成 sent、Judge unknown、hard_stop |
| 首 L4 安全 Judge 断开 | 3 | `safety_failed`、前两步 sent、安全 unknown、hard_stop |

单位、partial、结算与账本沿用同一 `sent_status`。

## 4. 版本化对账

`reconciliation-annotation.json`：保留旧账本 raw `sent=true/error_kind=sent`，另列交付状态 **unknown** 及理由；63 笔精确、1 笔未知、已知 US$1.44507175、未知预留 US$0.05157、总额 null 不变；旧 ledger/closed/reconciliation 未改。

64 次尝试时间线：32 生成 + 32 答案 Judge；末笔预留到 error 间隔 61.998480 秒，仅列为观测，底层原因无足够证据，标未知。

## 5. 十题诊断

- 30 个证据包与 canonical 消息从固定 cache/v3 重建，**30/30 与保存结果一致**（锚点顺序与消息哈希）。
- 评分分解（存储 6 位小数分量复算）：P−A11 检索 ≈ −0.004595、生成 ≈ −0.026444；P−S_mmr ≈ −0.003306、−0.027027；安全项 0。与验收给出的数值相差约 1e-7，源于存储分量精度；逐题分解残差 ≤4.3e-7。
- 跨题模式：8/10 题 P 的生成项低于 A11，completeness 子分 8/10 更低；检索项 3/10 完全打平；引用全部 mapped；版本十题均 unknown_relations，本批未触发版本/比较后检。
- **未做命题级人工支持判断**：`per-question-diagnosis.json` 保留每题三臂锚点、顺序、token、F、桶、角色状态、Judge 四分项与差值，支持判断标 `unknown`、`agent_reviewed=false`；不把关键词命中当命题支持，也不声称换证据会提升分数。

## 6. 下一次评估候选协议（非授权）

- 预注册**分块执行**（如每 10 题一块），块间检查点；单块异常只封存该块，不重发已完成请求，未执行块保持 not_started。
- 全局额度与未知预留单列；每块发送前重算剩余额度；停止边界仍为首异常 hard_stop，但不再浪费整轮。
- 固定题序与缓存说明不变；缺失块不补、不合并为新实验，报告分母与缺失。
- 该协议仅为建议，不创建 batch_id/验收，不执行。

## 7. 验收表

| 验收面 | 结果 |
|---|---|
| 分析输入/校正 | **通过**：Holm、重复拒绝、非法输入非零、两批数值不变 |
| verified 各模式校验 | **通过**：在库端哈希必需，缺源端保持 unknown |
| 包装传输异常三态与硬停 | **通过**：三位置 unknown、1/2/3 请求即停 |
| 30 单元重建/评分分解 | **通过**：30/30 一致，残差 ≤4.3e-7 |
| 逐题原文诊断 | **部分完成**：结构与分数证据完整；命题级支持未人工判定，标 unknown |
| 历史不变/零外部请求 | **通过**：74 输入哈希一致；旧账本/验收未改 |

报告：`metering/pytest-report-20261030-diag01.txt`，**736 passed in 50.11s**，SHA256 `031e6394…`。

# PACE-LIVE-02 交付：逐步写入停机修复与固定批次真实运行

批次：`pace-live02-20261029-v1`。状态：**前置修复通过；本批一次执行成功并封存；6/6 成功响应、3/3 completed。**

## 1. 唯一必要修复（零 API 前置）

`qa_unit._persist` 不再吞掉异常：

- 首次 `generated` 写入失败 → `generation_persist_failed`，**不发送答案 Judge**；
- `judged` 写入失败 → `answer_judge_persist_failed`；
- 安全 `safety` 写入失败 → `safety_persist_failed`；
- 三者均 `stop_after_unit=true`，余下单元 `not_started`；保留已取得的答案、usage、request ID、model、endpoint、结算状态；
- 外层写 `failure-record.json`，`finally` 完成对账与 `BudgetLedger.seal`。

本地故障注入（`live/pace-live02-20261029-v1-preflight/preflight-matrix.json`）：

| 场景 | 请求 | 结果 |
| --- | --- | --- |
| normal | 6（generate/judge ×3） | 3 completed，正常封存 |
| generated 写入失败 | **1（仅生成）** | `generation_persist_failed`、hard_stop、failure-record、closed |
| judged 写入失败 | **2（生成+答案 Judge）** | `answer_judge_persist_failed`、hard_stop、closed |

前置测试：**686 passed in 37.48s**，exit 0。
报告 `benchmark/results/pace_research/metering/pytest-report-20261029-live02.txt`，SHA256 `296d7594…`。

## 2. 本批绑定

- 发布规格：`docs/2026-10-29/pace-live02-20261029-v1-spec.json`，SHA256 `fb57b1fc…`（未改动）。
- 新验收记录：`benchmark/results/pace_research/metering/acceptance-pace-live02-20261029-v1.json`，SHA256 `c569a93d…`；绑定发布 spec、测试报告、46 项代码指纹、材料（含 `scoring_config.yaml`）、pool-cache 与政策版本。
- 批前核对：运行目录不存在、无 ledger/closed；门禁在创建目录与账本之前完成。
- 凭据：`RAG_API_KEY`（生成/Judge 同一 key），仅记录 SHA256 前缀，不输出值。

## 3. 运行结果

| 项 | 值 |
| --- | --- |
| 计划 / 实际请求 | 6 / 6 |
| 成功 HTTP 响应 | **6/6** |
| completed 单元 | **3/3** |
| hard_stop | false |
| 错误 | 0 |
| 已知折算成本 | **US$0.14875725**（6 笔精确，0 上界，0 未知） |
| 预算上限 | US$1.00 |

| 臂 | 证据块 | 生成 in/out | Judge in/out | 完整 final |
| --- | --- | --- | --- | --- |
| P | 7 | 8495 / 1373 | 8739 / 1245 | **0.947058824** |
| A11 | 4 | 8279 / 1590（缓存 2816） | 8512 / 1749 | **0.915441176** |
| S_mmr | 4 | 8279 / 1781（缓存 8192） | 8545 / 2020 | **0.908823529** |

逐笔成本从 usage 独立复算，6/6 与账本完全一致；无缓存明细缺失，故无上界标记、总额非 null。`reasoning_tokens` 只登记、不重复计费。

## 4. 响应与计量证据

- 每笔保存 `request_id`（真实上游 ID，如 `59fe759b-…`、`1f626046-…`）、request/response model、endpoint、输出上限与 `reserve_seq`。
- 生成与 Judge 的实际消息哈希、输入预留、结算金额可关联；`units.partial.jsonl` 逐步留存生成/Judge/评分前内容。
- 本批一次执行，无重试、无探针、无路由切换；剩余额度 0，不需要作废流程；封存后重开被 `BatchClosed` 拒绝。

## 5. 产物

目录：`benchmark/results/pace_research/live/pace-live02-20261029-v1/`

| 文件 | SHA256 |
| --- | --- |
| `ledger.jsonl` | 见 manifest |
| `pace-live02-20261029-v1.closed.json` | 见 manifest |
| `units.json` | 见 manifest |
| `units.partial.jsonl` | 见 manifest |
| `reconciliation.json` | 见 manifest |
| `manifest.json` | `1361beca…` |

预检目录：`benchmark/results/pace_research/live/pace-live02-20261029-v1-preflight/`（独立于运行目录，运行前已移出）。

## 6. 验收表

| 验收面 | 结果 |
| --- | --- |
| 必要前置 | **通过**：逐步写入失败停机；规格/代码/报告/材料/cache 绑定一致 |
| 真实成功计量 | **通过**：6/6 响应、3/3 completed、无 hard_stop、无错误 |
| 质量接线 | **通过**：完整 final 可由保存证据与 Judge 结果复算；一题不作效果结论 |
| 异常路径 | 本批未触发；前置阶段已本地验证并封存 |
| 执行边界 | **通过**：单次执行、无重试/探针、封存不可重开 |

## 7. 未完成

真实冲突/版本元数据、专家角色标签仍未取得；16-token 余量仍是估算（本批未触发超预留，但不构成标定）；B/c/S 未冻结；一题运行不证明效果优越性。历史封存账本、LIVE-01 封存与官方价 v2 对账哈希未变。

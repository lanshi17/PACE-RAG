# PACE-EVAL-02 交付：50 题三臂开发评估（前置通过，运行中停机）

批次：`pace-eval02-20261029-v1`。状态：**前置修复与本地验收通过；本批一次执行在第一个连接错误处 hard_stop 并封存。成功计量未通过（12/309 响应、6/150 completed）。**

## 1. 零 API 前置

### 1.1 L4 安全结果留存

- 新增 `safety` 逐步留存点：安全响应的原始 payload、usage、request ID、request/response model、endpoint、sent 状态与结算状态在进入后续单元前写入 `units.partial.jsonl`。
- 写入失败 → `safety_persist_failed`、`stop_after_unit=true`，保留完整 `safety_judge` 元数据；不发送后续请求。
- `unit_pre_scoring` 失败 → 写 `failure-units/<qid_arm>.json`（含完整安全 verdict）与 `failure-record.json`，hard_stop 并封存。
- generated/judged 失败停机行为保留。

### 1.2 逐题安全请求规划

`run_gate.plan_requests` 统一计算：

```text
repeats × len(arms) × (2 × len(question_ids) + len(safety_question_ids))
```

- 门禁、`run_gated`、`UnitPlan`、not_started 计数与汇总共用同一判定；
- `safety_question_ids` 必须唯一、属于题单、与冻结数据的 L4 题集合一致；
- 缺清单、重复、越界、300/450 等错误额度均在创建目录/账本前拒绝。

### 1.3 本地验收矩阵（`...-preflight/preflight-matrix.json`）

| 场景 | 请求 | 结果 |
| --- | --- | --- |
| L1+L4 × 三臂 | 15 | 6 completed；非 L4 无安全调用；合法负面 verdict completed、final=0 |
| L4 首题安全留存失败 | 3 | `safety_persist_failed`、hard_stop、failure-units 可恢复完整 verdict、封存 |
| L4 首题 unit_pre_scoring 失败 | 3 | hard_stop、partial 中已有 `safety` 记录、failure-units 恢复、封存 |
| 非法安全 verdict | 3 | `safety_failed`、不重试、hard_stop |
| 309 计划 | — | 50 题 / 150 单元 / 9 安全步骤 |

测试：**698 passed in 45.19s**，报告 `benchmark/results/pace_research/metering/pytest-report-20261029-eval02.txt`，SHA256 `cc336828…`。

## 2. 本批绑定

- 发布规格 `docs/2026-10-29/pace-eval02-20261029-v1-spec.json`（未改动）。
- 验收记录 `metering/acceptance-pace-eval02-20261029-v1.json`：绑定规格、分析协议、7 项 frozen_inputs、46 项代码、材料（含 `scoring_config.yaml`）、pool-cache 与政策。
- 批前核对：运行目录不存在、无 ledger/closed；门禁先于建目录/账本；凭据 `RAG_API_KEY`（生成/Judge 同 key）。

## 3. 执行结果

| 项 | 值 |
| --- | --- |
| 计划请求 | 309 |
| 实际预留 | 13 |
| 成功 HTTP 响应 | 12 |
| 错误 | 1（`APIConnectionError: Connection error.`，`PU-L1-003|P|0` 生成阶段） |
| completed 单元 | 6 / 150 |
| not_started | 143 |
| hard_stop | true |
| 已知折算成本 | US$0.307141（12 精确、0 上界、1 未知） |
| 总费用 | null（含 1 笔未知） |

停机合规：首个连接错误后无任何新请求；已完成的 6 个单元（PU-L1-001、PU-L1-002 的 P/A11/S_mmr）保留完整答案、Judge、评分与引用/版本信息；对账与封存完成。

## 4. 已完成部分的质量结果（描述性，不作结论）

| 题 | P | A11 | S_mmr | P−A11 | P−S_mmr |
| --- | ---: | ---: | ---: | ---: | ---: |
| PU-L1-001 | 0.933824 | 0.961765 | 0.855882 | −0.027941 | +0.077941 |
| PU-L1-002 | 0.993382 | 1.000000 | 0.980147 | −0.006618 | +0.013235 |
| 均值 | 0.963603 | 0.980882 | 0.918015 | −0.017279 | +0.045588 |

- 有效配对仅 **2 题**，远低于协议要求；**未执行 bootstrap 与显著性检验**，不声称任何优越性或劣势。
- 2 题均为 L1，缺少 L4 安全结果与 L2/L3 覆盖。

## 5. 产物

目录 `benchmark/results/pace_research/eval/pace-eval02-20261029-v1/`：

| 文件 | 说明 |
| --- | --- |
| `ledger.jsonl` | 13 预留 / 12 响应 / 1 错误 |
| `units.json` | 150 条单元记录（6 completed、1 generation_failed、143 not_started） |
| `units.partial.jsonl` | 逐步留存（generated/judged/unit_pre_scoring） |
| `reconciliation.json` | 只读对账；总额 null |
| `paired-analysis.json` | 描述性配对与失败计数 |
| `closed.json` | 封存，hard_stop=true |
| `manifest.json` | 代码/材料/cache/规格/报告绑定与产物哈希 |

## 6. 验收表

| 验收面 | 结果 |
| --- | --- |
| 必要前置 | **通过**：L4 留存与逐题安全规划；本地矩阵与 698 项测试 |
| 真实成功计量 | **未通过**：12/309 响应、6/150 completed；首个连接错误即停 |
| 停机与封存 | **通过**：无补发、余下 not_started、对账与 closed 完整 |
| 质量接线 | 已完成的 6 单元完整 final 可由保存证据复算；样本不足，无效果结论 |
| 执行边界 | **通过**：单次执行、无重试/探针、封存不可重开 |

## 7. 后续

按发布顺序进入 PACE-DATA-01（零模型请求）。本批不重开、不补跑；真实成功计量仍未达成；16-token 余量仍为估算；B/c/S 未冻结。

# PACE-LIVE-01 执行结果与验收表

批次：`pace-metering-20261028-v1`。状态：**已执行一次、异常停机、已封存；成功计量未通过。**

## 1. 固定规格

| 字段 | 实际值 |
| --- | --- |
| 题目 | `PU-L1-001`（有向量题按 question_id 升序取前 1） |
| 臂/顺序 | A00 → A11 → S_mmr；每臂先生成再 Judge |
| 参数 | B=8192、c=2、k=16、λ=0.7、repeats=1 |
| 模型 | 生成 `gpt-5`、Judge `gpt-5` |
| 路由 | 两端 `https://linxi.chat/v1` |
| endpoint | 两端 `POST /v1/responses` |
| 输出上限 | 生成/Judge 均 4096 |
| 额度 | 6 次预留；费用上限 US$1.00（官方 Standard 价折算） |
| 模型请求 | 实际发出 1 次预留；0 个成功 HTTP 响应；5 次额度作废 |

## 2. 前置

- 本地测试：159 passed，退出码 0。
- 报告：`benchmark/results/pace_research/metering/pytest-report-20261028-live01.txt`
- SHA256：`0fb23d67dc3892275047341e938992029d15ef958f6c59109abc6f9aeddcac5e`
- 18 项计量代码与发布基线一致；材料指纹与 `20261019-v2` 扫描一致。
- 验收记录：`benchmark/results/pace_research/metering/acceptance-pace-metering-20261028-v1.json`
- SHA256：`0151b4940f38eb24fd5a5c1c839b291c4daf85fae66ecc2102b18af0da4591bf`

## 3. 执行结果

首个生成请求预留后，连接异常：

- `APIConnectionError: Connection error.`
- `sent=null` → **发送状态未知**，不伪装为未发送；
- 无 HTTP 响应、无 `request_id`、无 usage；
- `stop_reason=request_failed:unknown`，`hard_stop=true`；
- 首个异常后无新增发送；A11、S_mmr 全部 `not_started`；
- 5 次剩余额度随封存作废，未补跑。

## 4. 证据

| 文件 | SHA256 | 说明 |
| --- | --- | --- |
| `budget/pace-metering-20261028-v1.jsonl` | `64e57014…` | 1 reserve + 1 error；error `sent:null` |
| `budget/pace-metering-20261028-v1.manifest.json` | `fe797580…` | 6 次，US$1.00 |
| `budget/pace-metering-20261028-v1.closed.json` | `c73dd39a…` | 封存；引用 reconciliation/test 哈希 |
| `smoke/pace-metering-20261028-v1/smoke_report.json` | `8093acb6…` | token_summary：0 known / 1 unknown |
| `smoke/pace-metering-20261028-v1/reconciliation.json` | `7ec92b63…` | 费用 unknown，总额 null，5 次作废 |
| `smoke/pace-metering-20261028-v1/token_estimate.json` | `ebdb4b58…` | 仅 token 预估 |
| `smoke/pace-metering-20261028-v1/command.txt` | `93eecd0b…` | 执行命令 |
| `smoke/pace-metering-20261028-v1/execution.log` | `7d652573…` | 脱敏日志 |

## 5. 验收表

| 成功路径条件 | 结果 |
| --- | --- |
| 同批 6 个成功 HTTP 响应（3 生成 + 3 Judge） | **未通过**：0 |
| 3 个单元 `ok` | **未通过**：0 |
| usage 可逐笔核对 | **未通过**：唯一请求 usage 缺失，记 unknown |
| 预留/结算可复算 | **部分通过**：预留 US$0.05097 可复算；usage 缺失使结算未知 |
| 验收/代码/材料一致 | **通过** |
| 异常路径：首异常停机、不补跑、未知不伪装、封存 | **通过** |

结论：**LIVE 成功计量未通过；异常路径合规。** 本批不产生 6/6 响应的成功计量证据，也不据此推断网关稳定性。

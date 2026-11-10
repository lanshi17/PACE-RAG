# 网关 429 人工移交材料（M7，零模型请求）

- 生成时间：2026-10-25 11:13 +08（Asia/Shanghai）
- 范围：M3（2026-10-23）与 M6（2026-10-25）最近两次 429
- 性质：**待人工提交**；不含任何密钥，未代为发送，未发布新付费批次
- 时区：全文时间均为 **UTC+08:00（Asia/Shanghai）**；账本时间戳为 epoch 秒，已换算

## 1. 摘要

两次均由 **gpt-5-mini 生成请求**在首个业务请求触发同型 429：

> `Current group upstream load is saturated, please try again later`

两次均在首次 429 后立即停机，未发送 Judge（gpt-5），未收到成功响应。错误只给出 “Current group”，**未返回分组名**；两次是否为同一分组，现有记录无法证明。

| 项 | M3 | M6 |
|---|---|---|
| 批次 | `metering-20261023-b8192-c2-v3` | `metering-20261025-b8192-c2-v4` |
| 时间（+08） | 2026-10-23 16:13:18–16:13:21（ID 内嵌 16:13:20） | 2026-10-25 02:12:16–02:12:18（ID 内嵌 02:12:17） |
| 路由 | `https://linxi.chat/v1` | `https://linxi.chat/v1` |
| 模型 | `gpt-5-mini`（生成）；`gpt-5`（Judge，未到达） | 同左 |
| endpoint | **未记录**；按当批代码指纹推定为 `POST /v1/chat/completions` | **已记录**：`POST /v1/chat/completions` |
| request ID | `20261023161320242210153F0W9fmGi` | `20261025021217744920120PM6UDKnX` |
| 结果 | 1 次预留、0 成功响应、0 完成单元 | 1 次预留、0 成功响应、0 完成单元 |

错误原文（两次除 request ID 外完全一致）：

```text
RateLimitError: Error code: 429 - {'error': {'message': 'Current group upstream load is saturated, please try again later (request id: <REQUEST_ID>)', 'type': 'new_api_error'}}
```

## 2. 请求标识回溯

| request ID | 批次 | 原始记录位置 | 回溯结论 |
|---|---|---|---|
| `20261023161320242210153F0W9fmGi` | M3 | 账本 `metering-20261023-b8192-c2-v3.jsonl` 第 2 行（`seq=1`）`detail` 字段；`smoke_report.json` 的 `/per_question/0/runs/A00/repeat_0/error`；`reconciliation.json` 的 `/per_request/0/request_id` | 与账本 `seq=0` 的预留一一对应；错误时间 16:13:21，ID 内嵌时间 16:13:20，均在 +08 |
| `20261025021217744920120PM6UDKnX` | M6 | 账本 `metering-20261025-b8192-c2-v4.jsonl` 第 2 行（`seq=1`）`detail` 字段；`smoke_report.json` 的 `/per_question/0/runs/A00/repeat_0/error`；`reconciliation.json` 的 `/stop/request_id`；`closed.json` 的 `/historical/request_id` | 与账本 `seq=0` 的预留一一对应；账本同条已记录 `endpoint` 与 `request_model`；错误时间 02:12:18，ID 内嵌时间 02:12:17，均在 +08 |

> 说明：两次账本的 `request_id` 结构化字段均为 `null`，ID 只存在于 `detail`；对账文件已分别以 `/per_request/0/request_id`（M3）与 `/stop/request_id`（M6）结构化留存。该缺口为已登记的低优先级改进项，不影响本索引的可追溯性。

## 3. 证据索引

| # | 证据 | 路径 | 定位 | SHA256 | 证明 |
|---|---|---|---|---|---|
| 1 | M3 账本 | `benchmark/results/pace_research/budget/metering-20261023-b8192-c2-v3.jsonl` | 第 1 行 `seq=0` 预留；第 2 行 `seq=1` 错误 | `27161cbbde86a059e4b101d643aae8d439d98cb5f8846c725a9887271c08b3be` | 1 预留 + 1 个 429；错误原文与 ID |
| 2 | M3 运行报告 | `benchmark/results/pace_research/smoke/metering-20261023-b8192-c2-v3/smoke_report.json` | `/per_question/0/runs/A00/repeat_0/error`；`/ledger/state`；`/spec/route` | `e8987259b4b87f75b120a0757fb43904c779603a53568b2ab103f983c6779cac` | 首单元失败、后续 `not_started`、路由与模型 |
| 3 | M3 对账 | `benchmark/results/pace_research/smoke/metering-20261023-b8192-c2-v3/reconciliation.json` | `/per_request/0/request_id`；`/counts`；`/cost`；`/aborted` | `8532bc88fe084c72614a820819793cfea92684cf83f782ebed2bddfcb43bb89c` | 请求 ID 结构化留存；1 预留、0 响应、费用未知 |
| 4 | M3 验收记录 | `benchmark/results/pace_research/metering/acceptance-metering-20261023-b8192-c2-v3.json` | `/code_sha256/benchmark/pace_research/llm_client.py` = `226b3c4d6196dbb7…`；`/spec`（无 `endpoints` 字段） | `91cac2175ca0de6a23a4c351561e557db0cf7df372f647def02a13bc64aeef81` | 当批代码指纹；证明 endpoint 未进入规格 |
| 5 | M3 封存 | `benchmark/results/pace_research/budget/metering-20261023-b8192-c2-v3.closed.json` | `/reason`、`/historical` | `5d6a77f4c8ae43314e8617e1b7c16a6e261d10d61b7218cfca66d4764dca119f` | 批次已封存、不补跑 |
| 6 | M6 账本 | `benchmark/results/pace_research/budget/metering-20261025-b8192-c2-v4.jsonl` | 第 1 行 `seq=0` 预留（含 `meta.endpoint`）；第 2 行 `seq=1` 错误（含 `endpoint`、`request_model`） | `3336fc0b3b756e12bf4c00dd1756d5ee181ed1c3f24e4c866d2180fee44e42ad` | 1 预留 + 1 个 429；method/path 与请求模型已记录 |
| 7 | M6 运行报告 | `benchmark/results/pace_research/smoke/metering-20261025-b8192-c2-v4/smoke_report.json` | `/per_question/0/runs/A00/repeat_0/error`；`/spec/endpoints`；`/ledger/state` | `48c233736053349430aa8946745ac4b2249f3db63b2a6a7d2dbf58d875c65925` | 首单元失败、后续 `not_started`、两端 endpoint |
| 8 | M6 对账 | `benchmark/results/pace_research/smoke/metering-20261025-b8192-c2-v4/reconciliation.json` | `/stop/request_id`；`/stop/endpoint`；`/entries`；`/success_criteria` | `6cb4c74e41d46f1194528dc619855fde95a50dc8f19c265f127d39ba24d7e1e5` | 停机、费用未知、成功标准未达成 |
| 9 | M6 封存 | `benchmark/results/pace_research/budget/metering-20261025-b8192-c2-v4.closed.json` | `/historical/request_id`；`/historical/endpoint` | `4c6259e80e8f6701f06aa7c59ffba4818771631f10ce0860201a972cc3d92ff2` | 批次已封存、剩余 5 次额度作废 |
| 10 | M6 验收记录 | `benchmark/results/pace_research/metering/acceptance-metering-20261025-b8192-c2-v4.json` | `/spec/endpoints`；`/spec/route`；`/code_sha256`（17 项） | `37fc1589f4bbdd1388061aa4d918377aea0c7258d8765bd0dcbce3aa603f7fa1` | endpoint 已进入规格；代码指纹与运行报告一致 |

## 4. 待人工提交正文

> 以下为可直接粘贴的正文；请人工确认收件方与措辞后发送。**不要附密钥、账单信息或账号凭据。**

```text
主题：请求协助核实 gpt-5-mini 经 /v1/chat/completions 连续 429（分组上游饱和）

您好，

我们在以下两个时点通过 https://linxi.chat/v1 调用 gpt-5-mini，均在首个生成请求收到同一类 429；两次均未收到成功响应，随后立即停止，未重试。

| # | 时间（Asia/Shanghai） | 请求 ID | 模型 | 接口 | 错误摘要 |
|---|---|---|---|---|---|
| 1 | 2026-10-23 16:13:20 | 20261023161320242210153F0W9fmGi | gpt-5-mini | POST /v1/chat/completions（推定，见备注） | Current group upstream load is saturated |
| 2 | 2026-10-25 02:12:17 | 20261025021217744920120PM6UDKnX | gpt-5-mini | POST /v1/chat/completions（已记录） | 同上 |

两次错误原文（除 request ID 外一致）：
RateLimitError: Error code: 429 - {'error': {'message': 'Current group upstream load is saturated, please try again later (request id: <REQUEST_ID>)', 'type': 'new_api_error'}}

备注：第 1 次发生在我们的验收记录尚未纳入 endpoint 字段之前，账本未记录 method/path；按当批代码指纹推定为 chat.completions。第 2 次已由账本记录为 POST /v1/chat/completions，请求模型 gpt-5-mini。

请协助确认：
1. 上述两个请求分别落在哪个分组/渠道？是否为同一分组？该分组当前的饱和状态、具体原因（上游限流、并发、配额或路由）以及是否已恢复？
2. 该分组是否支持 gpt-5-mini 与 gpt-5 通过 POST /v1/chat/completions 调用？我们于 2026-10-23/24 拉取的贵站 /api/pricing 将 gpt-5-mini 的 supported_endpoint_types 标为 ["openai-response"]，未列 chat；请确认这是目录展示、分组差异，还是需要改用 /v1/responses。
3. 恢复或调整配置的具体依据是什么（公告、工单、状态页、配置变更或测试结果）？我们如何核验该分组与模型已恢复？

以上请求 ID 与时间应足以在贵方日志中定位。我们不会在消息中附带任何密钥。谢谢。
```

## 5. 未知项（明确标注）

| 项 | 状态 | 说明 |
|---|---|---|
| 两个请求的分组名 | **未知** | 回包只有 “Current group”，未返回分组/渠道名 |
| 两次是否同一分组 | **未知** | 无分组字段，不能从同型错误推定 |
| 饱和原因与当前状态 | **未知** | 只有 “upstream load is saturated”，无上游、限流类型或恢复时间 |
| M3 的 endpoint | **未记录（推定）** | 账本/报告无 endpoint；按当批 `llm_client.py` 指纹 `226b3c4d…` 推定为 chat.completions |
| 429 是否计费 | **未知** | 无 usage；两次各 1 条未知费用，预留上限各 `$0.006098` |
| 当前是否恢复 | **未知** | M6 于 2026-10-25 02:12 仍返回同型 429；无服务方恢复声明 |
| gpt-5 的 Judge 接口 | **未验证** | 两次均在生成阶段停止，Judge 未发出 |
| 服务方状态页覆盖 | **未覆盖精确模型** | 公开状态端点未提供 `gpt-5`/`gpt-5-mini` 同名探针（M4 已记录） |

## 6. 处置

- 本材料**未发送**，不含密钥；不发布新付费批次。
- 旧批次（v3、v4）继续封存；B/c/S 不冻结。
- 下一次复验只在以下任一条件出现后安排：服务方给出分组/恢复依据，或同一 key/路由出现 429 后的成功记录；届时另行发布固定批次，不补跑旧批次。

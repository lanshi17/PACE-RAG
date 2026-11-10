# Responses 适配批次验收记录

日期：2026-10-26（Asia/Shanghai）  
批次：`responses-adapt-20261026-v1`  
结果：**链路部分通过；完整三臂成功计量验收未通过。批次已封存。**

本任务限定为一次真实三臂链路验收及基于响应的有限适配，题目为 `PU-L1-001`，B=8192、c=2、k=16、λ=0.7、每臂一次。请求额度为 12、费用上限 US$1。生成与 Judge 使用 Responses API、`https://linxi.chat/v1`，禁用 SDK 和 LiteLLM 隐式重试。每次尝试均先通过本地验收记录校验；三份运行报告与对应验收记录中的规格和 17 项代码指纹一致。

## 验收结果

| 阶段 | 结果 | 记录 |
|---|---|---|
| 本地前置 | 通过，pytest 退出码 0 | `benchmark/results/pace_research/debug/responses-adapt-20261026/preflight-tests.txt` |
| 原配置运行 | `gpt-5-mini` 生成在 Responses 端点返回 429（分组上游饱和）；立即停机 | `attempt-1/smoke_report.json`，request ID `20261026105929754941922cOOoHUxE` |
| 同凭据模型目录 | GET `/v1/models` 返回 200，目录包含 gpt-5 与 gpt-5-mini；这只证明目录可读 | `model-directory-summary.json`、`model-directory-response.json` |
| Judge 隔离诊断 | `gpt-5` Responses Judge 成功，返回评分、usage 和 request ID；输入 8491、输出 1938 tokens | `judge-isolation.json`，请求 ID `97a3fef7-cd82-4a03-a3de-5929fa19c1f5`。此诊断不作为实验评分 |
| 适配运行 | 将生成模型固定为同路由已成功返回的 `gpt-5` 后，A00 生成成功：输入 8002、输出 1679 tokens；随后 Judge 遇 TLS EOF，运行器停机 | `attempt-2/smoke_report.json`，生成请求 ID `63a73bd5-4133-441d-a41d-0b45f331604b` |
| 明确授权的一次重试 | 相同规格再次启动；首个生成请求发生连接错误、发送状态未知，运行器停机；A11 与 S_mmr 未启动 | `attempt-3/smoke_report.json` |

attempt-2 的 Judge 错误在账本中由调用层记作 `sent=true`，但没有 HTTP 状态、usage 或请求 ID，错误文本为 TLS EOF。验收对账将其作为“未取得 HTTP 响应、交付状态不确定”，不把包装层标记当作收到服务端响应的证据。attempt-3 的连接错误则记为 `sent=null`。这两笔均保留为未知费用。

## 计量与边界

- 持久账本共预留 6/12 次，其中 1 次为模型目录 GET、5 次为模型请求尝试。账本路径：`benchmark/results/pace_research/budget/responses-adapt-20261026-v1.jsonl`。
- 明确取得的模型 HTTP 成功响应 2 次（Judge 隔离诊断、attempt-2 生成）；另有 1 次 HTTP 429。2 次模型连接错误未取得 HTTP 响应，是否到达上游未知。
- 按发送前登记费率与 usage 计算的已知费用为 US$0.05678625；3 笔请求费用未知，关联预留 US$0.108633。总费用未知；估价不是服务方账单。
- 当前成功计量仅验证了单个 `gpt-5` 生成和单个独立 Judge 诊断，**不满足 6/6 响应或 3/3 完成单元标准**。不能据此推断三臂效果。
- 两条成功请求的输入 token 与本地文本计数差分别为生成 10、Judge 16。样本量不足以把该差值推广成通用余量。
- `gpt-5-mini` 当前 Responses 可用性仍未证明；一次 429 不能证明接口不兼容。B/c/S 均未冻结，50 题实验未启动。
- 剩余 6 次预留随封存作废。旧批次未重开；本批次不再发送或续用。

详细逐请求对账：`benchmark/results/pace_research/debug/responses-adapt-20261026/reconciliation.json`。本批未改动计量链路源码；任务文件、验收记录、控制台输出和运行报告均保存在同一 debug 目录。

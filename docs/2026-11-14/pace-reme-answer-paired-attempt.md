# PACE/ReMe 同题答案配对尝试（2026-11-14）

## 结论

尚无答案级胜负结论。50 题的共同数据、证据上下文和提示协议已完成预检，但 Linxi 生成 token 当前没有 `gpt-5-mini` 可用 channel。真实尝试收到网关 `404 model_not_found` 后已停止；没有得到任何生成答案，也没有发送 Judge 请求。

只读 `/models` 检查确认：生成 token 返回 200，但模型列表不含 `gpt-5-mini`；Judge token 返回 200，模型列表包含 `gpt-5`。网关错误正文提示应在 API token 设置中选择可用 channel group。无需修改 Judge token；需要为 RAG 生成 token 开通包含 `gpt-5-mini` 的组。

## 运行范围与协议

本轮范围是同一冻结 50 题上的单轮证据问答：使用扩展共同语料下的 ReMe BM25 顺序装包与 PACE 900-token 句子分片候选，双方统一使用 `common-evidence-v1` 证据格式、PACE-v2 系统提示、8192 `o200k_base` 证据预算、`gpt-5-mini` 生成和 `gpt-5` 答案 Judge。L4 题另加 safety Judge。ReMe 基线冻结为 `reme-ai 0.4.2.3`，commit `b13034ba2ff7339bb03df4fa4ee130b47a731c6c`。

新的无请求预检批次计划最多 206 次请求（100 生成、100 答案 Judge、6 次 L4 safety Judge）。使用 OpenAI Standard 官方模型价并按 2 倍费率预留，最坏预留约 **$6.3951**，低于 **$10** 的账本上限。此账本是官方标价折算额度，不保证与 Linxi 实际账单相同。

## 真实路由尝试

执行了 23 次生成请求尝试：21 次收到明确的 `404 model_not_found`，2 次在中断时发送状态未知；没有任何答案响应或 token usage，Judge 阶段未启动。账本已封存，失败请求没有重试。未能从网关账单侧确认实际费用。

新运行器现在会在首个请求错误后立即停机，并分别保存网关错误码、错误正文 request ID、HTTP 观测、模型回读、usage 与消息哈希。离线测试覆盖首错停机、协议参数配对、ReMe 片段还原、gold 不进入生成消息，以及单次 Responses API 请求行为。

| 产物 | 说明 |
|---|---|
| `benchmark/results/pace_research/paired_framework/20261114-gpt5mini-v2/attempt-failure.json` | 真实路由失败与逐请求账本摘要 |
| `benchmark/results/pace_research/paired_framework/20261114-gpt5mini-v3/protocol.json` | 最新冻结协议、模型与价格哈希、提示哈希 |
| `benchmark/results/pace_research/paired_framework/20261114-gpt5mini-v3/preflight.json` | 通过的本地预检；外部请求数为 0 |
| `benchmark/pace_research/paired_framework_run.py` | 配对准备、请求预算、生成与评分运行器 |

执行答案比较前，只需在 Linxi 为 RAG 生成 token 启用 `gpt-5-mini` 可用组。预检批次 v3 未发出请求；token 组配置更新后可重新做无请求门禁验证，再启动同条件评测。即使之后完成，这一结果仍只支持单轮问答比较，不代表 ReMe 的文件记忆写入、更新、删除或跨会话能力。

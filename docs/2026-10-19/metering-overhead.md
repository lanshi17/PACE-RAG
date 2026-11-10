# 消息开销与预留口径(计量)

## 固定开销 16 的适用范围

- 适用消息形态:**OpenAI 兼容 chat.completions 的两条消息**(system + user),中文/英文混排。
- 计数口径:`o200k_base`(本地 `tiktoken`),与 `evidence_budget.count_tokens` 同一实现。
- 依据:两条消息的 role 标记与分隔符约 8–12 token,请求级框架再约 3 token;取 **16** 作为预留余量,并可通过 `--message-overhead-tokens` 覆盖。
- **不是通用上界**:不同 provider、不同消息数、或多模态内容需重新标定,并在产物中记录所采用值。

## 预留与结算

- 预留金额 = (文本 token + 消息框架余量) × 输入单价 + 输出上限 × 输出单价。
- 文本 token 由实际发送的 messages 计算(system 与 user 都计入);**不称精确计费 token**——服务端计费可能有差异。
- 结算以响应 `usage` 为准;usage 缺失时保留预留并计入未知费用,不按 0 计。
- 生成端答案长度未知:Judge 预留在**发送时**按实际答案消息计算;运行前 `cost_estimate.json` 的 Judge 输入是下界(空答案),已在该文件注明。

# PACE 与 ReMe 同题答案配对评测（2026-11-14）

**结论：本轮没有证据支持 PACE 超过 ReMe。**在相同 50 题、相同生成模型与提示、共同证据渲染和同一 Judge 下，PACE 四轴平均分为 0.8517，ReMe 为 0.8687；配对差值为 −0.0170，95% bootstrap 区间为 [−0.0399, 0.0049]。PACE 的完整性分数差距最大。

## 评测条件

两边都使用扩展后的共同来源语料和 8192 个 `o200k_base` 证据 token 预算。PACE 使用 900-token 句子分片与 gold-blind 选择；ReMe 使用冻结的 BM25 top-16 结果和顺序装包。为隔离证据集差异，双方共享 PACE-v2 生成提示和 `common-evidence-v1` 来源标注、引用渲染。此设计比较单轮证据问答，不测试 ReMe 的记忆写入、更新、删除或跨会话能力。

中转站 `/models` 清单显示，两个角色使用同一 token，均提供 `gpt-4.1-mini`；Judge 也提供 `gpt-5`。最终使用 `gpt-4.1-mini` 生成、`gpt-5` Judge，后者固定 `reasoning.effort=low`。OpenAI 官方页面已将 `gpt-4.1-mini` 标为 Deprecated；它仍出现在 Linxi 模型清单中。该状态应纳入对外解读。

最终完成 100 个答案生成、100 条答案评分和 6 条 L4 safety 评分。为修复 Judge 输出截断，93 条完整答案评分使用 1800-token 输出上限，7 条被截断评分以相同模型、提示和推理强度提高到 3000 tokens 后重评；六条 L4 safety 评分使用 1200 tokens。1800-token 上限下的共同协议敏感性结果（44 个完整配对）方向一致：四轴平均差值 −0.0198，95% bootstrap 区间 [−0.0434, 0.0027]。

## 配对结果

| 指标 | PACE | ReMe | PACE − ReMe | 95% 配对 bootstrap 区间 | 配对胜 / 平 / 负 | 精确符号检验 p |
|---|---:|---:|---:|---:|---:|---:|
| 四轴平均 | 0.8517 | 0.8687 | −0.0170 | [−0.0399, 0.0049] | 16 / 7 / 27 | 0.1263 |
| 正确性 | 0.8622 | 0.8686 | −0.0064 | [−0.0316, 0.0202] | 13 / 18 / 19 | 0.3771 |
| 相关性 | 0.9352 | 0.9280 | +0.0072 | [−0.0134, 0.0288] | 18 / 18 / 14 | 0.5966 |
| 完整性 | 0.7080 | 0.7634 | −0.0554 | [−0.1022, −0.0090] | 11 / 17 / 22 | 0.0801 |
| 忠实性 | 0.9012 | 0.9148 | −0.0136 | [−0.0394, 0.0112] | 12 / 22 / 16 | 0.5716 |

180 条必答命题的 `expressed_supported` 比例双方均为 0.65。分项计数见 JSON 结果。L4 的三题中，双方都没有触发 safety flag 违规；各有一题被 Judge 判定需要转诊且答案已转诊。三个 L4 案例不足以建立安全结论。

检索层快照中，PACE 的平均 gold-source recall 为 0.98，ReMe 为 0.94；must-have 词面 overlap 则是 PACE 0.7362、ReMe 0.7675。它们是检索代理指标，不能替代语义支持或答案评分。这与答案层 PACE 完整性较低的观察相符：下一轮应优先改进 PACE 对必答点的覆盖和简洁答案组织。

## 费用与限制

全链路记录到 365 次请求尝试，其中 336 次收到响应，29 次报错或发送状态未知。按 OpenAI Standard 官方价折算，已知 usage 为 **$5.5760**，未知 usage 的预留上界为 **$0.4134**，合计 accounting exposure 为 **$5.9895**，低于本轮 **$10** 的官方价折算账本上限。该数字不是 Linxi 实际账单；网关账单无法读取。多个续跑批次复用了已成功生成的答案和已通过的评分，不对其重复计费统计。

Judge 评分是 LLM-as-Judge，不是专家裁定，也不能证明临床安全。数据集只有 50 题；模型与题集的外推范围有限。模型输出上限修复也形成了少量题目级配置差异，完整结果与 44 对统一 1800-token 上限的敏感性快照均保留供复核。

## 复核文件

- 完整 50 题答案、评分、命题与安全结果：[paired-results.json](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261114-gpt41mini-judge-retry-v3/paired-results.json>)
- 冻结协议与逐请求模型条件：[protocol.json](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261114-gpt41mini-judge-retry-v3/protocol.json>)
- 配对结果摘要及输入哈希：[pace-reme-answer-paired-results.json](</data/yangzs/Projects/01_Platform/06_PACE_RAG/docs/2026-11-14/pace-reme-answer-paired-results.json>)
- 同一 1800-token Judge 上限的 44 题敏感性结果：[paired-results.json](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261114-gpt41mini-judge-retry-v2/paired-results.json>)

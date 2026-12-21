# PACE_RAG 状态（2026-11-05，R7）

新增本地人工判断脚本已独立验收通过。它用于人工逐槽做二值合取判断，不替代专家审核，不写正式sidecar/评分/生产链。

| 事项 | 状态 |
| --- | --- |
| 本地人工判断脚本 | 通过：R2，18 tests，完整R4 120槽显示，逐条保存/恢复/过滤/安全保护 |
| 外部输入接收清单 | 通过：record13/envelope3/signature-bound12；真实输入仍待提供 |
| 真实专家审核 | 0/120，120 pending，accepted=0、complete=false |
| 中国筛查原文/临床标签 | 未完成，China-screening-2022及其他家族缺源保持unknown |
| 50题真实开发评估/效果优越性 | 未完成 |
| 16-token/M8/B/c/S | 未完成 |
| 新付费批次 | 未发布，US$20不是授权 |
| production_ready | false |

运行：`.venv/bin/python -m benchmark.pace_research.manual_judgment --output tmp/my-manual-judgments.jsonl`。可加`--question-id PU-L1-001`或`--arm P`；再次使用同一output自动恢复。请只输出到tmp或其他未冻结目录。y/是/1=是，n/否/0=否，s=跳过，q=保存退出。

证据：[人工脚本验收](pace-manual-binary01r2-acceptance.md)、[使用说明](pace-manual-binary01r2-usage.md)、`benchmark/results/pace_research/diagnostics/pace-manual-binary01r2-20261105-v1/`。本轮无PACE网络/模型/嵌入/消息/生产请求，无提交推送；历史批次和冻结材料不变。

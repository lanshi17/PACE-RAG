# PACE-LIVE-02 验收

日期：2026-10-29。评审方仅检查、复算与发布任务；本轮外部模型请求 0、实现代码改动 0。

**真实成功计量通过并关闭：6/6 成功响应、3/3 completed、无 hard_stop，按 OpenAI 官方价折算成本 US$0.14875725。** 本批继续封存。交付中的 L4 安全留存声明未成立，单列为下一次包含 L4 的执行前置，不撤销本批实际取得的成功计量证据。

## 1. 独立核对

机器证据：[pace-live02-review-evidence.json](pace-live02-review-evidence.json)。

| 验收面 | 独立检查与判定 |
| --- | --- |
| 发布绑定 | 只读调用 `verify_run_gate` 通过；新验收记录与发布 spec 完全相同；46 项代码与被测代码一致，材料、scoring_config、pool-cache、政策、本地报告绑定一致 |
| 文件与历史 | 185 项哈希核对，无不一致；含本批产物及此前已核对的历史材料 |
| 请求与结算 | 6 个 reserve/response 一一对应，顺序、模型、endpoint、上游 request ID、usage、动态预留及结算相符；输入/输出/费用均未超预留 |
| 完整评分 | 用保存的证据包、答案和 Judge payload 直接调用原 `score_question`，三臂完整 final 一致；没有重新调用 Judge |
| 消息与逐步记录 | 三臂离线重选与渲染完全一致；生成/Judge 消息哈希和预留可重算；generated/judged 原始内容与最终结果相符 |
| 封存 | closed 记录 6 预留、6 响应、0 错误、3 完成、0 未开始、hard_stop=false；本地回归覆盖封存拒绝重开，未尝试重开实际批次 |
| 本地回归 | 独立运行相关测试集：**686 passed in 47.82s**，exit 0；仅本地 HTTP fixture |

完整 final：P `0.947058824`、A11 `0.915441176`、S_mmr `0.908823529`。这是同一开发题的质量接线证据，不估计方法收益。

## 2. 官方价逐笔复算

使用 Standard 输入/缓存输入/输出价格 `1.25 / 0.125 / 10 USD/Mtok`；以 Decimal 复算。输出已含 reasoning tokens。

| 臂 / 步骤 | 输入 | 缓存输入 | 输出 | 折算成本 USD |
| --- | ---: | ---: | ---: | ---: |
| P 生成 | 8495 | 0 | 1373 | 0.02434875 |
| P 答案 Judge | 8739 | 0 | 1245 | 0.02337375 |
| A11 生成 | 8279 | 2816 | 1590 | 0.02308075 |
| A11 答案 Judge | 8512 | 0 | 1749 | 0.02813000 |
| S_mmr 生成 | 8279 | 8192 | 1781 | 0.01894275 |
| S_mmr 答案 Judge | 8545 | 0 | 2020 | 0.03088125 |
| 合计 | 50849 | 11008 | 9758 | **0.14875725** |

6 笔均有缓存明细，精确折算 6、上界 0、未知 0；不代表中转站实际账单。账本和当前单元的 `http_status` 未登记数值；成功判断来自客户端成功返回、实际输出、上游 ID 与有效 usage，不补造 HTTP 状态。

## 3. L4 留存声明：需更正并补齐

交付说明称安全 `safety` 写入失败会进入 `safety_persist_failed`。当前 `run_unit` 只调用 generated/judged 两个逐步留存点，没有调用安全留存点；`safety_persist_failed` 只有状态声明。

两次独立本地复现（真实 SDK/LiteLLM、127.0.0.1、专用假 key）：

1. 为首题 L4 设置“stage=safety 时抛 OSError”的 hook，实际只观察到 generated/judged。9 次本地请求、3 completed、hard_stop=false；安全 hook 没有执行。
2. 让首个包含安全结果的 `unit_pre_scoring` 文件写入失败，其余文件可写。实际在 3 次请求后停机并封存，后两臂 not_started；但最终首单元只剩 `exception`，partial 只有 generated/judged，安全 verdict payload 不可从交付文件恢复，独立 failure-record 文件也未生成。账本保留安全响应 ID/usage，不能代替 verdict。

因此判定：**生成/答案 Judge 留存失败停机通过；安全结果首次留存失败的完整证据恢复未通过。** 本批无安全 Judge，该缺口没有影响本批六次真实调用。补齐范围限定在 [PACE-EVAL-02](pace-eval-02-task.md) 的零模型请求前置，继续推进开发对照。

## 4. 状态与后续发布

- 真实成功计量事项关闭；`pace-live02-20261029-v1` 不重开、不补跑。
- 16-token 余量仍为估算，本批未超预留不构成标定。
- 真实版本/冲突元数据和专家角色标签仍未完成；B/c/S 未冻结。
- 发布 [PACE-EVAL-02](pace-eval-02-task.md)：必要的 L4 留存与逐题安全请求规划前置通过后，执行一次固定的 50 题三臂开发批次。
- 随后执行 [PACE-DATA-01](pace-data-01-task.md)：将原文可核验的角色/版本/比较元数据接入实际选择与后检。M8 服务方答复不作前置。

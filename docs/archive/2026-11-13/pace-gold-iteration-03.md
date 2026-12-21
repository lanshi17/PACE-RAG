# PACE 金标驱动迭代 03：v2 real50 离线候选（2026-11-13）

## 当前候选

基于迭代 02 的逐条 must-have Judge 与生成提示版本化，新建候选：
`benchmark/results/pace_research/runtime/pace-sota-a01r2-real50-20261113-v1/`。

R1 在本地请求链路检查中发现结果 `spec_echo` 未记录 generation prompt 版本。修复回显并加入 v2 loopback 断言后，保留 R1 原目录不变，另建 R2；本记录只指向 R2。当前 R1 预检因代码哈希变更已过期，R2 的 `code_current`、`prompt_version` 及其余 9 项仍全部为 true。

- Run ID：`PACE-SOTA-A-01R2-real50-20261113-v1`
- 规格：50 题、P/A11/S_mmr 三臂、repeat=1，共 309 个计划请求
- Generation prompt：`pace-v2`
- Judge：四项 aggregate scores + 每条 must-have 的六类 verdict
- 固定模型：`gpt-6-luna:stable`
- Provider / route / credential binding / official pricing：均未解决
- 生产授权：false；外部请求：0

`preview_real50_candidate` 只读验收 11 项均通过：协议哈希、题目和 block 分配、请求数、prompt 版本、代码/材料指纹以及 unresolved fail-closed 均匹配。候选文件见 [candidate.json](../../benchmark/results/pace_research/runtime/pace-sota-a01r2-real50-20261113-v1/candidate.json) 与 [manifest.json](../../benchmark/results/pace_research/runtime/pace-sota-a01r2-real50-20261113-v1/manifest.json)。

## 路由核查与边界

当前 `benchmark/.env` 可解析出 legacy RAG `gpt-5-mini` 与 Judge `gpt-5`，两者走 `linxi.chat`，模型注册和 OpenAI 官方价可查。这与固定的 `gpt-6-luna:stable` 测量条件不同；候选预检不能据此通过，不能把 legacy 路由接到 gpt-6-luna 的批次，也没有发起试探请求。

这份候选只证明 v2 代码已绑定到完整 real50 请求计划并能 fail-closed；它不证明生成质量变好，也不把 115/120 条本地二分判断升级成专家 gold。正式执行前仍需固定模型的有效 provider/route、凭据与价格登记，以及新的独立 preflight/acceptance。若改用 gpt-5-mini/gpt-5 作测量仪器，必须单独修订并冻结测量协议，结果只能作另一条件下的开发证据。

## 历史 completeness 分数的逐命题对照

为判断新增细粒度字段要解决什么问题，将旧 GPT-5 completeness 分数与 115 条本地二分判断按题臂对齐。只有 19/30 个题臂单元有有效分数，覆盖 73 条判断；10 个单元为 `not_started`，1 个 Judge 请求失败。可用子集中的“是”率随 completeness 分数区间上升：

| completeness 区间 | 有效题臂 | 人工“是”/判断数 | 是率 |
|---|---:|---:|---:|
| [0.0, 0.4) | 4 | 3/13 | 0.231 |
| [0.4, 0.6) | 7 | 7/28 | 0.250 |
| [0.6, 0.8) | 5 | 11/20 | 0.550 |
| [0.8, 1.0] | 3 | 10/12 | 0.833 |

这是小样本的描述性趋势，不是准确率、因果或显著性证据；本地判断非专家，且把表达与原文支持合成一个二值标签。它显示 aggregate completeness 有区分度，但不能定位具体漏项，也受旧批次硬停造成的缺分限制。新 `claim_assessments` 输出将提供逐项定位，后续仍需用可信专家裁定校准。

## 验证

- 新增候选构建/预检测试通过，验证 v2 版本、309 请求计划、当前代码哈希及 unresolved fail-closed。
- Judge 逐命题契约、提示版本重建、CORE-02 chain/E2E、EVAL-01A/B/C 关联测试组通过。
- v1 prompt 固定 EVAL04 三臂消息重建：30/30 哈希相符。
- 全程未发外部请求；历史 batch、ledger、R4 packet 与专家 sidecar 未改写。

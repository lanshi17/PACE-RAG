# PACE-EVAL-06-PREFLIGHT-01：50 题开发评估候选协议与生产门禁复核

状态：已发布，等待实现与独立验收。

## 目标

在不发送任何外部请求的前提下，复核下一次 50 题 P/A11/S_mmr 开发评估的候选协议、请求计划、预算门禁、代码指纹和本地 stub 闭环。该任务只产出可审查的 preflight 材料，不创建生产 batch、账本或付费请求。

## 固定输入

- EVAL-04 冻结规格：`docs/2026-10-30/pace-eval04-20261030-v1-spec.json`
- 当前 DIAG-02B R4-R2 manifest：`benchmark/results/pace_research/diagnostics/pace-diag02br4r2-20261108-v1/manifest.json`
- 当前 EVAL-05-PREFLIGHT-R4 输入绑定：`docs/2026-11-07/pace-eval05-preflight-r4-inputs.json`
- pool-cache 与 metadata sidecar 必须使用已登记版本；不得替换历史输入。

## 实现范围

1. 离线重算 50 题、三臂、repeat=1 的请求计划，核对 309 请求公式及安全题子集。
2. 复核 P/A11/S_mmr 共享候选池、标签渲染、预算函数、生成/Judge/后检/账本路径。
3. 本地 HTTP stub 闭环覆盖 normal、Judge 失败、usage 缺失、结算失败、超预留、429、安全失败等硬停场景。
4. 生产模式只做 fail-closed 门禁演练：缺 batch、规格漂移、代码指纹漂移、报告/材料/cache 漂移、未登记凭据或生产路由均须在发送前拒绝。
5. 生成 request-plan、offline-summary、local acceptance、gate-rejections、manifest 与复现命令。

## 禁止事项

- 不调用生产模型、嵌入服务、路由探针或外部网络。
- 不创建真实 batch_id、生产 ledger 或付费请求。
- 不重开、补跑或修改历史批次、历史 ledger、历史 manifest。
- 不生成或冒充专家审核结论；不以离线分数作效果或临床结论。

## 验收条件

- 309 请求计划由冻结 spec 公式重算一致；预算、模型、endpoint、输出上限一致。
- 本地闭环结果和硬停矩阵可逐项复算，失败单元不进入 completed，后续单元按规则停止。
- 所有拒绝用例发送前失败，且 `dir_created=false`、无 ledger。
- 当前代码清单、输入、报告、材料、pool-cache 哈希全部绑定；manifest 自检通过。
- 零外部请求证据可核对；测试报告与退出码记录完整。

实现完成后交回 Codex 独立验收；通过前不得发布真实批次。

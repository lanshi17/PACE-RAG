# PACE-COORD-INTEGRATION-01 交付说明

状态：**公共编排/全局门禁/跨块异常传播与本地 small/full 证据已完成，等待 Codex 独立验收。** 不宣称真实模型效果或父任务通过。零生产模型/嵌入/探针/付费批次，US$20 未授权，无 commit/push。

## 1. 公共门禁与 run_gated 接线

- `coord01_local.run_blocks` 作为公共协调入口：先构建全部块 spec/acceptance，逐块 `verify_run_gate`（代码/材料/metadata/cache/policy/报告/loopback）**全部通过后**才创建协调目录/账本。
- `CoordRun` 固定 registry；`register_block` 全部块后设置 `public_validated`；`run_gated` 直接调用若 `coordination` 未标记公共验证，在创建目录前拒绝；带标记时仍走 `coordination.preflight`。
- 顺序：global reserve→local BudgetLedger reserve→loopback HTTP→local settle→global settle；本地/全局任一失败保留 pending/unknown 并停机。

## 2. 来源透传

- settle 使用 `request_meta` 的真实 remote request_id/request_model/response_model/endpoint/http_status/error_kind；本地 request key 由 ledger 单独保存。
- 正常 full 309 settle：request_id/response_model/endpoint 空值均为 0；usage/sent/exact/upper/error 证据持久化。
- 309 实际 body 与 global reserve 摘要逐条匹配（`full/messages-check` 类校验）；本地/全局账本 seq/batch/handle 可回放。

## 3. 异常传播

- 14 个独立小账本（含两块 429）：生成 429、答案/安全非法、答案/安全 usage 缺失、未知 usage、超预留、全局/块 cap、真实 fsync 预留/结算失败、local reserve 失败、评分失败、两块 429。
- 任一首异常立即 global halt；当前块保留已发生请求/占用并异常封存；未来块 `not_started`、无本地 ledger、零 HTTP；`two_block_429` B2 未启动。
- 合法负面安全仍 completed/final0。

## 4. 正式结果

- 小闭环：15 HTTP / 15 双预留 / 15 双结算 / 6 completed；两块+全局封存。
- 完整：50 题五块 **309 HTTP / 309 双预留 / 309 双结算 / 150 completed**，块 60/60/60/60/69，五块+全局封存；600/600 canonical 匹配；统一 Holm paired-analysis 50 对、0 排除，标 stub。
- CLI exit 0 仅在小 15/6、full 309/150、600、paired 50、two-block halt 全部检查为真时；仅 closed 不判成功。

## 5. 守卫与冻结

- 原库树写 open/mkdir/remove/rename 拒绝、仅 loopback、禁止未保护子进程；原库 `mode=ro`/`query_only`。
- `driver.strace` / `tests.strace`：原库全 `O_RDONLY`、无非 loopback INET；22 项账本测试 exit 0。
- 冻结输入（父账本 4060 + 本任务 258）、运行源码、原库/26 文本/stat/旁文件核对一致；旧所有失败/封存/评审产物保留。

## 6. 产物

`benchmark/results/pace_research/runtime/pace-coord-integration01-20261102-v1c/`：prerequisite、report、registry、small/、full/、failure-*/、logs/、manifest。

## 7. 边界

公共编排/来源/门禁/跨块异常本轮完成；真实 50 题开发评估、中国原文、专家、16-token、B/c/S 冻结仍未完成。production_ready=false。

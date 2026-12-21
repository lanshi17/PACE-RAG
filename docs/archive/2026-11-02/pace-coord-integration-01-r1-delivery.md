# PACE-COORD-INTEGRATION-01-R1 交付说明

状态：**公共不可伪造入口、逐笔来源与 309 绑定报告已完成，等待 Codex 独立验收。** 不宣称真实模型效果或父任务通过；零生产/付费/嵌入/探针，无 commit/push。

## 1. 不可伪造公共入口

- 新增 `coord_coordinator.py`：`validate_and_build()` 先校验完整 manifest、全部块 spec/acceptance、code/material/metadata/cache/policy/report、请求计划、cap/批次/loopback/本地授权，再注册全部块并构造 `ValidatedContext`。
- `ValidatedContext` 只能由模块私有 token 构造；`run_gated` 仅接受该类实例，手工 `public_validated=True`、裸 `CoordRun`、`Fake` 对象、未注册块均在创建目录/ledger/HTTP 前拒绝。
- driver 不再设置布尔标记；坏后块（重复请求键）在 `validate_and_build` 阶段拒绝，协调目录不存在。

## 2. 逐笔来源

- 正常 full 309 settle：`request_model` 309/309 = `gpt-5`（请求发送模型）；`request_id`/`response_model`/`endpoint` 空值均为 0。
- 每笔保存 remote request_id、local `request_key`、request/response model、endpoint、HTTP、usage、sent 三态、error、exact/upper。
- `full/messages-check.json` **309 行逐笔**：block、local batch、request key、kind、global index/handle、global/local messages hash、local reserve seq/entry、body/system/user/reserve join、remote id/request model/response model/endpoint；150 条 generate 额外绑定 canonical package 的 messages/system/user/evidence hash；逐字段核对，非多重集合。

## 3. 公共门禁测试

`tests/test_pace_coord_integration.py`（3 项，guard+strace）：

- 裸 `Fake(public_validated=True)` 调 `run_gated` 在目录前拒绝；
- 真实 `CoordRun` 手工 bool 后仍拒绝，目录不存在；
- 坏后块（重复键）`validate_and_build` 拒绝且协调目录不存在。

账本 22 项 + 集成 3 项 = **25 passed / exit 0**。

## 4. 正式结果

- 小闭环：15 HTTP / 15 双预留 / 15 双结算 / 6 completed。
- 完整：50 题五块 **309 HTTP / 309 双预留 / 309 双结算 / 150 completed**，60/60/60/60/69；五块+全局封存；600/600 canonical；paired 50 对/0 排除；`messages_check.ok=true`、`canonical_rows=150`、0 mismatch。
- 14 个故障小账本（含两块 429）：首异常 halt、当前块异常封存、未来块 `not_started`、无本地 ledger/HTTP。
- exit 0 仅当 15/6、309/150、600、paired、two-block halt、messages 309 全部为真。

## 5. 守卫/冻结

- 原库树写拒绝、仅 loopback、原库 `mode=ro/query_only`；`driver.strace` 原库 256 次打开全 `O_RDONLY`，342 connect 无非 loopback。
- 4819 冻结输入（父账本 4060 + integration 258 + R1 501，授权 3 文件除外）、运行源码、原库/26 文本/stat/旁文件一致；v1/v1b/v1c 及旧证据保留。

## 6. 产物

`benchmark/results/pace_research/runtime/pace-coord-integration01-r1-20261102-v1/`：prerequisite、report、small/、full/（coordination、messages-check、paired-analysis）、failure-*/、logs/、manifest。

## 7. 边界

公共入口/来源/门禁/跨块异常本轮完成；真实 50 题开发评估、中国原文、专家、16-token、B/c/S 冻结仍未完成，`production_ready=false`。

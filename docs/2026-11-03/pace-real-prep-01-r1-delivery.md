# PACE-REAL-PREP-01-R1 交付说明

状态：**B/C 真实入口、reviewer index、完整 preview、公开 CLI 与 loopback 授权 fixture 已完成，等待 Codex 独立验收；父 A 故障矩阵保留下一任务。** 未重跑 309，未发生产请求，未创建生产 release/claim/ledger。

## 1. 冻结测试恢复与边界

- `tests/test_pace_coord_integration.py` 已恢复 R3 独立归档原文件，SHA256 `26d3e85e…`；新增测试独立 `tests/test_pace_real_prep.py`。
- 当前回归：22 账本 + 6 冻结集成 + 5 新测试 = **33 passed / exit 0**。
- 生产 registry（固定 `runtime/production-releases`）**仍不存在/空**；真实候选只 preview。

## 2. reviewer index 信任根

- `production_release.load_release` 只读固定 `RELEASE_ROOT/index.json`，以 **run_id -> release 实际文件 SHA256** 为信任根；release 自报 `registry_digest`/selfhash 不再被信任。
- 实际 index 缺失即拒绝；未登记/内容 hash 不符/错 run_id/错 route/预算 `20.9`/假 report/任一 spec 漂移均在 claim/目录/凭据/网络前拒绝。
- 候选 manifest/spec 的 `production_authorized=false` 保持字节不变；批准通过外部 context 表达，不需要改候选或先改布尔。

## 3. 完整候选与 preview

- `candidate-r3/`：新 run_id、5 个唯一 batch、50 题、五块 60/60/60/60/69、309 请求、US$20 候选；固定协议 `4f54c76a…`；完整 spec（k16/B8192/c2/λ0.7/repeat1/gpt-5 双 Judge/4096/endpoints/safety/价格/+16/停止封存）与 5 acceptances、当前 prerequisite/report。
- `preview` 只读校验协议、题号/块/顺序、全部 spec 字段、实际 metadata 文件 hash、cache 实际文件+policy、当前代码/材料、acceptance 内容、report hash/exit；不创建目录/claim/ledger，不解析凭据、不返回 context。
- 坏 B5（k=1/B=1/output=1/未知题）preview=false，CLI exit1；baseline preview=true。

## 4. 公开 CLI 与真实 fixture

- `real_cli.py` 修复 blocks 字符串 schema；`preview` exit 非零反映 ok；`run` 无 `--approved`/任意 release 路径参数，只读固定 index，先验证再 context。
- 直接 `run_gated` 非 loopback 无 context 在 `_resolve_api_key` 前拒绝，凭据 spy 0 调用、目录不存在。
- `approved-fixture15-r3/`：同一 CLI `main(argv)` 在隔离 fake release/index、假环境凭据、`local_fixture=false` 的 loopback fixture 下 **15 HTTP / 6 completed**，15 双预留/双结算、全局封存；实际 HTTP body、spec/acceptance、release/index、双账本、units、closed 已归档。

## 5. 产物与引用

`benchmark/results/pace_research/runtime/pace-real-prep01-20261103-v1/`：candidate-r3、negative-gates-r1、local15-r3、approved-fixture15-r3、tests、logs、source-diff、current-code、manifest。

local15 为当前代码 15/6；未重跑 full309，历史完整证据仅引用 `pace-coord-final01-20261103-v1` manifest `b1854054…`，未改绑。

## 6. 未完成/外部依赖

中国原文/专家真实审核、16-token 实测、B/c/S 冻结、生产凭据/固定批次与额度审批、M8 实际账单语义仍未完成；官方价折算不是服务账单，US$20 不是授权。父 A（全故障矩阵）下一任务处理。零生产/嵌入/探针/付费，无 commit/push。

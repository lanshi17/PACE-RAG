# PACE-REAL-PREP-01-R2 交付说明

状态：**共享 validate_bundle、12 个 preview 变体、真实 loopback 门禁、精确 release 与 CLI fixture 15/6 已完成，等待 Codex 独立验收。** 父 A 故障矩阵未在本任务运行；未重跑 309；零生产/嵌入/探针/付费，无 commit/push。

## 1. 共享只读验证

- 新增 `bundle_validate.validate_bundle`：完整校验 manifest/spec/acceptance、当前 CODE_FILES/代码/材料、metadata 实际文件与 DB source hash、cache 实际路径/hash/policy、protocol 文件、report 实际内容/hash/exit、spec 行为/题块映射/预算/顺序、acceptance code_files/报告、固定 50 协议 k16/B8192/c2/λ.7/repeat1/模型/端点/4096/+16/safety/预算。
- `validate_and_build` 与 `preview` 均调用同一函数；preview 不再另写字段清单，零创建/claim/ledger/凭据/DNS/HTTP。
- 12 个独立变体（后块题号/cap/order/route、acceptance code_files/report hash、B5 protocol/cap/safety/overhead/policy/source hash）全部 `ok=false` 并给出具体错误。

## 2. 真实入口与 release

- `run_gated` 无 context 时，凡 `local_fixture != True`（含 loopback）或非 loopback 均在 `_resolve_api_key`/目录/网络前拒绝；旧 local_fixture=True 正常。
- release 固定 `index.json` -> release 实际文件 SHA256 信任根；删除 `loopback-fixture` 通配，route 精确匹配 manifest/spec 实际 api_base；预算 Decimal 严格等于 manifest；报告校验实际文件内容 hash，无字段缺失回退。
- context 每次 preflight/reserve 重新检查 index/release 内容，撤销/替换即拒绝；测试仅 monkeypatch 隔离，生产 registry 仍空。

## 3. 候选与 CLI

- `candidate-r1/` 当前代码稳定后重新生成：proposed 五块 60/60/60/60/69、309、20 美元候选，spec/manifest `production_authorized=false` 字节保持；预览完整 `ok=true`。
- `real_cli.main` 修复 blocks 字符串 schema；`preview` 失败退出非零；`run` 无 `--approved`/任意路径参数。
- 同一 CLI 在隔离 fake index、假环境凭据、`local_fixture=false` loopback fixture：**15 HTTP / 6 completed**、15 双预留/双结算、正常封存；HTTP body、spec/acceptance、release/index、双账本、units、closed、strace 已归档。

## 4. 回归/证据

- 34 项（原22 + 原6 + 新6）**34 passed / exit 0**；冻结 integration 文件仍 `26d3e85e…`。
- 当前 local15 15/6；负例/变体均拒绝；guard/strace 原库只读、无非 loopback。
- 未重跑 full309，历史仅引用 `pace-coord-final01-20261103-v1` manifest `b1854054…`。

## 5. 产物

`benchmark/results/pace_research/runtime/pace-real-prep01-r2-20261103-v1/`：candidate-r1、preview-variants、negative-gates、local15、approved-fixture15、logs、source-diff、current-code、manifest。

## 6. 未完成

父 A 故障矩阵保留后续；真实 50 题付费评估、中国原文/专家、16-token、B/c/S、生产固定批次/额度、M8 实际账单仍未完成。US$20 不是授权。

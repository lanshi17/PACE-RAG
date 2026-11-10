# PACE-COORD-INTEGRATION-01-R2 交付说明

状态：**公共入口反例、直接 run_gated 首异常停机、官方 exact/upper 透传已修复；本地 small/full 通过，等待 Codex 独立验收。** 不自评父任务完成；零生产模型/嵌入/探针/付费，无 commit/push。

## 1. 公共入口完整规格

- `validate_and_build` 在创建协调目录/registry claim/ledger 前：`validate_manifest` + 逐块 `_validate_run_spec`/`verify_run_gate`，交叉核对 `block_questions`、逐笔 `request_order`、arms/repeats/safety、模型/价格、metadata 文件实际 hash、protocol 实际 hash、pool policy、顶层 `local_fixture/production_authorized`；spec/manifest/acceptance 全部深拷贝。
- 实测：合法 B1 + repeat0 B2、B2 题号漂移、metadata schema 置零、protocol 置零、顶层 production 置真均拒绝，**零协调目录/claim/ledger/HTTP**。
- 公共 `ValidatedContext` 由模块私有 token 构造；`run_gated` 还校验 context open、块顺序、out_dir=`coordination/blocks/block`、`request_index_base==next_index`。

## 2. 直接 run_gated 首异常停机

- 评分异常、partial/persist 异常、report 写入异常、local reserve/settle/seal/readonly 异常在失败记录/报告写入前调用 `coordination.halt`；report 失败同时 `hard_stop=true`、不再正常封存。
- 实测：scoring 2 HTTP 后 global=halted；partial 1 HTTP 后 halted；report 6 HTTP 后 `hard_stop=true`、halted；下一 reserve 全部 `CoordError`。

## 3. 官方 exact/upper 透传

- `_settle_into` 的 `detail` 改为完整官方 cost detail + extras，保留 `upper_bound`；`_coord_settle` 使用真实 detail，不再缺字段默认 exact。
- 缓存明细缺失混合实测：local 3 exact + 3 upper，global 3 exact + 3 upper，金额一致；unknown 仍保留占用、total=null。

## 4. 正式结果

- 两小块 15 HTTP/6 completed 先通过；随后 full：50 题五块 **309 HTTP/309 双预留/309 双结算/150 completed**，60/60/60/60/69，600/600 canonical，paired 50/0；309 settle `request_model` 空值 0；`messages-check.ok=true`，309 行逐笔、150 generate canonical 绑定、0 mismatch。
- 14 个故障场景（含 two_block_429）：首异常 halt、异常封存、未来块 not_started；后续块不创建本地账本。
- exit 0 仅当 small 15/6、full 309/150、600、paired、two-block halt、messages 309 全真。

## 5. 守卫/冻结

- 27 项测试（账本 22 冻结 + 集成 5）退出 0；`tests.strace`/`driver.strace` 原库只读、仅 loopback；4937+ 冻结输入核对、授权 4 文件除外。
- v1（输出目录已存在拒绝）保留；v1b 为正式证据；旧失败/评审不动。

## 6. 产物

`benchmark/results/pace_research/runtime/pace-coord-integration01-r2-20261103-v1b/`：prerequisite、report、probes、small/、full/、failure-*/、logs/、manifest。

## 7. 未闭合/边界

真实 50 题开发评估、中国原文、专家、16-token、B/c/S 冻结未完成；`production_ready=false`。

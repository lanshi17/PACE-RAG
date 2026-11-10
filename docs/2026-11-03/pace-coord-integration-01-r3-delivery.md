# PACE-COORD-INTEGRATION-01-R3 交付说明

状态：**focused 反例、三位置 local settle IO、远端 None、mixed 3+3 与两块 15/6 通过；等待 Codex focused 验收。** 本轮按任务**未运行 full309**；旧 R2 full 仅作历史引用，未改其 manifest。零生产/付费/嵌入/探针，无 commit/push。

## 1. 顶层绑定（补充 R2）

`validate_and_build` 现在额外校验：

- `pool_cache` 实际参数路径 resolve、文件 sha256、policy 与 manifest 完全一致；manifest 指向新写假 `{}` 文件并自洽 hash 也被拒绝。
- `metadata.dir` 实际存在且与各块 spec/manifest 一致。
- 题号必须属于固定 50 题协议、默认数据集、当前检索快照；跨块不得重复。`PU-L1-999` 在 spec+manifest+order+acceptance 一致时仍在 claim/目录/HTTP 前拒绝。

## 2. 远端未知标识（仅解冻一处）

- 仅移除 `coord_ledger.settle` 的 `request_id or rec.request_id` 回退；`request_key` 保留本地键，其余账本逻辑与 22 项冻结测试不变。
- 真实 loopback 断连：1 HTTP、`hard_stop=true`、global halted、remote `request_id=null`、`request_key=PU-L1-001|P|0|generate`、sent unknown、unknown 占用保留、下一 reserve 拒绝；异常封存后 inspect `closed` 可读。
- 纯账本另测显式 `remote-abc` 保留、None 保持 null。

## 3. focused 结果

- pool-zero、metadata-missing、pool-param-mismatch、unknown-question：均 `coord=false`、HTTP 0。
- 三位置 local settle IO（每场景独立 response 调用 nth=1/2/3，真实 OSError）：HTTP **1/2/3**、hook calls **1/2/3**、hard true、global halted、pending 保留、下一 reserve 拒绝、B2 无目录/ledger。
- mixed：6 HTTP、3 completed、local 3 exact+3 upper、global 3 exact+3 upper。
- 真实端口 scoring/partial/report 测试：spy 命中，HTTP **2/1/6**，hard true、halted、下一 reserve 拒绝、B2 无目录。

## 4. 测试与正式小闭环

- 28 项（账本 22 + 集成 6）**连续两次 28 passed/exit 0**；registry 均 monkeypatch 隔离。
- 两块 15 HTTP/6 completed，块 6+9，全局封存；仅小 15，未运行 full309。
- `focused/` 保留首次无效 IO 注入（9/18/27 HTTP、hard=false）作为失败证据；`focused-r1/` 为修正后证据，未覆盖旧文件。

## 5. 守卫/冻结

- 原库只读、仅 loopback；small/tests strace 归档，无外部连接。
- R3 冻结输入 477 + 既有父冻结共 5742 项核对；授权 5 文件与账本单点例外分别登记，其余 0 漂移。
- `coord_ledger.py` before `3cc70495…`，after 新哈希登记。

## 6. 产物

`benchmark/results/pace_research/runtime/pace-coord-integration01-r3-20261103-v1/`：focused/（失败）、focused-r1/（通过）、small/、diff.patch、manifest。

## 7. 未闭合/边界

完整 309 仅引用 R2 历史证据，未重跑、未重绑；真实 50 题、专家、中国原文、16-token、B/c/S 冻结未完成，`production_ready=false`。

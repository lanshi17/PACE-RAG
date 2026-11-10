# PACE-REAL-PREP-FAULTS-01 交付说明

状态：**父 A 限定故障矩阵已完成，等待 Codex 独立验收。** 未重跑 309；零生产/嵌入/探针/付费，无 commit/push。

## 1. 真实全局 settle 故障

- 在首笔 HTTP 完成、local BudgetLedger.response 已写入后，命中 `global-ledger.jsonl` 的 `_append` journal fsync（event=`settle`），单次实际 `os.fsync` 抛 `OSError`。
- 记录：`fd_path=.../global-ledger.jsonl`、`phase=global_settle_append`、`event=settle`、`settle_hits=1`、`fsync_calls=10`、`failed=true`。
- 结果：HTTP=1、pending `0.0510025` 保留、known/unknown 0、`total_if_final=null`、next reserve 拒绝；随后允许真实 fsync 完成异常封存，未持续注入。
- 旧 fsync 第 3 次场景更名 `global_reserve_checkpoint_fail`，不再冒充 settle。

## 2. 固定 19 场景矩阵

`fault-matrix/`：18 故障 + `two_block_429`，每个两个合法不同题号块（安全场景 B1=PU-L4-001）；B2 无目录/ledger/HTTP。

- HTTP 断言：1/1/2/3/3/2/1/1/0/0/0/0/1/0/1/2/1/6/1。
- 每场景断言：状态 closed + halt、pending/known/unknown 非负且关键场景保留、next reserve 拒绝、B1 capture/scenario/partial/closed、B2 缺失。
- 原始 spec/acceptance、global/local 账本、HTTP body、units/partial/failure/closed 全部归档。
- `verification.json` `ok=true`；固定期望集合缺失/多余/目标 false 均非零。

## 3. 报告变体

`report-variants/results.json`：每个场景分别做删除一行、改成 normal 成功、目标 hook false、金额负值；report_fail 另做删除 report-failure。全部变体 `checks_exit != 0`。

## 4. 回归/守卫

- 原 22 + 原 6 + 新 6 测试 **34 passed / exit 0**；账本、BudgetLedger、计量/选择/消息/Judge/评分、原库 26 文本未改。
- `logs/driver.strace` / `tests.strace`：原库只读、无非 loopback。
- 未重跑 309；旧 309 仅按旧版本 manifest hash 引用。

## 5. 产物

`benchmark/results/pace_research/runtime/pace-real-prep-faults01-20261103-v1f/`：fault-matrix、report-variants、logs、source-diff、current-code、manifest。

## 6. 边界

真实生产批次、源文/专家、16-token、B/c/S、M8 未完成；US$20 不是授权。父 A 故障范围本轮关闭，整体仍待独立验收。

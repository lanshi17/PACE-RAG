# PACE-COORD-LEDGER-02-R2 交付说明

状态：**仅补 `coord-closed.json.snapshot` 完整性校验，等待 Codex 独立验收。** 未运行 HTTP/309/公共编排/旧回归；零生产请求/付费/探针/嵌入，无 commit/push。

## 修复

- `inspect()` 在状态机完整重放后构造完整 expected snapshot（run_id/status/halt_reason/pending/known/unknown、known_exact/known_upper、n_exact/n_upper/n_unknown、occupied、requests、next_index、total_if_final、sealed_blocks），与 `coord-closed.json.snapshot` **逐字段严格相等比较**。
- 任一字段篡改、缺字段、类型漂移、未知额外字段、旧快照替换均 `LedgerCorrupt`；closed manifest/checkpoint seq/hash、abnormal 与 halt 状态仍并行校验。
- 正常封存校验 total/labels；异常封存同样校验 pending/known/unknown 与 abnormal 标记；成功/失败均不修改文件。
- 新增独立篡改测试：snapshot.known、pending、sealed_blocks、status、total_if_final、n_exact，以及正常/异常回放；原快照恢复后可继续只读审计。

## 验证

- 纯账本测试 **22 passed / exit 0**。
- `probes.json`：正常 closed 基线成功后，known/pending/sealed_blocks/status/total/n_exact 六类篡改全部拒绝；恢复原摘要后重新通过；异常封存 known 篡改拒绝。
- `logs/tests.strace`：零原库写打开、零 connect；4060+59 冻结输入、运行源码、原库/26 文本/stat/旁文件核对一致。

## 产物

`benchmark/results/pace_research/runtime/pace-coord-ledger02-r2-20261102-v1/`：probes.json、logs/pytest.txt、logs/tests.strace、manifest.json。

## 边界

仅封存摘要完整性；公共编排、来源透传、全局门禁、15/309 闭环父义务保留，未完成、未授权。

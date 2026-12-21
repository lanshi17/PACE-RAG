# PACE-COORD-LEDGER-02-R1 独立验收：一项未关闭

独立复核目录：`benchmark/results/pace_research/runtime/pace-coord-ledger02-r1-review-20261102-v1/`（将保存最终反例、源码、pytest/strace）。20项自测和主要反例通过：外部manifest修改不影响内部、重复bind/MAYBE/不明标签拒绝、checkpoint/closed写失败保守停机、halt后重哈希追加事件拒绝、正常/异常inspect可回放。

唯一未关闭：独立篡改 `coord-closed.json.snapshot.known` 后，`inspect()` 仍返回成功。inspect校验了closed manifest、abnormal和checkpoint tip，但没有把closed snapshot逐字段与重放状态比较。封存摘要是审计证据，必须校验，不能允许摘要漂移。

因此LEDGER-02-R1退回一项；父COORD/R1/LEDGER-02继续冻结，不得改写为通过。下一小修只允许补closed snapshot一致性校验和测试，不运行HTTP/309、不改公共编排。

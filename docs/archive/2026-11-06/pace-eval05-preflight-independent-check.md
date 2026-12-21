# EVAL-05 preflight 独立检查（2026-11-06）

当前检查被冻结输入漂移阻塞。针对性测试结果为 **18 passed、2 failed**：`test_freeze_readonly` 与 `test_run_normal_writes_package` 均在写入前因冻结校验失败退出。

`pace-eval05-preflight-r3-inputs.json` 声明的 2034 个冻结输入中，有 4 个当前源码哈希不一致：

- `benchmark/pace_research/pace_eval.py`
- `benchmark/pace_research/run_gate.py`
- `prenatal_rag/evidence/metadata.py`
- `prenatal_rag/evidence_store/store.py`

本轮没有修改冻结输入、没有重写历史材料、没有生成 preflight 包，也没有发送模型、嵌入或生产请求。机器记录见 [independent-check.json](../../benchmark/results/pace_research/diagnostics/pace-eval05-preflight-r3-independent-check-20261106-v1/independent-check.json)。后续需由新授权任务决定恢复这 4 个源码版本，或发布新的不可变输入快照后再验收。

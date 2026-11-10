# PACE-MANUAL-BINARY-01-R1 独立验收：主缺口已修复，原材料保护仍需R2

R1执行者回归13 passed，JSONL无末尾换行恢复已正确补分隔，整个benchmark/results已拒绝。332+R1冻结输入未漂移，主交互未退化。

独立保护测试发现 `PROTECTED` 仍只列 `benchmark/data/evidence_store`，没有覆盖整个 `benchmark/data`。对 `benchmark/data/nonexistent-manual-result.jsonl` 的输出路径检查未拒绝；尚未写入该路径。任务要求保护benchmark/data原材料，需最小R2将根改为 `REPO/benchmark/data` 并补真实路径策略反例，旧交付不覆盖。

# PACE-MANUAL-BINARY-01-R2 交付说明

状态：**输出保护扩展到整个 `benchmark/data`，等待 Codex 独立验收。** 主流程、无换行恢复、y/n/s/q、fsync 与恢复语义保持不变。

## 1. 修订

- `PROTECTED` 中原 `benchmark/data/evidence_store` 改为整个 `REPO/benchmark/data`；任意不存在的新路径也先拒绝。
- 保留 `benchmark/results`、`benchmark/qa`、`docs`、R4 包保护及目录/`..`/symlink 拒绝。
- 新增路径策略反例：`benchmark/data/__manual_forbidden__.jsonl` 不存在路径拒绝；既有 `evidence.sqlite3` 只读检查不变；`benchmark/data` 根目录拒绝。未写任何冻结文件。

## 2. 保留

- 每个明确判断立即 append+flush+fsync；无末尾换行安全补分隔；坏尾/重复/类型错误拒绝且字节不变。
- 120 槽完整展示、y/n/非法/s/q、EOF/Ctrl-C、过滤/恢复/全局 answered、`expert_signoff=false` 不变。
- accepted=0、无正式 sidecar/评分/生产链、无真实判断。

## 3. 测试/守卫/冻结

- 新测试 **14 passed / exit 0**；仅 pytest tmp_path/test-only，交付 0 条人工判断。
- 实际 `install_guards` 先安装后测试；`guard-run.json` PID、SQLite ro、0 blocked network；`tests.strace` network/openat。
- `freeze-audit.json` 377 项 0 缺失/0 漂移；R4/历史/其他代码未改。

## 4. 产物

`benchmark/results/pace_research/diagnostics/pace-manual-binary01r2-20261105-v1/`：tests、junit、guard、strace、freeze-audit、manifest。

## 5. 边界

本地判断不是正式专家审核；零 PACE 网络/模型/嵌入请求，无批次/claim；无 commit/push。

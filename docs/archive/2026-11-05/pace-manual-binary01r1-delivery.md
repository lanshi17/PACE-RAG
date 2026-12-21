# PACE-MANUAL-BINARY-01-R1 交付说明

状态：**F1 无末尾换行恢复、F2 历史 results 树保护已修复，等待 Codex 独立验收。** 主交互仍是简单本地是/否，不要求专家身份/签名。

## 1. F1 恢复分隔

- 合法 JSONL 最后一条无 `\n` 时，恢复仍可解析；追加前安全补分隔，再写入新记录。
- 最后有换行/无换行/空文件/坏尾行均有测试；坏尾行在追加前拒绝且字节不变。
- 第三次恢复不重复、不丢失；fsync 失败硬停返回非零。

## 2. F2 输出保护

- `_safe_output` 保护整个 `benchmark/results` 历史树、R4 包、`benchmark/data/evidence_store`、`benchmark/qa`、`docs`；仍然拒绝目录、`..` 和任一 symlink。
- 已用只读方式测试历史空 `tests.strace` 路径被拒绝，未写历史文件；推荐输出 `tmp/`。

## 3. 保留与测试

- 120 槽真实 R4 加载、完整答案/证据显示、y/n/非法/s/q、EOF/Ctrl-C、过滤、自动恢复、全局 answered、`expert_signoff=false` 未退化。
- 新测试 13 passed / exit 0；测试仅 pytest tmp_path/test-only，交付无真实人工判断。
- 实际 guard 先安装后测试；`guard-run.json` PID、SQLite ro、0 blocked network；`tests.strace` network/openat。
- 冻结 358 项 0 缺失/0 漂移；R4/旧数据/其他代码未改。

## 4. 产物

`benchmark/results/pace_research/diagnostics/pace-manual-binary01r1-20261105-v1/`：tests、junit、guard、strace、freeze-audit、manifest。

## 5. 边界

本地判断不是正式专家审核；零 PACE 网络/模型/嵌入请求，无 accepted sidecar、生产批次/claim；无 commit/push。

# PACE 本地人工是/否判断题（R2）

```bash
.venv/bin/python -m benchmark.pace_research.manual_judgment --output tmp/my-manual-judgments.jsonl
```

- `y/是/1` 是；`n/否/0` 否；`s` 跳过；`q` 保存退出；非法输入重问；EOF/Ctrl-C 保存退出。
- `--question-id`、`--arm` 可筛选；同一 `--output` 自动恢复，已答槽不重复。
- 每次明确判断立即落盘；输出是本地 JSONL，`expert_signoff=false`，不是正式专家签核。
- 建议只写 `tmp/`。程序会拒绝目录、symlink、`..`，并拒绝整个 `benchmark/data`、`benchmark/results`、`benchmark/qa`、`docs` 及 R4 包等冻结路径。

# PACE 本地人工判断题使用说明（R1）

```bash
.venv/bin/python -m benchmark.pace_research.manual_judgment --output tmp/my-manual-judgments.jsonl
```

只读固定 R4 包；不需要专家身份、公钥、签名或联网。每题显示题干、must_have 命题、当前臂完整答案和全部原文证据，只问一个合取判断题。

按键：

- `y/是/1`：是；`n/否/0`：否（不表示命题在医学上错误）；`s`：跳过留 pending；`q`：保存退出。
- 空/其它输入重问；EOF/Ctrl-C 保存退出。

筛选：

```bash
# 只做一题
... --question-id PU-L1-001
# 只做一臂
... --arm P
```

同一 `--output` 自动恢复；已合法保存的同槽跳过。输出是独立本地 JSONL，`judgment` 为严格 bool、`expert_signoff=false`，不是正式专家 sidecar，也不进入评分/生产链。建议始终输出到 `tmp/`；程序会拒绝目录、symlink、`..` 及 `benchmark/results`、证据库、`benchmark/qa`、`docs` 等冻结路径。

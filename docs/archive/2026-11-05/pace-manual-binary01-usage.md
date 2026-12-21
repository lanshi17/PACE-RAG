# PACE 本地人工判断题使用说明

## 一条命令开始

```bash
.venv/bin/python -m benchmark.pace_research.manual_judgment --output tmp/my-manual-judgments.jsonl
```

只读本地固定的 R4 审核包；不需要专家身份、公钥、签名或联网。

## 按键

- `y` / `是` / `1`：是（该答案表达了命题，且得到所列原文支持）
- `n` / `否` / `0`：否（不是“命题在医学上错误”，只表示未同时满足上述合取问题）
- `s`：跳过，留待以后；不写入是/否
- `q`：立即保存并退出
- 空输入或其它输入：重问；不会推断
- `EOF` / `Ctrl-C`：保存后正常退出

## 筛选与恢复

```bash
# 只做一题
.venv/bin/python -m benchmark.pace_research.manual_judgment \
  --output tmp/my-manual-judgments.jsonl --question-id PU-L1-001

# 只做某一臂
.venv/bin/python -m benchmark.pace_research.manual_judgment \
  --output tmp/my-manual-judgments.jsonl --arm P

# 两者可组合；再次运行同一 --output 自动跳过已合法保存的槽
```

每次明确按 y/n 后立即落盘；已完成槽不会重复询问。跳过或未做的槽仍保留，最终统计为“人工判断已回答/剩余”。

## 输出

独立 JSONL：本地人工判断，`kind=manual_binary_judgment`、`judgment=true/false`、`expert_signoff=false`。它**不是**正式专家 sidecar/accepted 记录，不接评分或生产链。输出目录示例为 `tmp/`；不要写入 R4 包、证据库或其它冻结路径。

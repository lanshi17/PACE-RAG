# PACE 本地 Web 人工判断题（R1 临时局域网）

## 启动（仅用户明确授权的临时局域网）

```bash
.venv/bin/python -m benchmark.pace_research.manual_judgment_web \
  --output tmp/my-manual-judgments.jsonl --host 0.0.0.0 --port 8766
```

启动后访问 `http://<本机局域网IP>:8766/`；按 `Ctrl-C` 停止。

- 默认仍是 `--host 127.0.0.1`，仅本机可访问。
- 只有显式 `--host 0.0.0.0`（或 `::`）才进入临时局域网模式；其它非 loopback host 拒绝。
- 页面显示“局域网临时模式，勿输入敏感信息”，仅适合可信局域网，**不是生产部署**。
- 不开放 CORS/外链；只在本机提供页面和 API，不发送外部请求。

## 操作

- 页面逐题显示题干、命题、当前臂完整答案和全部原文证据。
- `y/是/1` 是；`n/否/0` 否；`s` 跳过；`q` 保存退出；非法输入不提交。
- 每次明确判断立即落盘；同一 `--output` 自动恢复，已保存槽跳过。
- 输出为独立本地 JSONL，`expert_signoff=false`，不是正式专家签核；建议只写 `tmp/`，程序拒绝冻结路径、目录、`..` 和 symlink。

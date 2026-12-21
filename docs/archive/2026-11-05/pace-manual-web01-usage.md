# PACE 本地 Web 人工判断题使用说明

## 启动

```bash
.venv/bin/python -m benchmark.pace_research.manual_judgment_web \
  --output tmp/my-manual-judgments.jsonl --host 127.0.0.1 --port 8765
```

打开 `http://127.0.0.1:8765/`。只监听本机 loopback，不联网、不依赖 npm 或外链。

## 操作

- 页面显示题目、must_have 命题、当前臂完整答案、全部原文证据（source/anchor/page/span/quote）。
- 按键或按钮：`y/是/1` 是；`n/否/0` 否；`s` 跳过；`q` 保存退出。
- 每次明确是/否后立即落盘，然后刷新下一槽；已保存槽自动跳过。
- 页面顶部可筛选题目和臂；切换筛选不删除已有结果。
- 关闭浏览器/网络中断不会丢已 fsync 的判断；保存失败会显示错误并停止后续保存。
- `否` 只表示未同时满足“表达该命题且得到所列原文支持”，不是声称命题在医学上错误。

## 输出

独立 JSONL，字段与 CLI 完全一致，`judgment` 严格 bool、`expert_signoff=false`。它不是正式专家 sidecar，不进入评分/生产链。建议只写 `tmp/`；程序拒绝目录、`..`、symlink，以及 `benchmark/data`、`benchmark/results`、`benchmark/qa`、`docs` 等冻结路径。

`--output` 是本地启动参数，不是 HTTP 参数；网页无权选择任意文件路径。

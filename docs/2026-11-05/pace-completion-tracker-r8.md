# PACE_RAG 状态（2026-11-05，R8）

本地人工判断已有CLI和Web两种交互，Web工程独立验收通过。

- Web：loopback本地页面显示120槽题目/答案/原文，支持是/否/跳过/保存退出、筛选、API校验、JSONL恢复；不进入专家签核或生产链。
- CLI：R2工程验收通过，18 tests。
- Web执行者测试：6 passed；Codex HTTP黑盒和headless Chrome DOM复现通过。Playwright不可用，已如实记录。
- 真实专家审核：0/120，accepted=0，complete=false。
- 中国筛查原文、真实50题评估、16-token、M8、B/c/S、PACE优越性和生产授权仍未完成。
- 无PACE模型/嵌入/生产网络请求，无新批次，无commit/push。

运行：`.venv/bin/python -m benchmark.pace_research.manual_judgment_web --output tmp/my-manual-judgments.jsonl --host 127.0.0.1 --port 8765`。

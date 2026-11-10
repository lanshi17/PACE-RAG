# PACE-MANUAL-WEB-01 交付说明

状态：**本地 loopback Web UI/API 已实现，等待 Codex 用 Playwright 独立复验。** 不生成正式专家签核/评分/生产链。

## 1. Web/API

- 标准库 `ThreadingHTTPServer`；仅 `127.0.0.1/localhost/::1`。
- `GET /` 中文单页；`GET /api/state?question_id=&arm=`；`POST /api/judgment`、`/api/skip`、`/api/quit`。
- 页面逐题显示完整题干/命题/答案/全部证据；按钮与 y/n/s/q；进度 answered/120、remaining、session skipped；筛选不删除结果。
- 保存复用 CLI 的 schema/hash/恢复/冻结保护逻辑；严格 bool，拒绝 NaN/list/bool-as-index/未知字段/重复/未知 slot；保存失败 500 并停止后续保存。
- 错误统一结构化 JSON；无 traceback 作为正常协议；无 CORS、无外链、不执行 shell/模型/外网。

## 2. 测试/守卫/冻结

- 新测试 **6 passed / exit 0**：真实 120 槽、完整文本、yes/no/skip/quit、恢复、筛选、错误 JSON/NaN/类型/未知字段、重复与并发同槽、保存失败、坏 output/host/symlink/冻结路径。
- 实际 `install_guards` 先安装后测试；`guard-run.json` PID、SQLite ro、0 blocked network；`tests.strace` network/openat，仅 loopback 监听。
- 交付无真实判断；测试均为 pytest tmp_path test-only。
- `freeze-audit.json` 400 项 0 缺失/0 漂移；R4/CLI/数据/历史未改。

## 3. 产物

`benchmark/results/pace_research/diagnostics/pace-manual-web01-20261105-v1/`：tests、junit、guard、strace、freeze-audit、manifest。

## 4. 边界

本地人工判断不是专家审核；accepted=0；无生产批次/claim；零 PACE 模型/嵌入/外网请求；无 commit/push。

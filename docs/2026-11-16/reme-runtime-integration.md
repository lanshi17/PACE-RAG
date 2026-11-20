# ReMe 真实运行时接入验证

在隔离虚拟环境中按 ReMe 官方 quickstart 安装 `reme-ai[core]`，实际版本为
`reme-ai 0.4.2.2`、`AgentScope 2.0.11`。使用本地 workspace 写入一份 Markdown 记忆并启动
HTTP 服务，完成以下闭环：

- `POST /health_check`：`success=true`，ReMe healthy，BM25 keyword index 已启动；
- `POST /search`：返回 `metadata.results`，命中 `digest/wiki/integration-check.md`；
- `POST /read`：读取原始 Markdown 正文成功；
- `HttpReMeBackend`：直接连接真实 ReMe HTTP 服务，`ReMePlusPipeline.run()` 返回
  `status=complete`、原生片段可回指、生成消息 hash 正常；
- `ReMeSdkBackend`：通过官方 Python SDK `run_job("search")` 接入，先执行 `reindex` 后
  返回命中，`run_async()` 管线成功返回 1 个上下文片段。
- 真实 `read` 响应同时覆盖 HTTP JSON 和 Python SDK `Response` 对象（均提供
  `success` / `answer` / `metadata`）；带 `[Part 1/2]` 的命中触发一次有界读取修复，
  `read_repair_count=1`，且原生片段仍保留。若读取正文与原始命中相同，ReMe+ 会按原始
  路径与行范围去重，不会把同一证据重复计入上下文。
- 真实 HTTP `traverse` 返回 `answer.seeds/nodes/edges`；在一个未覆盖分面的隔离 workspace
  中，ReMe+ 从 `digest/wiki/index.md` 找到并读取 `digest/wiki/action.md`，结果为
  `graph_repair_count=1`、`native_preserved=true`、`within_budget=true`，未发模型请求。
- 同一邻域场景通过官方 Python SDK `ReMe.run_job("traverse")` 重放，显式 `reindex` 后返回
  两个图节点，`run_async()` 管线同样得到 `graph_repair_count=1`、`status=complete`。

该验证没有配置 LLM、embedding 或中转站密钥，外部模型请求数为 `0`。首次 SDK 启动时观察到
workspace watcher 尚未完成索引，搜索暂时返回 0；显式 `reindex` 后恢复命中。ReMe+ 在原生
查询第一次空命中时最多自动触发一次同一宿主边界的 `reindex`，并对原问题重试一次；恢复成功
时返回 `complete`，仍为空或重建失败时才写入 `native_empty` / `degraded` trace。这样不会把
空上下文当作正常完成，也不会伪造证据。

本次运行时审计使用隔离 workspace、ReMe `0.4.2.2`、AgentScope `2.0.11`，未配置
LLM、embedding 或中转站密钥，模型请求数为 `0`。HTTP 运行结果为 `status=complete`、
`native_count=1`、`selected_count=1`、`native_preserved=true`、`within_budget=true`；
SDK 进程内运行同样返回 `status=complete`、`read_repair_count=1`、
`native_preserved=true`。

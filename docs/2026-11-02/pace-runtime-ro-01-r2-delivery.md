# PACE-RUNTIME-RO-01-R2 交付说明

状态：**R2 仅补驱动硬守卫、源码绑定与三类 canonical 比对，单次正式本地证据已生成，等待 Codex 独立验收。** 未改当前 54 运行源码；仅 loopback/假 key；零生产模型/嵌入/探针/批次，20 USD 未授权，无 commit/push。跨块协调仍 blocked，`production_ready=false`。

## 1. 驱动硬守卫

- 原 `evidence_store` 树（DB + texts）：`open` 带 `w/a/x/+` 或 `O_WRONLY/O_RDWR/O_CREAT/O_TRUNC/O_APPEND` 在操作前拒绝；`os.mkdir/rmdir/remove/unlink/chmod/rename/link/symlink`、`shutil.copyfile/copymode/move` 同样拒绝。
- 网络保留：仅 loopback DNS/connect/sendto；线程/HTTP 服务不禁止。
- 子进程：`subprocess.Popen`、`os.system`、`os.posix_spawn`、`os.exec*`、`os.spawn*` 在启动前拒绝；不再用固定 `spawned_subprocesses=0`，改为实际 `blocked_subprocess` 事件列表。
- 安全反例：`guard-counterexamples` 用 `sys.audit` 产生真实事件（subprocess / DB 写 open / 原文写 open / mkdir / unlink / rename），6/6 被拒；同场景在 R1 review `driver-guards.json` 中全部 `blocked=false`，证明旧版失败、新版拒绝。无实际文件/网络副作用。

## 2. 源码与报告绑定

- 先决报告写入 `source_sha256`（driver、test）与当前 54 code map；门禁 acceptance 绑定该报告 path/hash/exit 0。
- 最终报告独立写入同一 `source_sha256`；生成后重新哈希，若变化 `source_drift=true` 且 exit 2，fail-closed；本次 `source_drift=false`。
- manifest 对报告内 source hash 与当前文件逐项自检，并并列当前 54 code map。

## 3. 三类 canonical 实际消息

- `normal/http-capture.json` 保存 15 条完整实际 body（假 key，无 Authorization）及 system/user/reserve join/canonical JSON 摘要、模型、cap、端点。
- 生成 6、答案 Judge 6、安全 Judge 3：逐条按保存 package / 答案 / gold 重建实际 canonical `(system,user)`，与 HTTP body 的 system/user SHA 全匹配；`canonical_mismatches=[]`。
- 生成另有 package 4 项 canonical 哈希对齐；reserve newline-join 摘要与 ledger 15/15 一致；canonical JSON 摘要与 reserve 摘要分列。

## 4. 单次正式执行

- 正式输出 `runtime/pace-runtime-ro01-r2-20261102-v1/`；目录存在则拒绝，不清理。
- 批次 `local-ro01r2-normal|generation429|safety_invalid-<timestamp>-<pid>`，全新唯一；未重开旧 v1/v1b/v1c。
- 正常 gated：15 请求 / 15 预留 / 15 结算 / 6 completed，封存；合法负安全 final=0 仍 completed。
- 故障：生成 429 = 1 请求 / 5 not_started；安全非法 = 9 请求 / 3 completed / 2 not_started；均硬停封存、不重试。
- 5 个完整 `run_gated` 反例：真实旧 54 指纹、当前漂移、metadata 错 hash、报告错 hash、未绑定生产路由；全部 GateError，零 out/ledger/HTTP。

## 5. 验证与冻结

- R1 已独立通过 21 tests（清理 8 项、15 canonical 实际消息）与 600 哈希，本轮不重复；仅运行新增守卫测试 **1 passed / exit 0**。
- `logs/driver.strace`：evidence.sqlite3 全 `O_RDONLY`；INET connect 仅 127.0.0.1；SQL trace 0 写。
- 2149 输入、350 额外冻结文件、当前 54、旧 54 快照、原库 `d80135bc…`、26 原文/stat/旁文件全部一致。

## 6. 就绪与限制

生产只读接线与本地 15 请求：pass；跨块协调：blocked；`production_ready=false`。16-token 仍估算；B/c/S 未冻结；专家/中国原文/50 题真实效果未完成。

## 7. 产物

`benchmark/results/pace_research/runtime/pace-runtime-ro01-r2-20261102-v1/`：manifest、report、prerequisite-report、acceptance-*、normal/（units/partial/ledger/sealed/http-capture）、failure-*/、negative-*、logs/（driver.strace、pytest-guards.txt）。

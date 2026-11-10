# PACE-RUNTIME-RO-01-R1 交付说明

状态：**R1 限定修订完成，单次正式本地证据已生成，等待 Codex 独立验收。** 仅 loopback/假 key；零生产请求/嵌入/探针/批次，20 USD 未授权，无 commit/push。跨块协调仍 blocked，整体 `production_ready=false`。

## 1. 初始化/清理资源作用域

- `run_local`：store 取得后立即保护；`_Stub` 构造、configure/start、`BudgetLedger` 构造任一失败均执行 `try/finally` 关闭 store；正常/异常 finally 为 `stub.stop`、`_assert_readonly_store`、`store.close` 三层嵌套 finally，**任一清理抛错仍 close**。
- `run_gated`：`_assert_readonly_store` 与 `BudgetLedger` 构造在 store 的 try 内，失败关闭 store；运行 finally 先 postcheck 再 close。
- `run_gate._verify_metadata`：连接成功后 `PRAGMA query_only` 纳入 try，`finally` 关闭连接。
- 新增真实 store 错误注入测试：stub.stop 抛错、第二次 readonly 后检抛错、gate PRAGMA 抛错，均验证连接关闭；未用假 store 替换。

## 2. 单次唯一执行与不覆盖

- 正式输出 `runtime/pace-runtime-ro01-r1-20261102-v1c/`；驱动要求目录不存在，否则拒绝。
- 首次尝试创建目录后因预建 logs 被驱动拒绝（`...-v1/`，空日志目录）**保留未删**；v1b 为自测通过但 capture 未含完整 body 的预终版，亦保留；最终证据全部在 v1c。
- 所有本地批次以 `local-ro01r1-` 开头并含时间戳/pid，每次唯一；未重开/复用任何旧封存批次。

## 3. 15 请求与全消息口径

- 全新 `run_gated`：15 loopback HTTP / 15 预留 / 15 结算 / 6 completed，账本封存；PU-L4-001/A11 合法负面安全 `contract_valid=true`、final=0、仍 completed。
- `normal/http-capture.json` 覆盖三类消息：生成 6、答案 Judge 6、安全 Judge 3；逐条保存完整实际 body（假 key，无 Authorization）、system/user/`reserve_sha256`（newline join）与 canonical JSON 摘要、模型、cap、端点。
- 15 条 reserve 摘要与 ledger `meta.messages_sha256` **全部一致**；生成 4 项 canonical 哈希与保存 package 对齐；模型全 gpt-5、cap 全 4096。

## 4. 故障与门禁反例

- `generation429`：1 请求、5 not_started、1 预留、硬停封存，不重试。
- `safety_invalid`：9 请求、3 completed、2 not_started、9 预留、硬停封存，不重试。
- 5 类 `run_gated` 反例：真实旧 54 指纹（baseline `source/` 前缀已正确剥离）、当前单文件漂移、metadata 错 hash、报告错 hash、未绑定生产路由；全部 GateError，**无 out 目录/无 ledger/无 HTTP**。

## 5. 600 哈希与只读

- 150 上下文 × 4 哈希（messages/system/user/evidence block）= **600 项逐项比较**，对冻结 v3 与 review 独立基准 0 mismatch； anchors/token 亦一致。
- 原库仅 URI `mode=ro` + `query_only`，`driver.strace` 显示 evidence.sqlite3 全 `O_RDONLY`（无 O_RDWR/O_CREAT），connect 仅 loopback；SQLite trace 202 语句 0 写；DB/26 原文/权限/旁文件前后一致。

## 6. 报告与绑定

- 先决报告 `prerequisite-report.json`（只读 API、缺库、选择/600、54 code、依赖版本）真实 exit 0；其 hash 绑定进本地验收记录。
- 最终报告 `report.json` 独立保存，记录 15/6、故障、反例、capture、code 54 与 openai/httpx 版本，真实 exit 0。
- 测试：`logs/pytest-final.txt` **21 passed / exit 0**（R1 10 项 + 临时库 11 项）；`logs/driver.strace` 覆盖 CLI 全路径。
- manifest 登记 2149 冻结输入、50 未改运行文件、旧 54 快照、原库/原文/stat、旧产物与 review 冻结哈希、新代码/测试/driver/报告 hash。

## 7. 就绪

生产只读接线与本地 15 请求：pass；跨块全局协调：blocked；整体 `production_ready=false`。16-token 仍估算；B/c/S 未冻结；专家/中国原文/50 题真实效果未完成。

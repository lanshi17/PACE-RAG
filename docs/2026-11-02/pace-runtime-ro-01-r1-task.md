# PACE-RUNTIME-RO-01-R1：限定修订

状态：发布，沿用用户继续工程授权。执行者仍为DSH现有单任务，Codex独立验收。先读本轮review及原runtime-ro任务/inputs/release。原任务全部边界继续有效，仅原4源码可改；其他50运行文件、2149冻结输入、旧54快照不改。

## 本轮封存与全新执行

原`pace-runtime-ro01-20261102-v1/`、review目录、原说明、attempt16日志从此冻结，不改删不移动。诚实登记原本地重复删除重建，不能补造丢失证据。不得rm -rf交付目录、清理封存或复用任何已使用batch ID。新输出仅`benchmark/results/pace_research/runtime/pace-runtime-ro01-r1-20261102-v1/`，新说明`docs/2026-11-02/pace-runtime-ro-01-r1-delivery.md`；本地batch ID以`local-ro01r1-`开头，每次执行唯一。驱动支持显式新out/唯一批次前缀；目录已存在即失败，不自动清理。先把代码/检查准备完整再单次执行，每次失败保留另建新目录，不覆盖报告/账本。原new driver/test可修订，另保存新版本hash。

## R1 初始化清理

run_local/run_gated在store成功取得后即拥有finally/ExitStack保护，覆盖_assert_readonly_store、stub配置/start、BudgetLedger构造等初始化异常。原finally中封存/停stub/postcheck抛异常也不能跳过store.close。不得通过强制GC代替close。测试真实readonly store，注入_assert失败、stub.start失败（local）、ledger构造失败（两入口）并记录关闭；不靠把EvidenceStore替换为假对象。正常链评分/选择/提示/预算/重试语义不变。

## R2 补齐可核验驱动

真实baseline keys为source/<path>。旧54真指纹、当前单项漂移、metadata错hash、报告错hash、未绑定生产路由全通过run_gated反例，证明无out/ledger/HTTP，不访问生产host/凭据。

全新run_gated正向：冻结v3元数据与原规格，15实际loopback请求/15预留/15结算/6completed，合法负安全仍completed/final0；独立生成429与安全非法verdict用全新gated账本，实际按qid外层顺序为1请求/5未开始与9请求/2未开始，不重试，均封存。旧run_local故障矩阵保留历史，勿混用数字。

保存15请求实际body（仅假key，不保存Authorization）及system/user/path/model/cap摘要。生成/答案Judge/安全Judge全部与实际包及答案构建的canonical消息比较，且与ledger reserve SHA256(newline join)一致；区别canonical JSON摘要。当前54代码清单和每项hash、驱动/tests/守卫新依赖hash绑定真实先决成功报告及exit0；最后报告另存，不伪造/覆盖。

重建150上下文，逐题比较anchors/token及4项canonical哈希=600（messages/system/user/evidence block），对冻结v3及独立R3基准。独立基准可读review中offline-hashes.json和已验收r1-review基准，不能改。原库URI mode=ro+query_only，无文本/DB/权限/旁文件改动。硬守卫应禁止外网DNS/connect/sendto、原evidence_store路径写open和文件变更；驱动内禁止产生未受保护子进程，或让守卫在子进程强制继承并有反例证据。相关CLI与pytest外层strace -f覆盖；仅当前新增tests与临时store测试，禁止历史原库写fixture。新先决报告/最终报告/code/manifest准确绑定。

结束前完整冻结输入/50运行文件/旧54快照/原探针/原库/26原文与stat/旁文件前后核查。R1新release文件会附上对原剩余产物和review的新增冻结hash。新局部源diff声明清楚。不要反复测试已通过未变的路径，更不要sleep70/80等长等待；短命令用job_output等实际完成通知。

零PACE生产生成/Judge/嵌入/探针、无生产batch，20USD未授权，不commit/push。DSH助手沿用已授权Qwen路由；跨块协调仍blocked，production_ready=false。完成退出等待独立验收，不自行宣称验收通过。

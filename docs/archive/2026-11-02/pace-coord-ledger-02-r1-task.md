# PACE-COORD-LEDGER-02-R1：关闭纯账本剩余反例

DSH实施、Codex独立验收。先读pace-coord-ledger-02-task.md和pace-coord-ledger-02-review.md及runtime/pace-coord-ledger02-review-20261102-v1。原COORD/R1/LEDGER-02全部冻结，不能回写为通过；本轮仍禁止改pace_eval/run_gate/coord01_local，不运行HTTP/309/旧回归。

仅允许改`benchmark/pace_research/coord_ledger.py`、`tests/test_pace_coord01.py`及新纯账本辅助/测试。新交付`runtime/pace-coord-ledger02-r1-20261102-v1/`和说明`docs/2026-11-02/pace-coord-ledger-02-r1-delivery.md`。

必须关闭独立7项：

1. 用不可变深拷贝（先copy再validate）构造全部内部manifest/validation对象；外部列表/字典/Decimal改动不得影响状态；任何非法类型/顺序都在公共API内记录halt并拒绝，不能漏ValueError。
2. pending handle只能一次bind；local_seq按本地BudgetLedger实际约定允许0起点但必须int且非负；path在注册块目录内，batch/messages摘要与reserve一致；重复/错值halt。
3. settle严格校验 sent_status 三态、actual/usage/unknown与exact/upper标签；保留远端request_id与本地request key，禁止“MAYBE”、exact=false且upper=false这类不明标签。unknown保留预留占用，总额null；exact+upper计数/标签可复算。
4. 封存采用先写临时closed、flush/fsync、原子替换及目录fsync，再追加可验证closed事件或设计等价事务；任何closed文件/open/write/flush/fsync/rename/目录fsync失败内存failclosed，不能留下journal closed但缺closed文件/锁未释放。异常封存必须显式abnormal并可只读审计；正常封存仍要求全计划/块/无pending/unknown/完整本地依据。
5. checkpoint/journal事件写入失败要回滚或保留保守占用并让inspect严格拒绝tip不一致；下一操作/新进程不可resume发送。覆盖 reserve/bind/settle/checkpoint/closed 各阶段实际IO异常。
6. inspect状态机对所有事件按当前状态重放：halt/closed后不得reserve/bind/settle；顺序、块、batch/kind、handle唯一、cap/请求数、pending/known/unknown、block sealed与closed摘要均核对；重新哈希的伪造尾事件仍拒绝。正常完整与异常封存各有fixture。
7. 测试覆盖 review所有反例和跨进程/线程，不用宽泛Exception；外层guard+strace，零HTTP/网络/原库写。manifest锁定当前代码、报告、探针与冻结输入；16+新增测试真实通过退出0。失败保留新目录，不删/不复用。

结束只报告纯账本结果；公共集成和完整开发评估仍未授权，零生产/付费/探针请求，无commit/push。

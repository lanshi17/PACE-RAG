# PACE-COORD-01 独立验收：退回修订

结论：跨块工程不通过。DSH v1d 保留，未接受其“跨块pass”自评。独立7项原测试确实通过，2584冻结输入/52冻结运行文件/196交付文件哈希无漂移；小15和完整309双账本计数、150completed及600哈希记录成立，但不足以证明异常、持久化与身份契约。

独立证据目录：`benchmark/results/pace_research/runtime/pace-coord01-review-20261102-v1/`，含反例脚本/结果、源码副本、pytest/strace、交付审计。所有反例仅新临时目录，零HTTP/外部请求，原库未写。

1. 同一已封存run_id和manifest可换目录重新创建，额度身份可重置。
2. 第一次调用可用request_index=1直接跳第二请求；B1请求可登记到B2/错误batch；B1未完成未封存就可开始B2。
3. NaN结算、重复请求拒绝后status仍open且下一预留成功；unknown结算后也继续预留。
4. bind_local只改内存；重放丢失local_seq/path/batch，pending历史可resume继续发送。
5. 实际os.fsync抛OSError后status仍open，下一预留成功；落盘出现两个seq=1。注入fail_*属性不等同真实IO失败。
6. 两线程同时预留0.6，在全局/块上限1内均获准，occupied=1.2。持有进程flock不能替代线程操作原子性。
7. 全局cap=-1也创建目录并成功构造；回放被篡改reserve=100超过cap=2仍接受；不完整行结束未拒绝。
8. 全局账本15/309均无持久化bind_local事件，无usage/sent/HTTP/ID证据及精确/上界成本标签；不能可靠跨账本审计。
9. run_blocks在完整全局规格验证前写acceptances目录，无全局严格validator；故障矩阵12例均只有一个块，不能验证后续块不启动，partial/评分真实失败尚缺。
10. CLI以status=closed判断成功，异常封存也能closed；应验证实际HTTP、完成数、双账本与绑定、哈希和异常预期。缺actual request body落盘逐笔比对。

已保存源和产物，不重开、不补跑、不删除原交付。修订须全部关闭；生产执行仍无授权。

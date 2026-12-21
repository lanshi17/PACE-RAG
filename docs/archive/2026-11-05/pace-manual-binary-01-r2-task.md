# PACE-MANUAL-BINARY-01-R2：保护整个 benchmark/data

先读pace-manual-binary01r1-review.md。用户要本地人工是/否脚本；R1主流程与无换行恢复已通过。只改 manual_judgment.py、test_manual_judgment.py和新R2说明/交付目录。不得改其他代码/历史/包/DB。

把输出保护范围扩展为整个 `REPO/benchmark/data`（保留results、qa、docs、evidence等既有保护和symlink/目录/..）；不存在的路径也先拒绝。增加path-policy测试覆盖benchmark/data根下任意新文件和既有只读材料；测试不实际写冻结文件。保持12？当前输出字段、y/n/s/q、恢复、fsync、统计和accepted=0边界不变。实际guard先装后测试、strace/freeze/hash/退出码，新唯一目录pace-manual-binary01r2-20261105-v1；零网络模型嵌入/消息/批次，不提交推送。

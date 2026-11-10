# PACE-EXPERT-SIDECAR-01-R3：严格时钟与审核时间高水位

DSH 单任务实现，Codex 独立验收。先读 pace-expert-sidecar01r2-review.md 和归档 audit.py/audit.json。R2 类型/计数、签名原语、包时间缺失 fail-closed、mtime稳定有效行为不得回退。仅改 benchmark/pace_research/expert_sidecar.py、tests/test_expert_sidecar.py 与新增纯sidecar辅助。真实入口所有输入 accepted=0、complete=false，不创建真实或测试 accepted 审核交付，不接真实 roster/密钥。

1. 时间验证捕获一次固定 UTC now，不允许任何未来时间容差。严格规范 UTC Z，合法日历日期；reviewed_at 不能晚于 now（含 +0.5秒/+1微秒），早于包时间拒绝，等于边界可通过时间原语。
2. 同 reviewer 时间只维护单调高水位；被拒绝的倒退项绝不能降低基准。10:30→10:20→10:25 后两项均标 reviewed_at_backwards；等于10:30允许。不同 reviewer 独立。使用纯时间原语/明确fixture，绝不让测试密钥/roster开启生产接受路径。
3. 即使固定包没有 created_at，仍独立检查 reviewed_at 类型、UTC格式、日历、未来和同reviewer单调性；缺包时间另标 package_time_unavailable 并 fail closed，不能跳过上述检查。不得使用mtime、猜包创建日期或修改R4。审查当前任意JSON类型稳健计数不回退。
4. 测试必须明确断言错误类别而非仅 accepted=0；冻结clock测试前/等于/未来微秒边界和高水位序列；重复/额外槽、120条伪审核、所有旧类型/签名反例继续拒绝。签名测试补私钥字节拒绝及关键字段签后篡改；密码学原语不进入生产接受路径。
5. 先装只读/网络guard再导入测试模块；strace network/openat，当前103项及41项冻结核对、代码/测试哈希、pytest退出码、机器反例明细与计数恒等式写新唯一目录 pace-expert-sidecar01r3-20261104-v1。交付 docs/2026-11-04/pace-expert-sidecar01r3-delivery.md。guard共享记录不得清理；/tmp接近满盘，所有新pytest临时文件/跟踪输出使用项目 tmp/ 或/data任务目录，不删旧目录。

R2交付与R2独立验收全部冻结，R4/数据库/26全文/旧账本不改；不改运行链、不提交/推送，零PACE模型/嵌入/网络/生产请求。真实专家、50题开发评估、16-token、M8、B/c/S仍未完成，US$20不是批准。完成退出等待独立验收。

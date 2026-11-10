# PACE-RELEASE-LOCK-01 独立反例

仅隔离/tmp、假批准index/release、loopback未连接地址，实际调用公开validate_and_build(real=True)，合法前置通过。撤销index后preflight虽PermissionError，但context.status仍open。恢复原index后preflight通过；替换为新合法release+index后preflight仍通过；随后reserve成功，pending=0.01。未解析真实凭据、未发送HTTP、未触及生产registry。测试完成已对隔离run执行halt/seal，pending不当作实际付费金额。

原REAL-PREP-R2任务明确要求撤销/替换后halt且恢复登记不得继续同context，此反例说明该项尚未实现；此前acceptance对共享bundle/CLI其他证据保持有效，不可再扩大为批准全生命周期通过。新任务只补context失败闩锁、初始批准身份及acceptance绑定，修订后重新独立验收。

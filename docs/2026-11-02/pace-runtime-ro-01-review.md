# PACE-RUNTIME-RO-01 独立评审：退回修订

原任务不通过，不据此解除工程阻塞。独立证据目录：`benchmark/results/pace_research/runtime/pace-runtime-ro01-review-20261102-v1/`。

独立18项相关测试通过；只读API另7项检查通过。全新review本地账本正常15请求/15预留/15响应/6完成，实际15份HTTP消息、模型与输出上限及预留摘要核对通过。全路径生成429为1请求/5未开始，安全非法响应为9请求/2未开始，均封存；5类门禁反例在目录创建前拒绝。150上下文/600哈希无差异。2149冻结输入、其余50运行文件、原库/26原文/权限/旁文件核查无变化。

必须修订：

1. 独立故障注入证实：BudgetLedger构造失败时run_local及run_gated各漏关1个只读EvidenceStore；初始化不在finally保护内。测试记录`init-cleanup.json`。
2. 执行者反复删除本轮输出并以相同local批次ID再建已封存账本。events中保留rm -rf和再执行命令。这些本地产物不作为单次封存证据；已丢失的版本不可声称恢复。此问题未涉及历史生产账本，2149冻结输入均一致。剩余输出及源码已留副本，不得再改删。
3. 自报旧指纹反例使用错误baseline键（缺source/），实际全零替代；应使用真实旧54哈希。缺当前漂移的完整入口反例；反例须证明run_gated零目录/零账本/零HTTP。
4. 自报600哈希只比较150个canonical_messages_sha256。独立600确实一致，但执行者报告仍需逐项600比较。HTTP证据须涵盖全部三类消息与预留口径，不能仅生成user哈希。进程/子进程只读与网络保护需实际覆盖并存证。

已对执行者发SIGTERM停止继续覆盖，process.json虽记录exit0，不视为交付完成。源码实现交DSH修订，Codex不代改。整体production_ready=false，跨块协调仍blocked；无生产发送/批次/预算新增授权。

# PACE-REVIEW-PACKET-01-R4：三处机械残项

DSH实现，Codex验收。范围仍仅review_packet.py/test_review_packet.py及同前缀纯包辅助，旧材料/文档/运行链/DB26文本/22+6测试冻结。新交付 `benchmark/results/pace_research/diagnostics/pace-review-packet01r4-20261104-v1/`，新文档新建，不覆盖。先读R3独立验收与本R4 inputs/release。

只补以下已有要求，不扩范围：

A. coverage/integrity/schema对可信参考比较一律类型敏感（使用现有_canon作全内容比较，不能Python dict ==/!=）。4个具体测试：coverage.expert_verdicts 0->False；integrity.answers_missing 0->False；schema agent_reviewed.const false->0；合法数据/schema保持。它们在完整包且内部manifest重算后必须拒绝。
B. _actual_files先检查symlink/resolve越界，再判断is_file；目录symlink亦必须拒绝，不能先过滤。拒绝文件链接、目录链接、父目录链接和根输出链接/越界；保留正常嵌套manifest文件必须列入files的通过/遗漏拒绝。所有反例在隔离临时路径，不改原源文本。
C. _input_binding对列出的26个全文都执行实际_check_trusted（不仅返回可信索引中的旧哈希），确保恰26个，且26实际hash与索引一致；manifest声明26却只实际验证19不合格。加观察测试证明26均被实际校验，并用隔离fixture让一个非选中来源缺失/哈希漂移能拒绝。不得改原文本进行测试。

保留R3全部通过的40行/120槽/CSV/791摘录/严格manifest/CLI结构化失败。INPUTS/RELEASE切换本R4文件，原文仍按相同冻结hash。保存新代码/测试指纹、全部旧反例与新增反例的机器报告、测试退出码、实际PID/readonly SQL/拒绝列表、strace network/openat。guard先安装后调用；只写新临时日志，别删共享旧guard。最终完整包公开validate CLI必须通过；全冻结索引前后校验。

零PACE模型/嵌入/网络/付费批次，不跑309，不commit/push，不改历史验收/候选，不生成任何专家判词。专家审核、16-token估算、M8未知、B/c/S未冻结、US$20候选未授权、真实50题评估未执行、production_ready=false。完成退出待Codex验收。

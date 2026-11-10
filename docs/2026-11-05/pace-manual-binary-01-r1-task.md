# PACE-MANUAL-BINARY-01-R1：恢复分隔与历史输出保护

DSH实施，Codex验收。先读pace-manual-binary01-review.md和归档audit.py/audit.json；用户仍要简单人工是/否脚本，无新增业务流程。

只改 benchmark/pace_research/manual_judgment.py、tests/test_manual_judgment.py；新增 docs/2026-11-05/pace-manual-binary01r1-usage.md、pace-manual-binary01r1-delivery.md 和唯一目录 benchmark/results/pace_research/diagnostics/pace-manual-binary01r1-20261105-v1/。原交付/文档/DB/R4/代码其他部分/账本/批准全部冻结。

F1：合法单条/多条JSONL最后无换行，恢复后追加必须保持逐条可解析且字节内容正确（允许安全补分隔），或在写之前结构化拒绝且原字节完全不变。推荐支持常见无末尾换行的正常JSONL。无论选择哪种，不得返回成功和两条已回答却损坏文件。覆盖最后有换行/无换行/空文件/坏尾行，确认第三次恢复不重复、不丢失。未成功fsync仍硬停不继续。

F2：输出path policy至少保护整个REPO/benchmark/results树（不仅data子目录或单个包）、benchmark/data原材料、benchmark/qa与docs；保持所有symlink/目录/..拒绝，禁止往冻结文件/历史目录新写记录。推荐用户tmp/输出。针对已知历史空tests.strace只做_safe_output拒绝测试，不真实写文件；用临时完整副本模拟空文件保护，所有332冻结输入与新索引必须不变。可增加源代码树保护但别修改已有代码。

主流程/中文显示、完整原文、y/n/s/q、非法重问、EOF/Ctrl-C、question-id/arm、逐笔保存自动恢复/全局answered统计与expert_signoff=false均不退化；不要求理由/身份/公钥/签名。不得生成真实判断文件或正式专家侧录；测试仅pytest tmp_path/test-only，新交付不含用户判断。

增加真正触发F1/F2的反例测试并重跑manual_judgment与必要review_packet回归。实际guard先安装后测试、strace network/openat、全部当前冻结输入核对、代码/测试/报告hash与退出码、复现命令保存新r1目录；临时在/data不清理共享guard/旧探针。零PACE网络模型嵌入消息探针，不建批次claim、不提交推送。完成退出由Codex验收。

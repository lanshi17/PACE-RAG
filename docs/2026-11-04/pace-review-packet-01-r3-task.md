# PACE-REVIEW-PACKET-01-R3：manifest残项与CLI失败封口

DSH单任务，Codex独立验收。先读R2独立验收、反例及本任务inputs/release。保留已通过的全部JSONL/CSV/原文/120null槽合同。仍只改review_packet.py/test_review_packet.py及同前缀纯包辅助；运行链/22+6测试/DB26全文/旧产物文档冻结。新目录 `benchmark/results/pace_research/diagnostics/pace-review-packet01r3-20261104-v1/`，失败换后缀，禁止覆盖。新文档仅新建。

1. 用完整、类型严格的确定性manifest合同替代现有key存在性/值白名单。应有共享纯函数生成固定metadata/可信绑定/完整code_files与sha/复现命令/计数，再逐字段canonical比较；不得调用build另生临时包或信任候选manifest内容来构造预期。artifact、n_questions=10、n_must_have40、n_slots120、精确三臂/选择规则/枚举/canonical规则/reproduce、external/model/embedding requests=0、expert_verdicts=0全部校验，缺字段/多字段/错类型/错值拒绝。code清单必须恰等于实际审核包依赖+测试，不接受多余fake依赖。
2. INPUTS/RELEASE改为本R3发布记录，校验可信索引sha与实际release，manifest显式绑定这两份文件路径和哈希；所有26源文本作为输入列出并验证。无循环自hash：发布索引不包含可变包代码，代码另按当前文件hash绑定。旧冻结材料不改。
3. files涵盖所有文件，唯一排除out_dir根manifest本身（不能用p.name排除子目录同名manifest）。拒绝绝对路径、..、目录、任何逃逸symlink或父目录symlink，hash/集合精确。可采用稳定基础manifest、不另加松散guard/tests摘要字段；报告文件只要真实加入files且验证即可。schema/coverage/integrity继续外部全内容校验，并用canonical比较避免False==0等类型漏洞。
4. build/validate公开CLI失败均结构化返回ok=false/明确error/退出非零。缺源或冻结输入漂移时保留错误报告、不留下成功manifest；目标已存在时拒绝且不改任何已有文件。不能以traceback充当失败协议。原始DB/text不得用来注入故障，测试隔离monkeypatch副本。
5. 重放已关闭的全部反例及本轮8类manifest反例，补缺计数字段/改枚举/清单依赖删增/可信索引错hash/嵌套manifest漏项/合法包symlink逃逸/报告类型False替代0/build源缺失与输入漂移/已有目录不改/JSON损坏CLI非零。每个反例完整前置、重算包内manifest与关联自hash，失败原因对应目标字段。保存机器报告与测试报告/退出码/当前code+test哈希。
6. 全部生成/测试/校验在实际runtime guard下：可使用 benchmark.pace_research.runtime_ro01_local.install_guards(record)，必须先安装再导入/调用包模块，记录PID、readonly SQL、拒绝列表，strace network+openat；strace/guard日志写新临时位置，运行结束复制进入最终包再生成最终manifest。不清理共享/tmp历史guard-*.json，不写死0当运行证据。真实完整交付包应能公开CLI validate通过。全冻结索引前后各核对一次。

先核查冻结库阻塞（只读可访问及输入hash），保留所有旧探针/失败材料。零PACE网络/模型/嵌入/生产批次，不跑309，不改历史验收/候选，不commit/push。真实专家审核仍待外部、16-token估算、M8未知、B/c/S未冻结、US$20候选未授权、真实50题评估未执行、production_ready=false。完成退出待独立验收。

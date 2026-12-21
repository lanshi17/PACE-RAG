# PACE-REAL-PREP-FAULTS-01（草案，R1验收后发布）

父任务A的限定闭合。DSH实施，Codex独立验收。只修改coord01_local故障驱动/报告校验与新增专用验证模块/测试，run_gate仅新增依赖登记。R1已验收运行门禁、冻结ledger/原22+6测试、计量/选择/消息/Judge/评分/原库/历史不可改；如有冻结阻塞提交最小反例。不要把generic halt当目标命中，不重复309。

1. 新增全局settle实际os.fsync单次失败：必须已完成第一HTTP且本地BudgetLedger.response已经写入后，命中global-ledger.jsonl中event=settle的_append持久化阶段；记录fd的实际路径、调用阶段/event、hook调用/命中数、HTTP前后、本地response事件。随后允许真实fsync完成封存；不要持续注入让封存也无关失败。优先验证settle写入失败（pending保留、total=null），可另验checkpoint失败（已持久settle，不强行抹成unknown）。原总fsync第3次夹具只能称reserve checkpoint故障，不能称settle。
2. 覆盖已承诺的全部18场景以及two_block_429。各场景两个合法不同题号块；安全分支B1必须真实L4。断言目标hook/错误状态/HTTP请求数与种类/已知未知pending金额/next reserve拒绝/B2无dir-ledger-HTTP；cap用正确预留超过对应cap，不因错误题号/重复身份/错误端口等前置失败冒充成功。逐场景原始spec/acceptance/global+local账本/HTTP body/units/partial/closed归档。
3. 固定期望场景集合，缺失、多余、目标未命中、无关前置失败、嵌套任意断言false均使同一driver CLI退出非零。不能仅len>=18，不能bool(dict)或只检查generic halted。故障检查必须在可能启动full之前；提供无需full的独立入口（faults-only或新driver）。
4. 每个场景分别做纯报告变体：删除一行、改成normal成功、目标hook false、关键金额错误；每个均通过driver实际使用的同一个验证器/exit逻辑拒绝。验证正常完整矩阵exit0；只测通用all(False)没有证明覆盖。
5. 先小测试与矩阵，不重跑309。旧309/150/600和309独立消息只以旧版本hash引用，不能改绑新指纹。本轮新代码/新报告/fault记录/全部实际依赖清单/guard+strace/冻结hash审计进manifest。新目录/新身份，旧失败记录保留；零生产请求/嵌入/路由探针/付费，无commit/push。

正式发布时补充R1验收与新的冻结输入/最终输出目录。本草案本身不授权执行。

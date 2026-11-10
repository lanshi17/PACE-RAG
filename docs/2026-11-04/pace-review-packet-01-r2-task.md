# PACE-REVIEW-PACKET-01-R2：完整合同与审阅表绑定

DSH单任务实施，Codex独立验收。先读R1独立退回报告和完整反例。父R1准确范围及边界全部保留；原任务不是专家审核，本次不产生任何判词。

只可改review_packet.py、test_review_packet.py及新建review_packet*纯包辅助模块/测试；原运行代码/22+6测试/数据库/26文本/所有旧交付与文档冻结。新交付 `benchmark/results/pace_research/diagnostics/pace-review-packet01r2-20261104-v1/`，重试换后缀，不覆盖。新文档2026-11-04仅新建。先核查冻结库阻塞与readonly访问，保留旧探针。

## 修订方式与验收

1. 不再依靠遗漏字段的白名单比较。可信输入重构的参考40行（包括schema_version、题干、difficulty/type、精确三臂及全部字段、evidence_index、citation状态/映射、来源路径、全部review_slots字段和枚举）须与包内逐字段严格比较；未知字段、缺字段、错类型、顺序身份不一致均拒绝。可通过稳定canonical JSON或明确完整合同实现，避免Python bool==1的类型相等漏洞。slot_id/question_id/must_have_index/arm四者与父行及精确三臂对应，120唯一，身份null且未填判词。
2. 生成及校验共用可审计的CSV序列化规则；CSV完整120行逐字段绑定JSONL/可信参考，不只比id集合。必须有question_text、must_have_text、完整answer/hash、arm/索引/slot_id、证据定位或引用包路径/数量、expert_verdict/agent_reviewed/review_status、reviewer_id/time/basis_quote/span；保持合法CSV多行与utf8。CSV中的伪造答案或判词必须拒绝，即使manifest重算。
3. schema须完整约束真实JSONL合同（含精确三臂、完整证据/审核槽字段、类型/null/必填/枚举）；生成器与校验器验证该合同，并对schema本身与固定版本合同作一致性检查。{"properties":{"review_slots":true}}不能通过。
4. manifest不能缺失必要字段或空files。验证固定artifact/选择规则/精确输入绑定/可信索引和发布hash/当前完整审核包代码+测试清单及哈希/复现命令/请求与审核计数；files必须覆盖所有产物（除了自身），逐文件实际哈希、拒绝绝对路径/..越界/目录或逃逸symlink。清单缺项/多报不存在项/代码清单缺依赖均拒绝；不能将包自报内容当成预期。生成结束后真实报告/guard加入manifest并验证。
5. coverage和integrity完整内容与可信参考重算一致，不只ok/n_errors。区分791 evidence_mentions/46唯一anchors、19来源、missing_mapping、source_metadata_missing、answers/evidence缺失、120pending。缺citation_map保留mapping=null，绝不补造引用。
6. 公开CLI支持 --validate <packet>（保留build兼容）；缺文件/JSON/类型/非法路径/schema错误须结构化失败+非零退出。build在缺源/哈希错时保留明确错误报告、退出非零，不留下自称通过包。禁止未捕获traceback充当正常验收协议。
7. 先重放原11及R1新增10反例；补全slot_id与CSV同步改、置换slot arm、索引/来源文件/引用状态/枚举/类型/null/extraarm、schema、manifest空/遗漏/路径、CSV单元格（保持合法CSV）、完整报告伪造、可信输入漂移等边界。所有变体从完整有效包复制，先断言基线通过，重算包内相关哈希与manifest，失败原因对应变更；不能靠缺guard/缺manifest/少行等不相关错误证明。机器可读报告注明具体原因，执行测试报告保存退出码与代码指纹。
8. 真实执行guard：导入现有 /tmp/pace-runtime-ro01-review-20261102/guard.py 或等价只读+拒绝网络审计后再导入/调用生成器、校验器、pytest；保存实际PID记录、SQL readonly连接及拒绝列表。配strace network+openat。guard.json不得写死0来冒充运行证据。测试不得写原DB或原冻结文本；输入漂移用隔离副本/monkeypatch。全冻结索引前后核对一次即可，不必每个变体重哈希全部历史。

原11反例/791真实span/可信答案等通过项须保留。只完成审核包工程：专家审核外部待办、16-token估算、M8未知、B/c/S不冻结、US$20候选非授权、真实50题评估未执行、production_ready=false。零PACE模型/嵌入/外部网络/路由探针，不跑309、不建生产账本、不改历史批准材料、不commit/push。DSH完成退出待Codex验收。

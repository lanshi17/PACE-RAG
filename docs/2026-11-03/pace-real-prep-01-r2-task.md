# PACE-REAL-PREP-01-R2：复用公共验证，关闭实际预检绕过

DSH实施；Codex独立验收。先读独立preview-probes.py及其报告（发布inputs提供准确路径）。R1的冻结测试恢复、无index伪造拒绝、非loopback direct提前拒绝、CLI loopback15都有效；但B/C仍不满足完成条件。父A故障矩阵继续保留，不在本任务跑。不重跑309、不改旧产物。

## 独立反例（正常候选preview.ok=true为前提）

以下12个变体各自仍被preview判ok=true：manifest后块题号/后块cap/请求顺序/route；acceptance.code_files伪清单/其local_acceptance报告hash伪值；B5的protocol/cap/safety_judge关闭/+16改0/pool_policy/清空source_text_sha256。spec变体将对应acceptance.spec同步，防止用“spec不符”掩盖目标。真实模式local_fixture=false的loopback spec无context直接run_gated仍进入凭据解析。

根因是preview另写字段清点，没有调用公共coord_coordinator/run_gate的完整只读验证，导致同一候选“预检通过、实际运行拒绝”。**必须抽出并复用公共纯只读验证**，不要再往字段清单补12个孤立if。允许修改coord_coordinator.py、run_gate.py、pace_eval.py、production_release.py、real_candidate.py、real_cli.py以及新增专用测试/必要验证模块；coord01_local本轮冻结，ledger840f76、原22+6测试及其他计量/选择/消息/Judge/评分/原库/历史冻结。

1. 提取validate_bundle/等价纯函数：对所有manifest/spec/acceptance做完整现有校验（包括完整CODE_FILES集合、当前code/material、metadata加载及真实source/span/hash、policy/cache路径/hash、protocol文件、report路径/hash/exit、spec行为与manifest块映射/预算/顺序），**零写入/身份claim/凭据/DNS/HTTP**。validate_and_build调用同一函数通过后才创建CoordRun；preview也调用同一函数，再校验固定50题协议中的具体值，而不创建context。报告错误应可定位变体目标。
2. 固定50协议不能只校验specs，manifest block_questions/block_batches/block_caps/block_max_requests/request_order/route和全部spec必须相互一致；global/block预算与固定候选协议对应；k16/B8192/c2/lambda.7/repeat1/模型/端点/4096/+16估算/safety清单/政策等实际字段匹配。metadata不能靠把声明hash和自己比较；调用现有严格加载器。所有acceptance引用报告都验证，报告必须与候选绑定的当前通过本地报告一致，不只验顶层报告。
3. run_gated：凡local_fixture不是True的真实模式，包括loopback假审批fixture，一律需要已批准真实context；没有context或localcontext时必须先于_resolve_api_key/目录/网络拒绝。保持旧明确local_fixture=True+loopback测试正常。bool不能授权。preview通过不生成可执行context。
4. release：固定reviewer index->实际release内容hash的信任根保留；删除route='loopback-fixture'通配旁路，route要精确匹配manifest与各spec实际api_base；Decimal额度等于manifest（不硬编码20来迁就fixture，不int截断请求数）。绑定全部spec和acceptance文件摘要/当前报告；报告文件实际内容hash也校验。捕获初始批准记录/index条目摘要，preflight/reserve须检测其后变化；撤销/替换后halt当前context，不能恢复登记就继续这个已停context。真实registry仍空，测试仅隔离monkeypatch，不提供自动批准函数/CLI。
5. 候选spec/manifest始终保持proposed false；未来对同一候选字节/当前代码/报告/材料登记审批后即可执行，无需改spec或源码。prepare/build拒绝覆盖已存在交付目录，生成新且未使用的run/batch身份；不重写历史候选。采用固定reviewer登记位置，不产生代码hash审批循环。

## 测试与交付

先独立12反例等价测试全部拒绝，再补metadata实际内容/坏报告exit/坏后块安全/pool参数/代码清单缺依赖/无context真实loopback/撤销恢复等针对性测试；它们必须在合法前置下命中对应分支。原22+6冻结回归。preview用硬guard证明不读凭据/不发DNS/HTTP/不写任何执行目录/ledger/registry，失败CLI非零。生产候选只preview或无批准拒绝，禁止真实请求。

最后源码稳定后新local15与**同一real_cli.main**隔离fake批准loopback15/6（假env，local_fixture=false，未授权false候选字节不改），实际HTTP body/双账本/units/partial/closed/exit、审批fixture与当前report/hash全部归档。公开candidate需绑定实际通过的当前测试和本地执行证据；不能只调用readonly prereq自动写exit0就声称整套本地报告。可以将这些报告汇总到单个固定JSON，再由完整候选引用。不得最后更改源码后继续引用旧指纹运行证据。

本次所有新增输出严格放 benchmark/results/pace_research/runtime/pace-real-prep01-r2-20261103-v1/，交付新manifest/source-diff/source快照/guard+strace/冻结审计/同日delivery。失败保留不覆盖，原R1输出只读引用。后续父A改driver清单会导致代码hash变化，届时如实按版本再准备候选，不改历史。无生产生成/Judge/嵌入/路由探针/付费、无commit/push。完成退出待独立验收，不自行声称整体完成。

# PACE 实验驱动状态（2026-12-02）

**跨框架代理报告更正：** [更正说明](../2026-12-03/pace-cross-framework-comparison-correction.md)指出，原报告中的 PACE 0.99 结果来自 `candidate_limit=16` 的事后片段重放，报告误写为 8；该结果不能证明默认配置或强制 ReMe 问答优于其他框架。保留原始哈希绑定以供追溯，正式比较仍待统一条件验证。

当前主线保持两个清晰边界：PACE 是知识库与证据核验服务，负责 BM25+向量固定 RRF、条件适用性、版本与引用校验；ReMe 是问答阶段必经的上下文窗口压缩/重排器。默认 `run_qa` 只能进入真实 ReMe 异步入口；旧同步工厂 fail-closed，本地确定性路径必须显式使用 `run_qa_local_experiment` 或 `create_local_experiment_workflow`。

已验证的本地契约包括：

- ReMe 历史压缩保护当前 PACE 证据，恢复引用逐字校验，token counter 不得修改消息。
- Judge answer 与 L4 safety 均保存可独立重算的输入绑定；晋升门核对题目、答案、上下文摘要、实际提示词摘要、`messages_sha256` 和绑定摘要。
- BM25 与向量检索必须进入固定 RRF；缺通道时服务 fail-closed。
- SQLite history archive 使用内容寻址并复核 UTF-8 内容哈希。
- 冻结 preflight 失败会区分 missing、mismatched、runtime 和 probes；原始历史清单不覆盖。
- `rebind_preflight_inputs.py` 可生成新 revision，保留 supersedes lineage；`--validate-source` 可独立只读验收。默认保留缺失输入并 fail-closed；仅在显式 `--drop-unavailable` 时，才会把不可用路径及原哈希写入 `removed_unavailable_inputs`，用于当前源码候选清单。

最近联合离线回归收集 241 项并全部通过；本轮针对 eval05、只读闭环和协调器的回归套件全部通过，增量审计索引包含 29 项，历史索引 69 项，当前哈希均匹配。依赖元数据已明确声明 benchmark 直接依赖：`httpx`、`litellm`、`openai`、`python-dotenv`、`tiktoken`；setuptools Core Metadata 已验证 extras 条目。

仍未声称正式晋升或临床优越性。历史默认 R4 入口继续因冻结快照漂移 fail-closed；当前 R9 current-source manifest（2033 冻结输入、54 runtime，显式记录 1 个已不可用 pyc）已通过 `--validate-source`，并用显式 `--inputs` 完成 eval05 全量本地预检：规格/计划、50 题离线重建、预算状态机、70/70 历史消息、2033/2033 冻结、54/54 runtime、127/127 probes 全部通过。进一步执行了隔离 loopback 本地闭环：15 请求、6 单元完成、L4 负面安全 final=0、账本封存、原证据库和文本树均未变化；`ValidatedContext`/`CoordRun` 本地跨块契约 28/28 通过。随后完成完整本地协调矩阵：5 块、150 单元、309 请求、600 条选择哈希、309 条消息绑定、50 个配对、19 个故障场景全部通过，异常后停机传播通过；旧 R1 review 与当前源码有 60 条可解释漂移，已独立记录而不阻断 current-source baseline。历史 R6 release readiness 仍仅剩生产 release identity 与完整多块授权认证阻塞，当前 `production_ready=false` 保持不变，R9 不替换默认入口。真实公开 ReMe wheel/全新依赖解析尚未验证；当前离线验证使用仓库 `.venv` 与本机源码/缓存。

下一步实验入口：`independent_semantic_holdout` 仍是未执行草案。只有独立题集冻结并哈希绑定、评分规程与协议锁定、安全评估和授权审阅准备完成，协议审计才会将预注册实验标记为 `execution_ready=true`；在此之前只运行本地契约与回归验证。

事后词面审计显示 head-only 的 12 题均值要点覆盖为 0.6534，对 baseline 的 0.6472 仅 +0.0062，胜/平/负为 1/10/1，gold 来源召回均值均为 0.7083；这是冻结上下文的代理指标，不支持策略晋升。

goal audit evidence hashes 已逐项按当前路径重算并测试；v152 继续使用无环哈希方向：索引绑定目标审计，目标审计不递归绑定当前索引。重建入口 `benchmark/pace_research/rebuild_current_experiment.py` 支持只读预览、显式 supplement 重绑定、实验协议和 validation run 绑定，以及原子写入失败回滚；只读审计重算目标审计的全部证据哈希、来源索引/来源审计/supplement provenance、实际 validation run 账本，并拒绝递归索引引用和潜在联网验证命令。

后续本地迭代：从文档中当前索引/审计/目标版本分别递增，运行并绑定一份新的 validation run；如源码有变，先以 `--refresh-supplement` 生成后继 supplement，再绑定当前实验协议。`--write` 才会落盘，默认只生成只读计划。

R9 current-source lineage 已成为当前绑定：v66 supplement 绑定 R9 manifest，R6 保留为历史漂移证据，不再作为当前源码通过依据。

current-source supplement v96 已通过校验，绑定局部代理指标 frontier 报告、实验前沿注册器、ReMe SDK runtime probe、required_inputs、readiness 输入交叉哈希校验、blocker 分类计数、NFKC 题目文本复用检测、18 项 mutation audit、执行门摘要交叉校验、协议审计器、执行门协议/目标一致性校验、索引生命周期必需项校验、路径安全门、候选预检报告一致性门、重建器、manifest 校验和题目/评分绑定测试；缺失/漂移均为 0。v95 及更早 supplement 保留为历史绑定。

HTTP comparison gate probe 已验证：两方 evidence 和 `comparison_relations_unverified` 经 loopback 与 ReMe 保留，citation 映射成功，但发布门返回 `coverage:comparison_incomplete`，外部请求 0。

loopback HTTP roundtrip probe 已验证：HTTP 返回的 E1/E2、line 和哈希经 ReMe 保持，丢弃 E1 引用 `out_of_range`，保留 E2 的 citation/claim binding 映射，但未路由 coverage 仍阻断发布，外部请求 0。

Async ReMe compaction fail-closed probe 已覆盖 `run_qa` 与 `run_qa_with_reme`：compaction 失败时 generation 与 PACE verify 均不执行，外部请求 0。

ReMe dropped-citation probe 已通过真实临时 EvidenceStore：被丢弃的 E1 引用返回 `out_of_range` 并阻断发布，保留的稀疏 E2 引用正常映射。

ReMe fail-closed probe 已覆盖同步和异步 QA：上下文优化失败时 generation 与 PACE verify 均不执行，外部请求 0。

应用级 QA runtime probe 已通过：`run_qa_local_experiment` 将 ReMe 重排后的 `[2,1]` 证据项同时传给生成器和 PACE verify，发布门按预期执行，外部请求 0。

运行时 label probe 已通过：强制 ReMe 重排后，evidence block、生成提示和 PACE package citation index 保持一致，trace 明确记录 `preserve_package_indices`，外部请求 0。当前代码版本的四臂 v2 重放与既有代理结果完全一致，绑定哈希已更新。

ReMe 上下文绑定审计已覆盖四臂 48 行：canonical `[E1..En]` 标签、anchor/source/text 哈希、ReMe trace、prompt/messages digest 和候选池边界全部通过，外部请求 0。原始 PACE 行号保留为元数据，最终提示编号由 canonical renderer 生成。

当前源码四臂 endpoint reserve 预检已完成：12 个 PRE 问题、48 行上下文，固定候选池和排序，仅改变 head/tail reserve 保护。事后 bootstrap：head-only +0.0063、tail-only +0.0035、head+tail +0.0097 词面覆盖，三者区间均跨 0，gold 来源召回不变；不晋升任何变体。

本轮新增 head-reserve ReMe 上下文预检：固定 PACE BM25+向量 RRF 候选池与排序，对 12 个 PRE 问题冻结 current reserve 与 head-only 两臂，共 24 行、外部请求 0；两臂均经过强制 `ReMeContextOptimizer`，上下文均在 8192 token 内。该结果仅验证可复现的上下文阶段绑定，不包含答案生成或语义质量结论，不晋升任何生产策略。

本轮增量：HTTP PACE 证据项现在序列化并传递渲染后的 `line` 字段；ReMe 上下文优化器遇到缺失渲染行会 fail-closed。旧 R5/R6 清单因源码漂移保持为历史证据；当前 R9 manifest 由 immutable R4 lineage 生成，并以 v66 supplement 绑定新增服务、审阅工具、重建入口、目标证据重算门、provenance 审计、安全命令门、实验协议契约和 ReMe runtime 测试。R9 的冻结、runtime、probes 及 supplement 检查均通过。相关联合回归通过；历史 R4/R5/R6 快照测试继续作为冻结漂移证据，不覆盖或改写。

历史 R9 manifest 与 supplement 绑定保留为来源链；当前源码的可复用验证以当前索引的 supplement 与 provenance 为准，源码变化后必须重新生成更高 supplement revision。

当前验证账本 `pace-local-validation-run-v110.json` 记录四条本地命令全部 returncode=0，并绑定最新协议审计器、holdout 预检绑定能力、实验前沿注册器、ReMe SDK runtime probe 和 ReMe/PACE 回归。

当前源码联合回归报告为 `pace-current-source-regression-v34.json`：当前源码子集通过；审计器拒绝未绑定条目增多和审阅计数篡改，测试版本从状态文档动态发现当前索引；三臂片段回放在新增 `line` 字段兼容规则下 50/50 精确匹配。候选深度 8/16/32 离线扫掠显示 16 的代理差异 CI 跨零、32 反而下降，默认 candidate_limit=8 保持不变。全仓库测试不作为当前源码通过依据：baseline 集合缺少可选依赖，历史 R4/diag02b 测试绑定的冻结源码已漂移；这些失败保持为历史证据，不通过修改历史清单消除。
当前实验索引：`pace-current-experiment-index-v154.json` 汇总最新清单、验证、回归、片段实验、三方案审阅包和盲化审阅工具。当前索引验证为 `pace-current-experiment-index-v154-validation.json`，只读一致性审计为 `pace-current-experiment-audit-v144.json`；两者均为 `passed_local_offline`。

当前检索实现绑定见 `docs/2026-12-03/pace-retrieval-implementation-binding-v1.json`，逐项固定 BM25、overlap bridge、service/search、pipeline、RRF 实现及对应回归测试的 SHA-256；前沿快照 v2 对该绑定执行文件存在性和哈希复核。

新增只读状态审计会拒绝额外未哈希条目、验证计数漂移、语义门不一致和非空漂移列表。claim guard 对相同动作和数值的显式极性反转新增保守复核门；合成反转 16/16 拦截、控制 0/15 误拦；中英双向时间边界极性反转均拦截，AC钟点、孕周否定、序数孕周、not until及不超过时长控制通过。历史回放由 5 条极性标记降为 0 条，但没有独立标签，均不构成语义或临床准确性证明。目标审计更新为 `pace-goal-audit-v154.json`；当前索引验证与只读审计以 v154 产物为准。它们确认当前架构边界、固定 RRF、强制 ReMe 上下文处理、发布门禁和可复现绑定；ReMe SDK runtime probe 明确当前公开 SDK 不在本地环境，真实 SDK 集成保持阻断；语义审阅仍未完成，候选策略不得晋升。

三方案证据审阅包仍为 `pending_review`（648 个审阅项、0 个已完成）；在获得授权的语义审阅前，片段候选不得晋升，词面/来源代理指标仅用于探索。
盲化审阅入口已生成：`pace-fragment-rank-three-arm-blind-review.csv`、`pace-fragment-rank-three-arm-blind-review.html`，解盲密钥独立保存在 `pace-fragment-rank-three-arm-blind-key.json`；不自动填写结论。

本轮补充真实 PACE 验证与发布门的极性集成测试：4 个对照均符合预期。一次 v20 预检期间 LiteLLM 经继承代理尝试获取远程价格表并失败；v23 已强制本地价格表、清除代理变量，并只允许显式登记的 fixture 端口。受控测试确认未登记 loopback 和 Unix socket 均被拒绝。


本轮时间边界极性验证：`NT should be measured but not at 11 weeks` 与相反表述的双向挑战均被 claim guard 标记，匹配负向边界控制不误报。12 项合成挑战为 6/6 拦截、6/6 控制通过；真实 PACE 检索—核验—发布门集成回归通过。新的受限离线预检绑定 supplement v25，150/150 离线行一致，309 步与 70/70 历史重建通过，网络阻断记录为空。首次 v24 哈希绑定因 claim guard 源码变更而被拒绝，v25 已更新并通过；生产就绪仍为 false，语义审阅仍是 0/648。


本轮精确率实验：历史回放显示数值极性启发式会把“肾脏不可见”误关联到3点钟方向，也会把“未在孕早期确定”关联到孕周数字。将数值极性收窄为直接否定数值/时间位置的局部形式后，原50题回放中的5条新增标记降至0；动作级和“not at 11 weeks / 不在11周”时间反转仍保留。18项合成挑战中8/8反转拦截、10/10控制通过；真实发布门集成回归通过。v26受限离线预检150/150行一致、309步通过、70/70历史重建、外部请求0。该结果仅为启发式精确率探针，不证明语义正确率；语义审阅仍0/648，production_ready=false。


精确率对照见 `pace-claim-guard-temporal-variant-comparison-v1.json`：同一冻结50题/100系统输出在 v25 的5条极性标记降至 v26 的0条；16/16 合成反转仍被拦、15/15 控制无极性误报，未改变历史回放的未引用声明、数值缺口和需审阅数量。该对照没有独立语义标签，只支持继续收窄启发式规则，不构成准确性或安全性提升结论。


时间边界变体实验：新增英语 during week 11 / in the 11th week / 11+0 weeks 与中文第11周等双向反转挑战，31 项套件中16/16反转被拦、15/15控制通过；六个 v26 曾漏检的精选变体本轮全部检出。50题/100系统历史回放仍为0条极性标记。v28 补充清单覆盖当前 claim guard、挑战器及集成测试，受限预检再次通过。该结果是有限表达覆盖验证，不是广泛语言召回率、语义准确率或临床安全结论。


检索门限实验结果：在50题开发集上，agreement<0.15 的纠偏臂词面增益为 +0.0257（17题，CI [0.0026, 0.0567]），但固定 0.15 门限在12题 PRE holdout 上整体变化 -0.0003、触发子集 -0.0004。该信号未稳定复现，因此不引入 CRAG 门限；固定 RRF(k=60)、candidate_limit=8、PACE 检索/核验和强制 ReMe 上下文流程保持不变。完整证据见 `pace-frontier-gate-holdout-current-v1.json`。


答案级发布门实验：冻结的12题 frontier 答案重放现已使用 PACE 默认 `safety_required=true`，不再把离线核验误当作可发布。12/12 返回 `safety_pending`，`service_publishable_count=0`、`publishable_count=0`，全部阻断原因为 `verification:not_publishable`；其中 claim binding 7题通过、5题需复核，但任何一项都不能绕过未执行的安全 Judge。


发布阻断原因诊断已细化但不改变门禁结果：重放产物按“claim binding → citation/version → safety”优先级记录可行动阻断原因。12题答案当前均为 `safety:safety_pending`，5题另有 claim binding 问题；最终仍 0 可发布。联合聚焦套件实际收集91项，之前回归文件的45项计数已由本轮回归修订更正。


多阻断诊断结果：12题重放仍全部因 `safety:safety_pending` 阻断；4题同时存在数值/边界绑定缺口，1题同时存在无引用/无引用映射。报告保留首要阻断原因与全部门计数，未改变发布策略或 `publishable_count=0`。


发布门矩阵实验：100个本地合成状态组合同时经过 ReMe gate 与 AnswerWorkflow。两入口零不一致；`unknown_relations` 仅在 citation mapped、claim binding 通过且 safety_checked 通过时允许，stale_only/current_unavailable 始终阻断，安全 pending/skipped 在必需安全模式下始终阻断。该矩阵验证契约一致性，不代表语义或临床正确性。


混合版本比较门禁修订：旧/新双方都被引用时，`mixed_comparison` 仍可作为比较材料返回，但 deterministic verify 不再把它视为可发布版本状态；必须通过语义审阅后才允许晋升。旧条款 `stale_only`、替代项不可得 `current_unavailable` 继续阻断。100组合矩阵与真实 EvidenceStore 集成反例均通过。由于当前源码漂移，直接从 immutable R4 生成 R9 manifest，并显式记录 1 个不可用历史 pyc；R9/v37 预检通过。


版本阻断诊断已细化：`verification_block_reason` 及 ReMe gate 对一个字段完整、引用映射成功、claim binding 通过、但版本状态为 `mixed_comparison` 的拒绝，明确返回 `version:mixed_comparison`；发布仍被阻断。矩阵通过100种组合，R9/v38预检通过。


混合版本探针已独立固化：旧条款单独引用为 stale_only；旧/新双方引用但回答只重复旧结论，以及明确比较两方，均为 mixed_comparison 且 service_publishable=false。三种场景均无模型请求。


比较覆盖门禁修复：当检索双方均入选但比较关系为 `comparison_relations_unverified` 或 `comparison_unknown_metadata` 时，ReMe 发布门返回 `coverage:comparison_incomplete`；缺少比较方仍要求逐项精确确认。该规则不影响普通非比较问答。R9/v40 预检通过。

实验协议生命周期 v1 已绑定当前索引：三项已有结果标记为历史事后探索；新增 `independent_semantic_holdout` 仅是预注册草案，计划至少冻结 50 道分层独立题目。审计器现要求独立题集路径/哈希、预注册锁路径/哈希、语义与安全评分方法及 rubric 哈希、结果与审阅证据哈希均可重算；不完整记录不能取得执行或晋升资格。当前草案 execution_allowed=false、无结果绑定，协议审计为 `passed_local_offline` 但 `execution_ready=false`。完整闭环合成契约通过正向测试；真实题集、授权评分规程及独立安全评估仍未提供。

独立 holdout 候选预检已对现有 `benchmark/qa/dataset/sample_questions.json` 执行：结果为 `blocked_local_offline`，原因包括非独立 split、候选路径复用和题目 ID 与历史数据重复。该拒绝报告已绑定当前索引；它证明当前本地数据不能冒充独立留出集，不能使草案进入执行状态。

索引语义校验已补强：当前审计不只验证 holdout 预检和执行门的路径哈希，还验证 artifact 类型、离线状态、执行关闭和未执行字段；把协议文件替换成这些条目会被拒绝。

本地 holdout 候选盘点见 `../2026-12-03/pace-holdout-candidate-inventory-v1.json`：5 个候选均不满足独立 holdout 条件；30 题条件变体和 6 题安全草案均不足 50 题且未标记独立 split，历史 12/50/62 题与已有数据复用。此盘点不认证语义或安全质量。

真实 service/search 分面回放 v4 使用 cases SHA 匹配的 v33-r2 cache；回放器在建索引前 fail-fast 校验 cases 和分面覆盖。结果 50/50、source recall 0.95、词面 claim overlap 0.8851；它仍是无答案生成/Judge 的开发集代理，详情见 `docs/2026-12-03/pace-service-facet-replay-current-v4.md`。

新增 v5 当前实验前沿注册器：`docs/2026-12-03/pace-experiment-frontier-registry-v10.json`，按无环哈希策略绑定 v146/v136，当前 v147 索引引用该快照 绑定当前真实资源 BM25-only、vector-only 与 BM25+vector RRF 三臂配对对照。代理结果显示 RRF 相对 vector-only 的选中词面覆盖和来源召回区间为正；相对 BM25 和逐题最佳单通道不支持稳定优势。该证据不支持 SOTA 或生产就绪。

三臂 BM25/vector/RRF 对照新增产物级完整性测试 `tests/test_service_facet_channel_comparison_integrity.py`：逐题核对当前真实 service replay 的 RRF candidate pool、最终 selected anchors、source recall 与 claim overlap（按报告精度比较），防止保存的对照报告脱离实际 service 轨迹。

最新 v149 readiness 摘要为 `docs/2026-12-03/pace-experiment-readiness-summary-v4.json`：协议和 mutation resistance 通过；独立题集、预注册执行门、语义/安全审阅仍是阻塞项。

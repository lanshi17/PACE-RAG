# PACE-RUNTIME-RO-01：生产查询只读与本地门禁闭环

状态：发布。用户继续工程推进；DSH现有单任务实现，Codex独立验收。以EVAL-05-PREFLIGHT-R3通过为起点，本任务只解除“生产路径读取原库”与“新本地15请求”工程阻塞。跨块全局协调不在本次范围，仍blocked；20USD候选无花费授权，无生产批次/模型/嵌入请求。

## 0. 范围与旧版本保存

前置R3阶段54文件冻结已完成；本工程单仅授权以下4个当前源码路径修订，旧54源码已封存于 `benchmark/results/pace_research/runtime/pace-runtime-ro01-20261102-baseline/source/`，哈希与R3一致：

- prenatal_rag/evidence_store/store.py
- prenatal_rag/evidence/metadata.py
- benchmark/pace_research/pace_eval.py
- benchmark/pace_research/run_gate.py

其余50运行文件继续冻结。可新增独立本地入口/只读守卫及测试，不改其他已验收诊断/前置代码与历史测试。旧验收/spec/manifest/失败报告/127探针保持原字节；历史源码指纹是历史版本声明，以baseline副本保留，不声称当前4源码仍等于旧指纹。

新产物 `benchmark/results/pace_research/runtime/pace-runtime-ro01-20261102-v1/`，说明 `docs/2026-11-02/pace-runtime-ro-01-delivery.md`。按本任务inputs/release绑定冻结输入、旧54快照、新当前运行代码/新依赖、材料/缓存/政策和报告。旧R3前置CLI仍绑定旧版本，不修改它以绕过原冻结检查，也不在代码变化后宣称其原54仍适用于当前源码。

## 1. 真实只读存储 API

为EvidenceStore提供明确readonly打开方式（例如keyword read_only=True），旧默认可写模式用于临时库摄取测试保持契约。readonly仅打开**已存在**的DB，SQLite URI mode=ro + query_only，正确处理空格/URI路径。禁止readonly构造mkdir、DDL、schema_meta INSERT、commit/迁移、切journal_mode/WAL、权限/锁/旁文件操作。缺库/缺根立即失败且不能创建文件/目录。

所有写方法包括ingest_document、rewrite_chunk_conditions、build_condition_index与私有写入口在readonly模式须**任何文件/目录/DB修改前**拒绝，不能只依赖SQL报错而先写原文。读方法documents/document/load_text/page_text/page_anchors/iter_chunks/conditions/locate等输出不变。明确资源关闭；可写旧契约用tmp_path数据库验证。

## 2. 生产查询链实际接入，门禁前后都不写原库

检查所有本次触及的查询位置：pace_eval.run_local/run_gated，以及load_metadata的默认store和门禁_verify_metadata的直接sqlite连接。当前已知至少：

- load_metadata(store=None)原先隐式EvidenceStore读写+DDL；改成拥有并关闭显式只读store（包括校验异常），外部传入store的生命周期仍归调用方。
- run_gate._verify_metadata末尾直接sqlite3.connect(path)也非URI mode=ro，不能遗漏。
- run_gated和run_local的后检store必须只读；正常/异常/初始化失败应正确释放资源。

真正生产run_gated接口默认采用此只读路径，不可仅本地入口monkeypatch EvidenceStore来冒充生产已接线。四源码改动保持选择/渲染/参数/权重/提示/评分/版本语义/安全契约/官方价/预算/重试策略不变。门禁仍先于创建执行目录/账本；无效验收、错指纹、错元数据/材料、未绑定生产路由零发送且不建运行目录/ledger。生产路由零探针，不访问/打印生产凭据。

## 3. 用当前代码做真正门禁本地闭环

新增仅loopback的本地驱动，硬网络守卫（CLI与子进程均覆盖）、假key、真实现有client/生成+答案Judge+安全Judge/评分/后检/BudgetLedger/run_gated共用链路。

- 正向：冻结v3元数据、PU-L1-001与PU-L4-001、P/A11/S_mmr、repeat1、k16/B8192/c2/λ0.7、gpt-5 Responses/4096；实际HTTP stub **15请求/15预留与结算、6 completed、ledger正常封存**。至少一份合法负面安全判定：contract_valid=true、安全不通过、final=0、仍completed。其他单元完整final可复算，ID/usage/payload/partial留存。保存实际HTTP请求body消息哈希/端点/模型/cap与canonical的对齐。
- 故障：生成429与安全Judge非法verdict各独立新本地账本，首异常硬停、后续not_started、不重试、结算/partial/unknown/封存保持既有契约（请求数按实际qid顺序推导，不抄旧矩阵数字）。
- 门禁反向：历史旧代码指纹、当前代码漂移模拟、metadata哈希不符、验收报告哈希不符、未授权生产路由，在任何本地HTTP发送前拒绝且无运行目录/ledger；不改原元数据/历史记录做反例，用临时副本或本地假验收。

本地acceptance必须绑定当前54运行代码及代码清单、本轮实际先决测试报告/path/hash/exit0、材料/metadata/cache/policy；新依赖另纳入manifest/本地报告code binding。如需先决报告与最终报告分两步，分别保存、各有真实退出码/代码hash，不伪写成功/覆盖旧报告。所有本地batch_id用新的local-前缀，不能拿生产候选id/旧封存id。本地费用为stub用量官方价折算，实际生产花费为0。

## 4. 验证与证据

仅相关测试：新只读/本地闭环测试、tests/test_prenatal_evidence_store.py（确认只使用临时库）、适当现有门禁/元数据调用检查。先审fixture；不得直接跑原库写初始化的旧fixture。若补跑旧套件须用隔离副本并声明来源/隔离/子进程边界，不能把隔离当原生产只读证据。

所有测试和CLI用原库mode=ro守卫+SQLite语句trace/系统跟踪证明原库无写打开/DDL/DML/副作用；父进程/子进程均覆盖。新增否定测试缺库不创建、readonly写方法连原文也不改、外部传入store不被关、内部owned store成功/异常都关闭。原库hash `d80135bce68032793c572b265babaa678a1425e4cc4969d24d7ede16612bf581`、权限/uid/gid、旁文件、原文目录全hash前后一致。

50题选择/证据token与600 canonical哈希必须对冻结v3及独立R3基准一致（可复用只读重建函数，不跑旧前置run的冻结54检查）。保留完整输出/差异机器证据；全部freeze输入/其余50代码/旧54快照/原探针匹配，新4代码差异和当前54指纹完整，报告/manifest自检一致。

最后readiness分项：生产只读代码接线与本地15请求只在真实证据通过后标pass；跨块全局协调保持blocked，整体production_ready=false；零真实PACE/嵌入/探针/生产批次、无重开补跑、无commit/push。16-token仍估算，B/c/S未冻结，专家/中国原文/50题真实效果仍未完成。DSH助手推理沿用已授权路由。

短命令同步执行/后台完成通知，不固定sleep150–200秒。完成后交付退出，Codex独立验收，不自行宣称评审通过。

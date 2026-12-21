# PACE-EVAL-05-PREFLIGHT：50题分块执行包与发布就绪审计

状态：已发布，仅离线/本地前置。DSH 实现，Codex 独立验收。依据 [DIAG-02关闭记录](pace-diag02-closure.json)及其 candidate-protocol.json（SHA256 4f54c76a5d917d44c3f4559715b45fd58724c4176427dc984d877dc995e05921）。**本任务不授权 US$20 支出，不创建生产验收/账本，不发送 PACE 生产请求。** DSH 助手沿用现有供应商/单任务/MCP授权。

输出新目录 `benchmark/results/pace_research/eval/pace-eval05-preflight-20261102-v1/`；说明 `docs/2026-11-02/pace-eval-05-preflight-delivery.md`。只允许新增独立 `benchmark/pace_research/eval05_preflight.py`、其必要新离线依赖和 `tests/test_pace_eval05_preflight.py`。已验收54生产文件、诊断代码/测试、旧产物、全部probe与持久副本保持。不要改选择/提示/评分/gold/元数据/价格/预算语义，不提交推送。

## 1. 可复核的固定执行包

加载实际冻结candidate协议，不复制一个手填总数冒充计算。从其固定50题、3臂、repeat1、L4安全清单生成150单元调度和309步骤计划，题→repeat→P/A11/S_mmr串行，块顺序B1…B5，每块10题、60/60/60/60/69步骤。每步给唯一逻辑键、类型、前置步骤、块/题/臂/repeat；禁止漏安全Judge/重复/跨块重叠。已有EVAL04结果不填入新实验，不生成“预期分数”。

输出总规格草案、5份块规格草案、固定分析协议及文档/代码/材料/cache/policy/v3 sidecar指纹。生产batch_id统一null，production_authorized=false、executed=false，不写生产acceptance。可有独立proposal_id但不得拿它发送。值按原协议：gpt-5/Responses、4096、k16/B8192/c2/λ0.7、16余量仍估算；路由仅作为待审字符串https://linxi.chat/v1，不解析域名/探针。

全局额度候选20 USD，块额度保持3.883495×4+4.466019=19.999999，报告1微美元舍入余量，不偷偷提升额度。所有金额用有限非负Decimal校验，不接受NaN/Inf/bool；重复、错题/错安全身份、arm/repeat/请求数/块序/额度算术变化均拒绝。

## 2. 当前输入下的50题离线重建

用现有eligible_pool、v3元数据、同一三臂选择/装包生成150条上下文结果、完整canonical消息哈希和每步计划绑定。逐字节对比EVAL04前置的冻结v3 offline/per_question.jsonl、summary.json；若输出格式不同，另明确逐字段等价比较，不能假称逐字节一致。预算最大≤8192，版本计数886 unknown+76 superseded=962，目标/选择不调整。

生成token可按完整已知消息计算；答案/安全Judge输入未知，标lower_bound或runtime_required，不能填空答案估算当真实预留。实际发送前生成预留完整输出cap；Judge在生成后、发送前按实际完整消息动态预留。区分预估下界、候选额度、真实预留。

## 3. 跨块预算/停机契约的可执行验证与能力审计

只实现离线验证/纯状态模拟，无生产发送入口。演示：B1正常关闭→B2可被单独发布；B1未知结算→全局保留未知预留、所有未开始块停止；预算不足发送前拒绝；已关闭块不可重开；不能借新block回收旧未知预留/重试旧单元。每条状态变化有原因与可复算占用；未知费用时总费用null，不用0。

**不要把模拟器写完说现有生产runner已支持全局跨块协调。** 逐项审查实际run_gated/BudgetLedger能力：它是否只管单账本、外层协调是否尚缺、哪些机制需要后续集成；缺口显式列required_before_release。当前54文件冻结，不能本轮悄悄改生产协调器。

## 4. 冻结库阻塞与本地证据

先用SQLite URI mode=ro核查DB/schema/hash/sidefiles和已有探针。原库仅允许mode=ro，不构造会DDL/迁移/写库的EvidenceStore，不改权限、不解冻、不删旁文件、不释放别人的锁。必须审查生产run_gated仍构造EvidenceStore的写初始化风险：字节未变不等于真只读。不得通过本地patch“证明生产已具备只读保证”。

可以用本地隔离fixture（新local ID、假key、127.0.0.1、缓存资产、硬外网guard）验证非L4+L4三臂15请求/6completed，含合法负面安全final0。若需隔离DB副本/readonly测试适配，显式保存测试接缝/代码哈希/副本来源/差异；原库不写，并将production_readonly_ready=false且列集成缺口。若不加接缝无法在安全边界内运行，明确local分支blocked与具体依据，不能绕过冻结库约束。该限制不阻止完成其他离线交付，也不把未做本地当通过。

新前置模块无real模式，不读取生产凭据；生产草案交给真实门禁必须发送前拒绝，out目录/ledger均不创建。正向本地若执行，验收绑定实际当前54代码+新模块+材料/v3/本轮不可变报告，不能只把旧报告改名充当新结果；阶段报告先完成再引用，不覆盖。

## 5. 历史16-token余量审计（只读，非标定）

从原始EVAL04 64笔与LIVE02等可核对历史记录，按请求类型对齐保存的预留输入、实际usage输入、消息哈希；输出逐笔差值、缺失/不可对齐原因、分位/范围/样本分母。不能把本地stub usage当真实校准，不能倒填unknown。若无法从保存消息独立复算，则标not_reconstructable，列缺的字段。无论观察结果如何，16-token仍估算；不调余量，不声称已建立未来请求的充分上界。

## 6. 验收与交付

独立可执行CLI：`--protocol <frozen candidate> --out <new dir>`，先校验全部输入/协议和目录冲突；非法协议非零退出、零有效输出。缓存资产、硬网络阻断；入口没有模型sender或生产real路径。候选协议数据仅在评估层使用，不进入选择逻辑。

测试以以上非平凡错误/不变性为主，新测试不得依赖当前交付已存在。最终代码下运行相关回归（项目.venv，禁pyc/pytest缓存；故意触网guard可单独），保存退出码/命令/完成时间/代码哈希；失败记录另存。manifest登记输入/输出/代码/报告及复现命令，核对历史/54生产代码/DB/原探针前后不变。

交付至少：spec草案与5blocks、150-unit schedule、309-step plan、analysis-protocol、offline/与等价比较、budget-stop-matrix、production-capability-audit、margin-history-audit、freeze/probes、当前报告、release-readiness.json（逐项pass/blocked/unknown及原因）、manifest。

完成标准是前置材料可复现、约束有真实反例、发布阻塞诚实可定位；**不要求把现存生产缺口伪装为已完成**。只有Codex独立验收后才能发布后续必要集成任务或具体付费批次。专家、中国原文、50题完整真实评估、余量标定继续未完成；B/c/S不冻结。旧批次不重开、不补跑，PACE生产/嵌入请求0，无生产路由切换。

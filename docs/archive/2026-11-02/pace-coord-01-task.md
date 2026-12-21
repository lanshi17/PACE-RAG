# PACE-COORD-01：持久化全局预算、跨块硬停与完整本地开发评估

状态：发布。用户要求“继续迭代直至完成全部”；DSH经现有单任务/MCP桥接实施，Codex独立验收。以RUNTIME-RO-01最终通过及EVAL05-PREFLIGHT-R3为基线；本任务关闭跨块工程阻塞并跑完整本地50题。不得把本地结果称作真实模型效果或309真实响应。

## 1. 授权范围与冻结

仅允许修改现有`benchmark/pace_research/pace_eval.py`、`benchmark/pace_research/run_gate.py`，新增协调器/全局账本/仅loopback本地驱动与相关新测试。旧54源码已另存本任务baseline；其余52运行文件、已验收runtime driver/test、全部历史产物/原探针/测试/说明不改。尤其BudgetLedger、官方价、qa_unit、选择/渲染/评分、EvidenceStore/metadata不改。若发现真正需要额外源码，先给证据，不擅改。新运行依赖须进入新CODE_FILES或新增源码绑定；老验收因版本变化应被拒，旧54副本保留，不能改旧清单迁就。

读本任务release与input清单、RUNTIME最终验收、候选协议（diag02br3 candidate-protocol，sha 4f54c76a…）、只读preflight的GlobalBudget状态语义。不要改已验收preflight/诊断代码，也不要运行旧preflight.run绑定旧54；可调用纯只读重建函数。

新交付`benchmark/results/pace_research/runtime/pace-coord01-20261102-v1/`，说明`docs/2026-11-02/pace-coord-01-delivery.md`。所有实际本地批次`local-coord01-...`唯一，目录已存在即拒绝；试验用repo/tmp唯一目录（工具/tmp隔离），失败保留另新版本，不删目录、不覆盖封存、不复用ID。prepare完整再执行，结束交付供独立验收。

## 2. 真正持久化协调，不仅调用离线模拟

新增有不可变运行清单、块注册表与可回放持久账本的公共协调入口，驱动调用真实run_gated，不用monkeypatch替换请求客户端/本地账本/评分或靠读取最终units才声称发送前扣占。可为run_gated增加显式可选协调接口，现有无协调参数的单批契约保持。全局账本以Decimal或等价精确金额计量，和本地逐笔关联（global handle、block/batch、qid/arm/repeat/kind、local reserve_seq、消息摘要）。

每次真实发送前须同时取得全局与块内预留：全局落盘成功优先于发送，所有上限（全局金额/请求数、块金额/请求数、固定单位顺序/唯一性）当场校验；任何预留失败不发送。顺序由冻结协议声明，后块只能在前块正常封存后开始；不能跳过失败块续跑。

两个持久存储不能假装原子：全局预留成功而local reserve失败，保留全局占用并硬停；local结算成功而global结算写失败，仍保留足额global pending/unknown并硬停，不能回收或双记。持久化含flush/fsync、进程锁/等价原子扣占，禁止并发超额。损坏/截断journal、清单漂移、写失败均fail-closed，可只读重放取证，但无自动恢复发送。

全局占用=pending+known+unknown；实际已知金额替换原预留（包括上界成本标签），usage未知保持原预留占用，绝不清零/新块回收。总费用只要有未结算或未知即为null；已知部分与已知上界标签独立保留。未知handle、重复结算、非法金额、超预留、重复请求键必须拒绝并全局硬停；已知超额实付不得丢弃。结算仍保留sent三态、真实HTTP来源证据、usage/ID/模型/端点。

首异常包括生成/答案Judge/安全Judge、usage缺失、解析失败、结算失败、超预留、评分/partial/报告写失败。停止当前及所有未开始块，未来调用不允许再reserve/send；记录不启动原因，保留已完成单位与所有占用，协调运行及已启动块封存。合法负面安全质量判定仍completed/final0，不是基础设施异常，不触发全局停机。

同一已封存协调运行不得通过换out_dir/改caps/新process复得额度；公开入口绑定不可变运行身份与登记位置，并在创建运行目录或HTTP前拒绝身份/路径/协议漂移。只读回放不是续跑。结束后封存不可重开，缺失closed标记不应让有异常或pending的历史运行自动恢复。

## 3. 规格与门禁

全局固定spec包含run_id、各块batch_id、顺序/题序/arm/repeat、请求计划、各块cap、全局cap、官方价、当前代码清单与材料/metadata/cache/policy、先决测试报告绑定。所有块先完整验证，再创建协调执行目录/账本和首个发送；不能先发B1才发现B5不合法。309请求/150单位/五块60+60+60+60+69与预算20候选协议只用于本地假key折算，不变成花费授权。

门禁反例至少：坏后块spec、旧代码指纹/新增依赖漂移、metadata/report hash、全局cap或块cap非法/不一致、重复题或请求键、未绑定生产路由。整个公共入口拒绝须零执行目录/全局及本地账本/HTTP。生产路由本任务一律无发布身份，零探针；不可提供绕过接口让本地coordinator对生产发送。

## 4. 本地闭环与异常证据

复用已验收硬守卫保护原库树、外网DNS/connect/sendto、禁止未保护子进程，允许HTTP线程；假key只loopback。原库URI mode=ro/query_only，原文/DB/stat/旁文件不改。CLI和相关测试外层strace -f/SQL trace存证。环境显式local成本表、PYTHONDONTWRITEBYTECODE=1、TIKTOKEN_CACHE_DIR=diag02ar3-20261031-v1/runtime/tiktoken-cache；不下载tokenizer/探针。

A. 小闭环：两个块分别PU-L1-001与PU-L4-001，三臂repeat1，k16/B8192/c2/λ.7，gpt-5 Responses4096，冻结v3；15实际HTTP/15全局预留/15本地预留/15双结算/6completed，合法负安全final0。全部global↔local↔实际body↔canonical可逐笔核对；两个块和全局封存。

B. 正式完整本地：冻结候选50题五块，三臂150单位309实际HTTP、309双预留/双结算、150completed，块计划60/60/60/60/69，封存；不要只生成计划冒充请求已执行。完整评分与安全使用真实客户端+stub/现有链。150选择/token及600 canonical哈希与已验收独立基准保持，输出跨块统一paired-analysis（只完整三臂配对，Holm两比较统计族全程不重置）。标签为stub接线数据，不能推断PACE优越性。

C. 独立新小账本反例：生成429、答案Judge非法/usage缺失、安全Judge非法/usage缺失、全局预算/块预算拒绝、未知费用/未知发送携带、超预留、local reserve失败、global预留写失败、global结算写失败、partial/评分失败；全部首异常停当前及后续块，后块无HTTP且不创建本地ledger，known/pending/unknown可复算。可把纯状态/持久化用例与HTTP用例分开，但不能以纯状态模拟替代真实hook接线。另覆盖journal重放/损坏、未知/重复handle、并发扣占、封存/换目录拒绝。

报告每个场景的真实HTTP数、全局/本地事件数、completed/not_started/block状态、全局金额三部分及null总额、首次停机原因、封存结果。先决报告绑定当前运行源码及driver/guard/tests hash、真实exit0，最终另存。manifest自检所有输出/源码/报告及冻结范围，禁止事后改hash假装当时测试当前代码。已有通过未改路径无需反复跑旧全套。

## 5. 完成与后续

本任务可使跨块工程能力pass；是否通过由Codex独立验收。交付同时提供剩余总清单的客观状态：50题真实开发评估仍需新固定批次与额度授权；真实中国原文和版本/冲突双方依据、专家审核、16-token标定与B/c/S冻结不得假称完成。准备后续可审固定候选spec但不建生产账本/不发送，不凭“完成全部”扩大既有付费授权。

零PACE生产模型/嵌入/探针/付费批次，20USD未授权；DSH助手推理沿用已授权Qwen路由；无commit/push。保持历史所有失败/封存记录，不删除探针，不解冻原库。短命令或job_output完成通知，不sleep70/80等待。

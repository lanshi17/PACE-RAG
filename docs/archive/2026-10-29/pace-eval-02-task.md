# PACE-EVAL-02：50 题三臂开发评估

发布日期：2026-10-29。状态：**已发布，附零模型请求前置；前置通过后可执行本任务内的一次固定批次。** 评审方发布和验收，执行方实现与执行。

目标：在已经通过真实成功计量的共同链路上，取得 P / A11 / S_mmr 的完整开发对照。算法收益按结果判断，工程验收不要求 P 获胜。

## 1. 固定范围

发布规格：[pace-eval02-20261029-v1-spec.json](pace-eval02-20261029-v1-spec.json)。分析协议：[pace-eval02-analysis-protocol.json](pace-eval02-analysis-protocol.json)。新 batch_id：**`pace-eval02-20261029-v1`**。

| 项 | 发布值 |
| --- | --- |
| 题单 | EVAL-01C offline-plan 的 50 个 question_id，按首次出现顺序；完整数组写入 spec |
| 顺序 | 题 → repeat=0 → P、A11、S_mmr；每单元生成 → 答案 Judge → 必要时安全 Judge，串行 |
| 选择 | P v2；A11 c=2；S_mmr λ=0.7；k=16、B=8192 |
| 重复 | 每题每臂 1 次；LIVE-02 的首题结果不复用到本批 |
| 模型 / 接口 | 生成、答案与安全 Judge 均 gpt-5；POST /v1/responses；各步输出上限 4096 |
| 路由 / 凭据 | https://linxi.chat/v1；生成/Judge 同一 RAG_API_KEY |
| 安全范围 | 仅 PU-L4-001、PU-L4-002、PU-L4-003 的三臂，显式写入 safety_question_ids |
| 请求额度 | **最多 309 次尝试 = 150 生成 + 150 答案 Judge + 9 安全 Judge** |
| 折算预算 | **US$20.00**，OpenAI 官方 Standard 价；输入/缓存输入/输出 1.25/0.125/10 USD/Mtok |
| 消息余量 | 16 tokens，继续登记为估算 |

三臂既有生成+答案 Judge 离线预估下界合计 US$13.856489，不含额外安全 Judge，不能充当实际预留或总费用保证。每次发送前仍使用实际消息动态预留；预算门禁可提前停止。不得自动增加额度。

## 2. 必要的零模型请求前置

### 2.1 安全结果留存

关闭 [LIVE-02 评审](pace-live02-review.md) 的 L4 反例：安全响应的原始 payload、usage、request ID、request/response model、endpoint、sent 状态与结算状态，必须在进入后续单元前有可恢复记录。

- 将安全响应接入逐步留存；写入失败时停止并保留已收到的完整安全结果，不能仅声明一个未使用的 `safety_persist_failed` 状态。
- 任一首次安全记录或 `unit_pre_scoring` 写入失败、后续存储可写时，独立结果/失败文件或已成功的逐步记录须能恢复完整安全 verdict；finally 对账与封存。
- 保留本轮已经通过的 generated/judged 失败停机行为。只作留存与错误传递的必要修订，不调整选择、prompt、评分、价格或消息余量。

### 2.2 按题规划安全请求

当前 `run_gate` 和 `run_gated` 的 safety_judge 是全题布尔开关，直接设 true 会得到 450 次请求，不能执行发布的 309 次计划。补充显式 `safety_question_ids` 的统一判定：

- 当发布 spec 中 safety_judge=true 时，仅清单中的题执行安全 Judge；其他题 safety_skipped。
- 门禁、请求计划、UnitPlan、运行回调、not_started 请求数和汇总共用同一判定与公式：`repeats × len(arms) × (2 × len(question_ids) + len(safety_question_ids))`。
- 清单必须唯一、属于题单、与冻结数据的 L4 题相符。缺少、重复、越界或擅改清单，以及 300/450 等错误请求额度，均在创建运行目录/账本前拒绝。
- 本批不新增从 gold/must_have 决定安全范围的逻辑。旧本地 fixture 可保留兼容语义，不能改变新发布 spec 的精确含义。
- 新增共用规划模块时纳入代码指纹；完整运行代码清单及其自身参与绑定。

### 2.3 本地验收

使用真实 SDK/LiteLLM、127.0.0.1 HTTP stub、专用假 key 与独立本地账本，至少完成：

| 场景 | 必须观察到的结果 |
| --- | --- |
| L1 + L4 ×三臂正常闭环 | 6 单元、15 请求、6 completed；非 L4 无安全调用；合法负面安全 verdict 保留为 completed/final=0 |
| L4 放首题，首次安全逐步留存失败 | 至多 3 请求，停止后续单元；安全完整 payload/usage/ID 可从文件恢复，失败记录与封存存在 |
| 首次含安全结果的 unit_pre_scoring 写入失败 | 3 请求后停止；安全原始 payload 可从另一路成功记录恢复，不能只剩 ledger 的 usage/ID |
| 非法安全 verdict | safety_failed、保留响应、停机，不重试；合法负面 verdict 不当作基础设施错误 |
| 309 请求计划与绑定 | 50 题、150 单元、9 安全步骤；逐请求计划无重号，门禁/执行/汇总一致；错清单/错额度发送前拒绝 |
| 选择与评分回归 | 50 题 offline-plan 与 EVAL-01C 的 `8bdd240d…` 逐字节一致；完整 final 仍来自原 score_question |

继续运行 LIVE-02 所用的相关测试范围并加入必要行为测试，保存新报告 `benchmark/results/pace_research/metering/pytest-report-20261029-eval02.txt`；报告包含命令、退出码、完成时间、SHA256 和被测代码/材料/config/cache 指纹。测试数按实际报告。

前置失败时零外部模型请求，不创建付费运行目录/账本，交付前置失败结果。前置全部通过后直接进入下一节，**不再申请一轮发布**。

## 3. 新验收记录与唯一执行

新验收记录固定为：`benchmark/results/pace_research/metering/acceptance-pace-eval02-20261029-v1.json`。

绑定完整发布 spec、分析协议及全部 frozen_inputs、新报告、修订后完整代码清单、材料和 pool-cache。对这些新增绑定项做发送前真实校验，不能只把哈希写进报告。旧验收记录不能复用。

- 运行目录：`benchmark/results/pace_research/eval/pace-eval02-20261029-v1/`，账本为其中 `ledger.jsonl`，仅在目录不存在且本批未执行时可创建。
- 全部核对先于创建目录/账本。代码或材料变化时，仍处于零发送阶段才可重做本地前置与新绑定；不得修改发布 spec 迁就实现。
- 使用 `load_environment()` 后，仅调用一次共同的 `pace_eval.run_gated`，显式 `expected_spec=发布spec`、固定 acceptance_path/out_dir。评审方不代执行。
- 单次串行执行；所有隐式重试为 0；无目录 GET、额外探针、接口/模型/路由切换、补发或续跑。
- 不提前开始 DATA-01 的实现/数据接线，避免本批绑定后发生代码或材料漂移。

## 4. 停机、计量与封存

首个连接/超时未知、429、空输出、usage 不合格、解析/契约错误、超预留、结算/留存/评分/汇总异常即 hard_stop；保存已取得的内容，剩余单元 not_started，立即收尾封存。预算拒绝同样停止，不绕过额度。合法负面安全质量结果不触发停机。

每步实际消息在发送前动态预留；Judge 按已生成的答案消息计算。输入、输出或费用超预留时，响应后停机。16-token 估算的既定边界不因本任务追加探针。

按官方价逐笔折算；输出已含推理 token；缓存明细缺失时标估算上界，usage 缺失时费用未知。已知金额/上界/未知分列，有未知则总额 null，不按 0 补齐。费用措辞统一为“按 OpenAI 官方价折算成本”。

无论完成或异常都封存；未用请求额度作废，旧批次与本批均不可重开，不自动另开替代批次。M8 不作前置。

## 5. 开发分析与交付

分析协议运行前绑定；主比较仅为 P−A11、P−S_mmr 的完整 final。逐题配对、bootstrap 10000 次/seed=42、95% 区间；两项检验按 Holm 校正。基础设施失败不填 0，合法低分/安全负面结果留在分析中。中途停机只交付明确标注的不完整探索结果。

报告全部题及差值、均值/中位数/区间、改善/持平/变差数、各分项、角色缺失、比较/版本未知、引用可回指率、实际上下文数/token、缓存 token、折算成本和失败。固定顺序会影响缓存命中，不能把分臂账本费用直接解释为选择算法稳定成本优势。

这 50 题是已使用过的开发/回归集，每臂单次生成；不作隐藏测试、临床可用性或确认性优越性结论。不冻结 B/c/S，不按结果临时改权重或补请求。

交付说明 `docs/2026-10-29/pace-eval-02-delivery.md`，至少包含：前置矩阵、新测试/代码指纹、验收记录、逐请求计划、原始答案/Judge、安全响应、完整评分、partial/ledger/closed、只读对账、逐题配对与汇总、manifest/复现命令、历史哈希核对和偏离记录。成功工程标准为 **309/309 成功响应、150/150 completed**；异常则分别验收已完成链路与停机合规。

结束封存或零发送退出并交付关闭说明后，按已发布的 [PACE-DATA-01](pace-data-01-task.md) 继续推进，不等待服务方或新增付费授权。

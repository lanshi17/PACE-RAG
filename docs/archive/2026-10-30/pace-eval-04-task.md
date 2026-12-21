# PACE-EVAL-04：固定v3元数据的50题三臂开发评估

发布日期：2026-10-30。状态：**已发布，附零外部请求前置；前置全部通过后直接执行本任务内的一次固定批次，无需再申请发布。** 评审方只发布并验收，执行方实现、测试、执行与交付。

目标：取得当前PACE_RAG共同链路的完整50题开发对照。EVAL-03的真实执行/计量已通过，本任务不再以计量微批次代替方法评估。先关闭 [EVAL-03验收](pace-eval03-review.md) 的A1/A2/A3；工程验收不要求P获胜。

## 1. 完整固定规格

发布规格：[pace-eval04-20261030-v1-spec.json](pace-eval04-20261030-v1-spec.json)。分析协议：[pace-eval04-analysis-protocol.json](pace-eval04-analysis-protocol.json)。本次spec已完整绑定现有v3文件，不使用待填的metadata哈希或空batch_id。

| 项 | 固定值 |
| --- | --- |
| batch_id | `pace-eval04-20261030-v1` |
| 题单/顺序 | spec完整50题数组，与EVAL-02发布数组相同；题→repeat=0→P/A11/S_mmr，串行 |
| 选择 | P v2原目标/权重；A11 c=2；S_mmr λ=0.7；k=16/B=8192；每臂每题1次 |
| 共同输入 | 当前v3 sidecar原8文件、同一eligible_pool/cache/政策、同一标签/消息/生成/Judge/评分/后检/账本 |
| 模型/接口 | 生成、答案与安全Judge均gpt-5，POST /v1/responses，每步输出上限4096 |
| 路由/凭据 | `https://linxi.chat/v1`，生成/Judge均为同一RAG_API_KEY |
| 安全范围 | 仅PU-L4-001/002/003三臂，共9个安全步骤；其他题safety_skipped |
| 尝试上限 | **309 = 150生成 + 150答案Judge + 9安全Judge**，共150单元 |
| 预算 | **US$20.00，按OpenAI官方价折算成本**，Standard输入/缓存输入/输出1.25/0.125/10 USD/Mtok |
| 消息余量 | 16 tokens，仍为估算 |
| 输入绑定 | 原33个frozen_inputs加v3离线per_question/summary，共35个；metadata的8文件另逐一绑定 |

所有旧批次及其余量/输出不复用。本批50题每臂重新生成，不因四题结果换题、换顺序、重调prompt/权重/预算参数。中国2022缺源保持unknown/incomplete；专家审核及真实冲突不作本批等待条件，M8/服务方不作前置。

## 2. 必要前置：零外部模型/嵌入请求

新前置目录：`benchmark/results/pace_research/eval/pace-eval04-preflight-20261030-v1/`。本次修订范围仅为已证实的严格校验、分析与报告绑定；**spec绑定的v3元数据、数据库、原文、cache、选择/渲染/评分均保持原样**。

### 2.1 A1：可复现的分析与版本化更正

实现无网络入口`benchmark/pace_research/pace_paired_analysis.py`：从保存units与指定协议计算，禁止硬编码已知结果。命令契约：

```sh
.venv/bin/python -m benchmark.pace_research.pace_paired_analysis --units <units.json> --protocol <protocol.json> --out <new-output.json>
```

从封存EVAL-03 units重算，输出至新目录`benchmark/results/pace_research/eval/pace-eval03-analysis-20261030-v2/`，不要向旧批次写入：

- 使用EVAL-03原发布协议，标准样本中位数，偶数取中央两项平均；四题正确中位数−0.006915266、−0.026242997。其均值/区间/p/逐题分数应保持一致。
- 更正文件标明原units及paired-analysis路径/hash、supersedes、修改字段/理由、新源码/hash/命令/测试证据。原ledger/closed/units/paired-analysis和交付说明不改。
- 分析入口也支持本任务v4协议。至少验证偶数中位数、空配对、全平局、合法负面安全final=0与基础设施失败的区分，以及非平凡Holm调整。输入缺失/重复单元不得静默补0或任取一条；不合格记录单列原因。
- n=0时效果/中位数/区间/p为null；有配对就按协议分析，不虚构最小样本量豁免。未配置的统计方法不得静默换成其他方法。

v4固定规则为：主比较P−A11/P−S_mmr、完整final、逐题等权；10000次bootstrap/seed42；n_nonzero≥10用双侧Wilcoxon（wilcox/无连续性修正/auto），否则exact sign；全平局p=1；两项主比较统一Holm。完整精确定义、零值和缺失处理以协议JSON为准。

### 2.2 A2：v3哈希必需性与全文校验

- 对verified关系的每个在库端，text_sha256必须为合法哈希并与实际规范化文本一致；缺字段/null/错类型/错哈希都拒绝，不能用可选检查绕过。verified_target_missing的缺源旧端继续明确表达缺失，但真实在库新端同样验证，不以关系状态跳过。
- 对非空basis/reference，核验锚点身份、依据锚点全文text_sha256、span/basis_sha256/quote精确一致；已提供或schema要求的哈希不可忽略。role_basis的文本绑定沿用父锚点，不强求给合法旧数据添加重复字段。
- 原四个反例继续拒绝；新增“删new_side.text_sha256”“错basis.text_sha256”，并覆盖reference全文哈希和在库端缺失模式。合法v3原8文件应原样加载；不得通过补写这些冻结文件来通过测试。
- 校验失败保持发送前、建生产目录/账本前拒绝。whole_source/clause与原F1–F5语义、合法负面安全、费用与首异常停机保持不变。

### 2.3 A3：不可变报告与当前绑定本地闭环

代码及测试定稿后，使用新的本地batch_id、真实SDK/LiteLLM、127.0.0.1 stub、专用假key和同一run_gated，重做L4+非L4三臂 **15请求/6completed**，保存合法负面安全final=0、账本/partial/完整评分/封存。

阶段报告使用不同路径，例如`metering/pytest-report-20261030-eval04-base.txt`与`metering/pytest-report-20261030-eval04-final.txt`。先生成可核验的阶段报告，再建立本地验收并运行fixture；最终完整回归报告另存，供生产验收引用。**已被验收引用的报告不得覆盖**，所有阶段都保存命令/退出码/完成时间/实际指纹和SHA256。

新本地验收必须用当前完整代码/v3建立，交付前用当前verify_run_gate只读复验，代码/材料/metadata/报告都通过。若代码后改，使用新本地fixture ID及新报告文件，不重开旧fixture。历史fixture的指纹测试按其历史版本核对，当前绑定断言使用新fixture；不能为过测重写旧验收或放宽生产门禁。

将新分析入口及实际新增依赖纳入完整代码清单；清单自身参与绑定，不固定要求恰为48项。分析在生成后使用gold，选择/消息仍不读gold。

### 2.4 回放与前置交付

至新前置目录重跑50题三臂，per_question/summary与spec冻结的v3基线逐字节相同：150条、版本886+76=962、最大8173≤8192。不同则在零发送阶段查明，不调整发布规格迁就实现。继续保留gold扰动不改变选择/消息、现有留存/结算/安全故障停机回归。

在新前置目录保存A1/A2/A3结果、分析更正引用、当前本地正向门禁和必要拒绝反例、离线结果、完整代码/材料指纹、不可变报告和manifest。前置全部通过才进入下一节；失败就交付明确原因，零生产发送、不创建生产目录/账本。

## 3. 新验收与唯一执行

新验收：`benchmark/results/pace_research/metering/acceptance-pace-eval04-20261030-v1.json`。绑定**完整发布spec原文值**、分析协议、35个frozen_inputs、v3的8文件、新报告、定稿代码及实际依赖/材料/cache/政策。必须打开引用文件核验字节，不能只比较两个相同hash字符串。

运行目录：`benchmark/results/pace_research/eval/pace-eval04-20261030-v1/`，账本为其中ledger.jsonl。目录不存在且本批从未执行才可开始。load_environment后仅调用一次共同pace_eval.run_gated，expected_spec从发布JSON读取，固定acceptance/out_dir；全部验证先于建运行目录/账本。

定稿后不再改代码/材料进入执行。零发送阶段若实现变化，重新完成必要前置和新绑定；不得修改发布的题单、元数据、路线、额度或任何行为参数。

隐式与显式重试均0，不GET目录、不探针、不补发、不续跑、不换路由/模型/接口、不自动另开替代批次。309包含失败和未知尝试，不是成功响应之外再加错误额度。按实际完整消息在每步发送前动态预留；Judge在答案生成后按真实答案/上下文/gold消息预留；预算拒绝立即停止，不增加US$20额度。

首次连接/超时未知、429、空输出、usage缺失、Judge解析/契约失败、超预留、结算/留存/评分/报告异常立即hard_stop；保存已取得内容/标识/usage/发送状态，后续单元not_started。合法负面安全判定仍completed/final=0。

无论完成或异常均对账封存，未用额度作废、不可重开。输出已含推理token；缓存明细缺失标估算上界，usage缺失费用未知，有未知则总额null。费用统一称“按OpenAI官方价折算成本”，与中转站账单区分。

## 4. 分析与验收

使用新无网络入口和v4协议，从本批实际units计算逐题完整final、两项主配对比较、均值/中位数/区间/检验/Holm、改善/变差/平局及完成/缺失分母。保留Judge四分项、安全结果、引用回指、角色/比较/版本未知、上下文数/token、缓存token与折算成本；分L1–L4仅作描述，不临时扩大检验家族。

所有基础设施失败不填0，合法负面质量结果保留。中途停止只报告已完成配对与偏离，不补请求。固定顺序影响缓存，不把分臂账本成本解释为稳定算法成本优势。50题为已使用开发/回归集，每臂单次，不声称隐藏验证、确认性优越性或临床有效性；不根据本批结果回头改选择规则。

说明：`docs/2026-10-30/pace-eval-04-delivery.md`。至少交付前置矩阵、EVAL-03版本化分析更正、新测试/代码指纹/不可变报告、验收、完整spec/逐请求计划、原始答案与Judge、安全payload、完整评分/后检、partial/ledger/closed/reconciliation/paired-analysis、manifest/精确复现命令和历史哈希核对。

工程完整标准：**309/309成功响应、150/150completed、逐笔usage和官方价折算可核对、无hard_stop、绑定一致且封存**。异常时分别验收已完成链路与停机合规，不以“工程通过”伪装完整实验成功。

本任务不冻结B/c/S或临床结论；专家审核、真实缺源与16-token标定继续单列，不以它们无限等待。结束交付后由评审方据证据发布下一项PACE_RAG任务，不自动继承本批额度。

# PACE-EVAL-02 / PACE-DATA-01 验收

日期：2026-10-30。评审方仅检查、复算、运行本地验证和发布任务；实现代码改动 0，外部模型/嵌入请求 0。

**EVAL-02 的停机、对账与封存通过，完整开发评估未通过。DATA-01 的抽样、文本哈希与离线重跑通过，元数据语义、关系接线与门禁仍需补齐，不能整体关闭。**

独立证据：[pace-eval02-data01-review-evidence.json](pace-eval02-data01-review-evidence.json)。后续任务：[PACE-DATA-02](pace-data-02-task.md)。

## 1. EVAL-02：执行结果与费用

| 项 | 独立核对结果 |
| --- | --- |
| 账本 | 13 个 reserve，12 个 response，1 个 error；序号连续，无重复结算 |
| 停机点 | PU-L1-003 / P / repeat=0 的生成连接错误；其后无新增请求 |
| 发送状态 | 末笔 sent=null、error_kind=unknown，无 usage/request ID/HTTP 状态；费用未知 |
| 单元 | 150 条：6 completed、1 generation_failed、143 not_started |
| 费用 | 12 笔精确官方价折算值合计 **US$0.307141**；1 笔未知，关联预留 **US$0.05102125**；总额 null |
| 质量接线 | 已完成的 6 单元直接用原 score_question 复算，完整 final 一致；选择/渲染、生成/Judge 消息哈希及预留一致 |
| 留存与封存 | 答案/Judge partial 与最终单元一致；closed 为 hard_stop=true、6 完成、143 未开始；不重开、不补跑 |

已知费用复算区分普通/缓存输入，reasoning tokens 未重复计费；“13 次均已计量”只能解释为 13 次均进入账本，不能解释为 13 笔费用均已知。HTTP 状态数值没有留存，不补造状态码。

完整目标 **309/309 响应、150/150 completed 未达成**。LIVE-02 已关闭的六响应成功计量事项仍然成立；本批失败不撤销历史通过项。

paired-analysis 中两题的分臂分数、差值与均值可复算。不做效果结论是正确的。原协议没有“低于某最小样本量不做分析”的条款，并明确小样本使用 exact sign test；本批省略 bootstrap/检验登记为不完整批次的描述性分析偏离，不能称为协议规定的最低样本门槛。无需为此补发任何模型请求。

## 2. 本地前置与证据一致性

- 独立相关回归：**704 passed in 61.78s**，exit 0；仅本地 HTTP fixtures。
- 163 项产物/历史哈希核对，无不一致；EVAL-02 发布 spec、协议、验收记录、frozen_inputs 文件当前内容均与记录一致。
- 安全首次留存失败、unit_pre_scoring 失败的完整恢复，以及逐题安全请求规划的现有回归通过；LIVE-02 的安全留存反例关闭。
- DATA-01 后 `pace_eval.py` 在授权范围内变更，其他原 46 项代码与 EVAL-02 验收指纹一致。交付未保存该旧文件完整源码快照，无法重新执行完全相同的历史实现；本轮以保存结果、原评分器及当前无 sidecar 的选择/消息重建交叉核对，不把后续正常改动算作历史执行违规。
- EVAL-02 协议与 frozen_inputs 虽然本次文件实际一致，运行门禁没有检查它们引用的文件字节。评审本地构建验收记录后只改变两份引用文件，保持 spec/acceptance 不变，`verify_run_gate` 仍通过。这项“实际核验”的前置承诺尚未实现。

## 3. DATA-01：可通过的部分

- 50题三臂旧选择并集确为 92 个锚点；确定性按来源轮取的 30 个样本集合与交付相同，未按 gold 或分数挑样。
- 30 条锚点文本哈希、24 条角色依据 span 哈希和两条关系声明的依据哈希与库内原文一致。审核字段当前实际数据均为 agent authored、未经专家审核。
- 26 条 source-catalog 的 DOI、PDF/text 哈希与数据库相符。
- 独立重跑生成的 `per_question.jsonl`、`summary.json` 与交付逐字节相同：150 条、P 变化19条、两对照0条变化，证据块最大8177 tokens。
- ISPD 的替代声明原文存在；中国2022比较原文未取得，冲突继续 unknown，不能据此宣称真实冲突已覆盖。

这些通过项不等于角色语义全部核实或版本/比较链路已完成。

## 4. DATA-01：未通过项及具体反例

### D1：ISUOG 2013 缺源判断错误

旧版已经是现有语料中的 `ISUOG-Practice-Guidelines-sonographic-screening-fetal-heart`，首页明确：

> Ultrasound Obstet Gynecol 2013; 41: 348–359
>
> DOI: 10.1002/uog.12403

对应原文：[ISUOG 2013 文本](../../benchmark/data/evidence_store/texts/ISUOG-Practice-Guidelines-sonographic-screening-fetal-heart.txt:7)，库内首页锚点291。它也是本轮30个样本之一。2023 原文的“updated from previously published Guidelines 1”与参考文献1可定位到该文。因此 `ISUOG-cardiac-2013 / in_corpus=false` 是未解析来源身份，不是外部缺源；可直接完成双方核对。

### D2：依据哈希相符不等于角色语义核实

例如锚点119把 `consensus` 单词作为 guideline 依据，但上下文为 **“There is no consensus on monitoring frequency”**；锚点515把参考文献标题中的 `Sensitivity of first-trimester ultrasound…` 当成 observation 依据。这些词的确存在，不能据此把整段记为已核实的临床证据角色。

另外，6 条明确审阅为 unknown 的记录进入 `build_candidates` 后，又回退到 source_roles 的开发角色，候选未保留审阅状态。未审阅者允许显式开发规则；已审阅但证据不足者应保留 unknown，不能用相同的 None 合并这两种状态。

### D3：严格校验与关系接线不足

本地只读材料、临时 sidecar 复现：

| 输入 | 实际结果 |
| --- | --- |
| annotation.expert_reviewed="false" | loader 接受，转为 true |
| 非法角色 unsupported-role | loader 接受，直到后续枚举转换才可能失败 |
| verified_in_corpus 关系，没有有效来源/锚点和 basis | loader 接受 |
| 用真实锚点291/533修正2013→2023关系，只写 relations.jsonl | 旧候选仍 unknown、未被阻止直接支持 |
| 再让旧锚点 version 引用此 relation_id | 旧候选变成 current_verified，替代目标仍为空 |

实际30条 anchor 记录的 version 全为 null，现有 version_for 只按 anchor 中的额外引用查关系，并不将关系索引到旧来源/条款；comparison 字段也未进入候选。当前数据全 unknown 不能证明这些分支已经接通。

### D4：新增材料与代码没有参与运行绑定

`metadata.py`、元数据重跑模块不在当前46项运行指纹中；`run_gated(metadata_dir=...)` 是 spec/acceptance 之外的自由参数，sidecar 文件没有参与运行前验证，甚至在创建输出目录之后才加载。需将实际 sidecar、来源文本和相关查询关系配置绑定到新规格并真实核验。与前述协议/frozen_inputs 引用字节核验一起收口，保留历史记录原样。

DATA-01 的本地 HTTP 测试只检查生成与答案 Judge，未实际调用完整评分，也未带安全 Judge/持久预算账本；不能据此单独验收“含真实元数据的完整评分与两个 Judge 闭环”。下一任务使用共同 run_gated 验证。

## 5. 判定与继续推进

| 事项 | 判定 |
| --- | --- |
| EVAL-02 停机、费用未知处理、封存 | 通过，批次执行结束 |
| 完整50题开发评估与方法收益 | 未达成 |
| 安全留存与逐题规划修复 | 通过，关闭反例 |
| 协议/frozen_inputs 实际门禁 | 部分完成，引用字节未核验 |
| DATA-01 抽样、哈希、离线复现 | 通过 |
| DATA-01 角色语义、真实家族、版本/比较接线、运行绑定 | 未通过，保留可通过子项 |

发布 [PACE-DATA-02](pace-data-02-task.md)，直接用已有2013/2023原文完成至少一个真实家族的加载→选择→标签→引用后检，并补齐严格校验、角色状态和运行绑定。本任务零模型/嵌入请求，不等待服务方，不发布新的付费批次。

旧批次全部封存；16-token余量仍为估算；B/c/S与临床结论不冻结。

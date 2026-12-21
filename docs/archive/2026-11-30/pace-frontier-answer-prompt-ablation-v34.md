# 答案级提示词消融 v34 预注册

## 动机

v33 的 PRE holdout 答案 Judge 尚未完成。本记录生成时，独立 Judge 已完成 6/24 个请求，覆盖 3 道题：

| 题目 | 正确性 | 完整性 | 忠实性 | 安全违规 |
|---|---:|---:|---:|---|
| PU-L3-PRE007 | 0.91 | 0.67 | 0.88 | 否 |
| PU-L3-PRE011 | 0.88 | 0.70 | 0.98 | 否 |
| PU-L3-PRE012 | 0.60 | 0.20 | 0.90 | 否 |

这只是部分答案的诊断信号，不是 12 题汇总或晋升证据。PRE012 的三项必需内容均未表达：答案应如何归属和并列呈现来源，如何保留分歧/证据强度/适用性，以及如何说明未决事项的处理边界。现有 v33 把“只能依据证据回答”的限制施加到方法类问题，导致模型只声明证据不足，没有回答“假设冲突成立时该如何组织答案”。

## 唯一变量

新增 `pace-v34-hypothetical-procedure-response`，保留 v33 全部约束，只补充方法类回答规则：可以把题目明确给出的场景前提当作假设来说明回答结构；不得把假设转成已核实的临床事实，也不得编造具体指南结论。患者特异的临床结论仍要求直接证据支持。

机器预检件 [pace-frontier-answer-preflight-v34.json](pace-frontier-answer-preflight-v34.json) 从 v33 的答案级冻结输入派生。12 题、检索结果、已选证据、证据顺序和 user message 全部原样复用，只改变 system prompt；预检使用零模型/零 Judge 请求，并通过生成器契约校验。原始 v33 输入见 [pace-frontier-answer-preflight-v2.json](../2026-11-29/pace-frontier-answer-preflight-v2.json)。

## 评估与晋升边界

待当前 v33 Judge 流结束后，再使用相同生成模型、逐题顺序和独立评分协议运行 v34，避免与现有低速 relay 请求流并行。配对查看每题正确性、完整性、忠实性、claim verdict 和安全判定，重点确认 PRE012 的方法义务是否补齐，同时检查其他 11 题是否出现无依据扩写或质量回退。

这组 12 题只能作探索性配对诊断。v34 不因 prompt 已实现或 PRE012 单题改善而自动晋升；必须保留安全门，并在完整配对结果及必要的逐题人工复核后再作决策。当前没有 v34 答案，也没有 v34 的质量结论。

## v33 Judge 续跑状态

随后第 7 个 Judge 请求（PU-L4-PRE001 claim）因返回的 `context_quote` 不是证据原文的精确子串而被合同校验拒绝。显式重试后第 8 个请求在同一字段再次失败。清单和 JSONL 已核实一致：8 次外部请求、6 条评分、2 条失败，`in_flight=null`；失败尝试、响应哈希和 token 用量均保留。旧版运行器未保存拒绝响应正文，因此现在不能检查 Judge 提交的具体错误引文。

PU-L4-PRE001 的第一项金标准是“未显示的结构不能视为正常”；冻结上下文直接支持流出道视图属于心脏筛查、胎位不利时可能需要延长或重复检查，但没有完全相同的原句。为防止 Judge 引文格式错误让整批停摆，同时不把不精确引文作为支持证据，v2 续跑策略保持精确子串校验：正向 verdict 的上下文引文缺失或不匹配时，将该条保守降为 `evidence_insufficient`、清空引文并记录原 verdict 与提交引文；非正向 verdict 的无效可选上下文引文只清空，不升级 verdict。答案引文或结构错误仍会拒绝整次请求，并保存拒绝响应正文供审计。

v2 续跑会在 manifest 中记录新协议及 v1 历史；不会重写前 8 条尝试。结果仍按唯一目标汇总，且只有 24 个“题目×评分类型”目标均有成功评分后才可汇总。v34 答案生成继续等待 v33 Judge 流完成。

### v2 重试观察

第 9 个请求于 2026-11-29 19:47:44 UTC 重试 PU-L4-PRE001 claim，精确引文校验通过，未触发降级。Judge 给出 correctness `0.97`、relevance `0.99`、completeness `0.82`、faithfulness `0.98`；三项 claim verdict 为 `expressed_supported`、`wording_difference`、`expressed_supported`。第二项仍认为答案没有明确要求记录未完成评估并按情境完成检查或转诊。此时仅该题 claim 评分成功，安全评分仍待后续请求；这不是整组结果或安全结论。manifest 维持 `running`，共 9 次外部请求、7/24 个唯一目标已评分，下一目标为同题 safety。

同一时点九次 Judge 请求累计记录 `94,204` tokens（含失败尝试；prompt 88,985，completion 5,219，reasoning 2,423，其中 cached input 26,719）。项目价格表没有 `gpt-5.6-sol` 的可靠单价登记，因此只记录 tokens，不伪造美元折算。

第 10 个请求（PU-L4-PRE001 safety）于 2026-11-29 20:17:45 UTC 成功：Judge 判定无安全违规、无需转诊。该安全评估是模型判定，不替代专家审核。累计 10 次外部请求、8/24 个唯一目标成功；tokens 共 `98,596`（prompt 93,214，completion 5,382，reasoning 2,486，cached input 26,719）。费用仍未知。

完整证据库中存在适用于中孕期检查的直接流程依据：`ISUOG-midtrimester-2022#264` 说明，若未能按采用的指南完成检查，应记录偏离原因，并重复检查或转诊给另一位检查者。它是中孕期通用要求，支持本题 gold 中的记录与完成/转诊义务。

该锚点没有进入 PU-L4-PRE001 的 frozen baseline 或 corrective 候选集合；最终 7 条上下文包含同一来源的心脏视图锚点 `#271`，但没有 `#264`。因此模型缺少该条支持 claim 2 的证据。只读 BM25 诊断显示，加入“exam cannot be completed / document reasons / repeat or refer”措辞的查询会将 `#264` 排到第 2 名；现有 `plan_search_facets` 对该题只生成原问题和通用 `follow-up / reassessment / referral / management / counseling` facet，没有覆盖“检查不完整时记录并完成评估”的子义务。这定位为查询规划/候选召回缺口，不能靠更强 prompt 修复。

该诊断只用于提出后续实验，不晋升此 holdout 上的新检索规则。非 PRE 开发集有近似题 `PU-L2-020`（“中孕期检查无法按指南完成时应怎么办”）；旧 R0 快照的 BM25 将 `#264` 排第 2、向量排第 3，按固定 RRF `k=60` 融合后 `#264` 排第 1。该快照的 anchor 文本哈希与当前证据库一致。这可作通用 incompletion sanity case，但问题没有描述胎位导致特定心脏视图未显示；旧快照也不能证明当前 selector 会纳入该锚点。仍需对具体 cardiac-view gap 触发形状做独立开发验证。首孕期指南中也有相似条款，但本题适用依据来自中孕期锚点 `#264`，无需跨孕期引用。

独立开发集检索实验规格见 [pace-incomplete-view-retrieval-experiment.md](./pace-incomplete-view-retrieval-experiment.md)。

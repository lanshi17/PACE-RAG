# PACE-v6 证据缺口审阅（开发集，2026-11-15）

使用冻结的 50 题配对答案、各自选择的证据和逐项 Judge 理由建立[审阅队列](../../benchmark/results/pace_research/paired_framework/20261115-pacev6-atomic-evidence-coverage-gpt41-v3-r1/evidence-gap-review.json)。180 条金标中，16 条（12 题）被 Judge 判为 ReMe “表达且有支持”，而 PACE 未获得该判定。队列是按结果筛选的开发样本，不能用于推断总体性能；原始 gold 内容只用于离线分析，不能送入实际选择器或生成器。

PACE 的 Judge 理由在 6/16 条中引用了可解析的 `[E#]`。逐条抽查这些片段，发现它们不能直接归为同一种“已检出却漏答”的问题：

- `PU-L1-016` 第 2 项：PACE 的 E1 明确提到清晰可见的完整皮肤线；Judge 指出答案只说皮肤完整性，没有明确提出可见皮肤线。这个例子适合研究如何从证据中保留检查动作与可见性要求。
- `PU-L2-032` 第 1 项：PACE 的 E12 明确给出“12 周时膀胱应为中线低回声圆形结构”；Judge 指出答案缺少 12 周及形态描述。该片段对遗漏的具体信息有直接参考价值。同题第 3 项的理由也指向 E12，但片段中的这句话本身没有明确写出“基本最低要求”，不能仅凭引用认定完整金标项已覆盖。
- `PU-L2-018` 第 2 项：E10 分别列出头颈矢状位检查 NT，以及生物测量矢状位的 CRL 和 NT；它们是否足以支持金标中“头颈正中矢状位同时测 CRL 和 NT”的合并表述，需要人工核对，不能把并列条目自动拼接为同一结论。
- `PU-L3-024` 第 4 项：Judge 称 E12 支持混合病变，但该片段未出现 hybrid/mixed，文本只说 CCAM 可有系统供血且产前无法进行最终组织学诊断。因此不能把此引用当作混合病变已覆盖的证据。`PU-L3-027` 同一金标要点所引用的 E1 则明确提到 hybrid lesions；其完整临床语境仍需核查。

其余 10 条 PACE Judge 理由没有解析到 E 编号；这不等于 PACE 片段中没有证据。队列保留两个系统的答案、Judge 原文和已引用片段，并记录无效编号；全部选择片段可由同目录冻结 `cases.jsonl` 逐题复核。复核应先标记完整支持、部分支持、未找到或无法判断，再针对问题内容设计不依赖金标的候选，最后在独立题集和相同生成/Judge 条件下验证。当前证据不足以晋升任何候选，也不能宣称超过 ReMe。

对 v6 的 BM25 top-16 和 900-token 分段重新按冻结协议重建后，16 个缺口的离线分类为：10 项“已选证据词面覆盖、但答案省略”、2 项“top-16 检索缺口候选”、2 项“已检索锚点的分段损失候选”、2 项“已检索片段未被 PACE 选择”。这进一步支持先改证据选择/片段顺序，再改提示。

一个零请求反事实只在冻结 top-16 锚点的片段内部按 BM25 重新排序，再使用相同 joint selector；它不增加新锚点，也没有生成答案。对两个安全/使用题（`PU-L4-003` 的 ALARA/非医疗留念和暴露风险），相关 FDA 片段覆盖从 0.6667 分别提高到 0.8333 和 1.0；其他缺口没有据此证明普遍改善。这个结果只是选择器候选信号，不能替代同模型端到端评测。

完整 50 题反事实审计显示，重排改变了全部 50 题的片段集合；180 个必答项的平均词面覆盖从 **0.8716** 增至 **0.8839**，整体增量 **+0.0123**。20 项提高、10 项下降，其余不变；变化项自身的平均增量为 +0.0739。这个方向有收益也有回退，且仍只是词面代理指标，不能直接支持模型质量提升。审计结果见 [fragment-rerank-counterfactual-audit.json](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261115-pacev6-atomic-evidence-coverage-gpt41-v3-r1/fragment-rerank-counterfactual-audit.json>)。

完整离线审计见 [gold-facet-evidence-coverage.json](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261115-pacev6-atomic-evidence-coverage-gpt41-v3-r1/gold-facet-evidence-coverage.json>) 和 [anchor-completeness-audit.json](</data/yangzs/Projects/01_Platform/06_PACE_RAG/benchmark/results/pace_research/paired_framework/20261115-pacev6-atomic-evidence-coverage-gpt41-v3-r1/anchor-completeness-audit.json>)。

## v7 候选和公平对照预估

基于以上线索新增 `pace-v7-evidence-detail-fidelity`：保留 v4 的证据约束，要求回答相关问题时保留证据直接支持的对象、动作、时间、形态与条件；同段或相邻条目的概念不能自动拼为同一对象、平面或条件下的关系。它仅是待评估候选，默认提示未变，尚无模型输出或质量结果，也没有超越 ReMe 的证据。

后续默认生成模型已变为 `gpt-4o-mini`，所以历史 `gpt-4.1-mini` 的 ReMe 生成和 Judge 结果不应充当本次同模型配对对照。以 50 题冻结上下文、PACE-v7 / ReMe-v2、两臂均重新生成及 `gpt-5` Judge 为例，离线估算 206 个请求、保守预留 `$9.516777`；已有项目实验支出与未知费用应另计。按难度各取题号最小的两题得到[八题开发诊断计划](pace-v7-diagnostic-plan.json)：36 次请求，保守预留 `$1.629794`。这八题来自已用于开发的 50 题，不能视为独立测试；两臂对照同时改变框架和提示，若要隔离 v7 的提示作用，还需相同条件下的 PACE-v4 臂。计划只是离线估算，不是可执行预检，运行前须核对项目预算、失败请求未知费用及中转站状态。

验证时，v7 的提示接入、金标不进入生成消息及原有默认提示不变均有自动测试覆盖。历史回放曾在 `PU-L1-002`、`PU-L1-003` 的 P 臂各出现 3 个消息/证据哈希差异：原实验记录的必需角色是 guideline + observation，而回放误用了当前版本只要求 guideline 的推断规则。现已改为从各臂冻结 package 的 config 读取原始角色要求，历史 30 个单元的消息哈希测试全部通过；当前选择器的角色规则不受这一回放修复影响。

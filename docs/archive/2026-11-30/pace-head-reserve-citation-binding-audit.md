# Head-reserve 冻结数据引用编号审计

检查对象：`pace-head-reserve-reme-answer-preflight-v1.json` 中全部 24 条记录。结果：24/24 条至少一个证据标签与实际提示中的编号不一致。

原因是 ReMe 重排保留了 PACE 原始 `item.index` 和 `item.line`，冻结数据的 `contexts[*].label` 与 `evidence_bindings[*].label` 沿用该编号；而实验的 `render_generation_messages` 经 `render_context` 按重排后的列表顺序重新编号。Judge 也按同一顺序渲染上下文，因此生成和 Judge 的上下文编号一致，但冻结的原始绑定不能直接用于解释答案里的引用，也不能直接交给按该绑定核验引用的离线 verifier。

例如 `PU-L3-PRE007::baseline` 的第一个重排片段锚点为 33，冻结标签为 E3，而生成提示和 Judge 上下文中它是 E1。对这条回答把 E1 映射到冻结标签 E1 会指向另一个锚点。

这项发现不直接证明 Judge 的语义评分无效：Judge 收到的文本及其顺序编号与生成提示的证据渲染一致。但任何涉及引用到锚点的结论必须按实际提示重建映射，并逐条检查完整提示；不能从原始 `evidence_bindings` 推断。PACE service verify 使用显式编号版 claim binding；历史离线配对审计仍使用按渲染顺序的兼容入口，避免把旧账本的检索编号误当成生成标签。后续实验应在生成提示、Judge 和核验之间统一编号契约，并在生成前验证标签、文本哈希和锚点的一致性。

复现：逐行比较 `contexts` 的顺序位置（从 1 开始）与各项 `label`；对 24 条记录均可发现至少一处差异。此审计未发出模型请求。

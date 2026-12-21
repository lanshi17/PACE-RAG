# v12 配对题集标注状态核查

基于封存的 cont10 `cases.jsonl` 中 50 个唯一题号，与 `benchmark/qa/dataset/unified_62_seed42.json` 按题号匹配，全部 50 题均匹配。本次只读取已有文件，没有调用模型，也没有修改题目、答案或评分。

- 49/50 题 `adjudicated=false`，1/50 为 `true`（PU-L3-025）。字段值本身不能证明裁决流程或人员身份。
- 40/50 题两名标注者均为 `REVIEW-A` / `REVIEW-B`，两条评分均为 `pending`；其余 10 题有 MD 编号和非 pending 评分，但本次未找到可验证其身份、独立性及原始审核过程的证据。不能把编号直接当作专家资质证明。
- 50/50 的 `split` 为 null。60 条 `gold_sources` 的 `page` 均为 null；不能据此断言所有来源都没有章节或不可核验，只能说明这些记录没有页码。
- 40/50 的 `agreement_kappa` 为 null，另外 10 题有数字；本次未核实其计算或来源，不能据此证明真实标注者一致性。
- 这 50 题已经用于开发分析，例如 PU-L2-025 和 PU-L3-024 出现在 11 月 16 日双题诊断，PU-L1-001 出现在 v11 一致性和 v12 输出分析中。至少这些题不是未接触的隐藏验收题；此证据不量化其余题目被使用的范围。
- 11 月 9 日内容复核 sidecar 的 manifest 自标 `provisional_untrusted_content_review`，审核者标识为 `codex-independent-content-review`；它是辅助复核材料，不能替代独立临床专家审核。

因此现有分数可用于探索和回归，不能作为经独立临床裁决的金标或隐藏集上的超越证明。应由有资质人员核对来源与适用范围、独立审核和裁决，并按情境家族另建未参与调优的冻结验收集。已封存的评测仍按原协议保留；上述核查不会改变旧评分。

可复核的输入 SHA-256：`unified_62_seed42.json` 为 `33c7e0d1f71367e23c43e151efe09503d368a7ef85954658e0c688b97b7d65d6`；cont10 `cases.jsonl` 为 `a7c8cc62797457d42472a702013e9063c8f4c886256fe3cdf194725bfdd74121`。参考 `benchmark/qa/dataset/PRECLINICAL_REVIEW.md`、`docs/2026-11-16/reme-plus-slow-rate-two-question-summary.json`、`docs/2026-11-19/pace-v11-evaluation-checkpoint.md` 和 `docs/2026-11-09/pace-expert-content-review-sidecar-20261109.manifest.json`。

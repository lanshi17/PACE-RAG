# 跨框架来源召回比较更正

先前报告把 0.99 的 PACE 来源召回代理结果标注为 `candidate_limit=8`。该标注有误：用于计算该结果的片段上下文归档，与 [片段策略重放检查](../2026-12-02/pace-fragment-policy-replay-check-v2.json) 中的 baseline 归档相同；[重放代码](../../benchmark/pace_research/fragment_rank_policy_replay_check.py) 显式将 `candidate_limit` 设为 **16**，片段阈值和上限均为 600 token。生产默认配置仍为 8，未因该实验改变。

证据关联：

- [depth16 事后比较](../2026-12-02/pace-depth16-exact-fragment-paired-posthoc.json) 的 `fragment_replay_sha256` 是 `c5e7afafb98c01f71c4da98ae59c504bdf6aeebe02f01a23b81f59769d000003`，与 `pace-fragment-rank-dev50-baseline-context.json.gz` 解压后的 SHA-256 一致。
- 该归档在片段策略重放检查中有 50/50 题的所选片段匹配记录；重放代码使用 `candidate_limit=16`。
- [原跨框架代理报告](pace-cross-framework-partial-proxy-v1.json) 的 `controls.pace_candidate_limit=8` 是硬编码，与以上实验不一致。[实验前沿注册器](pace-experiment-frontier-registry-v1.json)引用了该报告，所以也不能用于证明默认配置胜出。

原报告的数值可以作为**不同配置的事后来源 ID 代理比较**保留，但不证明当前默认 `candidate_limit=8` 的 PACE 或强制 ReMe 问答系统优于其他框架。PACE 一侧统计已选择的片段来源，对照侧统计历史评测返回的来源；两者的上下文构建阶段、模型和评测流程并未统一。相同题目和部分语料文本指纹相同，不能单独证明完整语料及评测条件一致。配对 bootstrap 区间不消除这些系统性差异，也不构成确认性优势。

后续应在固定 `RRF(k=60)`、`candidate_limit=8` 和必经 ReMe 的条件下，使用同一独立题集、语料、检索阶段和评分规则，重新运行配对实验；在此之前保持 `production_ready=false`。

已有固定候选数 8 的本地 50 题开发集检索重放，逐题重算来源召回均值为 **0.94**，见[描述性报告](pace-default-depth-source-recall-v1.json)。该重放仅使用整题查询，未执行 ReMe 或答案生成，不能用作跨框架优势结论，也不能与上述深度 16 分片结果视作同一实验的单变量对照。

# PACE-SOTA-ROADMAP-01 阶段 B 交付（2026-11-10）

本批次建立了知识库证据选择的独立离线实验。实现位于 `benchmark/pace_research/stage_b_selection.py`，配置位于 `benchmark/config/stage_b/pace-sota-stage-b-v1.json`，结果位于 `benchmark/results/pace_research/stage_b/pace-sota-b-01-offline-20261110-v1.json`。

比较对象为当前 PACE 候选池顺序参考、查询自适应覆盖/互补贪心、离线 ridge 学习排序、两阶段命题覆盖选择和已知命题 oracle 上界。每个入选候选同时记录覆盖、可靠性、新鲜度、互补性、冲突风险和 token 成本；hard-negative 按“词汇重叠但命题集合不重叠”构造，固定 seed=42。

本批次只使用冻结的本地小型 fixture 运行，`network_calls=0`、`embedding_requests=0`。测试覆盖预算约束、命题覆盖、价值拆分、hard-negative 规则和离线指标。PACE/A11/S_mmr 既有实现与历史结果未修改。

结果仅用于机制和回归比较。fixture 上的离线分数不等价于真实回答质量、引用正确率、安全或成本收益，因此本交付不作“超越 SOTA”结论，也不触发生产发布。

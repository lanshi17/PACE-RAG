# 受约束 protected-union selector

本实验将 baseline 与 corrective 检索结果合并为候选池，再交给 PACE 真实 `build_joint_candidates + select_joint`，而不是简单拼接文本。

约束包括：

- baseline 排名优先；
- corrective-only anchor 标记为 facet reserve；
- `k=16`、token budget `8192`；
- guideline role、适用性和 evidence bucket 由 PACE selector 处理；
- 全程零网络请求，输入是此前冻结的 PRE 检索 ID。

PRE 12 题的后验 lexical proxy 平均 Δ 为 **+0.0174**。直接替换 corrective context 的 PRE 结果是 -0.0003，因此 protected union 更稳定；但该数值仍是 gold 读取后的后验诊断，不是答案级或安全结论。

机器结果：

- [union selector v2](pace-frontier-union-selector-v2.json)

下一步固定该 selector 配置，运行答案级 citation/claim/safety 评测；在该评测完成前不修改生产检索逻辑。

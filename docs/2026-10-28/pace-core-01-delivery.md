# PACE-CORE-01 交付：联合证据选择与离线接线

状态：**已实现并完成 50 题离线运行；零外部 API。** 工程行为可验收；医学有效性、真实效果优越性不在本项范围。

## 1. 实现

| 文件 | 内容 |
| --- | --- |
| `prenatal_rag/evidence/joint_selection.py` | 核心：适用性×角色×版本×预算的集合选择；确定性贪心；完整逐候选原因/轨迹；小池穷举校验 |
| `prenatal_rag/evidence/__init__.py` | 导出 `JointCandidate`、`select_joint`、`brute_force_best` 等 |
| `benchmark/pace_research/pace_offline.py` | 50 题离线适配器：候选元数据、PACE 渲染、A11/S_mmr 对照、逐题 JSONL、汇总与 manifest |

旧 `select_evidence` 保留原契约；新增入口不依赖 `benchmark.*`，不读 gold，不调用生成器/Judge。

## 2. 选择语义

**直接支持**只来自 `PRIMARY_SUPPORT`：`Applicable` + 角色匹配 + 锚点有效 + 未被已核实的整文/条款替代。`Unknown` 进 `applicability_unknown`，`Inapplicable` 进 `comparative`；二者都不删除，预算不足时保留 dropped 原因。

**版本作用域**：
- `source_superseded_by`：整文替代，旧来源所有条款不得直接支持；
- `clause_superseded_by`：只作用于对应条款，同一旧来源其他条款仍可直接支持；
- 无关系依据：`unknown`，不按年份/标题猜测，不伪称“未被替代”。

**比较材料**：显式传入 `comparison_side` 时保留双方；预算不足时输出 `missing_comparison_sides`，不把单侧呈现为完整共识。真实 50 题没有已核实的冲突元数据，报告标 `verified_conflict_metadata=false`，不声称已保留真实医学分歧。

**目标/权重**（登记于 `summary.json`）：
```text
relevance + primary_bonus + role_weight×role_coverage
+ source_diversity − source_penalty×duplicates
− missing_role/missing_comparison penalties
```
贪心每步取边际收益最大；并列按 relevance desc、retrieval_rank asc、anchor_id asc。PACE 使用**软同源惩罚**（每多一条同源 −0.5），不沿用 c=2 硬上限；A11 仍按 c=2 既有定义。

**预算**：所有桶共享 k=16、B=8192；代价使用完整渲染行（编号、来源、适用性/角色/版本标签、正文），编号按 `E99` 保守宽度；最终实际渲染再核对 ≤B。长候选放不下则跳过并继续。

## 3. 50 题离线结果

配置：k=16、B=8192、A11 c=2、S_mmr λ=0.7；50 道有向量开发题全部出具逐题记录。

| 指标 | 值 |
| --- | --- |
| 题数 | 50 |
| 必需角色覆盖 | guideline 36/50；observation 32/50 |
| 缺失角色 | 1 题（`PU-L2-029`，observation） |
| 选中数均值 | 6.88 |
| 证据块 token 均值 | 7912.8（最大 8172，≤8192） |
| 完整 prompt token 均值 | 8081.6 |
| 预算绑定题数 | 50 |
| 标签进入证据块 | 50/50 |
| 版本关系 | 已知 0；unknown 1470 个候选 / 选中 344 条 |
| 比较意图题 | 1（`PU-L3-026`），无已核实冲突元数据 |
| A11 选中均值 / token 均值 | 6.48 / 7965.4 |
| S_mmr 选中均值 / token 均值 | 6.62 / 8005.8 |
| 与 A11 完全相同锚点 | 2/50 |
| 与 S_mmr 完全相同锚点 | 2/50 |
| 选取后 gold_source_recall | 0.81（仅评估层，不参与选择） |

差异是完整配置差，不能归因于任一组件；也不声称 PACE 效果优于 A11/S_mmr。

## 4. 证据路径

目录：`benchmark/results/pace_research/core/pace-core-20261028-v1/`

| 文件 | SHA256 |
| --- | --- |
| `per_question.jsonl` | `4adba74af5585ff06f76d78d376a775c5fa93b79a9d8e0d6c44d510ce38f4e4a` |
| `summary.json` | `44ed866622123a860119b7abf8f661047ea7248871564850ad026ebdfb0b0a22` |
| `render_example.json` | `3e2ffe0c3dde03e2a24043fb69525bba8d4f1a61fe445488c2b8dc4211f9bb97` |
| `manifest.json` | `708ef7c7a3a39dd9550cac5603adbd79cdb8f8ca6c3e6174f787a940dec3e2c0` |

`render_example.json` 含 `PU-L1-001` 的完整 system/user prompt、证据块、token 与哈希；证据块 8172 tokens，完整 prompt 8342 tokens。

复现：
```bash
NO_PROXY=localhost,127.0.0.1 no_proxy=localhost,127.0.0.1 \
.venv/bin/python benchmark/pace_research/pace_offline.py \
  --snapshot benchmark/results/pace_research/r0/snapshot \
  --out benchmark/results/pace_research/core/pace-core-20261028-v1
```

代码/输入哈希见 `manifest.json`：
- `joint_selection.py`：`0fc2263c…`
- `pace_offline.py`：`88e7166d…`
- 4 项材料与发布基线一致。

## 5. 测试

- **173 passed**
- 报告：`benchmark/results/pace_research/metering/pytest-report-20261028-core01.txt`
- SHA256：`7d285ab4557e87119fa53d0185275a115900f553a68f5ded076d26dfe4a15c11`

新增覆盖：

- 非平凡冗余/互补：靠前同源高相关候选被跳过，靠后不同源互补候选入选；
- 三值：Applicable/Unknown/Inapplicable 分桶且全部可审计；
- 条款版本：部分替代只封对应条款，同源其他条款仍直接支持；整文替代全封；
- 比较：双方保留；预算放不下时显式 `missing_comparison_sides`；
- 预算：长候选跳过、后续短候选入选；空池/缺失角色；标签后渲染 ≤B、≤k；
- 穷举：n=5 独立枚举与贪心目标对比（本 fixture gap=0；实现支持 n≤16）；
- 接线/泄漏：真实渲染含三类标签；篡改 `gold_answer/must_have/gold_sources/...` 不改变选择、prompt、trace；
- 回归：原 `select_evidence` 契约与既有测试继续通过。

## 6. 验收表

| 验收面 | 证据 | 判定 |
| --- | --- | --- |
| 联合选择 | 非平凡 fixture、确定性/并列测试、50 题 trace | 通过（工程行为） |
| 三值判断 | 三桶测试；Unknown 不消失、不承担直接支持 | 通过 |
| 条款版本 | 部分/整文替代测试；无关系记 unknown | 通过（工程行为） |
| 分歧保留 | 合成 fixture 保留双方；预算不足显式不完整 | 通过（fixture 行为，非真实医学冲突） |
| 预算 | 标签后渲染 ≤B、总条数 ≤k；长候选跳过；空池/不可行 | 通过 |
| 优化核查 | 小池穷举；本次 fixture gap=0；支持 n≤16 | 通过 |
| 接线/泄漏 | 50/50 标签进入证据块；gold 扰动不变；0 外部请求 | 通过 |
| 回归 | 173 passed，旧选择器契约保留 | 通过 |

## 7. 限制与后续数据工作

- 角色模板是**开发规则**（`pace-dev-role-template-20261028-v1`），未经专家审核；真实角色元数据缺失。
- 真实版本关系未提供；50 题所有候选/选中条目版本状态均为 `unknown`。条款/整文替代行为仅由合成 fixture 验证。
- 真实同适用范围冲突元数据缺失；比较行为仅由 fixture 验证，不能据此声称真实分歧已覆盖。
- 1 题 observation 角色未覆盖，已显式保留，未补造证据。
- 50 题离线运行只证明工程接线与选择行为；不证明答案质量提高、医学有效性或临床可用性。
- 正式 B/c/S 冻结、独立隐藏集、专家审核仍待后续里程碑。

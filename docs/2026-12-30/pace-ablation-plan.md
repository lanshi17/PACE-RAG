# PACE 消融实验计划：HEAD 上的四项单机制消融

2026-12-30 · [v7 冻结方案](../2026-12-22/pace-confirmatory-protocol-v7.md) · [快照版本表](../../eval/src/ours/README.md)

**范围**　只保留 4 项，全部在当前 HEAD（`05ce2cd`）上执行，不加载 `eval/src/ours/versions/` 下的历史快照。每项只关闭一个机制；Full 臂与 −X 臂共享同一索引、同一交付流程和同一生成器。状态：planned，尚未执行。

**背景**　v9 技术评测的 H2 联合标准未满足（误用 P−S −0.0056，95% CI [−0.0389, +0.0278]）。因此本计划的目的不是逐项证明机制有效，而是查出 P 相对 S 的增量里哪一部分有贡献、哪一部分应当移除。判读规则必须允许"无贡献"这个结论。

## 共同锁定

除被消融的那个开关外，两臂完全一致。运行前先把实际取值读出并记录哈希，不能只记"与 Full 相同"。

| 项目 | 取值 | 来源 |
|---|---|---|
| 代码版本 | HEAD `05ce2cd` | 流程与 v19 等价；v19 之后三个提交为非流程变更 |
| 截止日索引 | 与 v7 相同 | v7 协议 |
| 检索通道 | BM25 + BGE-M3 向量，RRF 融合 | `SearchRequest.channels` 默认 `("bm25", "vector")` |
| 每通道候选上限 | 8 | `DEFAULT_CANDIDATE_LIMIT`（`service/contracts.py:43`） |
| 每臂条数 / 预算 | k=16 / 8192 tokens | `SearchRequest` 默认（`service/contracts.py:107-108`） |
| 必需角色 | 实际运行值（默认仅 `guideline`） | `DEFAULT_REQUIRED_ROLES` |
| 打包 profile | `baseline` | `SearchRequest.optimization_profile` 默认 |
| 交付流程 | `application/qa.py` → `application/prompt.py` 的 `DEFAULT_SYSTEM_PROMPT` | v7 协议指定 |
| 生成器 / 核验 / 安全回调 | 与 v7 相同 | v7 协议 |
| 重复次数 | 每题每臂 3 次 | v7 协议 |

**终点**　H2 六终点：误用率，以及任务成功、忠实性、完整性、正确且有据的义务覆盖、有效回答覆盖。检索侧机制（v10、v11、v04）另记 gold 来源召回、宏平均断言重叠、平均入包锚点数。

**统计**　每题 3 次重复先取均值，再压缩到题目级；臂间做题目级配对差，整族分层 bootstrap 重抽 10,000 次取 95% 区间，与 v7 一致。

## 四项

### 1. v16 两级证据层级加权

| 项目 | 内容 |
|---|---|
| 来源版本 | `v16-two-level-evidence-0004560` |
| 机制 | 选择目标里按证据级别加分（LEVEL_1 0.5、LEVEL_2 0.1），并在渲染行标注级别 |
| 关闭方式 | `search(..., include_evidence_level=False)`（`service/search.py:132`），已暴露为参数 |
| 前置核查 | 见下方"关闭后行为" |
| 状态 | planned |

关闭后行为有三处同时变化，不是纯打分开关：

1. 目标函数不再加级别分（`evidence/joint_selection.py:575-579`）。
2. 渲染行不再输出"证据级别"标签（`evidence/joint_selection.py:461`）。
3. 角色 `case_data` 在渲染行与证据包项中改写为 `observation`（`evidence/joint_selection.py:455`、`evidence/pace_package.py:574`）。

第 2、3 项会改变送进生成器的证据块文本，因此 −X 臂与 Full 臂的差异同时来自打分和提示文本。代码注释说明这正是层级引入前的冻结回放状态（`evidence/joint_selection.py:251-252`），所以按"回到层级前状态"定义是自洽的；但必须在报告里写明这是打包的关闭，不把差异单独归给级别加分。

### 2 + 3. v10 分面候选保留、v11 受保护分面候选加分

两者是同一条链上的两步，单独各自对 Full 比较会互相混淆，因此用链式臂设计：

| 臂 | 配置 |
|---|---|
| A0 | Full（HEAD） |
| A1 | −v11：保留分面候选但追加到尾部，`facet_reserve_bonus=0`（即 v10 状态） |
| A2 | −v10：不做分面保留，候选池只取查询级 RRF 结果 |

判读：v11 的贡献 = A0 − A1；v10 的贡献 = A1 − A2；A0 − A2 是两者合并效应。

| 项目 | v10 | v11 |
|---|---|---|
| 来源版本 | `v10-facet-candidates-6195e9c` | `v11-protected-facets-2ec388b` |
| 机制 | 查询级 RRF 之后，为每个分面保留至多 2 个未被选中的候选（该分面融合排序的首项与末项），避免只在单一分面出现的专指段落被整题 RRF 抹掉（`service/search.py:270-307`） | 保留候选在选择目标中加 `facet_reserve_bonus`（默认 1.0，`evidence/joint_selection.py:568`），并把保留候选插到排序前部 `reserve_slot = min(len(candidate_ids), max(1, k // 3))`（`service/search.py:304`），避免其检索名次过低而进不了预算内选择 |
| 关闭方式 | 跳过 `service/search.py:270-307` 的保留块 | `facet_reserve_bonus=0` 且保留候选改为尾部追加 |
| 开关是否已暴露 | 否 | 否 |
| 状态 | planned | planned |

需要先知道的三件事：

- **开关未暴露。** `search()` 构造 `JointSelectionConfig` 时只传 k、token_budget、required_roles、comparison_intent、include_evidence_level（`service/search.py:394-400`），`facet_reserve_bonus` 无法从调用方传入。两项都需要一处代码改动（或绕过 `search()` 直接调 `select_joint`）。改动单独提交并记录，不改 `eval/src/ours/versions/` 下的快照。
- **单查询时为空操作。** 保留块只在 `len(per_query_rankings) > 1` 时执行（`service/search.py:271`）。若运行里题目只有单一查询，这两项消融恒等于无差异，应先统计多查询题占比。
- **v10 提交里还有不可消融的部分。** 同一提交引入了 BM25+向量强制 RRF 的 fail-closed 门（`RetrievalConfigurationError`）与类型收窄断言。关掉它只会允许单通道回退，违反 v7 对双通道融合池的锁定，因此本项只消融分面保留。

历史参考（不作为本次效应证据）：`docs/archive/2026-11-27/pace-service-facet-replay-v33*.json` 共 10 份回放产物，50 题上 gold 来源召回在所有 reserve 变体间都是 0.94–0.95，宏平均断言重叠在 0.865–0.889 之间。这提示两项机制的收益可能很小；但那是旧选择器下的数字，[v6 复审](../2026-12-21/pace-experiment-design-review-v6.md)记录这些旧消融在当前选择器下不能复现（首次偏离在 PU-L1-004），必须重跑。

### 4. v04 图检索 seed anchors

| 项目 | 内容 |
|---|---|
| 来源版本 | `v04-graph-seed-anchors-ddb561e` |
| 机制 | 从查询条件的三值分类里取"非明确不适用"的锚点作为图检索种子（`service/search.py:216`） |
| 关闭方式 | 从 `SearchRequest.channels` 去掉 `"graph"`。种子只喂图通道（`condition_seed_anchors` 全仓只有这一处调用），所以关掉图通道等价于关掉种子 |
| 前置核查 | **默认通道不含 graph**（`DEFAULT_CHANNELS = ("bm25", "vector")`）。若实际运行没有显式传 `"graph"`，本项恒为空操作，应从清单剔除 |
| 状态 | planned，条件性 |

## 剔除项

| 版本 | 剔除理由 |
|---|---|
| v02 条件池前置过滤 + diverse top-k | v12 重写了整个 `retrieval/`，当前 `retrieval/pipeline.py` 已无 `diverse`/`prefilter` 逻辑，只能做快照级；旧快照不含当时的驱动脚本与数据，可运行性未验证 |
| v03 BM25 候选池过滤位置 | 同上 |
| v05 stage-B 评测栈 | 11 文件 3341 行打包变更，相邻快照对比无法归因到单一机制 |
| v06 ReMe+ 证据流水线 | 7 文件 3515 行打包变更，同上 |
| v07 服务边界拆分 | 服务边界重构，非检索/选择/生成/核验机制 |
| v08 v33 证据最小化提示 | v 系列提示不在确认性 H2 运行路径上：v7 指定 `application/qa.py`，它用 `application/prompt.py:159` 的 `DEFAULT_SYSTEM_PROMPT`，既不是 v33 也不是 v34，也不含证据义务账本；`pace_runtime/pipeline.py:561` 默认用 V28 且账本 opt-in 关闭 |
| v09 检索防护加固 | 5 行改动，效应不可测 |
| v12 真值库 + QA 门 + postcheck | 37 文件 3112 行打包变更，同 v05 |
| v13 BM25 索引漂移 fail-closed | 只在索引覆盖漂移时生效，正常语料下不触发 |
| v14 / v15 医学 E1–E7 | 只改 `ours.py` 评测适配器，流水线核心未变 |
| v17 v6 冻结配套对齐 | 21 文件 1783 行打包变更，同 v05 |
| v18 快照回归修复 | 63 文件 188 行，主要是 `src/` 布局迁移 |
| v19 Phenopacket v2 | 未提供患者上下文时各维度保持 Unknown，对当前框架惰性；只有确认性运行确实喂 Phenopacket 上下文才需重估 |

## 前置核查清单

1. 读出并记录实际运行配置：k、token_budget、candidate_limit、channels、required_roles、comparison_intent、optimization_profile、fragment_threshold_tokens。
2. 统计多查询题占比；为 0 则 v10、v11 无差异。
3. 确认是否传 `"graph"`；不传则 v04 无差异。
4. 为 v10、v11 准备代码改动，单独提交。
5. 确认 v16 的"关闭"同时改变渲染行与角色名是否可接受（见该项说明）。
6. 旧回放测试 `tests/test_facet_boundary_reserve_ablation.py`、`tests/test_facet_endpoint_reserve_factorial.py` 在当前工作区的通过情况。[v6 说明](../2026-12-21/v6/README.md)记录为 4 通过 / 3 因历史基线不匹配失败；本次未运行。

## 结果落盘

每项一份 `eval/reports/pace-ablation-<id>.{json,md}`，格式照 `eval/reports/e7-m4-split`：status 头 → 臂表 → 题目级配对差与 bootstrap CI → 限制。报告须写明臂间除被消融开关外的全部锁定项取值。

## 未验证

- 各项开关在实际运行配置中的取值未读出（只读了代码默认值）。
- v10、v11 的代码改动尚未编写，也未试跑。
- `facet_evidence_indices`（`service/search.py:423`）是选择完成后的覆盖归因输出，不是 v10 的输入开关；早先把它当作 v10 开关的说法有误，以本文件的 `facet_reserve_ids` 为准。
- `facet_coverage_weight` 不属于 v11：它来自 `evidence/coverage_balance.py` 的 `facet_balanced_v1` profile，在默认的 `baseline` profile 下已是 0.0。

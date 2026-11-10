# 映射验收规则修正说明(任务 1 交付)

日期:2026-10-19。实现版本:`mfv-impl-20261019-v1`(原 `mfv-impl-20261017-v2`);政策版本不变:`mfv-policy-20261016-v1`。

## 1. 问题

`vector_policy.py` 的 `verify_mapping` 旧实现中,唯一候选且 `occurrences==1` 的 **`partial_overlap`**(两侧均未完整覆盖,但最长公共块 > `PREFIX_ONLY_CHARS`)被升级为 `verified`。这会放过"长前缀相同、后文不同"的行:同一文献的不同版本/改写段落可被误判为已核实映射,进而参与向量聚合。

## 2. 新规则(候选命中 ≠ 已核实映射)

- **候选命中(candidates)**:按 `_longest_block` 对齐记录,含 `match_type`、span、coverage、`occurrences`。`PREFIX_ONLY_CHARS=200` **仅用于候选发现下限**:低于它的部分重叠连候选都不记录(记 `short_partial_overlap`)。
- **已核实(verified)**:当且仅当唯一候选满足以下全部条件:
  1. 匹配类型为 `equal` / `anchor_in_row` / `row_in_anchor` 之一(即**至少一侧完整覆盖**;多片段聚合场景依赖 `row_in_anchor`);
  2. 该 source 内无多个全覆盖候选(`ambiguous_candidates` 不通过);
  3. 公共块在行正文中唯一出现(`ambiguous_position` 不通过)。
- **部分重叠(`partial_overlap`,两侧均未完整覆盖)**:只保留为候选诊断,一律 `unresolved`,reason=`partial_overlap_unverified`。**除非有独立可复核的来源坐标证据**(当前材料中没有该证据源);不得通过调高 `PREFIX_ONLY_CHARS` 解决。
- 其余规则不变:非同源 `unresolved`;映射锚点不在候选中 `mapped_not_qualified`。

## 3. 测试

`tests/test_pace_vector_policy.py` 改写并新增:

- 正例:完整包含(`anchor_in_row`)verified、`row_in_anchor`(多片段场景)verified;
- 反例:长共享前缀+后文不同 → `partial_overlap_unverified`,候选仍记录(含 span);
- 边界:`PREFIX_ONLY_CHARS` 处 `short_partial_overlap`,`PREFIX_ONLY_CHARS+1` 仍 `unresolved`(不再升级);
- 既有规则保持:多候选 `ambiguous_candidates`、重复块 `ambiguous_position`、异源 unresolved。

结果:13 项全部通过(2026-10-19 运行)。

## 4. 成员变化清单

见 `benchmark/results/pace_research/offline_compare/pool_member_change-20261019-v1.json`(**真实基准**:直接对比留存 v2 与 v3 扫描产物的 `pool` 块,材料指纹一致,零 API):

- 新池锚点 121 → 145:新增 55、移除 31(净 +24);
- 已核实行 179 → 194;逐行状态变化 101 条;
- `partial_overlap_unverified` = 264 为当前实现下的**存量总量**,不是本轮"全部转出数量";
- 旧实现(v2)的全部未核实行 288 条当时均记为 `ambiguous_candidates`(无部分重叠区分)。

早先以"新实现上模拟旧规则"得到的 176→145 为模拟中间规则对照,不代表留存 v2 池,已废弃。逐题选择与覆盖变化随 v3 重扫产物报告。

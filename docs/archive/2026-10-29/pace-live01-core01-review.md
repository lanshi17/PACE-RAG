# PACE-LIVE-01 / PACE-CORE-01 评审验收

日期：2026-10-29（Asia/Shanghai）。依据：[原任务单](../2026-10-28/pace-implementation-task-release.md)。评审方只做证据核对、本地复验和任务发布。

## 1. 判定

| 项目 | 评审结论 |
| --- | --- |
| PACE-LIVE-01 成功计量 | 未通过：0/6 成功 HTTP 响应，0/3 完成单元 |
| PACE-LIVE-01 异常路径与执行边界 | 通过：1 次预留、发送状态未知、立即停机、其余未开始、封存后 5 次作废 |
| PACE-CORE-01 50 题离线接线 | 通过该子项：50 条完整记录、标签渲染、预算与交付哈希可核对 |
| PACE-CORE-01 联合选择契约 | **部分通过，暂不关闭**：比较覆盖与目标函数存在以下可复现缺口 |

LIVE 已封存，执行任务结束；成功计量目标仍未达成。CORE 的既有实现和离线结果保留为开发基线；不以本次评审将其升级为完整联合选择契约通过。

## 2. 已核对的证据

- LIVE 的验收记录、报告与发布基线的 18 项代码哈希一致，当前文件亦一致；完整规格 SHA256 与报告 `internal_spec_sha256` 一致。
- LIVE 账本恰为一条 reserve、一条 error；`sent=null`、usage/request_id 缺失。预留 `(8008×1.25 + 4096×10)/1e6 = US$0.05097`；对账总费用 null。封存记录关联对账及本地测试哈希，剩余 5 次作废。
- LIVE 本地报告确为 `159 passed in 9.07s`，SHA256 `0fb23d67dc3892275047341e938992029d15ef958f6c59109abc6f9aeddcac5e`。
- CORE 的 manifest、逐题、汇总与渲染示例 SHA256 与交付一致；两项新增实现文件与 manifest 指纹一致。50 题唯一，证据块最大 8172 tokens，均 ≤8192；1 题缺失角色为 PU-L2-029。
- CORE 本地报告确为 `173 passed in 5.23s`，SHA256 `7d285ab4557e87119fa53d0185275a115900f553a68f5ded076d26dfe4a15c11`。
- 评审方另行运行 `tests/test_pace_joint_selection.py`、`tests/test_pace_offline_adapter.py`、`tests/test_prenatal_evidence.py`、`tests/test_prenatal_supersession.py`：**62 passed in 2.10s**，使用 `-o addopts='' -q -p no:cacheprovider` 和本地 `.venv/bin/python`，无外部模型请求。
- 原封存历史材料的哈希与发布基线一致。

本轮另外启动的全量重放在既有向量映射的 `SequenceMatcher` 重算阶段耗时较长，由评审方停止（退出码 130），未进入 50 题选择与新结果写出；临时目录已清理。**不将这次未完成重放作为通过证据，也不把它归为实现测试失败。** 上述 50 题结论限于原产物、实现与逐题核对，独立执行证据为 62 项回归及下述最小反例。

反例实际输出、复验命令和被评审代码指纹保存于 [评审证据 JSON](pace-live01-core01-review-evidence.json)。

## 3. F1：比较完整性会误报通过

位置：`prenatal_rag/evidence/joint_selection.py` 的 `_objective`、`_marginal`、`select_joint` 比较汇总（当前第 265/282、320、456–458 行）。`comparison_group` 未参与覆盖身份；比较双方仅取全局 `comparison_side` 集合。

本地反例：两个冲突组 g1/g2 均使用 A/B 标签，共 4 个候选，k=2。仅选中 g1-A 与 g1-B 时：

```json
{
  "selected": ["g1-a", "g1-b"],
  "required_group_sides": [["g1", "A"], ["g1", "B"], ["g2", "A"], ["g2", "B"]],
  "reported_comparison": {
    "required_sides": ["A", "B"],
    "preserved_sides": ["A", "B"],
    "missing_sides": [],
    "complete": true
  }
}
```

g2 未覆盖却报告完整。另一个反例：`comparison_intent=True` 但候选没有任何比较元数据时，同样返回 `complete=true`、无 incomplete reason。预期比较方也不能只从“已召回的候选”反推，否则召回时缺失的一方无法被发现。

修复需要按 `(comparison_group, comparison_side)` 跟踪，并显式区分预期比较方、已召回方和已选方；无依据时标 unknown。当前 `pace_offline._logical_payload` 固定传 `comparison_intent=False`，必须保留问题比较意图与“尚无已核实冲突元数据”的差别，不能通过关闭意图抹去缺口。

这属于原任务“分歧保留与无法容纳时显式不完整”的未满足项。原两方 fixture 测试通过不足以覆盖该语义。

## 4. F2：选择时的边际收益与登记目标不一致

位置：`prenatal_rag/evidence/joint_selection.py::_objective` 与 `_marginal`（当前第 255、290 行）。

`_objective` 包含来源多样性、新增角色数量、缺角色/缺比较方惩罚等；`_marginal` 未按同一函数计算差值，遗漏来源多样性与缺失惩罚，一个候选新增两个角色仍只加一次 role_weight，还存在未计入 `_objective` 的桶奖励。`brute_force_best` 则自行构建默认配置，不能核查调用方自定义权重。

本地反例：a/b 同源 S1，相关性 1.0/0.9；c 来源 S2，相关性 0.1；均 Applicable、guideline，k=2，预算充足，`source_diversity_weight=10`。a 选中后：

| 下一候选 | `_marginal` 返回 | 已登记目标的真实增量 |
| --- | --- | --- |
| b | 1.4 | 1.4 |
| c | 1.1 | 11.1 |

当前选择 a+b，报告目标值 19.4；a+c 的目标值为 29.1。这证明实现没有执行所声称的“该目标的贪心边际最大选择”。本项不要求贪心达到全局最优；需要选择、轨迹和穷举核查使用同一目标与配置。

## 5. 下一步

以上两个缺口纳入 [PACE-CORE-02](pace-core-02-task.md)，与生成/引用/后检接线一并交付；通过后关闭 CORE-01 的剩余契约项。仅发布这一项零外部 API 工程任务，不追加 LIVE 补跑或付费探针。

真实版本/冲突元数据缺失、角色规则未经专家审核、16-token 余量未一般标定、真实成功计量未达成继续如实登记。M8 不作推进门槛。

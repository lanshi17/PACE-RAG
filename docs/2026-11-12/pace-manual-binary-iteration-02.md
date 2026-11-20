# PACE 金标驱动迭代 02：逐条 must-have 评估（2026-11-12）

## 依据与边界

承接 [迭代 01](pace-manual-binary-iteration-01.md)：R4 的本地二分判断为非专家开发信号；同包 provisional sidecar 也没有外部信任根。两者不能当正式 gold 或临床验收。

交叉核查 19 个三臂全“否”命题时，旧 PACE 离线选择产物在 16/19 个命题对应题目中选中了至少一个 `gold_sources` 来源；但仅 3/19 个命题选中了按命题词面重合度最高的锚点。这里的 source 与锚点数字来自不同冻结批次的探索性对照，且词面重合不是语义支持证据；它只能说明来源级召回可能掩盖题内段落缺失，不能据此判定哪条证据正确。

原始批次 Judge 只给一个 `completeness` 分数，无法指出 40 条 must-have 中哪些具体遗漏。故本轮增强评估层粒度，继续保持生成输入不读取 gold。

## 本轮实现

- Judge 对 `must_have_statements` 逐项输出 `claim_assessments`：`must_have_index`、六类 verdict 和简短理由。类别包括 `expressed_supported`、`expressed_unsupported`、`not_expressed`、`wording_difference`、`evidence_insufficient`、`cannot_determine`。
- 校验要求每项恰好出现一次、序号唯一连续、verdict 合法、reason 非空；缺项或重复作为已发送后的 Judge 契约错误处理，并保留实际 usage。
- 汇总保留各类别计数；仅 `expressed_supported` 计入模型判定的支持率，不把其余失败类型折叠成一个原因。
- `judge_adapter` 把逐项结果和汇总保存在 `answer_judge.payload`。本地 HTTP stub 对每项返回 `cannot_determine`，明确表示 stub 不模拟语义判断。
- 生成仍只接收问题与所选证据。逐项结果是模型 Judge 输出，不是专家签核，不能导入专家 sidecar 或替代人工复核。

上一轮的 generation prompt 也已按版本隔离：`pace-v1` 保留原始内容和固定 SHA-256
`70c310ec52b1a25cfe25d66cf2d60bb1ab8e0f7831d1af7571e7d3e3eb92efe8`；本轮候选使用
`pace-v2`。证据包记录 `system_prompt_version`，EVAL 规格缺省为 v1，gpt-6-luna 候选明确绑定 v2。
只读重建旧 EVAL04 十题三臂包后，30/30 个 system/user/evidence/message 哈希相符。

## 验证

- `tests/test_qa_judge_claim_assessments.py`：逐项覆盖、六类 summary、空列表、重复/越界/bool 序号、非法 verdict、空 reason 和多余字段。
- `tests/test_pace_eval_01c.py::test_fixed_candidate_binds_cap_and_credentials`：本地真实请求链路中，Judge 输出条数与冻结题目 must-have 数一致并进入单元记录。
- `tests/test_pace_prompt_versions.py`：固定 EVAL04 的 30 个单元在 v1 下重建全部四类消息哈希，0 mismatch。
- Judge/预算/endpoint、EVAL-01A/B/C 和 CORE-02 chain/E2E 关联测试组通过。
- 一次首轮 E2E 回归因本地 stub 仍返回旧 JSON 失败；更新 stub 后 CORE-02 chain/E2E 关联用例通过。该修复只改本地测试服务，不为模型伪造语义标签。
- `git diff --check` 通过；未发外部模型请求，未改历史 batch/ledger/packet。
- `tests/test_pace_diag_02b.py` 的整套历史验收仍拒绝当前工作区：它绑定 2026-11-01 的冻结代码/测试指纹，而当前有多处不一致（包括 pricing、judge、prompt、PACE eval 与测试文件），不是只由本轮改动造成。只读核查显示数据库 quick-check 正常；历史诊断产物和输入清单未改写；单独的 30 包 v1 消息哈希重建通过。
- 对现有 `pace-sota-a01-real50-20261109-v1` 做只读 candidate preview：问题/请求计划仍匹配，但 `prompt_version` 与 `code_current` 均为 false，`external_requests=0`。该旧候选不能覆盖本轮 v2 变更，后续执行前必须生成并独立验收新候选。

## 历史 Judge 分数对照（探索性）

将能取到 completeness 分数的旧 EVAL03/04 单元与同题逐条本地判断对齐：仅 19/30 个题臂单元有有效 Judge 分数、覆盖 73 条人工判断；另 10 个单元因旧批次硬停而 `not_started`，1 个 Judge 请求失败。可用子集里，completeness 分数区间从低到高时，本地“是”率依次为 3/13、7/28、11/20、10/12。这个小样本只显示聚合分数与逐条标签有描述性关联；判定来自单人本地判断，且“表达+证据支持”合在一个二值标签中，不能用于显著性或阈值选择。它支持新增逐条字段来定位差异，但不证明新 Judge 更准确。

## 后续

下一次合规的新批次会同时记录 aggregate completeness 与每条 must-have 的模型判定，从而区分遗漏、表达但缺乏支持、证据不足和无法判断。要评估实际收益，仍需按新代码哈希重做 candidate/preflight，并取得固定 `gpt-6-luna:stable` 的 provider、route、凭据和价格登记；模型 Judge 结果之后还需与可信专家裁定对照。当前实现本身不证明回答质量提升。

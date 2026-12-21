# PACE-EVAL-01A 交付：受控三臂开发对照入口与评测前置

状态：**已实现、本地验证完成、零外部 API。** CORE-02 的 F3/F4/F5 与 R1 已收口；P/A11/S_mmr 共用同一消息、评分与计量口径。真实运行仍待评审方发布批次。

## 1. 修复

### 1.1 F3：真正消费 Judge 响应

- 删除客户端适配层的固定评分；`benchmark/pace_research/judge_adapter.py` 委托既有 `judge_answer`（四项分项）与 `judge_safety`（严格四 bool 契约），分数只能来自响应体。
- 答案 Judge 严格契约：`faithfulness / answer_relevance / completeness / answer_correctness` 四项齐全、数值、落在 [0,1]；缺字段、非法 JSON、空响应 → `answer_judge_failed`，保留 usage/request_id/response_model/endpoint。
- `required` 答案 Judge 未配置 → `answer_judge_unavailable`，**零请求**。
- 生成/答案 Judge/安全 Judge 分别校验 usage 必需字段（`prompt_tokens`/`completion_tokens`/`total_tokens` 非负整数）；缺失即 `*_metering_failed`，保存已完成内容、`stop_after_unit=True`，阻断后续步骤与后续单元。
- 保存实际 Judge payload、四项分项、`final_score`（`GenerationMetrics.weighted_mean` 同权重 0.25/0.15/0.25/0.20 归一）与 payload 哈希。
- 回调异常与结算异常均被捕获：答案落盘、异常入 `notes`，不吞证据。

### 1.2 F4：版本关系与引用使用分开

- 证据包新增 `supersedes`（`scope`=clause/whole_source、目标 source/clause/anchor、basis）与 `clause_id`；**不再**从冲突 group/side 推断替代。
- 后检状态区分：`stale_only`（替代项在包内但未引用）、`mixed_comparison`（双方都引用）、`current_unavailable`（替代项不在包内）、`no_superseded_citations`、`unknown_relations`、`no_citations`。
- 原先把“只引 E1”断言为 `mixed_comparison` 的测试已修正为 `stale_only`；新增整文替代、同源未替代条款、无替代关系的分歧组、关系未知等用例。

### 1.3 F5：契约通过 ≠ 安全通过

- `contract_valid` / `safety_passed` / `review_required` 三字段独立。
- `violates_flags=true` 是合法判定：`safety_checked`、`contract_valid=true`、`safety_passed=false`、`review_required=true`，`safety_quality_score=0.0`，单元仍 `completed`（进入质量结果，不当作基础设施失败）。
- 未执行/未发送 → `safety_pending`；解析或契约失败 → `safety_failed`；规则命中只置 `review_required`。

### 1.4 R1：目标差更正

CORE-02 把缺失的 CORE-01 目标基准当 0，`+19.195` 实为当前均值。更正按**同一 v2 候选属性/目标/配置**重算旧、新集合的 F：

| 指标 | 值 |
| --- | --- |
| 可比题 | 50 / 50 |
| 无法重构（null） | 0 |
| 平均 ΔF（新−旧） | **+0.001449** |
| CORE-02 原报“平均差” | +19.195456（= 当前均值，不能作为改善证据） |

原 CORE-02 产物未改动；更正文件声明 `supersedes` 的字段，`null` 表示不可比而非 0（有单测覆盖）。

## 2. 三臂受控入口

`benchmark/pace_research/pace_eval.py`，`--mode offline|local|real`：

- **共用**：候选池、候选元数据、标签渲染器（`build_package_from_selection`）、预算函数（标签后 token）、生成适配器、答案/安全 Judge、引用/版本后检、账本。
- **分流**：P = `pace-joint-selection-20261029-v2`；A11 = 前置过滤 + c=2；S_mmr = 无过滤/无限额 MMR λ=0.7。
- **real 模式**：要求批次验收 + 代码指纹一致；本项未发布批次，一律 fail-closed，`--mode real` 退出且不发送。

### 2.1 50 题离线

| 臂 | 平均入选 | 最大证据块 token | 缺角色题 | 预估成本下界（US$） |
| --- | --- | --- | --- | --- |
| P | 6.78 | 8175 | 1 | 4.618633 |
| A11 | 6.30 | 8165 | 5 | 4.618740 |
| S_mmr | 6.42 | 8175 | 3 | 4.619116 |

- 比较状态：147 `not_requested`、3 `unknown_metadata`（无已核实冲突关系，不声称完成）。
- 请求计划：`50×3×2 + 3×n_L4 = 300 + 9 = 309`（n_L4=3）。
- 预估为下界：生成按完整消息 + 4096 输出上限；Judge 的答案长度在发送前未知，字段标 `judge_input_is_lower_bound=true`，实际预留须按已生成答案重算。

### 2.2 本地三臂闭环

| 项 | 结果 |
| --- | --- |
| 单元 | 6（3 臂 × 普通 PU-L1-001 + L4 PU-L4-001） |
| 请求 | 15 = 计划 15（普通 2、L4 3） |
| 完成 | 5（S_mmr/L4 因 malformed 安全 verdict → `safety_failed`） |
| 合法分数变化 | 高分组 `0.857059`、低分组 `0.385294` 均进入保存结果 |
| 负面安全判定 | A11/L4 `safety_passed=false`、`quality=0`、状态 `completed` |
| 账本 | 15 预留 / 14 结算 / 1 error（malformed verdict 记 error 但保留 usage） |

硬停场景：第 2 单元生成返回 500 → 3 次请求后停止，其余 4 单元 `not_started`。

## 3. 验收表

| 验收面 | 结果 |
| --- | --- |
| F3 Judge 消费 | **通过**：非法/缺字段/缺 usage/required 未配置/回调异常均失败并留证；两组合法分数改变结果 |
| F4 版本作用域 | **通过**：stale_only / mixed / unavailable 分离；显式替代目标；不从冲突组推断 |
| F5 安全语义 | **通过**：三字段独立；`violates_flags=true` 不得输出通过 |
| R1 目标更正 | **通过**：同配置重算，ΔF=+0.001449；缺失不置零 |
| 三臂同口径 | **通过**：同消息对象、同预算函数、同评分与计量 |
| 请求计划 | **通过**：309 = 300 + 9，与 n_L4 一致 |
| 本地正例/失败 | **通过**：15/15 请求、5 completed、1 safety_failed、4 not_started 硬停 |
| 真实门禁 | **通过（未激活）**：real 模式 fail-closed，无外部请求 |
| 可复现 | **通过**：653 passed；产物/代码/材料/缓存哈希齐全 |

## 4. 交付物

目录：`benchmark/results/pace_research/eval/pace-eval01a-20261029-v1/`

| 文件 | SHA256 |
| --- | --- |
| `offline-plan.jsonl` | `8bdd240d47e9574545b8276c1fe9f40c4a6593ed6a957aa28d60ea2ca84dab9d` |
| `offline-summary.json` | `3cc83a8069d716a46fa926da3211c411bec93f435c7eec3e041b5b179a27343b` |
| `request-plan.json` | `cb1b279bb7e97249c90aef2c6e136de4087e04a84ff115502abe34448ff73a62` |
| `r1-objective-correction.json` | `98d0be85bd2095c70de7f1668a5774f35963ea7e79842cf875e9d940a46bfa75` |
| `real-candidate-spec.json` | `3b3dbc7d288fe7bb4dc769faa8e12324e8f2161a9b100a4da45266e4c5f72218` |
| `code-fingerprints.json` | `5064a56fb9f2c1c852c1373a40f20c6577d3aab335d2b83a79be56093b4297b5`（38 项） |
| `manifest.json` | `4de512e9ac0e6f5c7df079f9c7fdb4996206d2b32fca48d6ace08ec66cc08c49` |
| `acceptance-table.json` | `9914451af1b76193b7db0e135c450eefe400653d1884d60ed5e0640464ffdb61` |
| `local/units.json` | `db573246b18106c8145299a4476787c91ac850ac21a8d9c5cdc798c2b4c28b98` |
| `local-hardstop/units.json` | `5721903fc78ebef85f1846af563bcaea1a29a69b833b96f687c39f75a82c6b4b` |

- 测试：**653 passed in 30.47s**，退出码 0
- 报告：`benchmark/results/pace_research/metering/pytest-report-20261029-eval01a.txt`
- SHA256：`b55257d347aebf062ff67363e1e9ec74bbdf10fb3e29616a1e90ae2fcd0ae1f3`
- 池缓存：`.../core/pace-core02-20261029-v1/pool-cache.json` SHA256 `413cccec…`，policy `mfv-policy-20261016-v1`

复现：

```bash
OUT=benchmark/results/pace_research/eval/pace-eval01a-20261029-v1
.venv/bin/python benchmark/pace_research/pace_eval.py --mode offline --out "$OUT"
.venv/bin/python benchmark/pace_research/pace_eval.py --mode local --out "$OUT"
.venv/bin/python benchmark/pace_research/pace_eval.py --mode local --hardstop --out "$OUT"
.venv/bin/python benchmark/pace_research/r1_objective.py --out "$OUT/r1-objective-correction.json"
```

目录已存在且非空时拒绝覆盖。

## 5. 真实验证候选规格（待发布）

`real-candidate-spec.json`：

| 字段 | 值 |
| --- | --- |
| 题 | `PU-L1-001` |
| 臂 | P → A11 → S_mmr，每臂生成 + 答案 Judge |
| 请求 | 6（3×2），不含安全 Judge |
| 模型/路由 | 生成与 Judge 均 `gpt-5`；`https://linxi.chat/v1`；`POST /v1/responses` |
| 上限 | 输出 4096；k=16、B=8192、c=2、λ=0.7；消息余量 16 |
| 预算 | US$1.00（官方 Standard 价折算） |
| 逐臂预估下界 | P 0.092641、A11 0.092371、S_mmr 0.092371；合计 **0.277384** |

该文件不建账本、不执行；`batch_id` 留空由评审方发布。

## 6. 分析协议与未完成项

**预登记对比**：P−A11 与 P−S_mmr，主指标 `final_score`；同题先按 repeats 聚合再题级配对；报告有效配对数、每臂失败率、质量分项、引用/安全状态、tokens 与官方价成本。失败单元不填 0、不复用答案；合法低分与安全违规不是基础设施失败。只对完整配对题做主比较，成功子集描述统计单列。本轮为开发探索，不升级为确认性结论。

**仍未完成**：真实冲突/版本元数据缺失（comparison `unknown_metadata`、version `unknown`）；角色为开发规则；本地 stub 不证明模型质量或临床有效性；16-token 余量未标定；真实成功计量（6/6 响应、3/3 单元）未达成；未发布付费批次。

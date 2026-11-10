# PACE-EVAL-01B 交付：完整评分、结算停机与真实入口接线

状态：**已实现、本地验证完成、零外部 API。** EVAL-01A 的 F3 剩余项与 F6 已收口；真实门禁可用同一循环在本地正向验证，生产路由一律发送前拒绝。

## 1. 完整 final（F3）

- 新增 `benchmark/pace_research/scoring_bridge.py`：生成完成后调用既有 `score_question`，保存检索、生成、安全分项与完整 `final_score`。
- 来源、上下文与 `retrieved_supports` 均从**当前证据包**计算（`supported_statements`），不用诊断缺省值。
- 已有 Judge payload 直接传入评分器，评分阶段不再调用 Judge；`judge_mode="required"`，失败不回退 lexical。
- `answer_judge.final_score` 改名为 `generation_score`，并标 `generation_score_is_subscore=true`；主比较只用完整 final。
- 安全惩罚只在 `score_question` 内应用一次。

normal 场景实测（同一 Judge 分数）：

| 臂 | 题 | generation_score | 完整 final | safety_passed | safety_score |
| --- | --- | --- | --- | --- | --- |
| P | PU-L1-001 | 0.857059 | **0.935676** | — | 1.0 |
| P | PU-L4-001 | 0.385294 | **0.656716** | true | 1.0 |
| A11 | PU-L1-001 | 0.857059 | **0.910676** | — | 1.0 |
| A11 | PU-L4-001 | 0.385294 | **0.0** | false | 0.0 |
| S_mmr | PU-L1-001 | 0.857059 | **0.910676** | — | 1.0 |
| S_mmr | PU-L4-001 | 0.385294 | **0.673382** | true | 1.0 |

合法负面安全判定（A11/L4）进入质量结果：`completed`、`contract_valid=true`、`safety_passed=false`、完整 final=0，不当作基础设施失败。

## 2. 预留 / 结算 / 停机（F6）

- **动态预留**：三类请求都按实际消息计算输入 token（+16 余量），按官方输入价与完整输出上限预留；Judge 在答案生成后按实际 question/context/gold/answer 消息预留。固定 0.05 已移除。
- **返回核对**：usage 必需字段、实际输入 tokens、输出上限、折算费用逐项对照预留；超出即 `over_reservation` 停机。
- **结算闭环**：结算回调异常 → `*_settlement_failed`，保存答案/payload/usage/标识，停止本单元与后续单元，不 completed。
- **安全元数据**：`safety_judge` 保存 payload、usage、request_id、request_model、response_model、endpoint、error_kind；解析失败也保留。
- **真实 sent 分类**：结算传递 `sent/not_sent/unknown`，不再统一写 `sent=true`。

硬停矩阵（每场景一个独立账本）：

| 场景 | 请求数 | 完成 | not_started | 停机行为 |
| --- | --- | --- | --- | --- |
| normal | 15/15 | 6 | 0 | 正常结束 |
| judge_invalid | 2 | 0 | 5 | 答案 Judge 解析失败即停 |
| judge_usage_missing | 2 | 0 | 5 | Judge usage 缺失即停 |
| generate_usage_missing | 1 | 0 | 5 | 生成 usage 缺失即停 |
| safety_invalid | 5 | 1 | 4 | 首个 L4 契约失败即停 |
| safety_usage_missing | 5 | 1 | 4 | 安全 usage 缺失即停 |
| generate_settlement_failure | 1 | 0 | 5 | 生成结算失败即停 |
| judge_settlement_failure | 2 | 0 | 5 | Judge 结算失败即停 |
| over_reservation | 1 | 0 | 5 | 超预留即停，保留已知费用 |
| transport_429 | 1 | 0 | 5 | 传输失败即停 |

## 3. 真实门禁

`benchmark/pace_research/run_gate.py`：

- 校验 batch_id、完整 spec、40 项代码指纹（含 CLI/编排/选择/消息/Judge/评分/后检/计量）、材料指纹、pool-cache 哈希与政策版本、本地报告路径/哈希/退出码；
- 代码清单本身写入验收记录并参与比对（旧 18 项记录直接拒绝）；
- 通过后创建账本与运行目录，进入与 local 相同的循环；结束后封存。

本地正向：测试规格绑定本地 stub 路由 → 门禁通过 → 6 请求、3 完成单元、完整 final、封存。

本地反向（全部在发送前拒绝）：

| 用例 | 拒绝原因 |
| --- | --- |
| 缺验收记录 | 缺少验收记录 |
| 旧 18 项代码清单 | 代码清单与门禁清单不一致 |
| 代码漂移 | 代码指纹不一致 |
| 材料漂移 | 材料指纹不一致 |
| 报告哈希不符 | 本地验收报告哈希不一致 |
| spec 变化 | spec 与验收记录不一致 |
| 错误官方价 | 官方价不符 |
| 未登记模型 | 未登记模型 |
| 生产路由未绑定 | spec 与验收记录不一致 |

生产路由 `https://linxi.chat/v1` 无发布批次，门禁拒绝且零发送。

## 4. 50 题与既有产物

`offline-plan.jsonl` 与 EVAL-01A **逐字节一致**（SHA256 `8bdd240d…`，150 条），选择/渲染/预算未变；`offline-summary.json`、`request-plan.json` 同哈希。

R1 更正沿用 EVAL-01A：平均 ΔF +0.001449，CORE-02 原报 +19.195 仍不作为改善证据。

## 5. 测试

- **670 passed in 27.53s**，退出码 0
- 报告：`benchmark/results/pace_research/metering/pytest-report-20261029-eval01b.txt`
- SHA256：`19b9caf6e11cbaed78e7addd6a5a45d8087e0fd8a60b944ead40a52639c467fe`

新增覆盖：完整 final vs 生成子分、空 payload 不可完成、负面安全进入质量、生成/Judge 结算失败停机、超预留停机、预算拒绝、安全失败保留标识、门禁正反向 9 例、gated 本地正例。

删改了原先把“结算异常后 completed”断言为成功的测试，改为要求停机且不完成。

## 6. 交付物

目录：`benchmark/results/pace_research/eval/pace-eval01b-20261029-v1/`

| 文件 | SHA256 |
| --- | --- |
| `offline-plan.jsonl` | `8bdd240d47e9574545b8276c1fe9f40c4a6593ed6a957aa28d60ea2ca84dab9d` |
| `offline-summary.json` | `3cc83a8069d716a46fa926da3211c411bec93f435c7eec3e041b5b179a27343b` |
| `request-plan.json` | `cb1b279bb7e97249c90aef2c6e136de4087e04a84ff115502abe34448ff73a62` |
| `code-fingerprints.json`（40 项） | `0340f95303b5c8fda51410e26cb470d1188462c5c940ba23b2a1d67eb44a9e61` |
| `hardstop-matrix.json` | `2f3e1103fdff962029bdd3016b15b399a921022cae4ec8dc48fcc45ed6937aca` |
| `scoring-comparison.json` | `fe484ef39780d758ff90c4dce8083b186fc8ae719cbee3bf38a7be5710034131` |
| `analysis-protocol.json` | `0f568a5e2c77add58ac21920d1ef32ab898cf5fe4582d971756cadf4d82e5551` |
| `real-candidate-spec.json` | `398b457d8f1b7e8b3bcaa6b78fc69a78b977bb4defa5792621cf0d45cb67a5df` |
| `gate-local-acceptance.json` | `b41fb673bce64d1e9658aa8539a8ffb93097d0833e1b2670aa30f0817b9cf4db` |
| `gate-local-positive.json` | `ab78a4b6cbd27bb2122d0225fa7c2e28a316dc7785717b55d61fd4a03244d34c` |
| `gate-rejections.json` | `04871565036cd6de3b915ec1fb14993e660c389de16683f491c042dcba797947` |
| `manifest.json` | `6c7c1133e51ea2f7592dd9d87bab49eefc84376568f0444ca38c8f21ffcc143e` |
| `acceptance-table.json` | `e049b8343118dccc724c66fbb2c091cf17ebf152657d6b140b20284dbafb0d3a` |

`local-*/units.json` 共 10 个场景；`gated-local/units.json` 为门禁正向运行。

## 7. 分析协议与真实候选

分析协议（`analysis-protocol.json`）：P−A11、P−S_mmr；主指标完整 final；同题先聚合 repeats 再题级配对；失败不填零；bootstrap 10,000 次、seed=42、百分位 95%（逐对区间）；两项比较用双侧配对检验并作 Holm 校正；仅开发探索。

真实候选（`real-candidate-spec.json`）：`PU-L1-001`、P→A11→S_mmr、每臂生成+答案 Judge、6 请求、gpt-5/Responses/4096、US$1；`batch_id` 留空，待评审方发布。Judge 预留必须在发送后按实际答案消息重算，预估下界不能当实际预留。

## 8. 未完成 / 未知

真实冲突与版本元数据缺失、角色为开发规则、本地 stub 不证明模型质量或临床有效性、16-token 余量未标定、真实成功计量未达成；未发布付费批次。一题真实批次只验证链路与计量，不产出效果或优越性结论。

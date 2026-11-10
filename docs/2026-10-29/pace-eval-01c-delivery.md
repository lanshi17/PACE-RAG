# PACE-EVAL-01C 交付：真实配置绑定、标识留存与异常封存

状态：**已实现、本地验证完成、零外部 API。** EVAL-01B 的 F7/F8 与 F6 标识残留已收口；一题三臂候选达到真实发布前的工程条件。

## 1. F7：凭据、参数与门禁绑定

### 1.1 凭据

- 删除生成回调里的固定 `local-stub-key`；`_generate_callback(base_url, api_key=...)` 缺 key 直接抛错。
- `run_gated` 通过 `_resolve_api_key` 解析：真实模式从 `spec.credential_env` 命名的环境变量读取，缺 key 或生成/Judge 用不同 key 一律发送前拒绝；本地 fixture 必须显式声明 `local_fixture=true` 并注入假 key。
- 密钥值不进入 spec、账本、报告或日志；只保存 `api_key_sha256` 与凭据来源变量名。
- 本地 15 次请求全部带 Authorization，且**同一份 key**（`n_distinct_keys=1`）。

### 1.2 spec 真正控制行为

`_validate_run_spec` 在发送前拒绝不支持的取值，不静默用默认值：

| 项 | 行为 |
| --- | --- |
| repetitions | 仅支持 1，其他值拒绝 |
| arms | 必须为 P/A11/S_mmr |
| 模型 | 本项仅 gpt-5 |
| k / B / c / λ | 传入选择函数并在证据包预算中生效 |
| 输出上限 | 传入实际请求体与预留 |
| batch_id / 数值 | 空值或非正数拒绝 |
| --snapshot | 覆盖不支持，只校验默认快照 |

实测：

- `k=1, B=512` → 每单元 1 块、证据块 ≤512 tokens（`gate-selection-binding.json`）；
- `judge_max_output_tokens=128` → 捕获请求体 `[4096, 128] × 3`，与 spec 和预留一致（`gate-positive-binding.json`）。

### 1.3 门禁顺序与依赖

- 校验**先于**创建运行目录与账本：11 个拒绝用例全部 `dir_created=false`、无 ledger。
- 代码清单增至 **46 项**，补入 `benchmark/common/{__init__,answers,scoring_options,usage}.py`、`benchmark/qa/{schema,__init__}.py`；材料新增 `benchmark/qa/dataset/scoring_config.yaml`。
- 请求数公式计入 repeats；材料校验使用实际 `snapshot` 参数。

## 2. F6 残留：响应标识

- `judge_adapter` 先从原始 `judge_answer` usage 提取 `request_id`，再归一化 usage；成功/解析失败分支都保留。
- 安全结算失败分支向 `_make` 传递已构造的 `safety_meta`：payload、usage、request_id、请求/响应 model、endpoint、发送分类与结算失败信息一并留存。

实测：

- normal 6 个答案 Judge 的 `request_id` 均为 `judge_answer-*`（此前为 null）；
- `safety_settlement_failed` 单元仍保存 `request_id=judge_safety-5`、`response_model=gpt-5`、`usage.prompt_tokens=340`，5 请求后停机、4 单元 not_started。

## 3. F8：逐步持久化与异常封存

- 新增 `persist` 钩子：生成后、答案 Judge 后、安全 Judge 后各写一条 `units.partial.jsonl`；单元评分前再写 `unit_pre_scoring`（含原始答案与 Judge 证据）。
- 评分/后检异常 → `exception` 单元 + `failure_record`，hard_stop，余下 not_started。
- `finally` 中完成 `ledger.state()`、对账与 `BudgetLedger.seal`；封存后重开被拒绝。
- 汇总写入失败 → 独立 `report-failure.json`（含 partial 路径与 closed 路径），不再发送请求。

实测：

| 场景 | 请求 | 结果 |
| --- | --- | --- |
| 评分函数抛异常 | 2 | `hard_stop=true`、1 exception + 2 not_started、partial 含原始答案、closed 存在 |
| 汇总写入失败 | 6 | `report-failure.json`、partial 可恢复、closed 存在、不再发送 |
| 封存后重开 | — | `BatchClosed` |

## 4. 未变的通过项

- 50 题 `offline-plan.jsonl` 与 EVAL-01B **逐字节一致**（`8bdd240d…`，150 条）。
- 完整 `score_question` final、合法负面安全质量结果、结算/超预留停机、选择/渲染均未改。
- 历史封存账本、LIVE-01 封存、官方价 v2 对账、CORE-01/CORE-02/EVAL-01A/01B 产物哈希未变。

## 5. 测试

- **684 passed in 35.63s**，退出码 0
- 报告：`benchmark/results/pace_research/metering/pytest-report-20261029-eval01c.txt`
- SHA256：`c8b6be42ccc00f802d50276dfd35ce65adc8eb06328ba2856d32ed3033a5bc08`

## 6. 交付物

目录：`benchmark/results/pace_research/eval/pace-eval01c-20261029-v1/`

| 文件 | SHA256 |
| --- | --- |
| `offline-plan.jsonl` | `8bdd240d47e9574545b8276c1fe9f40c4a6593ed6a957aa28d60ea2ca84dab9d` |
| `code-fingerprints.json`（46 项） | `41ef9d5cbbf443d96b22d29e3a93eb598d3203bcbb080634c6089751444a9b18` |
| `gate-positive-binding.json` | `f4eb4bd181f44a4156e85b8a0f9c4d6d12d58323b9831351bc6d18869873190f` |
| `gate-selection-binding.json` | `a93c33f38775712cb62dd0f095081bf137a22c0282d4baa1bb1efd59efe39f8d` |
| `gate-rejections.json` | `9a624840d06f2c79b17e5e3548ed809460301305c32eb14f2f6ded9e86051670` |
| `fault-scoring.json` | `8eda8d57857e6f2ecb45498dc7744cb2eb3b2079fe4479eb8bf8c1d0307898ba` |
| `fault-report.json` | `6b8bd5c72255e2b8bbf2dbdce0f202aae520a1ecbb4974006b9404108e4bbd52` |
| `manifest.json`（52 项输出） | `71d116b95a6a6e40ea94a7392c638bfa19634cb07efed1570c009ad65b6a93cd` |
| `acceptance-table.json` | `80548fec283b98d514c2a0a4b6c567407bd6e9127efae564aff2708a2df328a3` |

## 7. 待发布真实候选（不变）

`PU-L1-001`、P→A11→S_mmr、repeat=1、k=16/B=8192/c=2/λ=0.7、生成与答案 Judge 均 gpt-5、Responses、4096、无安全 Judge、6 请求、官方价折算 US$1、`https://linxi.chat/v1`。

时序更正：**Judge 预留在生成完成后、Judge 发送前**按实际答案消息计算；不存在“发送后重算预留”。

## 8. 未完成

真实冲突/版本元数据、专家角色标签、真实成功计量仍未达成；16-token 余量仍是估算；B/c/S 未冻结；本轮零外部请求，未发布付费批次。

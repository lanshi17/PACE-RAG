# PACE-EVAL-03 交付：五项前置收口与四层级三臂开发批次

批次：`pace-eval03-20261030-v1`。状态：**前置通过；唯一批次 27/27 成功响应、12/12 completed、无 hard_stop，成本 US$0.75578575。**

## 1. 五项缺口关闭

| 缺口 | 处理 |
|---|---|
| D2A 角色依据语义 | 锚点 10 改用 “Recent studies showed that an early anatomical scan at…”（observation）；62、466 降为 `reviewed_unknown`。v3：24 verified / 6 unknown。 |
| D3A 关系依据可绕过 | 加载器强制：basis 必须有 anchor_id；basis/reference span+哈希+**引文逐字等于切片**；两端可定位来源/锚点的文本哈希必须匹配。四个反例（空 basis、错 reference 哈希、假引文、错 side 哈希）均显式失败。 |
| D3B 整文作用域 | `whole_source` 按目标 source_id 匹配该文档任意正文锚点；`clause` 仍限制锚点。真实 291/534、420/292 由 `current_unavailable` 更正为 `stale_only`；双方引用为 `mixed_comparison`。 |
| D4A 本地闭环绑定 | 用当前 48 项代码与 v3 sidecar 重跑本地 15 请求/6 completed（新 fixture ID），验收记录与实际代码指纹一致。 |
| D5 版本条目汇总 | 改为按 per_question 字典权重累加：v3 为 unknown 886 + whole_source_superseded 76 = **962**，等于 `n_selected` 总和与 `version_status_entries`；另列“单元出现次数”单字段。 |

DATA-02 原文件不改，更正写入新目录；说明中声明 supersedes。

## 2. 前置证据

`benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/`：

- `metadata/`：v3 sidecar 8 文件（schema、anchor、relations、comparison、family review、catalog、corrections、coverage）。
- `version-family-e2e.json`：291/533 首页、291/534 正文、420/292 正文的 stale/mixed 隔离测试（人工答案）。
- `offline/`：50 题三臂回放（150 条），加权汇总自洽。
- `local-run/`、`local-acceptance.json`：当前代码 15 请求/6 completed、负面安全 final=0、成本 US$0.136（fixture）。
- `final-spec.json` + SHA256；机械重构 `expected_spec` 与所存 spec 完全一致，仅比 immutable_spec 多 `metadata` 字段。
- 测试报告：`metering/pytest-report-20261030-eval03-preflight.txt`，**723 passed in 69.30s**，SHA256 `03c7d756…`。

## 3. 批次结果

| 项 | 值 |
|---|---|
| 计划 / 实际请求 | 27 / 27 |
| 成功响应 | 27 |
| completed | 12 / 12 |
| hard_stop | false |
| 错误 | 0 |
| 折算成本 | **US$0.75578575**（27 精确、0 上界、0 未知） |

| 题 | P | A11 | S_mmr |
|---|---:|---:|---:|
| PU-L4-001 | 0.781392 | 0.948529 | 0.916912 |
| PU-L1-011 | 0.963480 | 0.949706 | 0.946008 |
| PU-L2-029 | 0.910147 | 0.857441 | 0.884176 |
| PU-L3-026 | 0.766471 | 0.794076 | 0.836429 |

## 4. 配对分析（按发布协议）

| 对比 | 均值 | 中位数 | bootstrap 95% | 改善/变差/平 | exact sign p | Holm p |
|---|---:|---:|---|---:|---:|---:|
| P−A11 | −0.032065 | +0.013775 | [−0.121909, +0.033240] | 2/2/0 | 1.0 | 1.0 |
| P−S_mmr | −0.040509 | +0.017472 | [−0.102739, +0.021721] | 2/2/0 | 1.0 | 1.0 |

n=4，区间跨 0，p=1；**不支持任何优越性或劣势结论**。缓存命中受固定顺序影响，分臂费用不可解释为稳定成本优势。PU-L3-026 比较仍 `incomplete`（中国 2022 缺源），未伪造覆盖。

## 5. 产物与封存

目录 `benchmark/results/pace_research/eval/pace-eval03-20261030-v1/`：`ledger.jsonl`、`units.json`、`units.partial.jsonl`、`reconciliation.json`、`paired-analysis.json`、`closed.json`、`manifest.json`（哈希自检一致）。

封存：27 预留 / 27 响应 / 0 错误；剩余额度 0；不可重开；无补发/重试/探针。

## 6. 验收表

| 验收面 | 结果 |
|---|---|
| 五项前置 | **通过**（角色语义、关系校验、作用域、当前代码绑定、加权汇总） |
| 真实成功计量 | **通过**：27/27、12/12、无 hard_stop |
| 质量接线 | **通过**：完整 final 来自 `score_question`；负面安全 final=0 |
| 分析 | **通过**：配对、bootstrap、sign test、Holm；n=4 明示局限 |
| 执行边界 | **通过**：单次、无重试、封存不可重开 |

## 7. 未完成

EVAL-02 的 50 题完整开发目标仍单列；专家审核、真实中国原文、16-token 标定仍未完成；四题不证明方法优越性或临床有效性；B/c/S 未冻结。

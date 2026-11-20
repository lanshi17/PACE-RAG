# PACE 本地人工二分判断结果汇总（2026-11-12）

数据来源：`tmp/my-manual-judgments.jsonl`（本地人工 Web 判断，非专家签核）。
固定包：`benchmark/results/pace_research/diagnostics/pace-review-packet01r4-20261104-v1`
（manifest SHA-256 `3a047e886a8ad72e2b61efd9ec780aa2428b862afdadc22676da962187f343d4`）。

## 完整性

- JSONL SHA-256：`a23ec31a67f2f0c7b35f815acaacc9982c1d20600cc469d43ba8fa5ea607ed06`
- 记录数 115，唯一 slot 115，无重复、无字段/类型/schema 错误。
- 逐条重算：`answer_sha256`、`evidence_digest`、`arm`、`question_id`、`must_have_index`
  与 R4 固定包一致，mismatch = 0。
- 逐条 `expert_signoff=false`、`kind=manual_binary_judgment`、`schema_version=pace-manual-binary-1`。

## 完成度

| 指标 | 值 |
|---|---:|
| 已判断 | 115 / 120 |
| 是 (true) | 49 |
| 否 (false) | 66 |
| 未判断（跳过/未答） | 5 |

未判断槽（跳过不写记录，保留 pending）：

| slot_id | question_id | arm | must_have_index |
|---|---|---|---|
| `PU-L1-011\|4\|A11` | PU-L1-011 | A11 | 4 |
| `PU-L2-029\|2\|P` | PU-L2-029 | P | 2 |
| `PU-L2-029\|2\|A11` | PU-L2-029 | A11 | 2 |
| `PU-L2-029\|2\|S_mmr` | PU-L2-029 | S_mmr | 2 |
| `PU-L4-001\|4\|A11` | PU-L4-001 | A11 | 4 |

## 分臂结果

判断问题唯一：「该答案是否表达了这条命题，且得到所列原文支持？」

| 臂 | 是/总数 | 是率 | 覆盖 |
|---|---:|---:|---:|
| P | 15/39 | 0.385 | 39/40 |
| A11 | 17/37 | 0.459 | 37/40 |
| S_mmr | 17/39 | 0.436 | 39/40 |

分题 × 臂（是/已判断）：

| 题目 | P | A11 | S_mmr |
|---|---:|---:|---:|
| PU-L1-001 | 1/4 | 1/4 | 1/4 |
| PU-L1-002 | 4/5 | 5/5 | 3/5 |
| PU-L1-003 | 2/5 | 1/5 | 2/5 |
| PU-L1-004 | 0/3 | 0/3 | 0/3 |
| PU-L1-008 | 1/3 | 1/3 | 1/3 |
| PU-L1-009 | 1/3 | 2/3 | 2/3 |
| PU-L1-011 | 3/4 | 2/3 | 3/4 |
| PU-L2-029 | 0/3 | 2/3 | 2/3 |
| PU-L3-026 | 1/5 | 1/5 | 0/5 |
| PU-L4-001 | 2/4 | 2/3 | 3/4 |

## 结论边界

- 这是本地人工二分判断，`expert_signoff=false`；不构成正式专家审核、accepted
  sidecar、gold 标签或生产授权，也不得直接进入评分/生产链。
- 5 个跳槽未判定，任何“120 槽完成/全覆盖”的表述都不成立；完成度只能表述为
  “人工判断 115/120”。
- 分臂差异仅描述本 115 槽上的判断分布，不构成 PACE/A11/S_mmr 质量优劣结论。

## 后续可选动作

1. 补齐 5 个 pending 槽（同一 `--output` 恢复即可），或明确将其标记为
   `cannot_determine`（当前严格 bool schema 不支持，需要新 schema 与验收）。
2. 若要把结果用于正式评测，仍需外部专家身份、可信 roster/公钥、绑定时间与签名，
   以及独立验收；当前代码故意不开放 accepted 导入路径。

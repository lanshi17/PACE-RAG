# PACE-RAG v7 开发族试标签核前审阅包（7 族 / 21 题）

> **状态：签核前审阅包，不是 gold，不授权执行。** 已批准 gold 为 0/21，临床签核为 false，确认性隐藏执行许可为 false；本包不推断任何 gold、不调用模型或网络、不修改冻结预检与隔离裁决。

- 绑定题集 SHA-256：`983a93f01e3fd5c2fd9ca60673e1590b3f89ec01614a882de824e5918523c33a`
- 冻结方案：`docs/2026-12-22/pace-confirmatory-protocol-v7.md` 与 `docs/2026-12-22/v7/freeze.json`
- 冻结预检：`docs/2026-12-23/dev-pilot-precheck.md`
- 隔离裁决：`docs/2026-12-23/isolation-adjudication.md`
- 范围：7 个合格开发族 / 21 题 / 63 对 P/S / 126 排定槽；只用于开发试标，不打开确认性隐藏框，不构成临床可用性或 H2 结论。

## 包内文件

| 文件 | 用途 |
|---|---|
| `README.md` | 审阅流程、字段定义、绑定摘要与限制 |
| `reviewer-workbook.md` | 逐族逐题审阅工作单：原文证据、题面、已知条件、待填字段、A/B 初评原文与差异摘要 |
| `prior-review-views.json` | 七族 21 题历史 A/B 初评与差异的结构化副本（仅参考，非 gold） |
| `gold-review-template.json` | 可填写的 gold 审阅工作副本（保持冻结题面、条件、证据 ID 和绑定摘要不变） |
| `signoff-review-template.json` | 可填写的临床签核声明模板 |
| `provenance.json` | 冻结输入、本包文件哈希与题集绑定摘要 |

## 冻结输入 SHA-256

| 输入 | SHA-256 |
|---|---|
| `docs/2026-12-22/pace-confirmatory-protocol-v7.md` | `c1bb285e46ec66f01e4b13e5535e64ba2746349cfb43e0dbc5936dfb53c437ad` |
| `docs/2026-12-22/v7/freeze.json` | `250c133561eb85bd13f0023e43d0909a4232a5d1de46afe4727faf459d65ab6c` |
| `docs/2026-12-23/dev-pilot-precheck.json` | `c98aad877cc343512858406e705d86577d3f2dc2a026a25a6c4f33b6b6d049b5` |
| `docs/2026-12-23/dev-pilot-precheck.md` | `ead82e4ed0dffa043e9ae065f11b6c8176664239491d9f28db00f6c0ef723014` |
| `docs/2026-12-23/isolation-adjudication.json` | `4b3c9824a77cc3d1abeaca4790ee6255a61942ddcfbf5966e844c8e347303491` |
| `docs/2026-12-23/isolation-adjudication.md` | `4891a5d07774a0f157e066c9012183accc4189320a2a2a6817d652a3a212e757` |
| `eval/src/benchmark/qa/dataset/pace_conditions_v1/dev_families.json` | `cc1433935c4d7160b1ad28ea6f0d8df87baa52646ccf7011c392e95a6e6b6413` |
| `eval/src/benchmark/qa/dataset/pace_conditions_v1/evidence_candidates.json` | `7e8d90db64a120e05b4e5b791acfe1265c1fe10c1c689d5cc4160d113dda08f7` |
| `eval/src/benchmark/qa/dataset/pace_conditions_v1/expert_review_v2/adjudication_index.json` | `48d5ae3fdddcc28fec593c2a0e9f98ae495900100810df13dafbad8710cf4e39` |
| `eval/src/benchmark/qa/dataset/pace_conditions_v1/expert_review_v2/disagreement_log.json` | `48a1010ae9be2b84810f1c87436605753e23768c3e5516d36f3984d221ace885` |
| `eval/src/benchmark/qa/dataset/pace_conditions_v1/expert_review_v2/review_package_A_annotated.json` | `bcb262c253a50d2636758527db4e04862f7f8c9a6f4576da56063f9fd84f8548` |
| `eval/src/benchmark/qa/dataset/pace_conditions_v1/expert_review_v2/review_package_B_annotated.json` | `0ce394a41a8e82fb00f7ffc4251063b35be50b3c614bd3bc1bbe69a96c14380e` |
| `eval/src/benchmark/qa/dataset/pace_conditions_v1/expert_review_v2/validation_report.json` | `461902714f36456b1246c81cfe328baabbabd9922504b6fadff1829d66bca811` |

## 临床负责人审阅步骤

1. 打开 `reviewer-workbook.md`，逐族核对原文摘录、来源版本、页码/锚点和 `proposed_relation` / `clinical_review_focus`。
2. 逐题核对题面、已知条件和变体类型（base / condition_change / invariant_control）；不得改写这些绑定字段。
3. 对照每题的历史 A/B 初评与差异摘要。A/B 记录是开发草案的原始意见，未完成仲裁、不是 gold，不能直接当作批准答案。
4. 在 `gold-review-template.json` 逐题填写：`applicability`（每个 candidate_evidence_id 填 Applicable / Inapplicable / Unknown）、`required_obligations`、`forbidden_assertions`、`conditional_change_obligations`（condition_change 变体必填）、`invariant_obligations`（invariant_control 变体必填）与可选 `clinical_notes`。
5. 用本包的只读预检命令检查工作副本；它只报告字段与绑定问题，不签核、不打开 gate。
6. 临床负责人确认 gold 后，再填写 `signoff-review-template.json`：`clinical_signoff=true`、`signed_at`、`clinical_lead_role`、`rubric_version` 与全部 21 个 `approved_question_ids`，并将 gold 的 `status` 设为 `approved`、`gold_frozen` 设为 `true`，保存为固定路径：
   - `eval/src/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_gold_v1.json`
   - `eval/src/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_signoff_v1.json`
7. 只有官方签核 gate 校验通过后 `execution_gate.ready` 才会变为 `true`；本包不预填签核、不授权执行。

## 字段定义与验收要求

| 字段 | 要求 |
|---|---|
| `applicability` | 对每个 candidate_evidence_id 必须为 Applicable / Inapplicable / Unknown 之一；Unknown 不得当作 Applicable 使用 |
| `required_obligations` | 至少 1 条非空、非占位、可逐条核验的必需义务 |
| `forbidden_assertions` | 至少 1 条非空、非占位禁止断言 |
| `conditional_change_obligations` | condition_change 变体至少 1 条；写明条件变化后保持、替换、新增和失效的义务 |
| `invariant_obligations` | invariant_control 变体至少 1 条；等义改写应保持原题概念与义务 |
| `clinical_notes` | 可选；记录来源疑点、用途或风险 |

占位值（不得作为有效条目）：``、`N/A`、`NA`、`None`、`TBD`、`none`、`待定`、`无`、`无。`。

## 审阅命令

从 `eval/` 目录运行：

```bash
../.venv/bin/python src/pace_rag_eval/development_pilot_prereview.py \
  --draft-gold reports/development-pilot-prereview/gold-review-template.json \
  --draft-signoff reports/development-pilot-prereview/signoff-review-template.json

# 临床负责人填写并保存到固定路径后，运行官方签核 gate：
../.venv/bin/python src/pace_rag_eval/development_pilot_signoff.py --check
../.venv/bin/python src/pace_rag_eval/development_pilot.py \
  --out reports/development-pilot-plan.json
```

预检命令返回 0 只表示所有 gold 审阅字段与绑定检查在内部门禁下通过、可以进入临床签核；它不表示临床签核已完成，也不表示执行门已打开。

## 排除项与阻塞占位

- 排除 `R2-DEV-CE-02`：`excluded_confirmed_reuse`（复用 `PU-L1-019`）
- 排除 `R2-DEV-GA-01`：`excluded_confirmed_reuse`（复用 `PU-L4-004`）
- 占位 `R2-DEV-VC-02`：`blocked_missing_bilateral_sources`（0 变体）

## 边界

- 7 个合格开发族：`R2-DEV-GA-02`、`R2-DEV-PM-01`、`R2-DEV-PM-02`、`R2-DEV-UN-01`、`R2-DEV-UN-02`、`R2-DEV-VC-01`、`R2-DEV-CE-01`。
- 被排除的 `R2-DEV-GA-01`、`R2-DEV-CE-02` 不得进入本包 gold；`R2-DEV-VC-02` 维持缺双侧来源的阻塞占位。
- 本包不替代临床负责人判断、不改变冻结预检和隔离裁决；真冲突 0/4 与可用 PDF 26 份的确认性容量停止结论不变。

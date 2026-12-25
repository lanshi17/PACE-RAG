# PACE-RAG v7 隐藏集预检与统计计划前置检查

> **状态：`blocked_pre_hidden_set`。** 本报告只做冻结输入与门禁的只读前置检查；不创建隐藏题、不推断 gold、不调用模型或网络、不授权隐藏执行。

- 绑定题集/设计：`docs/2026-12-22/pace-confirmatory-protocol-v7.md`、`docs/2026-12-22/v7/freeze.json`
- 冻结预检：`docs/2026-12-23/dev-pilot-precheck.md` / `.json`
- 隔离裁决：`docs/2026-12-23/isolation-adjudication.md`
- 准备就绪：`ready_to_freeze_hidden_set_preregistration=false`；`hidden_execution_allowed=false`；`external_requests=0`；`hidden_questions_authored=0`

## 就绪矩阵

| 前置条件 | 状态 | 依据 |
|---|---|---|
| `design_freeze_integrity` | **通过** | v7 冻结清单 39 个绑定文件哈希一致；state=design_frozen_unsigned_pending_signoff |
| `source_disjoint_frame_capacity` | **未通过** | 可用 PDF 26 份，缺源豁免下需 58 份；可用上界 28 族 < 基础配额 60 族 |
| `bilateral_conflict_frame_capacity` | **未通过** | 含双侧真冲突需 62 份 PDF；当前 26 份 |
| `true_conflict_groups_and_bilateral_sources` | **未通过** | 已确认 0/4 组；双侧来源对 0；clinical_adjudication=False |
| `hidden_allocation_and_question_authorship` | **未通过** | 已分配家族 0/60；已出题 0 |
| `hidden_gold_frozen` | **未通过** | hidden_allocation.gold_frozen=False |
| `development_pilot_gold_and_signoff` | **未通过** | 开发试标 `blocked_missing_gates`；已批准 gold 0/21；clinical_signoff=False |
| `paired_pilot_data_for_sizing` | **未通过** | annotation answer_pilot_in_records=False；approved_gold_in_records=0 |
| `confirmed_N_and_statistical_preregistration` | **未通过** | confirmed_N=None；interpretation_required.proposed_N_only=None；numerical_only_control.proposed_N_only=60（合成停止规则对照，不是真实样本量提案） |
| `clinical_statistical_registration_signoffs` | **未通过** | registered=False；clinical_signoff=False；statistical_signoff=False |
| `hidden_execution_gate_open` | **未通过** | hidden_execution_allowed=False |

## 冻结输入哈希

| 输入 | SHA-256 |
|---|---|
| `docs/2026-12-22/pace-confirmatory-protocol-v7.md` | `c1bb285e46ec66f01e4b13e5535e64ba2746349cfb43e0dbc5936dfb53c437ad` |
| `docs/2026-12-22/pace-experiment-design-review-v7.md` | `62b18ce0adafb95a197a61fa8ad56128e2c441322e65e12aabdf44cd8d82c6ff` |
| `docs/2026-12-22/v7/annotation-check.json` | `49fa60dc8a58b30f82d074fab69368b560bbf096d5b642332acddfead17fb551` |
| `docs/2026-12-22/v7/controls.json` | `f3526b42bbfb158641f298bfc4de07ffdb3d5fdd519c7bf0e68d92a8478ad8d7` |
| `docs/2026-12-22/v7/freeze.json` | `250c133561eb85bd13f0023e43d0909a4232a5d1de46afe4727faf459d65ab6c` |
| `docs/2026-12-22/v7/sizing-control.json` | `8042990107a09588cc724c94f3777b33ebc345ae5519dd3c0362998f6c8b5e32` |
| `docs/2026-12-23/dev-pilot-precheck.json` | `c98aad877cc343512858406e705d86577d3f2dc2a026a25a6c4f33b6b6d049b5` |
| `docs/2026-12-23/dev-pilot-precheck.md` | `ead82e4ed0dffa043e9ae065f11b6c8176664239491d9f28db00f6c0ef723014` |
| `docs/2026-12-23/isolation-adjudication.json` | `4b3c9824a77cc3d1abeaca4790ee6255a61942ddcfbf5966e844c8e347303491` |
| `docs/2026-12-23/isolation-adjudication.md` | `4891a5d07774a0f157e066c9012183accc4189320a2a2a6817d652a3a212e757` |
| `eval/benchmark/qa/dataset/pace_conditions_v1/dev_families.json` | `cc1433935c4d7160b1ad28ea6f0d8df87baa52646ccf7011c392e95a6e6b6413` |
| `eval/benchmark/qa/dataset/pace_conditions_v1/evidence_candidates.json` | `7e8d90db64a120e05b4e5b791acfe1265c1fe10c1c689d5cc4160d113dda08f7` |
| `eval/benchmark/qa/dataset/pace_conditions_v1/hidden_allocation.json` | `a5a535f67f09b5490eac75ba38a0561850df7f86c17c28df27033da5bdbbfdd3` |
| `eval/reports/development-pilot-plan.json` | `7bad270da68a63918d15e6a9a0ab8ba9c05775e0526e209f6141534a55b7d90e` |
| `eval/reports/development-pilot-plan.md` | `20fe8dc35ff80051b0955a418499a855793a608a061f3705f33deadda41e861b` |
| `eval/reports/development-pilot-prereview/README.md` | `da1a39a5d7e237566d675dfad9a26f3e61f17430a769ec805e407fb235428819` |
| `eval/reports/development-pilot-prereview/provenance.json` | `530e9f88da01c62759c0ee9648ed6916021cabd72ff04d7e6104587f68be346e` |

## 阻塞项

- source-disjoint frame infeasible: 26 available PDFs vs 58 required (missing-source exempt) and 62 with bilateral conflicts; upper bound 28 families < base quota 60
- true conflicts unavailable: 0/4 confirmed groups, 0 bilateral source pairs verified, clinical adjudication absent
- hidden pool empty: 0/60 families assigned, 0 questions authored
- hidden gold is not frozen
- development-pilot gate is blocked_missing_gates: approved gold 0/21, clinical sign-off false
- no paired development-pilot P/S answer data in records; confirmed N cannot be planned
- confirmed N is null and the v7 interpretation rule has no proposed N; the numerical-only N=60 control is synthetic and not a real proposal
- registration, clinical sign-off and statistical sign-off gates are all false
- hidden execution is not allowed

## 统计计划前置检查

- 冻结方案规则：`v7_six_endpoints_no_pause_at_least_partial_qualified_replacement`；`confirmed_N=None`。
- 解释性判定规则下 `proposed_N_only=None`，`hidden_execution_allowed=False`；每格 `worlds=18445`，测试上限 `{"answer_arbitrations": 1080, "generation_calls": 2160, "initial_answer_reads": 2160, "other_family_cap": 60}`。
- 纯数值规则对照 `proposed_N_only=60` 是 `synthetic_stop_control_not_a_real_sizing_proposal` 的合成停止规则对照，不能作为真实样本量提案。
- 无配对 P/S 试标数据：`answer_pilot_in_records=False`，`approved_gold_in_records=0`，`new_submissions_since_seals=0`。
- 构造反例范围：`nonmedical_constructed_examples_only_no_power_estimate`；不声明 H2 或隐藏执行。

## 下一步必要动作

1. clinical lead reviews and signs the 7 remaining eligible development family rubrics/gold
2. rewrite GA-01 and CE-02 as whole families and re-review before they can re-enter the pilot pool
3. record a predeclared supplementary development batch for missing strata before any results
4. if pursuing the five-task confirmatory frame, obtain 4 independent same-scope true-conflict groups with two locatable sources each and a new frozen corpus/time view
5. after development-pilot data exists, compute and freeze confirmed N with the v7 interpretation rule under predeclared limits
6. before any hidden output, freeze the hidden roster/gold, preregistration record, clinical and statistical sign-offs in a new protocol version

## 复现与边界

从 `eval/` 目录运行：

```bash
../.venv/bin/python src/pace_rag_eval/hidden_set_preregistration_preflight.py \
  --out-dir reports/hidden-set-preregistration-preflight

../.venv/bin/python src/pace_rag_eval/hidden_set_preregistration_preflight.py --check
```

本检查不替代临床或统计签署，不修改冻结方案或预检快照，不在没有 4 组独立同范围真冲突双侧来源、足够来源容量和配对试标数据时生成确认性 N 或冻结隐藏集。

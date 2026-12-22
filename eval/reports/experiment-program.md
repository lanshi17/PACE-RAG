# Experiment program report: pace-rag-experiment-program-v1

- Generated: 2026-12-22T16:09:05.855658+00:00
- Dataset: `prenatal-qa-unified62-seed42` (development_reuse)
- Confirmatory claim allowed: **False**
- Confirmatory status: **blocked_development_reuse_only**
- Multiple comparison: Holm within stage x metric family

## S1_H1_factorial — H1 2x2 factorial comparison - filter position x source de-duplication

Kind: `comparison`; scope: `development_reuse_exploratory_only`; inference policy: `development_evidence_descriptive_paired_contrasts`

| Experiment | Run | Arm | k | max/source | gold_source_recall |
| --- | --- | --- | ---: | ---: | ---: |
| A00 | `exp-a00-k16-m2-l0.7-b0a76ba2b4` | A00 | 16 | 2 | 0.6371 |
| A10 | `exp-a10-k16-m2-l0.7-6e587c5b69` | A10 | 16 | 2 | 0.6371 |
| A01 | `exp-a01-k16-m2-l0.7-f309d7eba6` | A01 | 16 | 2 | 0.6532 |
| A11 | `exp-a11-k16-m2-l0.7-241f5eca19` | A11 | 16 | 2 | 0.6532 |

| Contrast | Metric | n | Mean diff | 95% CI | p raw | p Holm |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| prefilter_main | pace_rag_eval_gold_source_recall | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| prefilter_main | pace_rag_eval_context_precision | 62 | +0.0010 | [-0.0007, 0.0036] | 0.6128 | 1 |
| prefilter_main | pace_rag_eval_context_recall | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| prefilter_main | pace_rag_eval_coverage_at_k | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| prefilter_main | pace_rag_eval_miss_at_k | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| prefilter_main | pace_rag_eval_budget_compliance | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| dedup_main | pace_rag_eval_gold_source_recall | 62 | +0.0161 | [-0.0323, 0.0806] | 0.7664 | 1 |
| dedup_main | pace_rag_eval_context_precision | 62 | -0.0060 | [-0.0282, 0.0153] | 0.594 | 1 |
| dedup_main | pace_rag_eval_context_recall | 62 | +0.0161 | [-0.0323, 0.0806] | 0.7664 | 1 |
| dedup_main | pace_rag_eval_coverage_at_k | 62 | -0.0022 | [-0.0215, 0.0172] | 0.8975 | 1 |
| dedup_main | pace_rag_eval_miss_at_k | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| dedup_main | pace_rag_eval_budget_compliance | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| prefilter_x_dedup | pace_rag_eval_gold_source_recall | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| prefilter_x_dedup | pace_rag_eval_context_precision | 62 | +0.0002 | [-0.0014, 0.0020] | 0.8608 | 1 |
| prefilter_x_dedup | pace_rag_eval_context_recall | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| prefilter_x_dedup | pace_rag_eval_coverage_at_k | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| prefilter_x_dedup | pace_rag_eval_miss_at_k | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| prefilter_x_dedup | pace_rag_eval_budget_compliance | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| A11_vs_A00 | pace_rag_eval_gold_source_recall | 62 | +0.0161 | [-0.0323, 0.0806] | 0.7664 | 1 |
| A11_vs_A00 | pace_rag_eval_context_precision | 62 | -0.0051 | [-0.0273, 0.0166] | 0.6571 | 1 |
| A11_vs_A00 | pace_rag_eval_context_recall | 62 | +0.0161 | [-0.0323, 0.0806] | 0.7664 | 1 |
| A11_vs_A00 | pace_rag_eval_coverage_at_k | 62 | -0.0022 | [-0.0215, 0.0172] | 0.8975 | 1 |
| A11_vs_A00 | pace_rag_eval_miss_at_k | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| A11_vs_A00 | pace_rag_eval_budget_compliance | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |

| Gate | Passed | Action |
| --- | --- | --- |
| S1_to_S2_signal | False | No positive pre-filter CI signal; keep S2 as an exploratory feasibility screen and do not escalate an H1 claim. |

Exploratory slices: descriptive only; no significance tests.

## S2_budget_screen — Exploratory design screen - selection budget and source-cap sensitivity

Kind: `exploratory`; scope: `development_reuse_exploratory_only`; inference policy: `hypothesis_screening_only_no_confirmatory_inference`

| Experiment | Run | Arm | k | max/source | gold_source_recall |
| --- | --- | --- | ---: | ---: | ---: |
| A00_k8 | `exp-a00-k8-m2-l0.7-275a649b30` | A00 | 8 | 2 | 0.6371 |
| A11_k8 | `exp-a11-k8-m2-l0.7-bab0fea569` | A11 | 8 | 2 | 0.6532 |
| A00_src1 | `exp-a00-k16-m1-l0.7-d2f2bca3c9` | A00 | 16 | 1 | 0.6371 |
| A11_src1 | `exp-a11-k16-m1-l0.7-212aef0beb` | A11 | 16 | 1 | 0.7823 |

| Contrast | Metric | n | Mean diff | 95% CI | p raw | p Holm |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| A11_vs_A00_at_k8 | pace_rag_eval_gold_source_recall | 62 | +0.0161 | [-0.0323, 0.0806] | 0.7664 | 0.7664 |
| A11_vs_A00_at_k8 | pace_rag_eval_context_precision | 62 | -0.0066 | [-0.0280, 0.0135] | 0.5375 | 1 |
| A11_vs_A00_at_k8 | pace_rag_eval_context_recall | 62 | +0.0161 | [-0.0323, 0.0806] | 0.7664 | 0.7664 |
| A11_vs_A00_at_k8 | pace_rag_eval_coverage_at_k | 62 | -0.0022 | [-0.0215, 0.0172] | 0.8975 | 1 |
| A11_vs_A00_at_k8 | pace_rag_eval_miss_at_k | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| A11_vs_A00_at_k8 | pace_rag_eval_budget_compliance | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| A11_vs_A00_at_src1 | pace_rag_eval_gold_source_recall | 62 | +0.1452 | [0.0645, 0.2339] | 0.0016 | 0.0032 |
| A11_vs_A00_at_src1 | pace_rag_eval_context_precision | 62 | -0.0078 | [-0.0527, 0.0358] | 0.7262 | 1 |
| A11_vs_A00_at_src1 | pace_rag_eval_context_recall | 62 | +0.1129 | [0.0484, 0.1935] | 0.008299 | 0.0166 |
| A11_vs_A00_at_src1 | pace_rag_eval_coverage_at_k | 62 | -0.0008 | [-0.0331, 0.0304] | 0.9649 | 1 |
| A11_vs_A00_at_src1 | pace_rag_eval_miss_at_k | 62 | -0.0323 | [-0.0806, 0.0000] | 0.2699 | 0.5397 |
| A11_vs_A00_at_src1 | pace_rag_eval_budget_compliance | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |

| Gate | Passed | Action |
| --- | --- | --- |
| S2_k8_direction_check | False | Direction does not hold at k=8; document budget instability and do not promote sensitivity as a finding. |
| S2_src1_direction_check | True | Source-cap=1 shows a positive exploratory contrast; hand off as a candidate hypothesis for a future frozen sensitivity/ablation protocol, not as a confirmatory claim. |

Exploratory slices: descriptive only; no significance tests.

## S3_mmr_comparison — Coupled arm comparison - MMR vs applicability filter + de-duplication

Kind: `comparison`; scope: `development_reuse_exploratory_only`; inference policy: `development_evidence_descriptive_paired_contrasts`

| Experiment | Run | Arm | k | max/source | gold_source_recall |
| --- | --- | --- | ---: | ---: | ---: |
| A11 | `exp-a11-k16-m2-l0.7-241f5eca19` | A11 | 16 | 2 | 0.6532 |
| S_mmr | `exp-s_mmr-k16-m2-l0.7-38388b32ed` | S_mmr | 16 | 2 | 0.6210 |

| Contrast | Metric | n | Mean diff | 95% CI | p raw | p Holm |
| --- | --- | ---: | ---: | --- | ---: | ---: |
| S_mmr_vs_A11 | pace_rag_eval_gold_source_recall | 62 | -0.0323 | [-0.0968, 0.0323] | 0.4436 | 0.4436 |
| S_mmr_vs_A11 | pace_rag_eval_context_precision | 62 | -0.0274 | [-0.0579, 0.0028] | 0.08229 | 0.08229 |
| S_mmr_vs_A11 | pace_rag_eval_context_recall | 62 | -0.0161 | [-0.0806, 0.0323] | 0.7664 | 0.7664 |
| S_mmr_vs_A11 | pace_rag_eval_coverage_at_k | 62 | +0.0075 | [-0.0161, 0.0323] | 0.5582 | 0.5582 |
| S_mmr_vs_A11 | pace_rag_eval_miss_at_k | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |
| S_mmr_vs_A11 | pace_rag_eval_budget_compliance | 62 | +0.0000 | [0.0000, 0.0000] | 1 | 1 |

| Gate | Passed | Action |
| --- | --- | --- |
| S3_mmr_vs_A11_direction | False | MMR does not clear a positive CI over A11; retain A11 as default development selector. |

Exploratory slices: descriptive only; no significance tests.

## Coupling map

- `S1_to_S2_gate` (gated_followup): ['S1_H1_factorial'] -> S2_budget_screen [evaluated]
- `S1_shared_A11_to_S3` (shared_baseline_experiment): ['S1_H1_factorial'] -> S3_mmr_comparison [verified_shared]
- `dev_evidence_to_ablation_design` (hypothesis_handoff_blocked_until_freeze): ['S1_H1_factorial', 'S2_budget_screen'] -> M2_H1_component_ablation [handoff_blocked_until_freeze]
- `dev_comparison_to_confirmatory` (blocked_confirmatory_gate): ['S1_H1_factorial', 'S3_mmr_comparison'] -> M1_confirmatory_H2 [blocked]
- `external_panels_separate` (separate_protocol_no_merging): ['X1_external_E1_E2_E3', 'X2_controlled_E4_E5', 'X3_reliability_E6_E7'] -> M1_confirmatory_H2 [separate]

## Blocked / external boundaries

- `M1_confirmatory_H2` (confirmatory, blocked): Independent hidden question set, frozen expert gold, clinical sign-off, and sample-size freeze do not exist yet (protocol v7 P0 blockers).
- `M2_H1_component_ablation` (exploratory_mechanism, blocked): Requires a separately frozen component-ablation protocol; M4 citation instruction and abstention gating must be split into independent arms.
- `M3_H3_citation_audit` (exploratory_mechanism, blocked): Requires expert-labeled draft citations, supported statements, and false-positive/false-negative audit materials on frozen drafts.
- `X1_external_E1_E2_E3` (external_generalization, external_not_in_evalkit): Separate protocols and historical public result panels; do not merge with prenatal development findings or expand MMLU-Med/BioASQ QA.
- `X2_controlled_E4_E5` (controlled_mechanism, external_not_in_evalkit): Controlled synthetic knowledge-base materials with small event counts; descriptive mechanism evidence only, never part of the prenatal main table.
- `X3_reliability_E6_E7` (reliability_ablation, external_not_in_evalkit): Historical panels with documented gaps (single reviewer ID, content filter failures); archived separately, no automatic expansion.

Warnings: development-reuse results are diagnostic/exploratory and cannot support confirmatory or clinical-safety claims.

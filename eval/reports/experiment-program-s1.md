# Experiment program report: pace-rag-experiment-program-v1

- Generated: 2026-12-22T15:36:36.079261+00:00
- Dataset: `prenatal-qa-unified62-seed42` (development_reuse)
- Confirmatory claim allowed: **False**
- Confirmatory status: **blocked_development_reuse_only**
- Multiple comparison: Holm within stage x metric family

## S1_H1_factorial — H1 2x2 factorial comparison - filter position x source de-duplication

Kind: `comparison`; scope: `development_reuse_exploratory_only`; inference policy: `development_evidence_descriptive_paired_contrasts`

| Experiment | Run | Arm | k | max/source | gold_source_recall |
| --- | --- | --- | ---: | ---: | ---: |
| A00 | `exp-a00-k16-m2-l0.7-764ca6fcf4` | A00 | 16 | 2 | 0.6371 |
| A10 | `exp-a10-k16-m2-l0.7-2fdb0d461f` | A10 | 16 | 2 | 0.6371 |
| A01 | `exp-a01-k16-m2-l0.7-e7f8380d65` | A01 | 16 | 2 | 0.6532 |
| A11 | `exp-a11-k16-m2-l0.7-b093f48f1d` | A11 | 16 | 2 | 0.6532 |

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

## Coupling map

- `S1_to_S2_gate` (gated_followup): ['S1_H1_factorial'] -> S2_budget_screen [evaluated]
- `S1_shared_A11_to_S3` (shared_baseline_experiment): ['S1_H1_factorial'] -> S3_mmr_comparison [not_verified]
- `dev_evidence_to_ablation_design` (hypothesis_handoff_blocked_until_freeze): ['S1_H1_factorial', 'S2_budget_screen'] -> M2_H1_component_ablation [handoff_blocked_until_freeze]
- `dev_comparison_to_confirmatory` (blocked_confirmatory_gate): ['S1_H1_factorial', 'S3_mmr_comparison'] -> M1_confirmatory_H2 [blocked]
- `external_panels_separate` (separate_protocol_no_merging): ['X1_external_E1_E2_E3', 'X2_controlled_E4_E5', 'X3_reliability_E6_E7'] -> M1_confirmatory_H2 [separate]

## Blocked / external boundaries


Warnings: development-reuse results are diagnostic/exploratory and cannot support confirmatory or clinical-safety claims.

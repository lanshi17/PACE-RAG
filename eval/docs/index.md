# Evaluation methodology

This EvalKit project evaluates PACE-RAG evidence selection on the frozen
prenatal QA development set (`prenatal-qa-unified62-seed42`, 62 questions).

## Data and target

- Data: `eval/benchmark/qa/dataset/unified_62_seed42.json`, resolved through
  `eval/benchmark/qa/dataset/manifest.json` with sha256/digest verification. Status:
  `development_reuse` — not a hidden holdout.
- Retrieval rows: `eval/benchmark/results/pace_research/r0/snapshot/retrieval.jsonl`
  (BM25 + graph + vector rank snapshot).
- Pool/vectors: `benchmark.data.evidence_store` and `benchmark.data.light_rag_unified62`
  via `benchmark.pace_research.pool_inputs.load_pool_inputs`.
- Selection arms: `benchmark.pace_research.arm_contexts.build_arm_contexts`
  (`A00`, `A10`, `A01`, `A11`, `S_mmr`), default `A11`.

## Metrics

Defined in `eval/benchmark/evaluation/scoring.py` and
`eval/src/pace_rag_eval/prenatal_eval.py`:

| Metric | Direction | Source |
| --- | --- | --- |
| `pace_rag_eval_context_precision` | maximize | `compute_retrieval_metrics` |
| `pace_rag_eval_context_recall` | maximize | `compute_retrieval_metrics` |
| `pace_rag_eval_coverage_at_k` | maximize | `compute_retrieval_metrics` |
| `pace_rag_eval_miss_at_k` | minimize | `compute_retrieval_metrics` |
| `pace_rag_eval_gold_source_recall` | maximize | `run_offline_compare` recall definition |
| `pace_rag_eval_budget_compliance` | maximize | `tokens <= token_budget` and `n_selected <= k` |

Source matching uses `source_match_mode: hybrid` and any equivalence groups from
`eval/benchmark/qa/dataset/scoring_config.yaml`. `must_have_statements` coverage uses
`benchmark.evaluation.text.supported_statements`.

## Coupled experimental design

`experiments/plan.yaml` separates three kinds of work:

1. **Comparative experiments**: S1 2×2 factorial (`A00`, `A10`, `A01`, `A11`)
   and S3 `S_mmr` vs `A11`; per-question paired differences with project
   `paired_bootstrap` and Holm adjustment across pre-declared contrasts per
   metric family.
2. **Exploratory design**: S2 screens `k=8` and `max_per_source=1` with
   `A00`/`A11`; stratified slices by `question_type`, `difficulty`, and
   `rag_arch_type` are descriptive only.
3. **Coupling and boundaries**: S1 gates S2 framing; S1 shares its `A11` run
   with S3; blocked confirmatory H2/ablation/H3 stages and external E1–E7 panels
   remain separate and never inherit development claims.

All executed stages are `development_reuse`; `confirmatory_status` stays
`blocked_development_reuse_only`.

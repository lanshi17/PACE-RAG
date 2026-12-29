# Evaluation methodology

This EvalKit project evaluates PACE-RAG evidence selection on the frozen
prenatal QA development set (`prenatal-qa-unified62-seed42`, 62 questions).

## Current minimal closed-loop scope

Current reports keep only the minimal closed-loop matrix (see root README and
`eval/src/benchmark/medical/results/BENCHMARK_REPORT.md`): the domain main experiment
(development pilot + blind answer review complete; approved gold 21/21 and
sign-off true; hidden confirmatory frame still blocked: no independent holdout,
capacity/true-conflict stop rule, `hidden_execution_allowed=false`,
`confirmed_N=null`),
controlled mechanism E4/E5 plus E7 retrieval ablation, E1 MedQA top-5, E2
TREC-COVID/BioASQ, E3 MedHopQA top-5 baseline table, and E6 LLM-judge sample
(human second reviewer missing).

The offline selection screens below are developer diagnostics outside that
matrix; they never enter the paper main table or current evaluation reports.

## Data and target

- Data: `eval/src/benchmark/qa/dataset/unified_62_seed42.json`, resolved through
  `eval/src/benchmark/qa/dataset/manifest.json` with sha256/digest verification. Status:
  `development_reuse` — not a hidden holdout.
- Retrieval rows: `eval/src/benchmark/results/pace_research/r0/snapshot/retrieval.jsonl`
  (BM25 + graph + vector rank snapshot).
- Pool/vectors: `benchmark.data.evidence_store` and `benchmark.data.light_rag_unified62`
  via `benchmark.pace_research.pool_inputs.load_pool_inputs`.
- Selection arms: `benchmark.pace_research.arm_contexts.build_arm_contexts`
  (`A00`, `A10`, `A01`, `A11`, `S_mmr`), default `A11`.

## Metrics

Defined in `eval/src/benchmark/evaluation/scoring.py` and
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
`eval/src/benchmark/qa/dataset/scoring_config.yaml`. `must_have_statements` coverage uses
`benchmark.evaluation.text.supported_statements`.

## Offline development screen (outside minimal closed-loop matrix)

`configs/plan.yaml` is a standard EvalKit `PlanSpec` (schema 1.0.0,
`strict_lock: true`) executed by `evalkit plan configs/plan.yaml`. It
separates three kinds of work:

1. **Comparative experiments**: S1 2×2 factorial (`S1_A00`, `S1_A10`,
   `S1_A01`, `S1_A11`) and S3 `S_mmr` vs the shared `S1_A11` baseline; standard
   pairwise contrasts, `paired_bootstrap`/`holm` statistics, and declared
   contrast families.
2. **Exploratory design**: S2 screens `k=8` and `max_per_source=1` with
   `A00`/`A11` as pairwise contrasts under BH correction and direction gates;
   no significance claims.
3. **Coupling and boundaries**: standard `GateSpec` gates couple S2 to S1;
   S3 references the S1 `A11` experiment; blocked confirmatory H2/ablation/H3
   stages and external E1–E7 panels remain separate and never inherit
   development claims.

All active stages declare `claim_scope: development_reuse` and
`confirmatory_allowed: false`; blocked `M1` is `confirmatory` with
`confirmatory_allowed: false`. Standard plan reports are written under
`.evalkit/plans/<plan_id>/report.json`; a failed gate yields `status="gated"`
and a nonzero exit code.

## v7 development-pilot plan

`src/pace_rag_eval/development_pilot.py` reads the frozen v7 precheck and the
2026-12-23 reuse adjudication, then emits a deterministic plan for the seven
eligible development families (`R2-DEV-GA-02`, `R2-DEV-PM-01/02`,
`R2-DEV-UN-01/02`, `R2-DEV-VC-01`, `R2-DEV-CE-01`). The two confirmed-reuse
families are excluded and `R2-DEV-VC-02` remains a blocked placeholder.

The plan contains 21 questions, 63 P/S pairs, 126 scheduled slots, and
counterbalanced arm order from the existing v6 allocator. It records upper
bounds of 252 generation calls, 252 initial reviews, and 126 arbitrations, but
performs zero external calls and fails closed: `execution_gate.ready` stays
false until clinical sign-off and 21 approved gold questions exist. No
confirmatory hidden execution is allowed by this plan.

`src/pace_rag_eval/development_pilot_signoff.py` provides the post-signoff gate
reader plus the seven-family checklist and blank gold/sign-off templates. The
gate requires both signed artifacts, exact coverage of the frozen 21-question
roster, per-evidence applicability values, non-placeholder required/forbidden
fields, conditional/invariant coverage, and the frozen question-set digest.
Any missing or inconsistent artifact keeps the gate closed.

`src/pace_rag_eval/development_pilot_prereview.py` assembles the pre-signoff
review package under `reports/development-pilot-prereview/`: the frozen
evidence/workbook bindings, the prior A/B development opinions marked as raw
unarbitrated input (not gold), fillable gold/sign-off working copies, and a
sha256 provenance record. Its `--draft-gold` / `--draft-signoff` check reports
structural completeness before clinical signing; it never approves gold, never
writes canonical sign-off files, and never opens the execution gate.

`src/pace_rag_eval/hidden_set_preregistration_preflight.py` checks the
hidden-set freeze and statistical-planning prerequisites read-only and writes
`reports/hidden-set-preregistration-preflight/`. It recomputes freeze bindings
and capacity/allocation facts, verifies `confirmed_N=null` and the absence of
paired pilot data, and exits nonzero from `--check` while prerequisites remain
unmet (`blocked_pre_hidden_set`); it authors no hidden questions, infers no
gold, and makes no model or network calls.

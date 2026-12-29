# Pace RAG Eval

EvalKit evaluation project for the PACE-RAG experiment suite. The starter
example components have been replaced by adapters over the repository's real
dataset registry, offline evidence-selection code, and retrieval scoring engine.

## Current scope: minimal closed-loop matrix

Current documentation and reports retain only the minimal closed-loop matrix
defined in the root README:

| Loop item | Necessary matrix | Status |
|---|---|---|
| Domain main experiment (H2, five guardrails, H3) | independent hidden prenatal set, P vs S; 21-question development-pilot sign-off (7 families, 63 pairs, 126 slots) | development pilot + blind answer review complete (126 slots: 9 checked_answer / 33 review_required / 84 abstained; 42 body slots adjudicated); gold 21/21, sign-off true; supplementary 21 families / 63 questions gold frozen (VC-08/VC-09 A/B and gold review 6/6 passed; 23-family/69-question gold v2 candidate assembled pending clinical signoff); v8 corpus has 74 usable docs and capacity 58/62 met, 48 new PDFs have automated documentary pre-review (license/relevance signals; independent signoff pending); hidden allocation record filled 60 families / 180 questions; v9 technical authoring validated 60 families / 180 questions and technical gold frozen (model-assisted, independent human clinical signoff pending); exposure-clean conflict screening found 0 high-confidence new groups; the 2 low-confidence candidates C1/C2 were reviewed and both rejected (0 confirmed); 4 new exposure-clean true-conflict candidates N1-N4 were independently model-assisted reviewed and all 4 confirmed, and the v9 data-level corpus/time-view freeze (82 docs = v8 74 + N1-N4 8), structural exposure lock and preregistration draft are complete; independent human freeze approval, human clinical confirmation and signoffs remain pending (model-assisted evidence review, not independent human signoff); all 4 recorded true-conflict groups exposed by development sources, `hidden_execution_allowed=false`, `confirmed_N=null` |
| Controlled mechanism | E4 dynamic KB (252 cells), E5 conflict set (15 cells), E7 retrieval ablation (M1/M2/M3) | complete; M4 split not run |
| External QA | E1 MedQA top-5 shared protocol, six systems | complete; coverage bottleneck (Ours coverage 5.27%), no superiority claim |
| External retrieval | E2 TREC-COVID 5-system panel; BioASQ shared API panel (supplemental) | complete |
| Multi-hop baseline table | E3 MedHopQA top-5, seven shared baselines | baseline table complete; no shared Ours pair |
| Reliability / citation | E6 LLM-judge sample; double review and prenatal H3 | E6 double review complete at platform-account level (259 answerability / 64 citation occurrences from labelstudio:1 and labelstudio:7; consensus 227/259 and 33/50; Ours abstention accuracy 0.933 vs baseline 0.308–0.500, citation support 0.983 vs baseline 0.000); model-assisted annotations, independent human identity unverified; H3 remains tied to the hidden main experiment |

Medical report entry points: `eval/src/benchmark/medical/results/BENCHMARK_REPORT.md`,
`THREE_TIER_EVALUATION.md`, and `docs/2026-12-17/pace-effect-analysis/REPORT.md`.
Other E1-E7 panels, wide cutoffs, P1 native indexes, and historical tables are
archived in frozen artifacts/git history and are not current scope.

## Layout

```text
eval/
├── pyproject.toml               # evalkit-core>=1.2.5,<2, src layout, entry point
├── evalkit.yaml                 # project manifest
├── README.md
├── .gitignore
├── configs/
│   ├── data.yaml                # prenatal QA dataset (registry-verified)
│   ├── target.yaml              # offline PACE selector + arm settings
│   ├── runtime.yaml             # local runner, seed 42
│   ├── scoring.yaml             # project retrieval metrics
│   └── plan.yaml                # standard EvalKit PlanSpec experiment program
├── datasets/                    # EvalKit scaffold dataset layout
│   ├── README.md
│   ├── raw/
│   ├── processed/
│   ├── golden/
│   └── manifests/
├── docs/index.md
├── outputs/.gitkeep
├── reports/
│   ├── .gitkeep
│   ├── templates/.gitkeep
│   └── ...                    # v7 pilot gate/review/preflight reports
├── scripts/README.md
├── src/
│   ├── pace_rag_eval/
│   │   ├── __init__.py          # register_components entry point (1.2.5 scaffold)
│   │   ├── prenatal_eval.py     # dataset/target/metrics/evaluator adapters
│   │   └── development_pilot*.py # v7 pilot/review/preflight protocol helpers
│   ├── benchmark/               # relocated PACE/medical benchmark suite
│   └── ours/                    # frozen PACE/Ours pipeline snapshots per iteration
└── tests/
    ├── test_project.py
    └── test_development_pilot*.py
```

The directory follows the `evalkit-core` 1.2.5 `evalkit init` scaffold: decoupled
`configs/`, a `src/` plugin package registered through the `evalkit.components`
entry point, and standard `datasets/`, `reports/`, `outputs/`, `docs/`,
`scripts/`, and `tests/` layout.

## Integration

- Dataset: `pace_rag_eval_prenatal_qa` loads `prenatal-qa-unified62-seed42`
  through `benchmark.datasets.load_dataset`, which verifies the manifest
  sha256 and question digests. All 62 records are `development_reuse`.
- Target: `pace_rag_eval_offline_selector` reproduces the offline PACE selection arms
  (`A00`, `A10`, `A01`, `A11`, `S_mmr`) from
  `eval/src/benchmark/results/pace_research/r0/snapshot/retrieval.jsonl` using the same
  `pool_inputs` / `arm_contexts` code as
  `benchmark.pace_research.run_offline_compare`. Default arm is `A11`
  (applicability pre-filter + source deduplication), `k=16`, token budget
  `8192`. No LLM, embedding, or network calls are made.
- Scoring: `pace_rag_eval_retrieval_evaluator` computes `benchmark.evaluation.scoring`
  retrieval metrics from the project's `scoring_config.yaml`
  (`source_match_mode: hybrid`), plus `gold_source_recall` and
  `budget_compliance`.

## Run

From `eval/`:

```bash
../.venv/bin/evalkit run --project evalkit.yaml --summary-only
../.venv/bin/evalkit run --project evalkit.yaml \
  --config '{"arm": "S_mmr", "k": 16}' --summary-only
../.venv/bin/evalkit verify --project evalkit.yaml <RUN_ID>
../.venv/bin/evalkit compare --project evalkit.yaml <RUN_ID_A> <RUN_ID_B>
../.venv/bin/evalkit validate --project evalkit.yaml
../.venv/bin/evalkit doctor --project evalkit.yaml
../.venv/bin/evalkit paths --project evalkit.yaml
```

`--config` overrides both dataset and target runtime config for one run; edit
`configs/data.yaml` and `configs/target.yaml` to persist a different
configuration.

## Offline development screen (outside the minimal closed-loop matrix)

`configs/plan.yaml` is a standard EvalKit `PlanSpec` (schema 1.0.0,
`strict_lock: true`) executed by the EvalKit CLI. It is **not** part of the
minimal closed-loop matrix, is never promoted to a paper main table, and its
generated reports are not kept in `reports/`; regenerate them on demand:

- `S1_H1_factorial` — 2×2 factorial `filter position × source de-duplication`
  arms (`A00/A10/A01/A11`) evaluated through standard pairwise contrasts and
  Holms-corrected contrast families, with a standard gate feeding S2.
- `S2_budget_screen` — exploratory design screen over `k=8` and
  `max_per_source=1` (`A00` vs `A11`) as pairwise contrasts with BH correction
  and direction gates; no significance claims.
- `S3_mmr_comparison` — reuses the `S1_A11` baseline experiment by reference and
  compares it with `S_mmr` under Holm correction.
- `M1/M2/M3` — confirmatory H2, component ablation, and H3 citation audit stay
  explicitly `blocked`; `M1` is `confirmatory` with
  `confirmatory_allowed: false`.
- `X1/X2/X3` — external E1–E3, controlled E4/E5, reliability E6/E7 panels stay
  `external` protocol assets, never merged into the prenatal development table.

Run (executes missing deterministic EvalKit runs, reuses healthy persisted
runs, and writes the standard plan report under `.evalkit/plans/`):

```bash
../.venv/bin/evalkit plan configs/plan.yaml
../.venv/bin/evalkit plan configs/plan.yaml \
  --bootstrap-resamples 10000 --output <PLAN_REPORT_JSON>
```

All active stages declare `claim_scope: development_reuse` and
`confirmatory_allowed: false`; a failed standard gate marks the stage `gated`
and the CLI exits nonzero (fail-closed) while still writing the report.

## v7 development-pilot gate

`src/pace_rag_eval/development_pilot.py` implements the latest frozen v7
development-pilot plan as a deterministic, fail-closed artifact:

- applies the confirmed-reuse exclusion of `R2-DEV-GA-01` and `R2-DEV-CE-02`
  and keeps the blocked `R2-DEV-VC-02` placeholder out of the pool;
- expands the remaining 7 families / 21 questions into 63 P/S pairs and 126
  scheduled slots (3 repeats per question, counterbalanced arm order);
- reports the 252 generation-call, 252 initial-review and 126 arbitration
  upper bounds without making any model, embedding, or network call;
- reads the post-signoff gold/sign-off artifacts and refuses execution until
  both are present and valid.

`src/pace_rag_eval/development_pilot_signoff.py` owns the post-signoff gate
contract. It validates a signed gold file covering exactly the 7 eligible
families / 21 questions and a clinical sign-off attestation bound to the same
frozen question set. Missing, unsigned, incomplete, extra-question, or
digest-drifted artifacts keep `execution_gate.ready=false`. The frozen
2026-12-23 precheck snapshot is left untouched.

Generate the seven-family sign-off checklist and blank JSON templates:

```bash
../.venv/bin/python src/pace_rag_eval/development_pilot_signoff.py \
  --out-dir reports
```

Outputs: `reports/development-pilot-signoff-checklist.md`,
`reports/development-pilot-gold-template.json`, and
`reports/development-pilot-signoff-template.json`. The two templates are saved
(after clinical approval) as
`eval/src/benchmark/qa/dataset/pace_conditions_v1/dev_pilot_gold_v1.json` and
`dev_pilot_signoff_v1.json`; both files default to missing.

Check the post-signoff gate and read it into the pilot plan:

```bash
../.venv/bin/python src/pace_rag_eval/development_pilot_signoff.py --check
../.venv/bin/python src/pace_rag_eval/development_pilot.py \
  --out reports/development-pilot-plan.json
```

Use `--gold` and `--signoff` on either command to validate artifacts stored in
a custodian directory.

Generate the current plan (JSON plus Markdown):

```bash
../.venv/bin/python src/pace_rag_eval/development_pilot.py \
  --out reports/development-pilot-plan.json
```

The current plan status is `planned_ready_for_execution`: approved gold is
21/21 and clinical sign-off is true. The development pilot ran all 126 slots
and complete blind answer review (42 answer-body slots). See
`eval/reports/development-pilot-results.md`. The confirmatory hidden frame
remains stopped (`blocked_pre_hidden_set`, no independent holdout, capacity
26<58/62, true conflicts 0/4); the plan never upgrades development evidence to
a confirmatory claim, and even an open development-pilot gate never sets
`hidden_execution_allowed=true`.

### Pre-signoff review package

`src/pace_rag_eval/development_pilot_prereview.py` builds the clinical
pre-signoff package under `reports/development-pilot-prereview/` for the seven
eligible development families / 21 questions:

- `reviewer-workbook.md` and `prior-review-views.json` assemble the frozen
  source excerpts, question bindings, and the prior A/B development-review
  opinions marked as raw, unarbitrated input (not gold);
- `gold-review-template.json` and `signoff-review-template.json` are the
  fillable working copies;
- `provenance.json` binds every frozen input and package file by sha256 and
  records `approved_gold_questions=0`, `clinical_signoff=false`, and
  `external_requests=0`;
- `--draft-gold` / `--draft-signoff` validate a working copy before clinical
  signing and report whether all 21 rows are structurally complete. This check
  never sets `clinical_signoff=true`, never writes canonical sign-off files,
  and never opens `execution_gate.ready`.

```bash
../.venv/bin/python src/pace_rag_eval/development_pilot_prereview.py \
  --out-dir reports/development-pilot-prereview
../.venv/bin/python src/pace_rag_eval/development_pilot_prereview.py \
  --draft-gold reports/development-pilot-prereview/gold-review-template.json \
  --draft-signoff reports/development-pilot-prereview/signoff-review-template.json
```

### Hidden-set preflight and statistical-plan precheck

`src/pace_rag_eval/hidden_set_preregistration_preflight.py` produces a read-only
preflight package under `reports/hidden-set-preregistration-preflight/` for
the independent hidden-set freeze and statistical planning prerequisites. It
recomputes the v7 freeze bindings and corpus/hidden-allocation facts against
the frozen 2026-12-23 precheck, and reports the readiness matrix, blockers, and
required next actions. Current status is `blocked_pre_hidden_set`:
`ready_to_freeze_hidden_set_preregistration=false`, `confirmed_N=null`,
`hidden_execution_allowed=false`, `external_requests=0`, and zero hidden
questions authored. The v7 interpretation rule yields no proposed N; the
numeric-only N=60 control is a synthetic stop-rule control, not a real sizing
proposal. `--check` exits nonzero while any prerequisite is unmet.

```bash
../.venv/bin/python src/pace_rag_eval/hidden_set_preregistration_preflight.py \
  --out-dir reports/hidden-set-preregistration-preflight
../.venv/bin/python src/pace_rag_eval/hidden_set_preregistration_preflight.py --check
```

## Ours pipeline snapshots

`src/ours/` keeps self-contained code snapshots of the PACE/Ours pipeline at each
git iteration that touched it (`prenatal_rag`, runtime adapters, medical
`systems/ours.py`, and `pyproject.toml`). Snapshots preserve original
repository-relative paths so historical versions can be used for ablation,
baseline, and reproduction runs without switching branches. See
`src/ours/README.md` for the version index and layout differences (pre-`src`,
`src` layout, and the `eval/src/benchmark` move):

```bash
python3 src/ours/tools/snapshot.py list
python3 src/ours/tools/snapshot.py check
```

## Test

```bash
../.venv/bin/python -m pytest -q
```

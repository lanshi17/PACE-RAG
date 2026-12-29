# Datasets

This directory is the standard `evalkit init` (1.2.5) dataset layout. This
project's prenatal QA dataset is registered and hash-verified through
`benchmark.datasets.load_dataset`, whose manifest and frozen records live
under `eval/src/benchmark/qa/dataset/`; the standard `datasets/` subdirectories
remain as empty local scratch placeholders and are not read by the EvalKit
dataset adapter.

- `raw/` — raw inputs (unused by default)
- `processed/` — normalized samples (unused by default)
- `golden/` — frozen expert gold placeholders (protocol gold lives under
  `benchmark/qa/dataset/pace_conditions_v1/`)
- `manifests/` — dataset manifests (registry manifest lives under
  `benchmark/qa/dataset/manifest.json`)

# Scripts

Evaluation execution, scoring, and the standard experiment plan run through the
EvalKit CLI (`evalkit run --project evalkit.yaml` and
`evalkit plan configs/plan.yaml`). Component adapters live in
`../src/pace_rag_eval/prenatal_eval.py`. The v7 development-pilot gate lives in
`../src/pace_rag_eval/development_pilot.py`:

```bash
../.venv/bin/python src/pace_rag_eval/development_pilot.py \
  --out reports/development-pilot-plan.json
```

Generate the seven-family sign-off checklist and blank templates:

```bash
../.venv/bin/python src/pace_rag_eval/development_pilot_signoff.py \
  --out-dir reports
```

Validate signed gold/sign-off artifacts before rebuilding the plan:

```bash
../.venv/bin/python src/pace_rag_eval/development_pilot_signoff.py --check
```

Project-side experiment entry points remain in the repository's
`eval/src/benchmark/pace_research/` directory, for example:

```bash
PYTHONPATH=src ../.venv/bin/python -m benchmark.pace_research.run_offline_compare
```

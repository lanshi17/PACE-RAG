# Medical RAG Benchmark — Reproduction Runbook

## Prerequisites
```
uv pip install --python .venv/bin/python datasets rank_bm25 scikit-learn transformers torch --index-url https://download.pytorch.org/whl/cpu
```
Credentials in `eval/benchmark/.env` (OPENAI_API_KEY/BASE, RAG_COMPLETION_MODEL, RAG_EMBEDDING_MODEL).

## Data
Already under `eval/benchmark/data/medical/` (gitignored): MedQA, MedMCQA, MMLU-Med
(6 subjects), PubMedQA, MedHopQA, TREC-COVID topics/qrels. MedRAG textbooks are enabled only for the isolated expanded QA protocol.

## Corpus + embeddings
```
python -m benchmark.medical.data_ops.corpus    # builds results/_cache/corpus_chunks.jsonl
```
Dense embedding backend: MedCPT article encoder run locally (see
EMBEDDING_DECISION.md). Build with the local encoder over all chunks into
`results/_cache/index/medcpt-corpus-emb.npy`. The relay embedding is the
canonical alternative when unthrottled.

## Running experiments
```
# smoke (small subset, fast)
python -m benchmark.medical.runner.run_all --smoke --smoke-n 20 --systems bm25 --evals e1

# full matrix
python -m benchmark.medical.runner.run_full --evals e1 e2 e3 e4 e5 e6 e7 --repeats 3

# E3 multihop all-systems (the priority experiment; auto-waits for embeddings)
python eval/benchmark/medical/runner/run_e3_allsystems.py
```

## Outputs
`eval/benchmark/medical/results/<eval>/` — raw jsonl + summary json with mean, 95%
CI, repeats. `report.py` regenerates consolidated tables. Generation cache in
`results/_cache/gen` makes repeats/ablations incremental and resumable.

## Validated state (this session)
- E1 BM25 full MIRAGE: MedQA 0.955 MedMCQA 0.825 MMLU-Med 0.949 PubMedQA 0.775
- E3 BM25 multihop: ans_acc 0.313, evidence_recall 0.02
- E4/E5 controlled: Ours beats BM25 on staleness (0.0 vs 1.0), version, conflict
- E2 retrieval, E6 mechanical reliability verified
- Dense retrieval mechanics + MedCPT verified end-to-end


## Native QA

Run `python -m benchmark.medical.runner.replay_native_qa` for the offline local-MedCPT E7 replay.
It requires the original `results/e7/e7_raw.jsonl` and rejects missing repeats, failed responses and changed context order.
For a local CPU pilot, use `HF_HUB_OFFLINE=1 python -m benchmark.medical.runner.local_native_pilot --model-dir /path/to/qwen2.5-1.5b --n 3`.
This needs local MedCPT weights and the complete MedRAG parquet at `eval/benchmark/data/medical/textbooks/textbooks.parquet`.

The separate shared-API entry point is `python -m benchmark.medical.runner.run_shared_qa --stages native_qa --concurrency 2`.
Append `--textbooks` to use 145,884 passages with a separate corpus fingerprint. Both commands in this paragraph
use the configured remote API and incur costs. At top-5 each of the 10,647 attempts can require up to three generations
before transport retries. They do not resume or alter the historical Full cells.
See the [native QA evaluation](../../docs/2026-12-17/native-qa.md) for definitions and limitations.

# Medical RAG Benchmark — Design and Reproducibility

Self-contained implementation of the medical RAG benchmark code. Current
reports retain only the minimal closed-loop matrix: E1 MedQA top-5, E2
TREC-COVID (BioASQ supplemental), E3 MedHopQA top-5 baseline table, E4/E5
controlled mechanism, and E6 LLM-judge sample (human second reviewer missing).
Other historical E1–E7 panels, wide cutoffs and P1 native indexes stay in code
and frozen artifacts but are outside current scope. Independent of the
prenatal-specific pipeline; shares only the `.env` credentials.

## Unified experimental controls

| Control | Value | Where enforced |
|---|---|---|
| Generator | single LLM API (`RAG_COMPLETION_MODEL` in `eval/src/benchmark/.env`) | `infra.py` `COMPLETION_MODEL` |
| Embedding | single embedding API (`text-embedding-3-large`, dim 3072) | `infra.py` `EMBEDDING_MODEL`; MedCPT is the separate professional-retrieval control |
| Reranker | fixed `BAAI/bge-reranker-v2-m3` | `retrievers/base.py` `get_reranker` |
| Context budget | 8192 tokens | `infra.py` `CONTEXT_BUDGET_TOKENS` |
| Top-K | 5 / 10 / 20 | per-eval `ks` |
| Temperature | 0 | `infra.py` `TEMPERATURE` |
| Repeats | ≥3 per cell | eval `repeats` arg |
| Stats | mean, 95% CI (bootstrap), paired bootstrap Ours-vs-baseline | `stats/__init__.py` |

## Datasets (paper scale, seed 0)

当前活动 E1 外部 QA 范围仅保留 **MedQA**；MedMCQA、MMLU-Med、PubMedQA 和 BioASQ QA 因基线接近饱和/范围收口已移出活动 E1，历史文件保留归档；BioASQ 检索仍属于 E2。见 `docs/2026-12-17/pace-paper-experiment-design.md`。

| Dataset | N | Status / source file |
|---|---|---|
| MedQA (4-opt) | 500 | active E1; `eval/src/benchmark/data/medical/medqa/test.parquet` |
| MedMCQA | 500 | out of active E1; `eval/src/benchmark/data/medical/medmcqa/validation.parquet` |
| MMLU-Med (6 subjects) | 1089 | out of active E1; `eval/src/benchmark/data/medical/mmlu/*/test.parquet` |
| PubMedQA (labeled) | 500 | out of active E1 (corpus source retained); `eval/src/benchmark/data/medical/pubmedqa/pqa_labeled.parquet` |
| MedHopQA (multi-hop) | 342 | active E3; `eval/src/benchmark/data/medical/medhopqa/validation.parquet` |
| TREC-COVID | 50 topics | active E2; `eval/src/benchmark/data/medical/trec_covid/` |
| BioASQ retrieval | 618 queries | active E2; `eval/src/benchmark/data/medical/bioasq/` |

## Retrieval corpus

`eval/src/benchmark/medical/data_ops/corpus.py` builds a chunked passage corpus uniform
across all systems:

- MedHopQA evidence abstracts (drug/protein/disease) — versioned 2021-03-01
- PubMedQA labeled PubMed abstracts — versioned 2019-06-01
- MedRAG medical textbooks (the canonical MIRAGE retrieval corpus) when the
  `textbooks.parquet` download completes — primary clinical-knowledge reference
- Concise fallback reference statements (`medref`)

Every chunk carries `version`, `timestamp`, `retracted`, and `source` so E4/E5
can model updates, retractions, and conflicts. Corpus is cached to
`results/_cache/corpus_chunks.jsonl`; embeddings to `results/_cache/index/emb-base.npy`.

## Systems

Baselines (`systems/baselines.py`): BM25, Dense, Hybrid+reranker, MedCPT, MedRAG.
Agentic/graph (`systems/agentic.py`): i-MedRAG, LightRAG, HippoRAG 2, BG-RAG.
Ours (`systems/ours.py`): generalized PACE — M1 BM25+dense RRF(k=60),
M2 version/retraction awareness, M3 conflict preservation, M4 citation
verification + abstention. E7 ablates each module.

## Experiments

- **E1** QA accuracy: Accuracy/EM/F1 per dataset per system. `evals/e1_qa.py`.
- **E2** evidence retrieval: Recall/MRR/nDCG @K on MedHopQA gold evidence
  (content-verified); TREC-COVID reported structurally (CORD-19 IDs not in
  corpus). `evals/e2_retrieval.py`.
- **E3** multi-hop: Answer Accuracy, Evidence Recall, Complete Evidence Recall
  on MedHopQA. `evals/e3_multihop.py`.
- **E4** incremental update: controlled 30-fact dynamic KB, 120 events across
  Insert/Update/Retract/Conflict at ratios 1/5/10%. Metrics: new-knowledge
  recall, freshness, update accuracy, version accuracy, stale-knowledge rate,
  update latency. `evals/e4_update.py`.
- **E5** conflict handling: 20 conflict + 10 control scenarios. Metrics:
  resolution accuracy, version accuracy, conflict-detection F1. `evals/e5_conflict.py`.
- **E6** reliability: faithfulness (LLM judge 0–3/3), citation accuracy
  (cited-ID membership), abstention accuracy/coverage. `evals/e6_reliability.py`.
- **E7** ablation: Ours full vs minus-M1/M2/M3/M4. `evals/e7_ablation.py`.

## Running

```
python -m benchmark.medical.runner.run_all --smoke --systems bm25 --evals e1
python -m benchmark.medical.runner.run_full --evals e1 e2 e3 e4 e5 e6 e7 --repeats 3
```

Generations are cached by content hash (`results/_cache/gen`), so repeats and
ablations never recompute identical calls.

## Known constraints (honest)

- The LLM/embedding relay is rate-limited; large embedding builds are slow.
- MedCPT requires `transformers` + the full MedCPT safetensors download; if
  unavailable it falls back to dense retrieval and reports `medcpt_available=False`.
- E4/E5 use controlled synthetic corpora by design — they test update/conflict
  *behavior*, not real-world coverage. This is the correct methodology for
  measuring mechanism correctness.

## Correctness findings during implementation (important for interpretation)

1. **Reasoning-token budget.** `gpt-6-luna` is a reasoning model: it spends
   `reasoning_tokens` before emitting content. With `max_tokens=1024`, hard
   questions (esp. MedHopQA) hit `finish_reason=length` with empty content.
   Generation uses `max_tokens=8192` (`infra.py`). Truncated answers are empty
   and fail-closed (counted wrong); non-empty answers are complete. E1 showed
   only 0.2% empty, so exam-QA numbers are unaffected.

2. **MedHopQA structure.** Questions are terse relational queries
   (`interacts_with DB01171?`) over drug/protein IDs. Choices are drug IDs,
   presented lettered (A–I); gold maps to the correct drug's letter. Evidence
   abstracts in the corpus are each prefixed by their entity ID. The task is
   genuinely multi-hop: identify the query entity, follow relationships across
   multiple entity abstracts. Flat BM25 retrieval struggles because the terse
   query has little lexical signal — this is exactly where iterative/graph
   retrieval should help, and is the research-relevant comparison.

3. **Zero-shot vs RAG ceiling.** MedQA zero-shot (no retrieval) = 0.80 vs
   BM25 RAG = 0.955 → retrieval contributes +15.5 points, so E1 discriminates
   retrieval value rather than measuring pure parametric memorization.

4. **Cache keys.** Generation cache keys encode system/qid/k/repeat (not
   max_tokens); embedding batch keys are sha256 of content (stable across
   processes — an earlier `hash()` bug made cache non-resumable; fixed).

5. **MedCPT** uses local encoders (no relay); the shared Dense/Hybrid/Ours use
   the relay embedding API so MedCPT remains a distinct professional control.

# Medical RAG Benchmark — Results

Unified controls: single LLM API (temp 0), single embedding API, fixed
reranker, 8K context budget, ≥3 repeats, mean + 95% CI + paired bootstrap.

## E1 — Medical QA Accuracy (MIRAGE)
| System | medmcqa | medqa | mmlu_med | pubmedqa |
|---|---|---|---|---|
| bm25 | 0.825 [0.816,0.838] | 0.955 [0.950,0.958] | 0.949 [0.945,0.951] | 0.775 [0.772,0.776] |

## E3 — Multi-hop Reasoning (MedHopQA)
_E3 not run_

## E2 — Evidence Retrieval
_see `e2/e2_summary.json`_

## E4 — Incremental Update
_e4 not run_

## E5 — Conflict Handling
_see `e5/e5_summary.json`_

## E6 — Evidence Reliability
_e6 not run_

## E7 — Ablation
_e7 not run_

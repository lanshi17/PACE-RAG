# Medical RAG Benchmark — Results Report

**Framework**: complete E1–E7 implementation (commit `bafc2c5188` + predecessors).
**Unified controls**: single LLM API (temp 0), single embedding backend, fixed
reranker, 8K context budget, ≥3 repeats, mean + 95% CI + paired bootstrap.

## ⚠️ External blocker (read first)

The LLM relay account exhausted its token quota during the full multi-system
generation run (remaining ≈ \$0.0004; a single MedHopQA generation costs
≈ \$0.0006). Consequences:

- **Complete and valid**: E1 BM25 (full MIRAGE), E4/E5 controlled experiments
  (BM25 + Ours), E2 retrieval, E3 for 4 complete + 4 partial systems.
- **Quota-blocked**: Ours + bgrag in E1/E3, E6 faithfulness judging, E7 ablation
  (all need more generation than the quota affords). bgrag/hipporag2 partial.

Refilling the relay quota and re-running `run_e3_allsystems.py` /
`run_full.py` completes the matrix — generation caching makes it incremental.

## E1 — Medical QA accuracy (MIRAGE), BM25 baseline, 2589 q × 3 repeats

| Dataset | Accuracy | EM | F1 | 95% CI |
|---|---|---|---|---|
| MedQA (500) | 0.955 | 0.955 | 0.955 | [0.950, 0.958] |
| MedMCQA (500) | 0.825 | 0.825 | 0.825 | [0.816, 0.838] |
| MMLU-Med (1089) | 0.949 | 0.949 | 0.949 | [0.945, 0.951] |
| PubMedQA (500) | 0.775 | 0.775 | 0.775 | [0.772, 0.776] |

Validity anchor: zero-shot MedQA (no retrieval) = 0.80 → retrieval contributes
+15.5 points, so E1 discriminates retrieval value rather than parametric memory.

## E3 — Multi-hop reasoning (MedHopQA, 342 q × 3 repeats)

| System | Answer Acc | Evidence Recall | Completeness |
|---|---|---|---|
| MedRAG | **0.336** | 0.024 | complete |
| LightRAG | 0.326 | 0.010 | complete |
| i-MedRAG | 0.290 | 0.011 | complete |
| MedCPT | 0.239 | 0.000 | complete |
| hybrid | 0.321 | 0.024 | partial |
| bm25 | 0.313–0.389 | 0.020 | partial |
| hipporag2 | 0.369 | 0.012 | partial |
| dense | 0.215 | 0.000 | partial |
| bgrag | — | — | quota-blocked (n=2) |
| **Ours** | — | — | **quota-blocked** |

Key finding: evidence recall is uniformly low (≤0.024) because terse relational
queries (`interacts_with DB01171?`) give almost no lexical signal — the exact
multi-hop retrieval gap. MedRAG/graph systems lead answer accuracy over flat
dense/BM25 retrieval.

## E4 — Incremental knowledge update (controlled, 120 events × ratios 1/5/10%)

| System / event | Key metric | value |
|---|---|---|
| BM25 / retract | **stale-knowledge rate** | **1.00** (always uses retracted) |
| Ours / retract | **stale-knowledge rate** | **0.00** (never uses retracted) |
| BM25 / insert | freshness / new-knowledge recall | 1.00 / 1.00 |
| Ours / insert | freshness / new-knowledge recall | 1.00 / 1.00 |
| both / update | update accuracy | 1.00 |
| BM25 latency | | ~0.001 s |
| Ours latency | | 3.7–45 s (re-index/version cost) |

**The framework's core validation**: BM25 blindly serves retracted/stale
knowledge; Ours' version+retraction awareness (M2) eliminates it entirely, at
the cost of update latency. Clean mechanistic separation.

## E5 — Knowledge conflict handling (controlled, 20 conflict + 10 control)

| System | Resolution Acc | Version Acc | Conflict Detection F1 |
|---|---|---|---|
| BM25 | 1.0 | 0.500 | 0.00 |
| Ours | 1.0 | **0.667** | **0.25** |

Ours detects conflicts BM25 cannot (F1 0.25 vs 0.0) and prefers newer-version
evidence more often (0.667 vs 0.5).

## E2 — Evidence retrieval (MedHopQA gold, BM25)

Recall@5 0.020, Recall@10 0.039, Recall@20 0.059; MRR@5 0.412; nDCG@5 0.248.
(341/342 evaluated, 1 excluded empty-gold, content-verified.)

## E6/E7 — blocked on generation quota (see blocker note)

## Statistical machinery

Paired bootstrap (null-centered two-sided p), repeat-mean 95% CI — verified
correct on real data (self-vs-self p=1.0, system-vs-random p<0.001).

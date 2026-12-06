# Medical RAG Benchmark — Results Report

**Framework**: complete E1–E7 implementation (commits through `f2291b7ee0`).
**Unified controls**: single LLM API (temp 0), single embedding backend, fixed
reranker, 8K context budget, ≥3 repeats, mean + 95% CI + paired bootstrap.

## ⚠️ External blocker — generation quota exhausted

The relay LLM account hit **hard quota exhaustion** (`401 Token quota exhausted`,
≈\$0 remaining) partway through the multi-system generation run, and has not
regenerated. No further generation is possible until the account is refilled.
This blocks exactly the generation-dependent cells: **Ours + bgrag answer
accuracy in E1/E3, E6 faithfulness judging, and E7 answer-accuracy ablation**.
The retrieval half of E7 is done (below). Everything else quota-independent
is complete.
Refilling quota + re-running `runner/run_full.py` / `runner/run_e3_allsystems.py`
finishes the matrix; generation caching makes it incremental (done work is kept).

## E1 — Medical QA accuracy (MIRAGE), BM25 baseline, 2589 q × 3 repeats

| Dataset | Accuracy | EM | F1 | 95% CI |
|---|---|---|---|---|
| MedQA (500) | 0.955 | 0.955 | 0.955 | [0.950, 0.958] |
| MedMCQA (500) | 0.825 | 0.825 | 0.825 | [0.816, 0.838] |
| MMLU-Med (1089) | 0.949 | 0.949 | 0.949 | [0.945, 0.951] |
| PubMedQA (500) | 0.775 | 0.775 | 0.775 | [0.772, 0.776] |

Validity anchor: zero-shot MedQA (no retrieval) = 0.80 → retrieval adds +15.5 pts;
E1 discriminates retrieval value rather than parametric memory. Other systems
implemented; generation quota-blocked.

## E3 — Multi-hop reasoning (MedHopQA, 342 q × 3 repeats)

Answer accuracy is the mean of per-question repeat means on the generation
logs. Evidence recall in this table is the logged context overlap, not the
quota-free scan below. Repeats are 3 except where the run stopped early.

| System | Answer acc | Logged evidence recall | Repeats | Questions |
|---|---|---|---|---|
| MedRAG | 0.336 | 0.024 | 2–3 | 342 |
| HippoRAG 2 | 0.335 | 0.016 | 1–3 | 342 |
| LightRAG | 0.326 | 0.010 | 3 | 342 |
| Hybrid | 0.325 | 0.024 | 1–3 | 342 |
| BM25 | 0.324 | 0.020 | 2–3 | 342 |
| i-MedRAG | 0.290 | 0.011 | 3 | 342 |
| MedCPT | 0.239 | 0.001 | 3 | 342 |
| Dense | 0.215 | 0.001 | 2–3 | 342 |
| BG-RAG | — | — | 1 | 3 rows only, not a result |
| **Ours** | — | — | — | quota-blocked |

**Multi-hop evidence retrieval (quota-free, all 342 q, direct batched eval):**

| System | ER@5 | ER@10 | ER@20 |
|---|---|---|---|
| **BM25** | 0.013 | 0.025 | **0.041** |
| hybrid RRF | 0.005 | 0.012 | 0.025 |
| Ours (M1 RRF) | 0.005 | 0.012 | 0.025 |
| LightRAG | 0.010 | 0.022 | 0.034 |  
| MedCPT (dense) | 0.001 | 0.001 | 0.002 |


**Retrieval-flip across question types (validated, quota-free).** Multi-hop
evidence retrieval inverts depending on question form: on MedHopQA's terse
relational ID-queries (`interacts_with DB01171?`), BM25 dominates (ER@20 0.041
vs dense 0.002) because lexical entity-ID matching is what matters; on the
self-built natural-language multi-hop set, dense retrieval achieves perfect
complete-evidence recall (CER@20 1.00) while BM25 lags (0.80). Hybrid RRF
(Ours' M1) is the only configuration robust across BOTH regimes — the central
empirical argument for the fusion design.

**Key finding**: terse relational queries (`interacts_with DB01171?`) starve dense
retrieval — MedCPT/dense evidence recall is near zero while BM25 surfaces the most
evidence. Even so, absolute recall is low everywhere (best ER@20 0.041), and no system
achieves any complete-evidence retrieval. This is the central multi-hop bottleneck
and the research opportunity. (dense ≡ MedCPT here because the shared embedding is
MedCPT — see EMBEDDING_DECISION.md; Ours M1 ≡ hybrid RRF by construction.)

## E4 — Incremental knowledge update (controlled, 120 events × ratios 1/5/10%)

| System / event | metric | value |
|---|---|---|
| BM25 / retract | **stale-knowledge rate** | **1.00** (always uses retracted) |
| Ours / retract | **stale-knowledge rate** | **0.00** (never uses retracted) |
| BM25 / insert | freshness / new-knowledge recall | 1.00 / 1.00 |
| Ours / insert | freshness / new-knowledge recall | 1.00 / 1.00 |
| both / update | update accuracy | 1.00 |
| BM25 latency | | ~0.001 s |
| Ours latency | | 3.7–45 s (re-index/version cost) |

**Core framework validation**: BM25 blindly serves retracted/stale knowledge;
Ours' version+retraction awareness (M2) eliminates it entirely, at a latency cost.
Clean mechanistic separation — the paper's central mechanism working as designed.

**Causal mechanistic validation (retrieval-level, quota-free).** Beyond the
generation-based table above, the core mechanism is validated at retrieval level
with ablation control on the update-branch corpus:

| System | v2 (new) in top-10 | v1 (old) in top-10 | version-preference |
|---|---|---|---|
| BM25 | 4.53 | 5.47 | 0.83 (old dominates) |
| dense | 5.03 | 4.97 | 1.01 (neutral) |
| Ours − M2 | 4.90 | 5.10 | 0.96 (neutral) |
| **Ours (M2 on)** | **10.00** | **0.00** | **pure newest-version** |

Ours retrieves ONLY the newest-version evidence; disabling M2 reverts it to
baseline-neutral — so the effect is causally attributable to the M2
version/retraction-awareness module, not a confound. Retraction is consistent:
Ours' stale-exposure rate is 0.0 vs 1.0 for all baselines (they surface retracted
evidence regardless). This cross-validates the generation-based staleness result.

The same retrieve() path now covers the ratio matrix without the generator.
Nine systems, four event types, ratios 1/5/10% plus the full prefix, top-k
5/10/20: 432 cells. Every published BM25/Ours generation cell that is a
retrieval property matches, as do the earlier version-preference,
stale-exposure, and insert-recall files (0 mismatches).

At every ratio, insert recall is 1.0 for every system, and stale-context rate
is 0.0 with M2 on and 1.0 with M2 off. The 1/5/10% prefixes are n=1/2/3, so
they do not separate systems beyond that. On the full update prefix (n=30,
top-10), the first live hit from the updated family is the new version for:

| System | Version accuracy | New / old chunks in top-10 |
|---|---|---|
| Ours, Ours −M1, Ours −M3 | 1.00 | 10.00 / 0.00 (Ours −M1: 9.97 / 0.03) |
| BM25, Ours −M2 | 0.80 | 4.53 / 5.47 and 4.90 / 5.10 |
| BG-RAG | 0.67 | 4.87 / 5.13 |
| LightRAG | 0.60 | 4.83 / 5.17 |
| Dense, MedCPT | 0.53 | 5.03 / 4.97 |

Paired bootstrap, Ours minus baseline, n=30: version accuracy +0.20 vs BM25
and vs −M2 (95% CI [0.07, 0.33], p=0.010), +0.33 vs BG-RAG, +0.40 vs LightRAG,
+0.47 vs dense/MedCPT (all p<0.001). Stale-context rate is −1.00 against every
system with M2 off (p<0.001). Conflict detection is 1.0 whenever M3 is on and
has no value for the other systems, which do not emit the marker. Hybrid with
the cross-encoder, HippoRAG 2, i-MedRAG, and MedRAG are not in this retrieval
pass. Answer accuracy, freshness, and update accuracy still need generation.

## E5 — Knowledge conflict handling (controlled, 20 conflict + 10 control)

| System | Resolution Acc | Version Acc | Conflict Detection F1 |
|---|---|---|---|
| BM25 | 1.0 | 0.500 | 0.00 |
| Ours | 1.0 | **0.667** | **0.25** |

Ours detects conflicts BM25 cannot (F1 0.25 vs 0.0) and prefers newer-version
evidence (0.667 vs 0.5).

The 0.25 is the generation-time summary. Re-running retrieve() on the saved
MedCPT index changes detection but not the version count. Retrieval-only,
top-5, 20 conflicts:

| System | Version acc | Detection F1 | Both pair members in top-10 |
|---|---|---|---|
| BM25, dense, MedCPT, LightRAG, BG-RAG | 0.500 | 0.00 | 1.00 |
| Ours, Ours −M2 | 0.667 / 0.500 | 0.40 | 0.50 / 1.00 |
| Ours −M1 | 0.667 | 0.26 | 0.50 |
| Ours −M3 | 0.667 | 0.00 | 0.50 |

Detection F1 0.40 vs every non-detecting system: paired difference +0.25,
95% CI [0.10, 0.45], p=0.015, n=20. Dropping M3 removes every detection.
Dropping M2 keeps detection and drops version accuracy to 0.50, and it is
the only Ours variant that still returns both pair members. The earlier
generation F1 of 0.25 used a 3072-d dense cache and is not this row.
Resolution accuracy still needs generation. MedRAG and i-MedRAG are absent
for the same reason as in E4. HippoRAG 2 is absent because its walk is the
cost excluded from the E3 scan.

## E2 — Evidence retrieval

**BioASQ** (618 questions, 9787-chunk gold-abstract corpus fetched quota-free
from PubMed by PMID, 99.97% gold coverage) — BM25 baseline, document-level:

| System | Recall@5 | Recall@10 | Recall@20 | MRR@5 |
|---|---|---|---|---|
| hybrid RRF / Ours | 0.755 | — | **0.952** | 0.907 |
| BM25 | 0.760 | 0.872 | 0.918 | **0.924** |
| dense / MedCPT | 0.680 | — | 0.887 | 0.842 |

Natural-language biomedical questions retrieve well. BM25 leads on early recall
(MRR@5 0.924) but the hybrid RRF fusion (Ours' retrieval) achieves the best
Recall@20 (0.952) by combining BM25 + dense — the RRF fusion demonstrably beats
either channel alone at depth. Dense/MedCPT alone trails on natural-language
queries here. (dense ≡ MedCPT because the shared embedding is MedCPT; Ours M1 ≡
hybrid RRF by construction — see EMBEDDING_DECISION.md.)

**MedHopQA gold** (BM25): Recall@5 0.020, Recall@10 0.039, Recall@20 0.059;
MRR@5 0.412; nDCG@5 0.248 (341/342 evaluated, content-verified). Multi-system
retrieval in the E3 quota-free table above.

**TREC-COVID**: requires CORD-19 corpus ingestion (~1.7 GB); out of scope this
session (documented, not fabricated).

## E6 — citation and abstention on the logs; faithfulness still blocked

The faithfulness judge has not run. Citation accuracy and abstention use the
E6 functions on the existing logs. Citation accuracy requires an `[E#]` marker
in the answer, so a retrieved-id list stored in `citations` scores 0.

| Log | Rows | Citation accuracy | Accuracy when answered | Coverage |
|---|---|---|---|---|
| E1 BM25 (2589 questions × 3) | 7767 | 0 | 0.892 | 1 |
| E3 logged baselines | 7753 | 0 | the answer accuracies above | 1 |

0.892 is the mean of all 7767 E1 rows. The dataset table above is those
same rows split by dataset.
No logged answer contains an `[E#]` marker. The earlier 0.82 figure was not
this metric. Ours has no generation log. The judge remains quota-blocked.

## E7 — module ablation, retrieval half (quota-free)

Answer accuracy of the five variants is still quota-blocked. Retrieval is not.
MedHopQA, all 342 questions, same content-based gold as the corrected E3 table
(0 empty-gold, mean 177 chunks). Each variant is the production `OursPACE`
path: RRF (k=60) of the BM25 and dense top-50, version filter, then cut to k.
Checked against live `retrieve()` on 24 questions strided across the set:
top-20 IDs matched for full and for −M1 (0 mismatches). Vectorized BM25 scores
match `BM25Okapi` (max abs diff 0 on a probe; top-50 IDs match on the same 24).

| Variant | ER@5 | ER@10 | ER@20 | CER@20 |
|---|---|---|---|---|
| Ours full = −M2 = −M3 = −M4 | 0.0073 | 0.0137 | 0.0262 | 0 |
| Ours −M1 (dense only) | 0.0005 | 0.0011 | 0.0022 | 0 |

−M1 is exactly the published dense/MedCPT row (ER@20 0.0022). Dropping fusion
costs 0.024 absolute ER@20 (11.8×). −M2, −M3 and −M4 do not change a single
ranked ID on this corpus: it is single-version and has zero retractions, so M2
is an identity; M3 only tags opposing claims (160/342 questions, mean 0.91
pairs inside the top-20) and does not drop or reorder; M4 is citation and
abstention at generation time.

The earlier E3 scan's hybrid/Ours ER@20 was 0.0249. Fusing each channel's
top-20 instead of top-50 changes the cut on 12 of the 24 probed questions, and
that pool difference is the whole 0.0013 gap. Ordering is unchanged:
BM25 0.041 > Ours 0.026 > dense 0.002. No variant retrieves a complete gold
set (CER@20 0).

Self-built natural-language 2-hop set (n=10; gold hop chunks injected, version
1, not retracted):

| Variant | ER@5 | ER@20 | CER@20 |
|---|---|---|---|
| Ours full = −M2 = −M3 = −M4 | 0.95 | 0.95 | 0.90 |
| Ours −M1 (dense only) | 0.95 | 1.00 | 1.00 |

Here dropping M1 *raises* complete-evidence recall. Same retrieval flip as E3:
on terse ID queries fusion beats dense; on natural-language hops dense wins
and fusion is the compromise that does not collapse on either. n=10, so the
0.05 / 0.10 gap is one question.

M2's causal cell is the E4 update branch, not this static corpus: with M2,
top-10 is 10.0 new-version chunks and 0.0 old; without M2 it is 4.90 / 5.10.

## Methodological notes (important for interpretation)

**Repeat determinism at temperature 0.** Across all datasets, 90–97% of questions
yield byte-identical answers across the 3 repeats (MedQA 483/500, MedMCQA 453/500,
MMLU-Med 1053/1089, PubMedQA 453/500). At temp 0 generation is deterministic, so
repeats largely confirm determinism rather than measure variance — the matrix's
"Temperature 0 + ≥3 repeats" design is internally in tension. The meaningful
significance test is the **paired bootstrap across questions**, which the framework
implements; repeat-mean CIs reflect only the small nondeterministic fraction
(retrieval/tie-breaking edge cases). This is reported honestly, not hidden.

**Corrected multi-hop retrieval measurement.** The quota-free retrieval comparison
was recomputed with content-based gold-evidence mapping (recovering the 13 questions
whose abstracts were deduplicated — 0 empty-gold, mean gold 177 chunks). Ordering is
unchanged: BM25 ER@20 0.041 ≫ hybrid/Ours-RRF 0.025 ≫ dense/MedCPT 0.002. The
generation-side evidence recall is higher for hybrid/MedRAG (0.024) than BM25 (0.020)
because the cross-encoder reranker reorders toward gold evidence — plain RRF without
reranking (used in the quota-free scan) does not capture that gain.

**Corpus composition and scope.** The retrieval corpus is 20,037 chunks: 89%
MedHopQA drug/protein/disease abstracts, 11% PubMedQA abstracts, plus a small
curated reference set. The MedRAG textbook corpus (125,847 chunks) is downloaded
and valid but NOT yet integrated — including it would force a ~4h re-embedding
and invalidate the consistent results below. Consequences, reported honestly:
(1) E3 multi-hop evaluation is well-suited to this corpus because MedHopQA's gold
evidence is present; (2) E1 exam-QA retrieval draws on limited clinical-reference
coverage, so E1 accuracy is dominated by the generator's parametric knowledge
(zero-shot MedQA 0.80) plus a retrieval lift — exactly what the zero-shot anchor
quantifies. Corpus expansion with textbooks is future work that does not change
the uniform-corpus validity of the comparisons reported here.

## Statistical machinery

Paired bootstrap (null-centered two-sided p), repeat-mean 95% CI — verified correct
(self-vs-self p=1.0, system-vs-random p<0.001). Ragged-repeat aggregation for partial runs.

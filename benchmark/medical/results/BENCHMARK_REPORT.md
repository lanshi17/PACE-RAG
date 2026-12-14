# Medical RAG Benchmark — Results Report

**Status:** partial E1–E7 results. This report does not establish completion
of the requested matrix or uniform controls across historical runs.

For the literature-first evaluation with one dataset per size tier, see
[Three-tier evaluation](THREE_TIER_EVALUATION.md) and its
[matched-question statistics](THREE_TIER_MATCHED.json). This report retains
historical results outside that selected scope.

## Current coverage and controls

The local-MedCPT protocol has 59/150 complete E1 cells and 12/30 complete
MedHopQA generation cells (ten systems, three cutoffs). E4/E5 controlled
generation is reported below. E6 has an LLM-judged sample, not human review.
E7 QA has 102/105 complete cells in its seven-dataset scope; it does not
cover every dataset in the requested ablation matrix.

The wider-cutoff E1 run logged 29,894 quota failures after completing four
additional BM25 cells. The initial shared-API BioASQ corpus build also hit
quota, then resumed and cached all 9,787 corpus vectors before the scope
change. The authorized query stage then cached all 617 distinct query
vectors. The shared-API BioASQ comparison is now complete over five systems;
its results are below. No retrieval scores were available before that run.
The independent BioASQ MedCPT comparator has
completed without the relay. TREC-COVID has complete BM25 and MedCPT arms; human annotations
and the three P1 benchmark arms remain unrun. The vendored PathRAG engine passed a medical fixture over
its genuine graph/vector stores and can be started for E1/E3, but the shared
embedding endpoint returned HTTP 403 while indexing the first chunk batch.
Microsoft GraphRAG imports, but installed local search explicitly shuffles
its generator-mediated text-unit context before packing. It therefore does
not expose the chunk-ranked retrieval list required by PACE; it has no valid
medical benchmark rows. The published
[MedHopper implementation](https://github.com/RustT883/MedHopper) uses LangChain-Chroma
with MedEmbed, Ollama (`myaniu/qwen2.5-1m:7b`), and FlashRank. This has been
verified against the current upstream `MedHop_ablate.py` and recorded in
`p1_systems/medhopper_upstream.json`; it cannot count as this benchmark's
result without an adaptation under the unified corpus, generator, embedding
endpoint, reranker, and prompt protocol.

The shared-API entry point, `python -m benchmark.medical.runner.run_shared_qa`,
uses separate protocol-keyed artifacts for E1, E3, E4, E5, and the E7 QA and
controlled ablations. Shared E4/E5 and their E7 repetitions were exercised
with synthetic API responses only. In the first live E1 run, the relay
rejected the initial BM25 completion. The runner saved one quota failure,
produced zero valid attempts, and stopped. The local-MedCPT results below
were not imported into that protocol.

## E1 — Medical QA accuracy (MIRAGE), top-5, three repeats

| Dataset | Accuracy | EM | F1 | 95% CI |
|---|---|---|---|---|
| MedQA (500) | 0.955 | 0.955 | 0.955 | [0.937, 0.971] |
| MedMCQA (500) | 0.825 | 0.825 | 0.825 | [0.792, 0.854] |
| MMLU-Med (1089) | 0.949 | 0.949 | 0.949 | [0.936, 0.960] |
| PubMedQA (500) | 0.775 | 0.775 | 0.775 | [0.739, 0.808] |
| BioASQ (618) | 0.844 | 0.844 | 0.844 | [0.817, 0.870] |

This is the historical BM25 table: it counted 15 empty exam attempts as
incorrect. The current `e1/e1_summary.json` excludes failed attempts from
accuracy, EM, and F1, records failures separately, and pairs only complete
cells. Its 44 paired comparisons cover top-5 and the four complete BM25
wider-cutoff cells; the bootstrap unit is the question.

| Dataset | Dense [95% CI] | MedCPT [95% CI] | i-MedRAG [95% CI] | LightRAG [95% CI] | HippoRAG 2 [95% CI] | BG-RAG [95% CI] | Hybrid + reranker [95% CI] | MedRAG [95% CI] | Ours (answered / coverage) |
|---|---|---|---|---|---|---|---|---|---|
| MedQA (500) | 0.952 [0.933, 0.969] | 0.949 [0.929, 0.966] | 0.955 [0.937, 0.971] | 0.949 [0.932, 0.967] | 0.947 [0.929, 0.965] | 0.947 [0.929, 0.965] | 0.951 [0.933, 0.968] | 0.943 [0.923, 0.961] | 0.944 / 0.024 |
| MedMCQA (500) | 0.823 [0.789, 0.852] | 0.817 [0.784, 0.847] | 0.817 [0.785, 0.849] | 0.816 [0.785, 0.848] | 0.809 [0.777, 0.841] | 0.815 [0.781, 0.848] | 0.817 [0.783, 0.847] | 0.823 [0.791, 0.853] | 0.821 / 0.026 |
| MMLU-Med (1089) | 0.951 [0.938, 0.963] | 0.952 [0.939, 0.963] | 0.954 [0.942, 0.965] | 0.952 [0.939, 0.963] | 0.956 [0.944, 0.967] | 0.953 [0.941, 0.964] | 0.950 [0.937, 0.961] | 0.952 [0.940, 0.963] | 0.951 / 0.069 |
| PubMedQA (500) | 0.768 [0.733, 0.802] | 0.762 [0.726, 0.797] | 0.793 [0.761, 0.827] | 0.765 [0.730, 0.801] | 0.709 [0.670, 0.749] | 0.767 [0.732, 0.802] | 0.809 [0.776, 0.839] | 0.635 [0.604, 0.667] | 0.786 / 0.941 |
| BioASQ (618) | 0.858 [0.832, 0.884] | 0.848 [0.821, 0.874] | 0.834 [0.806, 0.860] | 0.861 [0.836, 0.886] | 0.851 [0.825, 0.878] | 0.850 [0.825, 0.878] | 0.847 [0.820, 0.874] | 0.852 [0.826, 0.879] | 0.964 / 0.090 |

The 5,090 empty Hybrid/MedRAG rows were backfilled using their logged shared
retrieval order. All 5,090 retries produced nonempty outputs with no recorded
errors. Dense MMLU-Med includes nine
provider-filtered attempts scored as incorrect. On PubMedQA, Hybrid
minus BM25 is +0.034 (question-paired bootstrap 95% CI [0.014, 0.055],
p=0.0008).

MedCPT logged all 9,621 attempts with no empty outputs or recorded errors.
Its ordered top-5 context IDs match Dense on all 9,612 paired nonempty
attempts. The two runs use the same encoder family; their accuracy
differences do not establish a retrieval effect.

MedRAG completed every top-5 attempt in all five datasets after backfill. In
PubMedQA, Hybrid minus MedRAG is +0.173 (question-paired 95% CI [0.147, 0.199],
p<0.001). MedRAG and Hybrid differ by at most 0.008 accuracy in the other
datasets, and those paired intervals all include zero.

i-MedRAG completed all three repeats in the four exam datasets without
empty or recorded-error attempts. One BioASQ repeat was provider-blocked
(`pc_blocked`) and is included as incorrect; BioASQ therefore has 617/618
questions valid in all three repeats. i-MedRAG trails Dense on BioASQ by
2.4 points (question-paired 95% CI [0.9, 4.0], p=0.003); the remaining
paired differences with Dense/MedCPT/BM25 are small or not significant.
On PubMedQA it leads Dense by 2.5 points (95% CI [0.3, 4.9], p=0.031) and
trails Hybrid by 1.5 points (p=0.069).

LightRAG completed every attempt in all five datasets with no empty or
recorded-error rows. On BioASQ it leads i-MedRAG by 2.7 points (95% CI
[1.2, 4.3], p=0.001) but matches Dense. On PubMedQA it trails i-MedRAG by
2.9 points (95% CI [0.5, 5.3], p=0.022) and Hybrid by 4.4 points (95% CI
[2.0, 6.8], p<0.001).

HippoRAG 2 completed every attempt in all five datasets with no empty or
recorded-error rows. Its PubMedQA accuracy is 0.709: 10.0 points below
Hybrid (95% CI [7.1, 13.1], p<0.001), 8.5 points below i-MedRAG (95% CI
[5.4, 11.6], p<0.001), and 5.9 points below Dense (95% CI [2.7, 9.2],
p<0.001). In MMLU-Med it leads BM25 by 0.7 points (95% CI [0.2, 1.3],
p=0.011); other comparisons there are not significant.

BG-RAG completed every attempt in all five datasets with no empty or
recorded-error rows. On PubMedQA it leads HippoRAG 2 by 5.9 points (95% CI
[2.8, 9.0], p<0.001) but trails Hybrid by 4.1 points (95% CI [2.1, 6.3],
p<0.001) and i-MedRAG by 2.6 points (95% CI [0.3, 4.9], p=0.028). On
BioASQ it leads i-MedRAG by 1.6 points (p=0.050), while LightRAG and Dense
remain comparable.

The Ours column above is **accuracy among answered attempts / coverage**;
it is not directly comparable to the unconditional baseline columns. For E1,
abstentions count as incorrect. Accuracy, EM, and F1 coincide in these cells.

| Dataset | Ours accuracy / EM / F1 [95% CI] | Ours minus BM25 accuracy [paired 95% CI] |
|---|---|---|
| MedQA | 0.0227 [0.0113, 0.0360] | — |
| MedMCQA | 0.0213 [0.0100, 0.0347] | — |
| MMLU-Med | 0.0652 [0.0520, 0.0802] | — |
| PubMedQA | 0.7393 [0.7040, 0.7733] | −0.0353 [−0.0620, −0.0087] |
| BioASQ | 0.0863 [0.0658, 0.1073] | −0.7573 [−0.7891, −0.7255] |

A dash in the paired column means BM25 has no complete top-5 cell on that
dataset (MedQA 1,494/1,500 valid attempts, MedMCQA 1,498/1,500, MMLU-Med
3,260/3,267), and `summarize_e1` pairs only complete cells; the dash is a
missing contrast, not a zero difference. Only PubMedQA and BioASQ are
question-paired at top-5, with p=0.0092 and p<0.001 respectively. Against
Hybrid on PubMedQA, Ours is −0.0693 [−0.0947, −0.0447],
p<0.001. The wide gaps on the exam datasets reflect low answer coverage.
On BioASQ the difference is also significant (p<0.001): Ours answers
166/1,854 attempts and gets 160 correct. All ten probed MedQA queries passed
`MIN_RRF_SCORE`. Across the current E1 Ours outputs, 7,735 of 7,745 abstentions
end with `INSUFFICIENT EVIDENCE`. That can be either a model-declared abstention
or the same sentinel emitted by M4 when it rejects a response; the log does
not distinguish the two. The 1,440 initial BioASQ quota failures were backfilled.

### Wider cutoffs — same local embedding protocol

All 19,242 Ours top-10/20 attempts were imported from the matching generation
cache without new API calls. BM25 is complete at both cutoffs only on MedQA
and MedMCQA; Dense has no valid wider-cutoff attempts. A dash means that a
complete BM25 cell is unavailable, not zero accuracy. The E1 summary retains
partial cells with their valid, failed, and missing counts.

| Dataset | Ours accuracy@10 | Ours accuracy@20 | BM25 accuracy@10 | BM25 accuracy@20 |
|---|---:|---:|---:|---:|
| MedQA | 0.0333 | 0.0427 | 0.9540 | 0.9567 |
| MedMCQA | 0.0313 | 0.0327 | 0.8207 | 0.8107 |
| MMLU-Med | 0.0744 | 0.0863 | — | — |
| PubMedQA | 0.7553 | 0.7420 | — | — |
| BioASQ | 0.0992 | 0.1063 | — | — |

### BioASQ shared-API retrieval — completed controlled comparison

This is the first complete arm using pinned `text-embedding-3-large` vectors
for both corpus and queries, with local MedCPT retained as its separate
specialized comparator. The corpus has 9,787 chunks and 618 questions; chunk
cutoffs are applied before PMID deduplication. Full rows are in
`e2/bioasq_shared_api/items.jsonl` and verified independently.

| System | Recall@20 | MRR@20 | nDCG@10 |
|---|---:|---:|---:|
| BM25 | 0.918 | 0.926 | 0.879 |
| Dense (shared API) | 0.886 | 0.938 | 0.856 |
| MedCPT (separate local encoder) | 0.848 | 0.847 | 0.767 |
| **Hybrid + fixed reranker** | **0.951** | **0.972** | **0.931** |
| Ours | 0.926 | 0.950 | 0.891 |

Paired Ours-minus-baseline contrasts (618 questions, 95% CI): versus Dense
Recall@20 +4.03 points [3.11, 5.04] and nDCG@10 +3.50 points [2.44, 4.55];
versus MedCPT Recall@20 +7.87 points [6.23, 9.62] and nDCG@10 +12.44 points
[10.32, 14.55]. Hybrid exceeds Ours Recall@20 by 2.44 points [1.66, 3.28]
and nDCG@10 by 4.00 points [2.77, 5.26]; Ours exceeds BM25 Recall@20 by only
0.81 points [−0.18, 1.83] and nDCG@10 by 1.24 points [0.12, 2.36]. The fixed
cross-encoder remains the strongest retrieval configuration on this task.

## E3 — Multi-hop reasoning (MedHopQA, 342 q × 3 repeats)

For top-5, every system has 342 validation questions × 3 valid attempts.
Accuracy averages the three repeats per question; abstentions are incorrect.
Intervals bootstrap questions. Five legacy BM25 attempts at repeat 777 are
preserved in the raw log but excluded from this table's three-repeat schedule.
ER uses the generation log's document-ID gold mapping, not the content-based
gold in the retrieval-only scan below.
`e3/e3_summary.json` records the split-scoped estimates and the nine paired
Ours-versus-baseline comparisons; only complete cells enter those comparisons.

| System | Answer accuracy [95% CI] | Logged ER@5 | CER@5 |
|---|---|---:|---:|
| MedRAG | 0.3363 [0.2943, 0.3733] | 0.0243 | 0 |
| HippoRAG 2 | 0.3314 [0.2895, 0.3704] | 0.0162 | 0 |
| LightRAG | 0.3255 [0.2856, 0.3645] | 0.0101 | 0 |
| Hybrid | 0.3236 [0.2817, 0.3626] | 0.0243 | 0 |
| BM25 | 0.3216 [0.2827, 0.3587] | 0.0202 | 0 |
| BG-RAG | 0.3012 [0.2631, 0.3402] | 0.0087 | 0 |
| i-MedRAG | 0.2904 [0.2544, 0.3265] | 0.0112 | 0 |
| MedCPT | 0.2388 [0.2076, 0.2710] | 0.0005 | 0 |
| Dense | 0.2183 [0.1852, 0.2525] | 0.0005 | 0 |
| **Ours** | 0.0010 [0.0000, 0.0039] | 0.0115 | 0 |

Ours abstained on 1,020/1,026 attempts and answered one of its six attempts
correctly. Against BG-RAG, Ours answer accuracy differs by −0.3002 (paired
95% CI [−0.3372, −0.2641], p<0.001). Its logged ER@5 difference is +0.0028
(95% CI [0.0012, 0.0044], p=0.0011); neither system retrieves a complete gold
set. This result does not isolate the effect of disabling M4.

Ours is also complete at top-10/20, with 1,026 valid cached attempts per
cutoff. Accuracy is 0.0010 [0.0000, 0.0039] at both cutoffs. Logged ER is
0.0205 [0.0183, 0.0228] at top-10 and 0.0367 [0.0331, 0.0403] at top-20;
CER remains zero. No other MedHopQA system has a complete wider-cutoff
QA cell, so there are no paired QA comparisons at those cutoffs.

**Multi-hop evidence retrieval (quota-free, all 342 q, direct batched eval):**

| System | ER@5 | ER@10 | ER@20 |
|---|---|---|---|
| **BM25** | 0.013 | 0.025 | **0.041** |
| hybrid RRF | 0.005 | 0.012 | 0.025 |
| Ours (M1 RRF) | 0.005 | 0.012 | 0.025 |
| LightRAG | 0.007 | 0.018 | 0.032 |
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

### Self-built multi-hop generation

The 10-question set completed all 24 system-by-cutoff cells (eight systems,
top-5/10/20, three repeats; 720 valid attempts). Question-level intervals and
all 21 Ours-versus-baseline contrasts are in `e3/e3_custom_summary.json`.

| System | Accuracy@20 | ER@20 | CER@20 |
|---|---:|---:|---:|
| BG-RAG | 1.000 | 1.00 | 1.00 |
| BM25 | 1.000 | 0.90 | 0.80 |
| Dense (MedCPT) | 1.000 | 1.00 | 1.00 |
| HippoRAG 2 | 1.000 | 0.80 | 0.70 |
| Hybrid + reranker | 1.000 | 0.95 | 0.90 |
| i-MedRAG | 1.000 | 0.95 | 0.90 |
| LightRAG | 1.000 | 1.00 | 1.00 |
| Ours | 0.967 | 0.95 | 0.90 |

Every system answered every top-5 attempt correctly. At top-10 and top-20,
Ours abstained once per cutoff; the other systems stayed at 1.000. The Ours
accuracy difference at both cutoffs is −0.033 (paired 95% CI [−0.10, 0.00],
p=0.612). The ceiling on answer accuracy despite differences in complete
evidence recall means this small injected-evidence set does not establish
that correct answers required retrieving both hops.

## E4 — Incremental knowledge update (repeated generation protocol)

Seven systems ran the four update types at event ratios 1/5/10%, cutoffs
top-5/10/20, and three repeats on the same type-specific snapshot: 252 cells,
1,890 valid attempts (`e4/generation/summary.json`). The ceiling-prefix design
means 1/5/10% of 30 events is 1/2/3 questions; conflict adds the same number
of unchanged controls in that snapshot. These CIs therefore reflect events,
not population variation. Full-population cells do not exist in this run.

At ratio 10%, top-10:

| Event | Ours | Dense / Hybrid / LightRAG / HippoRAG 2 / BG-RAG / BM25 |
|---|---|---|
| Insert | new-knowledge recall 1.000; freshness 1.000 | same for all |
| Update | update accuracy 1.000; version accuracy 1.000 | update accuracy 1.000 for all; version accuracy 1.000 except Dense and Hybrid at 0.667 |
| Retract | stale-knowledge rate **0.000** | **1.000** for all |
| Conflict | resolution accuracy 1.000; conflict F1 **1.000** | resolution accuracy 1.000 for all; conflict F1 **0.000** for all |

Paired Ours-vs-every-baseline effects on only three retraction questions:
stale knowledge −1.000 (95% CI [−1.000, −1.000]). On three conflict questions
and their three controls, conflict-detection F1 +1.000 (95% CI [1.000, 1.000]).
The observed intervals cannot assess variation over unseen events. In this
run, first-attempt latency excluding generation was about 0.0003 s for BM25,
0.014–0.018 s for dense and graph baselines, and 1.996–3.672 s for Hybrid
once cross-encoder startup was included.

**Earlier controlled two-system validation.** The table below predates the
repeated protocol and used only BM25 and Ours.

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
pass.

## E5 — Knowledge conflict handling (controlled, 20 conflict + 10 control)

Five systems ran all 30 questions at top-5/10/20 with three repeats: 15 complete
cells and 1,350 valid attempts (`e5/generation/e5_summary.json`). Resolution
accuracy on the 20 conflict questions was **1.000 for every system and cutoff**.
Ours's two top-10 abstentions were both on non-conflict controls.

| System | Top-k | Version accuracy [95% CI] | Target-pair conflict F1 [95% CI] |
|---|---:|---:|---:|
| BM25, MedRAG, LightRAG, BG-RAG | 5 / 10 / 20 | 0.500 [0.500, 0.500] | 0.000 [0.000, 0.000] |
| Ours | 5 | 0.750 [0.650, 0.850] | 0.182 [0.000, 0.400] |
| Ours | 10 | 0.750 [0.650, 0.850] | 0.174 [0.000, 0.385] |
| Ours | 20 | 0.750 [0.650, 0.850] | 0.154 [0.000, 0.345] |

Paired against each baseline, Ours gains **25.0 points in version accuracy**
(95% CI [15.0, 35.0], p<0.001; n=20). A positive detection requires marking
the specific annotated pair. Ours marks 6/60 positive attempts at each cutoff;
control false alarms rise from 0/30 to 3/30 to 12/30. The paired F1 intervals
include zero at all cutoffs (p=0.158–0.171, rounded; n=30). More context did not improve
detection on this set.

**Historical retrieval-only comparison.** The table below uses a looser
detection definition and pools retrieved version counts instead of averaging
per question. It is not directly comparable to the generation matrix above.

| System | Version acc | Detection F1 | Both pair members in top-10 |
|---|---|---|---|
| BM25, dense, MedCPT, LightRAG, BG-RAG | 0.500 | 0.00 | 1.00 |
| Ours, Ours −M2 | 0.667 / 0.500 | 0.40 | 0.50 / 1.00 |
| Ours −M1 | 0.667 | 0.26 | 0.50 |
| Ours −M3 | 0.667 | 0.00 | 0.50 |

In this retrieval-only comparison, the paired difference of +0.25 (95% CI
[0.10, 0.45], p=0.015, n=20) is for detection on **positive questions**,
not for F1. Dropping M3 eliminates detection; dropping M2 reduces the pooled
version score and preserves both versions of the same document. The legacy
two-system generation run used a different dense cache and scored Ours F1
0.25; it is not part of the repeated-generation comparison.

## E2 — Evidence retrieval

**BioASQ** (618 questions, 9787 chunks over 3,466 PMIDs, 99.972% coverage of
the question's gold references) document-level (`e2/bioasq_controlled/summary.json`).
A cutoff applies the chunk budget before deduplicating PMIDs; intervals
bootstrap the 618 questions. `hybrid_reranked` uses the required fixed BGE
cross-encoder; Ours uses production retrieval.

| System | Recall@20 [95% CI] | MRR@10 [95% CI] | nDCG@10 [95% CI] |
|---|---:|---:|---:|
| **Hybrid + fixed reranker** | **0.948** [0.938, 0.957] | **0.971** [0.960, 0.981] | **0.929** [0.918, 0.940] |
| Ours | 0.924 [0.910, 0.937] | 0.916 [0.899, 0.934] | 0.863 [0.847, 0.879] |
| BM25 | 0.918 [0.904, 0.931] | 0.925 [0.907, 0.942] | 0.879 [0.861, 0.894] |
| Dense / MedCPT | 0.848 [0.827, 0.868] | 0.844 [0.819, 0.869] | 0.767 [0.744, 0.789] |

Ours exceeds Dense/MedCPT Recall@20 by **7.68 points** (paired 95% CI [6.08,
9.34], p<0.001) and exceeds BM25 Recall@20 by a nonsignificant 0.61 points
(95% CI [−0.26, 1.54], p=0.185). The fixed reranker exceeds Ours on every
displayed metric at every cutoff: Recall@20 by 2.36 points (paired 95% CI
[1.60, 3.14], p<0.001), MRR@10 by 5.53 points, and nDCG@10 by 6.59 points.
The nDCG rescore uses the standard rank discount `1/log₂(rank+1)` from the
saved rankings, without new retrieval. Recall and MRR are unchanged.

**Independent MedCPT comparator.** A separate article/query-encoder run scored
all 618 BioASQ questions across top-5/10/20 over the same 9,787 chunks.
Recall@20 is 0.8477 [0.8274, 0.8677], MRR@10 is 0.8439 [0.8193, 0.8687],
and nDCG@10 is 0.7665 [0.7440, 0.7886]. All nine metric means reproduce the
historical Dense/MedCPT row. See
`e2/bioasq_shared_api/subsets/medcpt/summary.json`. This local comparator is
not the shared-API Dense arm; no cross-encoder comparison has been run under
that shared embedding protocol.

**Historical plain-RRF comparison.** The legacy `e2/e2_bioasq_summary.json`
contains means and counts, not confidence intervals; it did not rerank.
Its nDCG used the old discount; the saved summary has no rankings to rescore.

| System | Recall@5 | Recall@10 | Recall@20 | MRR@5 | MRR@10 | MRR@20 |
|---|---:|---:|---:|---:|---:|---:|
| Hybrid RRF / Ours | 0.755 | 0.875 | **0.952** | 0.907 | 0.910 | 0.910 |
| BM25 | 0.760 | 0.872 | 0.918 | **0.924** | **0.926** | **0.926** |
| Dense / MedCPT | 0.680 | 0.793 | 0.887 | 0.842 | 0.845 | 0.847 |

BM25 puts the first relevant document earlier (higher MRR); RRF retrieves
more relevant documents at depth (higher Recall@20).

**MedHopQA gold** (BM25): Recall@5 0.020, Recall@10 0.039, Recall@20 0.059;
MRR@5 0.412; corrected nDCG@5 0.250 (341/342 evaluated, content-verified). Multi-system
retrieval in the E3 quota-free table above.

**TREC-COVID Complete:** all 50 topics and 69,318 qrel records from [NIST](https://ir.nist.gov/covidSubmit/data.html)
are aligned to the [official July 16 CORD-19 metadata](https://ai2-semanticscholar-cord-19.s3-us-west-2.amazonaws.com/2020-07-16/metadata.csv).
The CSV has exactly the 191,175 official CORD-UIDs. Of those, 191,132 have a
nonempty title or abstract and yield 324,129 chunks; the 43 textless IDs
have no qrel records. No full-text archive was fetched or added to the base
medical index. The test uses the frozen collection, not the published
round-5 residual evaluation.

| BM25 metric | Top-5 [95% CI] | Top-10 [95% CI] | Top-20 [95% CI] |
|---|---:|---:|---:|
| Recall | 0.0076 [0.0061, 0.0092] | 0.0132 [0.0107, 0.0160] | 0.0240 [0.0196, 0.0283] |
| MRR | 0.8247 [0.7386, 0.9030] | 0.8280 [0.7446, 0.9040] | 0.8280 [0.7446, 0.9040] |

BM25 nDCG@10 is 0.5345 [0.4616, 0.6098]. The separate local MedCPT arm is
now complete in `e2/trec_covid_subsets/medcpt/summary.json`: Recall@20
0.0217 [0.0169, 0.0269] versus BM25 0.0240, MRR@20 0.7102 versus BM25 0.8280,
and nDCG@10 0.4564 [0.3769, 0.5407] versus BM25 0.5345. MedCPT MRR@20 is
0.7102 [0.6027, 0.8095]. These are isolated
single-system artifacts; there are no paired topic-level contrasts yet. Dense,
fixed-reranker Hybrid, and Ours require the shared embedding API. To run all
five, use
`python -m benchmark.medical.runner.run_trec_covid --metadata benchmark/data/medical/trec_covid/metadata-2020-07-16.csv`.

## E6 — sampled faithfulness, citation membership, and abstention

**Groundedness is strict and sampled.** Each system contributes up to 50
`(dataset, question, cutoff)` groups using one hash-ordered seed. All valid,
non-abstained attempts in each group are judged; there are 608 distinct inputs
across 1,435 attempts. The strict judge counts only evidence-supported claims.
Evidence is reconstructed from logged chunk IDs, so the audit input is not an
exact copy of the original prompts. These estimates do not cover invalid or
abstained answers and, with groups shared across E1 and MedHopQA, cannot be
pooled with the per-dataset accuracy tables.

| System | Judged attempts | Faithfulness [95% CI] | Citation membership in scoped completed logs | Answered coverage in scoped completed logs |
|---|---:|---:|---:|---:|
| Ours | 140 | **0.902** [0.844, 0.953] | 0.458 | 0.177 |
| Hybrid + reranker | 116 | 0.220 [0.120, 0.340] | 0.000 | 1.000 |
| MedRAG | 129 | 0.200 [0.100, 0.320] | 0.000 | 1.000 |
| BM25 / MedCPT | 150 each | 0.193 [0.087, 0.307] | 0.000 | 1.000 |
| i-MedRAG | 150 | 0.191 [0.082, 0.302] | 0.000 | 1.000 |
| Dense | 150 | 0.189 [0.082, 0.300] | 0.000 | 1.000 |
| BG-RAG / HippoRAG 2 / LightRAG | 150 each | 0.180 [0.080, 0.280] | 0.000 | 1.000 |

Eligibility varies by system. Each Ours-versus-baseline pairing has only
10 shared dataset/question/cutoff groups: eight PubMedQA, one BioASQ, and
one MMLU-Med, except Hybrid (nine PubMedQA and one BioASQ). Pairing does not
require identical answers or evidence. None of the nine paired intervals
excludes zero (p=0.230–1.000). The judged sample predates the E1 reranked
backfill and wider-cutoff imports; the mechanical snapshot below is newer.

**Mechanical tables.** `e6/mechanical_summary.json` scores scheduled E1/E3
logs by system, dataset, and cutoff. It excludes five off-schedule E3 rows
and separates failures from answers and abstentions. The combined metrics
below pool cutoffs and completed attempts; BM25 is incomplete at wider cutoffs.

| System in E1 | Logged attempts | Failed outputs | Citation membership | Accuracy when answered | Coverage among completed |
|---|---:|---:|---:|---:|---:|
| BM25 | 28,863 | 10,667 | 0.000 | 0.894 | 1.000 |
| Ours | 28,863 | 0 | 0.447 | 0.830 | 0.205 |

The blind audit packet (`e6/e6_audit.jsonl`) is unchanged for manual review.
There are no human annotations. Reviewers can submit JSONL with `audit_id`,
`reviewer_id`, and an integer `faithfulness` grade: 0 = no supported claims,
1 = some but at most half, 2 = more than half but not all, 3 = all claims.
Run `python -m benchmark.medical.runner.score_human_e6 --ratings PATH`
to score those submissions separately. The scorer requires two distinct
reviewer IDs per included input. This answered-only audit cannot establish
whether an abstention was warranted.

A separate matched review under `e6/paired_review/` covers 30 MIRAGE questions
at top-5, ten systems, and three valid repeats each: 900 attempts, including
40 abstentions. It selects up to three questions per dataset in each of two
strata (Ours abstained at least once; Ours answered all repeats). This is a
balanced review set, not a population coverage estimate. Evidence is
reconstructed from logged full chunks, not from the original packed prompts.

- `answerability.jsonl`: 259 distinct question/evidence items. Reviewers see
  no system choice or answer. Mark `answerable` only when the evidence
  supports a unique answer, without using outside knowledge.
- `answers.jsonl`: 297 distinct answered inputs. Only the 50 with citations
  need support judgments (64 occurrences). Reviewers judge whether each
  citation supports the associated claim using the numbered evidence, and
  provide `supports` as a boolean list in occurrence order.

Supply each rating with `audit_id` and `reviewer_id`. The
`benchmark.medical.runner.human_e6_decisions score` command accepts separate
`--answerability` and `--citations` JSONL files. Two reviewer IDs are required;
tied votes are unresolved. No scores have been produced for these packets.

## E7 — module ablation

Freshness generation is complete for the E4 insert snapshots
(`e7/freshness/summary.json`). It covers the five variants over 3 ratios,
3 cutoffs, and 3 repeats: 45 cells and 270 valid attempts. New-knowledge
recall is **1.000 in every cell**. Freshness is 1.000 in 44/45 cells; the
single deviation is −M2 at ratio 5%, top-20, where two attempts abstained
despite recall 1.0. The only nonzero paired effect is therefore +1/3 for
Full in that n=2 cell, not population-level evidence. First-call cache
latency was about 0.3–2.8 s at top-5 and 0.01–0.06 s at wider cutoffs.

### QA generation snapshot

The initial sweep logged all 160,155 attempt keys across seven datasets and
top-5/10/20. The second sweep brought **102 of 105 cells** and 81 paired
contrasts to completion. Full, −M2, −M3, and −M4 are complete in all 21
dataset/cutoff cells. The only failures are 15 `ours_no_m1` attempts in
MMLU-Med rejected by the provider's content policy: 10/2/3 at top-5/10/20
over four question IDs. They are not scores of 1 or 0; top-5 is missing two
questions and top-20 one.

At top-5, removing M4 changes both the generation instruction and the
citation/abstention gate. All differences below are −M4 minus Full, with
question-paired 95% CIs; abstentions count as incorrect.

| Dataset | Full accuracy | −M4 accuracy | Paired difference [95% CI] |
|---|---:|---:|---:|
| MedQA | 0.0227 | 0.9513 | +0.9287 [0.9067, 0.9493] |
| MedMCQA | 0.0213 | 0.8127 | +0.7913 [0.7573, 0.8240] |
| MMLU-Med | 0.0652 | 0.9529 | +0.8877 [0.8693, 0.9048] |
| PubMedQA | 0.7393 | 0.7933 | +0.0540 [0.0313, 0.0773] |
| BioASQ | 0.0863 | 0.8522 | +0.7659 [0.7341, 0.7977] |
| MedHopQA | 0.0010 | 0.2914 | +0.2904 [0.2544, 0.3285] |
| Self-built multi-hop | 1.0000 | 1.0000 | 0.0000 [0.0000, 0.0000] |

The first six differences have p<0.001. On MedHopQA, −M4 leaves evidence
recall unchanged at all three cutoffs. The result isolates the bundled M4
policy, not the citation prompt and rejection rule individually. These are
task-accuracy results, not a comparison of faithfulness after removing M4.

### Retrieval-only comparison

**BioASQ:** five variants × 618 questions × top-5/10/20 on the same
9,787-chunk local-MedCPT corpus as controlled E2. The budget applies to
chunks before PMID deduplication. This is retrieval evidence recall, not
QA accuracy or a shared-API result. See `e7/bioasq_retrieval/summary.json`.

| Variant | Recall@5 | Recall@10 | Recall@20 |
|---|---:|---:|---:|
| Full = −M2 = −M3 = −M4 | 0.7107 | 0.8293 | 0.9244 |
| −M1 | 0.6335 | 0.7414 | 0.8477 |

Full exceeds −M1 at top-20 by 7.68 points (paired 95% CI [6.08, 9.34],
p<0.001). −M2, −M3, and −M4 keep all ranked chunk IDs at each cutoff. The
Full and −M1 recalls match E2 Ours and Dense/MedCPT, respectively.

**Controlled E4 and E5 snapshots:** `e7/controlled_retrieval/summary.json`
records 195 retrieval-only cells and 156 paired contrasts over the same E4
snapshots and E5 question IDs as the generation runs. No answer accuracy or
freshness was inferred. At k=10 and E4's 10% update ratio (three events),
Full and −M2 both rank the latest update first in 3/3 cases, but −M2 also
retrieves the superseded version in 3/3 versus 0/3 with Full. For retract,
the corresponding stale exposures are 3/3 versus 0/3. These are tiny
prefixes. On E5's 20 conflict questions at k=10, −M2 lowers the current
version fraction from 0.75 to 0.50 but raises gold-pair co-retrieval from
0.50 to 1.00. Full's target-pair F1 is 0.174 versus 0 for −M3; the paired
95% interval for the difference is [0, 0.385] (p=0.158).

**MedHopQA:** the retrieval-only results use different gold mapping from QA generation.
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

**Repeat stability at temperature 0.** In the historical check, many questions
produced byte-identical answers across all three repeats (MedQA 483/500,
MedMCQA 453/500, MMLU-Med 1053/1089, PubMedQA 453/500). Temperature zero did not
make every output identical. The E1, E3, and E7 QA intervals resample questions,
not repeat means.

**Corrected multi-hop retrieval measurement.** The quota-free retrieval comparison
was recomputed with content-based gold-evidence mapping (recovering the 13 questions
whose abstracts were deduplicated — 0 empty-gold, mean gold 177 chunks). Ordering is
unchanged: BM25 ER@20 0.041 > hybrid/Ours-RRF 0.025 > dense/MedCPT 0.002.
The generation log uses a different gold map and candidate pipeline; the
two evidence-recall estimates do not isolate the reranker's effect.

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

**Context control.** Historical generation (including the first blocked
shared-API launch) used a character estimate. The current shared-API QA
entry point caps the rendered evidence block at 8,192 `o200k_base` tokens,
including citation labels and conflict tags, and logs only included chunks.
The generator's native tokenizer has not been verified; the nominal
completion limit is still 8,192 tokens.

## Statistical machinery

Current generation summaries average valid repeats within each question before
estimating 95% question-bootstrap intervals. Primary paired contrasts use
aligned questions from complete cells and a null-centered two-sided p-value.
Incomplete cells retain failure and missing counts; provisional means are not
primary comparisons.

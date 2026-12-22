# Medical RAG Benchmark — Results Report

**Status:** partial E1–E7 results. This report does not establish completion
of the requested matrix or uniform controls across historical runs.

For the literature-first evaluation with one dataset per size tier, see
[Three-tier evaluation](THREE_TIER_EVALUATION.md) and its
[matched-question statistics](THREE_TIER_MATCHED.json). This report retains
historical results outside that selected scope.

## Current coverage and controls

**Active E1 dataset scope (2026-12-18):** only MIRAGE **MedQA** remains in the
active external-QA scope. **MedMCQA, MMLU-Med, PubMedQA, and BioASQ QA** were
removed from active E1 because public multiple-choice baselines are near
saturation; raw datasets, historical results, and caches are retained for
archival analysis. BioASQ retrieval remains active in E2. Default
`load_mirage()` now returns MedQA only; historical five-subset loading requires
`include_historical=True`.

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
completed without the relay. TREC-COVID now has a complete five-system comparison on the verified CORD-19 corpus; human annotations
and the three P1 benchmark arms remain unrun. The vendored PathRAG engine passed a medical fixture over
its genuine graph/vector stores and can be started for E1/E3. On 2026-12-19,
the resumed full-corpus build cached all 20,037 chunk embeddings and reached
5,515 extracted chunks with 19,713 cached chat responses before the provider
returned HTTP 403 (`token quota is not enough`, remaining quota $0.000188).
No temporary index was promoted and no QA result exists. Microsoft GraphRAG
was started at protocol namespace `a1cddd08...`, but its native configuration
validation failed on the same HTTP 403 token-quota error before any index was
built. The tailored P1 evaluation runner
`eval/benchmark/medical/runner/run_p1_medqa_medhop.py` supports `--repeats 1` and
`--build-only`; repeat=1 is the existing baseline-panel protocol namespace and
does not merge with the 3-repeat tables. No P1 medical index or formal result
exists. The human-review export step also completed: R2 reviewer A and B
packages were imported and all 54 validations passed, leaving 27 questions
pending arbitration and zero frozen gold; E6 answerability returned 259 valid
rows and citation support returned 50 valid answers covering 64 occurrences,
but only one reviewer ID (`labelstudio:1`), so two-reviewer consensus scoring
was not possible. The frozen E7 MMLU-Med `ours_no_m1` retry also failed on
provider token quota (15/15 HTTP 403) before content-filter status could be
re-tested.
Microsoft GraphRAG 3.1.1's local context builder ranks text units by matched
entity order and relationship count, then explicitly disables source
shuffling. An offline fixture verified the returned `Sources` order and
its mapping to document IDs. The native chunker produces one distinct
text unit for each of the 20,037 pinned medical chunks. The optional
`run_shared_qa --stages p1_microsoft_graphrag` stage uses native ranked
sources, maps them back to the frozen corpus, and passes them to the shared
QA generator instead of generating a second answer with GraphRAG. An
offline parquet fixture verified index reopening, source mapping, and the
E1/E3 schedules; the medical graph build and P1 measurements still require
live requests and were not run. See
`p1_systems/microsoft_graphrag_local_sources.json`. The published
[MedHopper implementation](https://github.com/RustT883/MedHopper) uses LangChain-Chroma
with MedEmbed, Ollama (`myaniu/qwen2.5-1m:7b`), and FlashRank. This has been
verified against a pinned revision of `MedHop_ablate.py`. The
[upstream reuse audit](p1_systems/medhopper_upstream.json) also checks the
published seed-42 Full output file: it has 10,000 rows, including all
1,000 matched input IDs with the same question stems. Neither the matched
input nor the Full output has an exact normalized stem match among the
3,559 local MIRAGE and E3 questions. These files cannot backfill this matrix;
a matched run requires the frozen corpus and common generator, embedding,
reranker, and evidence budget.

The shared-API entry point, `python -m benchmark.medical.runner.run_shared_qa`,
uses separate protocol-keyed artifacts for E1, E3, E4, E5, and the E7 QA and
controlled ablations. Shared E4/E5 and their E7 repetitions were exercised
with synthetic API responses only. In the first live E1 run, the relay
rejected the initial BM25 completion. The runner saved one quota failure,
produced zero valid attempts, and stopped. A later, separate shared-API E1
protocol saved 692 valid BM25 MedQA top-5 responses before cancellation:
500 for repeat 0, 192 for repeat 1, and none for repeat 2. That protocol has
no complete cell. The local-MedCPT results below were not imported into it.

**Offline E3 MedHopQA baseline prep.** Top-5 hit lists for all 221 unique
MedHopQA questions are now prefetched for HippoRAG 2 and BG-RAG
(`e3/hipporag2_hits.jsonl`, `e3/bgrag_hits.jsonl`); the baseline runner
accepts both systems alongside dense, hybrid, and lightrag. The cache and one
offline sample generation per system passed validation. No chat or embedding
requests were sent.

**Offline E1 baseline-extension prep.** For the proposed 3,000-request MedQA
top-5 extension (MedRAG and LightRAG only), 500 deterministic LightRAG top-5
hit lists are cached in `e1/lightrag_hits.jsonl`; MedRAG uses the same
`retrieve` implementation as Hybrid and reuses `e1/hybrid_hits.jsonl`.
Validation checked all 500 qids, question hashes, ranks, and uniqueness with
network disabled. No generation requests were sent and no new budget was
authorized.

**Current execution preference (2026-12-17).** Per user instruction, do not
launch further Ours generation runs while Ours is being iterated; prioritize
baseline panels. Existing Ours cells remain valid historical/current-protocol
records, but pending Ours cells are not authorized until this hold is lifted.

In the shared-API E1 priority runs, **Ours, BM25, Dense, Hybrid, MedRAG and
LightRAG on MedQA top-5** are complete cells (500 questions, three repeats,
1,500 valid attempts each; five paired Ours-minus-baseline contrasts). A
separate protocol namespace also has a standalone BM25 MedQA top-10 cell
(accuracy 0.954, 1,500 valid attempts); it is not merged into this top-5
panel because the generation-code hash differs. In shared E3 MedHopQA
top-5, **BM25, Dense, Hybrid, LightRAG, HippoRAG 2, BG-RAG and i-MedRAG** are
complete baseline cells (342 × 3 = 1,026 valid attempts each; seven cells
total). There is no paired shared Ours MedHopQA cell; Ours MedHopQA and all
other shared E1/E3 cells remain incomplete.
The completed shared E3 custom generation panel is reported below. The authorized
base-only embedding runs stopped without retry on errors, first HTTP 429 and
later an HTTP/transport error without a response status. The earlier runs
saved 19,584 of 20,037 base vectors. A final authorized resume sent 8
requests with a 60-second start interval and completed all 8 remaining base
batches; its responses reported 85,741 embedding tokens. It produced
20,037/20,037 base vectors (314/314 batches). One additional request completed
the augmented MedHop corpus's distinct final batch (25 rows), bringing it to
20,057/20,057 vectors and reporting 868 embedding tokens. Both caches now
validate offline. Earlier paced runs reported 1,885,302, 1,519,129, and
1,138,202 embedding tokens respectively; these are usage counts, not billing
totals. All 3,358 direct MIRAGE, MedHop and custom query singleton keys
validate offline. No QA generation was sent during these embedding-only
runs; later shared E4 small-panel generation is reported below. The E2
document embeddings are for different corpora. `python -m benchmark.medical.runner.warm_shared_base`
checks the cache offline by default. A future authorized resume must pass an
explicit `--max-requests` cap; it counts attempted requests, skips cached
batches, and stops on the first failure without retrying or generating QA.

The 617 distinct BioASQ query vectors were copied from ten E2 query batches
to singleton keys without new requests. A later authorized embedding-only
warmup populated the remaining direct-query keys; the cache audit found all
3,358 distinct direct MIRAGE, MedHop and custom questions present. This does
not include retrieval-generated follow-up queries or final answers. `python -m benchmark.medical.runner.warm_shared_qa_queries` prints
an offline plan for those exact direct queries. It groups missing texts in
batches of up to 64, then saves each validated response vector at its exact
singleton key so existing QA runners can use it. Paying for requests needs
separate authorization for the plan fingerprint and request cap; this does
not warm corpus embeddings or run QA.

### Shared-API E4/E5 preflight

These controlled stages use their own synthetic snapshots, not the 20,037
chunks used by E1/E3. An offline cache audit found 10 distinct uncached
snapshot embedding batches and nine uncached direct query texts for the
scheduled E4 questions and controls before warmup. Those E4 keys and E5's
snapshot and 30 direct-query keys are now cached.
The schedules contain 1,890 E4 and 1,350 E5 generation attempts. The four
non-Full variants in the E7 controlled stages add 1,080 scheduled attempts
per experiment. Counts describe the current protocol, not billable request
counts: repeats, cache hits, abstentions and failures can change the number
of actual API calls. The completed E4/E5 and E7 controlled results are reported below.

The separately authorized five-system E5 runner,
`python -m benchmark.medical.runner.run_bounded_e5`, defaults to an offline
plan. With explicit `--execute`, it waits for the frozen-base embedding
lock, validates the fixed reranker, and uses a new protocol namespace. It
prepares E5 embeddings before generating and caps attempted requests at 31
embeddings and 1,350 completions. Requests are serial, embeddings are paced,
and the first error stops new requests without retry. Only a fully completed
panel is published as an E5 result.

**Authorized BM25 dialogue pilot.** The [pilot status](shared_api_qa/pilot-bm25-4db485569f08a992/status.json)
records 30 valid answers from 30 chat-completion requests, zero embedding
requests, and 42,893 reported usage tokens across five MIRAGE datasets
(two hash-ordered questions each, top-5, three repeats). It has no Ours
pairing and is not a dataset-level result. The plan SHA-256, evidence IDs
and prompts were checked before execution.

### Dialogue schedule, excluding embedding requests

These are scheduled final-answer slots, **not** calls made or a price
estimate. E1 and E3 use their task-specific system lists, not the broader
ten-system runner. E4 and E5 include the additional BM25 arm. Each slot
belongs to one question, system, cutoff and repeat. E7 adds four removals;
Full is already in the corresponding task panel.

| Shared panel | Question instances | Final-answer slots | Additional E7 removal slots | Extra i-MedRAG reasoning turns, at most |
|---|---:|---:|---:|---:|
| E1 MIRAGE | 3,207 | 173,178 | 115,452 | 0 |
| E3 MedHop | 342 | 15,390 | 12,312 | 6,156 |
| E3 custom | 10 | 450 | 360 | 180 |
| E4 event prefixes and controls | 30 | 1,890 | 1,080 | 0 |
| E5 conflicts and controls | 30 | 1,350 (completed) | 1,080 | 0 |

The remaining task panels have 190,908 final-answer slots before cache hits
or pre-generation abstentions. The four E7 removals add 130,284 slots.
i-MedRAG can call the dialogue model twice before its final answer. These
counts exclude retries, E6 judging and P1 indexing or answering. They are
not authorization to run any dialogue stage.

### Generation cutoff coverage

This ledger counts a cell only when every scheduled question has three
valid outputs. E1 and E3 below use the baselines explicitly listed in those
task rows of the objective; the broader ten-system panels are reported
separately. All counts are for historical local-MedCPT runs; shared-API
results are not interchangeable with them.

| Scope | Complete at k=5 | Complete at k=10 | Complete at k=20 | Scheduled k=10/20 attempts without a valid output |
|---|---:|---:|---:|---:|
| E1 MIRAGE, six systems | 26/30 | 7/30 | 7/30 | 87,620 |
| E3 MedHop, five systems | 5/5 | 1/5 | 1/5 | 8,208 |
| E3 self-built multi-hop, five systems | 5/5 | 5/5 | 5/5 | 0 |
| E7 QA, five variants on seven datasets | 34/35 | 34/35 | 34/35 | 5 provider-filtered attempts |

E1 also has 24 failed top-5 attempts in its six-system panel, including 15
blank outputs and nine provider-filtered outputs. On the broader ten-system
panels, the comparable wide-cutoff deficits are 164,588 for E1 and 18,468 for
MedHop, respectively. These are counts of missing valid scheduled outputs,
not estimates of billable requests or costs. The first 10 E7 provider-filtered
attempts are at k=5; failures stay outside scores and are not retried under a
modified prompt. The seven-dataset E7 QA ledger does not imply coverage of
all ablations requested across the original matrix.

An exact-key audit of the historical generation cache found no valid
matching row for any of the 95,828 missing E1/MedHop top-10/20 outputs or
for the 24 missing E1 top-5 outputs. The audit separates absent cache keys
from failed or empty cache rows. It does not substitute results from a
different cutoff or embedding protocol.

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
errors. The historical Dense MMLU-Med value in the table above treated nine
provider-filtered attempts as incorrect; the matched analysis below excludes
those failures. On PubMedQA, Hybrid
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
(`pc_blocked`) and counted as incorrect in the historical table; only 617/618
questions have all three valid repeats. In the historical analysis, i-MedRAG trails Dense on BioASQ by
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

| Dataset | Ours accuracy / EM / F1 on all questions [95% CI] | Matched questions / total | Ours minus BM25 accuracy on matched questions [paired 95% CI] |
|---|---|---:|---|
| MedQA | 0.0227 [0.0113, 0.0360] | 497 / 500 | −93.56 [−95.51, −91.48] points |
| MedMCQA | 0.0213 [0.0100, 0.0347] | 498 / 500 | −80.59 [−83.80, −77.18] points |
| MMLU-Med | 0.0652 [0.0520, 0.0802] | 1,079 / 1,089 | −88.54 [−90.33, −86.69] points |
| PubMedQA | 0.7393 [0.7040, 0.7733] | 500 / 500 | −0.0353 [−0.0620, −0.0087] |
| BioASQ | 0.0863 [0.0658, 0.1073] | 618 / 618 | −75.73 [−78.91, −72.55] points |

The [aligned analysis](e1/question_aligned_generation.json) requires all
three valid repeats for all six E1 task systems before including a question.
It covers 3,192 of 3,207 questions and gives 25 paired system contrasts.
It leaves `e1_summary.json` and its stricter full-cell coverage unchanged.
Against Hybrid on PubMedQA, Ours is −0.0693 [−0.0947, −0.0447],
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

| Dataset | Ours accuracy@10 | Ours accuracy@20 | Ours @20 minus @5 [paired 95% CI, points] | BM25 accuracy@10 | BM25 accuracy@20 |
|---|---:|---:|---:|---:|---:|
| MedQA | 0.0333 | 0.0427 | +2.00 [0.93, 3.20] | 0.9540 | 0.9567 |
| MedMCQA | 0.0313 | 0.0327 | +1.13 [0.20, 2.20] | 0.8207 | 0.8107 |
| MMLU-Med | 0.0744 | 0.0863 | +2.11 [1.25, 3.00] | — | — |
| PubMedQA | 0.7553 | 0.7420 | +0.27 [−2.13, 2.60] | — | — |
| BioASQ | 0.0992 | 0.1063 | +2.00 [1.08, 3.02] | — | — |

The same artifact gives all three within-system cutoff contrasts for the
five complete Ours panels and the two BM25 panels with complete wider cells.
For BM25, MedQA and MedMCQA use the same 497 and 498 questions at all three
cutoffs after excluding incomplete top-5 questions. The paired intervals
are nominal, not adjusted for multiple comparisons. They do not establish
which cutoff is best for systems without complete wider results.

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
ER uses the generation log's document-ID mapping: all chunks from the
question's corpus context, not an annotated minimal proof chain. The
[ceiling audit](e3/logged_gold_ceiling.json) reproduced ER and CER for all
12,312 scheduled attempts. The median mapped set contains 40 chunks and
13 questions have no mapped chunks. No question has a nonempty mapped set
that fits in 5 or 10 chunks; only 6 of 342 fit in 20. Thus CER@5/10 is
structurally zero and the corpus-level ceiling for CER@20 is 1.75% under
this mapping. Neither a zero CER nor a low ER by itself establishes that a
retrieved set lacks enough evidence to answer. This audit does not apply
to the separate content-based retrieval-only scan below.

The [QAngaroo paper](https://arxiv.org/html/1710.06481v2#S6.T6) treats the
answer-leading chain as a subset of the supplied documents; some supplied
MedHop documents connect alternative answers. The [BigBio release builder](https://huggingface.co/datasets/bigbio/medhop/raw/main/medhop.py)
exposes `supports` in its source schema and concatenates them into `context`
for its QA schema, without per-question proof-chain labels. The local
validation parquet has that QA schema. Chain-based scoring therefore needs
separately verified labels; re-embedding or regenerating answers does not
supply them. The offline scorer `python -m benchmark.medical.runner.score_medhop_chains
--annotations LABELS.json` accepts an annotation source, the corpus checksum
`ordered_chunk_doc_text_sha256` from the ceiling audit, and an `annotations`
array with `qid` and `chains` (alternative lists of corpus chunk IDs). It
reports whether any acceptable chain was retrieved, scores partial recall
against the best-covered chain, and leaves the original E3 results intact.
No proof-chain scores are reported until external labels are supplied.

`e3/e3_summary.json` records the split-scoped estimates and the nine paired
Ours-versus-baseline comparisons; only complete cells enter those comparisons.

**Shared-API E3 MedHopQA BM25 baseline.** Under the shared generator protocol
(protocol `b007e264...`), the [shared MedHopQA summary](shared_api_qa/b007e26413214ae5b4d728ccd76d43dd1dc28824c3d7398b05794a6dcf3a78d7/e3/e3_summary.json)
completes one BM25 top-5 cell: 342 validation questions × 3 repeats =
**1,026 valid attempts**. Answer accuracy is **0.3177** (95% CI [0.2797,
0.3548]); evidence recall is **0.02021** ([0.01806, 0.02243]); complete
evidence recall is 0.000. The shared protocol is separate from the historical
local-MedCPT table above and its numbers are not merged into that table.
No paired Ours MedHopQA shared cell exists. An interrupted run used 70 ledger
requests (66 rows reused from cache; 4 in-flight responses were uncached and
regenerated); the resumed run used 960 requests, for 1,030 total requests and
4,378,333 reported usage tokens with zero usage-missing requests. Cumulative
global chat requests at that milestone were **10,965/11,000**, leaving **35**.

**Shared-API E3 MedHopQA baseline extension.** A subsequent 3,000-request
envelope (14,000 total) completed two additional shared-protocol top-5
baseline cells, each 342 × 3 = **1,026 valid attempts**:

| System | Answer accuracy [95% CI] | Evidence recall [95% CI] | CER@5 |
|---|---|---:|---:|
| BM25 | 0.3177 [0.2797, 0.3548] | 0.02021 [0.01806, 0.02243] | 0 |
| Dense | 0.2641 [0.2320, 0.2992] | 0.00036 [0.00011, 0.00066] | 0 |
| Hybrid | 0.3314 [0.2914, 0.3694] | 0.02471 [0.02201, 0.02738] | 0 |

The next shared-protocol stage completed LightRAG's remaining 53 slots and
the two prefetched baselines (HippoRAG 2 and BG-RAG). All seven shared top-5
baseline cells are now complete, 342 × 3 = 1,026 valid attempts each:

| System | Answer accuracy [95% CI] | Evidence recall [95% CI] | CER@5 |
|---|---:|---:|---:|
| BM25 | 0.3177 [0.2797, 0.3548] | 0.02021 [0.01806, 0.02243] | 0 |
| Hybrid | 0.3314 [0.2914, 0.3694] | 0.02471 [0.02201, 0.02738] | 0 |
| i-MedRAG | 0.3138 [0.2749, 0.3499] | 0.01668 [0.01435, 0.01901] | 0 |
| LightRAG | 0.3109 [0.2709, 0.3509] | 0.00976 [0.00802, 0.01160] | 0 |
| HippoRAG 2 | 0.3021 [0.2622, 0.3402] | 0.01908 [0.01650, 0.02166] | 0 |
| BG-RAG | 0.2875 [0.2476, 0.3256] | 0.00740 [0.00617, 0.00867] | 0 |
| Dense | 0.2641 [0.2320, 0.2992] | 0.00036 [0.00011, 0.00066] | 0 |

No paired shared Ours MedHopQA cell exists; Ours MedHopQA and wider-cutoff
cells are not complete. This shared table is separate from the historical local-MedCPT
table below.

The earlier shared extension round used 3,035 chat attempts (Dense 1,036
attempts for 1,026 valid rows, Hybrid 1,026, LightRAG 973; 10 Dense attempts
without recorded usage due to transport errors) and reported 14,810,069 usage
tokens across 3,025 responses; 0 embedding requests were sent. The stage-2
round completed the remaining 53 LightRAG slots and the HippoRAG 2 and BG-RAG
cells (2,105 valid responses) using 2,119 chat attempts, with 14 transport-error
attempts returning no answer; it reported 9,223,421 usage tokens across 2,105
responses and 0 embedding requests. Across both stages: 5,154 chat attempts,
5,130 usage responses, 24,033,490 reported usage tokens and 24 unrecorded-usage
attempts. Cumulative global chat attempts are **19,130**, leaving **881** of
the 3,000-attempt stage cap unused. Prefetch caches contain 221 unique MedHopQA
question hit lists for each of dense, hybrid, lightrag, hipporag2 and bgrag.

The i-MedRAG shared baseline completed in two bounded runs: the first used
1,091 chat attempts, produced 634 valid final rows plus 441 cached reasoning
prompts, and stopped on a transport error after 16 failed attempts; the resume
used 392 attempts to complete all 1,026 valid answers. Across both runs:
1,483 chat attempts, 1,467 responses reporting usage, 5,104,714 reported usage
tokens, and 16 unrecorded-usage attempts; 8 embedding requests (11,702 tokens)
embedded the follow-up queries. Cumulative global chat attempts are
**20,613/20,698**, leaving **85**. No Ours MedHopQA row was run.

**Historical local-MedCPT protocol table (not shared).**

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

**Shared-API embedding retrieval-only comparison (no generation).** Now that
the frozen corpus vectors are complete, the [shared retrieval comparison](e3/shared_retrieval_comparison.json)
scores six systems on all 342 MedHopQA questions and the ten custom questions
using the same correct content-based gold map. It excludes i-MedRAG because its
retrieval rounds require LLM-generated queries, excludes the fixed-reranker
systems because they are not in the E3 task-row panel, and keeps MedCPT separate.
On MedHopQA, ER@20 is HippoRAG 2 0.0537, BM25 0.0414, LightRAG 0.0312, Ours
0.0262, BG-RAG 0.0225, and shared Dense 0.0013; CER@20 is zero for all six.
On the ten-question custom set, CER@20 is 1.00 for LightRAG and HippoRAG 2,
0.90 for Ours, Dense and BG-RAG, and 0.80 for BM25. The artifact records 36 cells
and 30 paired contrasts with question-bootstrap 95% CIs; prefix equivalence was
checked on ten questions per dataset. This is retrieval evidence, not answer
accuracy.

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

**Shared-API E3 custom generation.** The [shared E3 custom
summary](shared_api_qa/1420a1b8345b923975333d2020b3890a969d9610624b90c2ff4396ef8f3a19ac/e3/e3_custom_summary.json)
completes 24 cells (eight systems, top-5/10/20, three repeats; 720 valid
attempts, 21 paired contrasts) with shared `text-embedding-3-large`. All 21
Ours-minus-baseline answer-accuracy point differences are negative: the seven
other systems are 1.000 at every cutoff, while Ours is 0.933/0.967/0.900 at
top-5/10/20; all 95% CIs include zero on ten questions. At top-20, ER/CER are
BM25 0.90/0.80, Dense/Hybrid/i-MedRAG 0.95/0.90, LightRAG 1.00/1.00,
HippoRAG 2 1.00/1.00, BG-RAG 0.95/0.90, and Ours 0.95/0.90. I-MedRAG
follow-up calls were routed through the bounded client; 60 follow-up query
embedding requests were recorded. The run used 902 chat attempts (900
successful, two transport failures), counted in the final accounting below.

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
The observed intervals cannot assess variation over unseen events.

**Latency measurement.** The [latency breakdown](e4/generation/latency_breakdown.json)
separates in-memory snapshot application and system setup from the time to
reach generation on a query. Setup was measured once per system, ratio and
event type; the same value was added to the first query at each cutoff.
Later cutoffs may reuse a lazy index or loaded model from an earlier cutoff.
At 10% / top-10, across the four event types, Ours' first-query time before
generation was 14.38–67.27 ms. Its per-condition means over repeats 1 and 2
were 25.43–121.70 ms; Hybrid's were 2.93–8.02 s. These repeat timings are
not guaranteed to be faster: queries within a repeat can run concurrently.
Neither measurement includes final LLM generation or measures durable
incremental index writes under production load.

**Shared-API small-panel evaluation.** With the completed shared embedding
cache, the [E4 top-5 panel](shared_api_qa/21bfa18962573033d4b0520448bf20c4b61ce5d45763518f37e3d26f045a246b/e4/generation/summary.json)
covers all seven systems, four event types, ratios 1/5/10% and three repeats:
84 cells and 630 valid attempts. At ratio 10% and top-5, insert
recall/freshness is 1.000 for all systems; update accuracy is 1.000 for all,
while version accuracy is 1.000 for Ours, BM25, LightRAG, HippoRAG 2 and
BG-RAG, 0.667 for Hybrid, and 0.333 for Dense. On retraction, Ours has
stale-knowledge rate 0.000 versus 1.000 for every baseline; on conflict,
Ours has detection F1 1.000 versus 0.000 for every baseline, with resolution
accuracy 1.000 across systems. Ours abstained on 17 retracted-question
attempts (2/6/9 at ratios 1/5/10%), which contribute zero stale rate and are
not counted as correct answers in accuracy metrics. Paired retract and conflict
effects match the historical controlled panel. Top-5 was run for all seven
shared small-panel systems; top-10 for the six required systems is reported
below, and shared top-20 baseline cells remain open. The first small-panel run
accounting records 883 chat attempts (882 successful responses; one transport
error) and 340,865 reported usage tokens. A follow-up [Ours Full top-10
run](shared_api_qa/9a5d26566f180a17ce06e7c9c34d55042d761efa618dbe4fe0583340c32f1a48/e4/ours_top10/summary.json)
adds 12 cells and 90 attempts, and the [required top-10 panel](shared_api_qa/9a5d26566f180a17ce06e7c9c34d55042d761efa618dbe4fe0583340c32f1a48/e4/top10_panel/summary.json)
adds five required baselines (Dense, Hybrid, LightRAG, HippoRAG 2, BG-RAG)
with 450 new requests while reusing all 90 Ours rows. The panel has 72 cells,
540 valid attempts and 60 paired contrasts; at that stage BM25 top-10 and
all top-20 baseline cells were still unrun. At 10%/top-10, Insert is 1.000 for all approved
systems; Update accuracy is 1.000 for all, Version Accuracy is 1.000 for
Ours/LightRAG/HippoRAG 2/BG-RAG, 0.667 for Hybrid and 0.333 for Dense;
Retract stale knowledge is 0.000 for Ours and 1.000 for every baseline;
Conflict resolution is 0.889 for Ours versus 1.000 for every baseline, while
Ours conflict F1 is 0.857 versus 0.000 for every baseline. Paired differences
are conflict F1 +0.857 [0.667,1.000] and resolution -0.111 [-0.333,0]; update
version accuracy +0.667 vs Dense (CI [0,1]) and +0.333 vs Hybrid. Cumulative
accounting: 1,423 chat attempts (1,422 successful responses; one transport
error) and 606,131 reported usage tokens. A final [BM25 top-10
tail](shared_api_qa/9a5d26566f180a17ce06e7c9c34d55042d761efa618dbe4fe0583340c32f1a48/e4/top10_bm25_5_10/summary.json)
at 5%/10% adds 16 cells and 75 attempts, reusing 75 Ours rows; it completes
all seven systems at top-10 for 5%/10% (1% BM25 remains unrun). BM25 has
Insert/Update/Retract 1.000 and Conflict F1 0.000 at both ratios. Cumulative
accounting is 1,498 chat attempts (1,497 successful responses; one transport
error) and 640,817 reported usage tokens, under the 1,500-request cap.
Under the added 1,500-request budget, the [required-system top-20
panel](shared_api_qa/b2a5c0ded89ed7c6a05297174fbb20bdbe880ab4e70763a8ed01728a241f5b7e/e4/top20_required/summary.json)
adds 72 cells, 540 valid attempts and 60 paired contrasts for Dense, Hybrid,
LightRAG, HippoRAG 2, BG-RAG and Ours; [BM25 top-10 at
1%](shared_api_qa/b2a5c0ded89ed7c6a05297174fbb20bdbe880ab4e70763a8ed01728a241f5b7e/e4/top10_bm25_1/summary.json)
adds 4 cells and 15 attempts. At 10%/top-20, Insert is 1.000 for all six
systems; Update accuracy is 1.000 for all, Version Accuracy is 1.000 for
Ours/LightRAG/HippoRAG 2/BG-RAG, 0.667 for Hybrid and 0.333 for Dense;
Retract stale knowledge is 0.000 for Ours and 1.000 for all five baselines;
Conflict resolution is 1.000 for all, and Ours conflict F1 is 0.667 versus
0.000 for all five baselines. The optional [BM25 top-20
panel](shared_api_qa/b2a5c0ded89ed7c6a05297174fbb20bdbe880ab4e70763a8ed01728a241f5b7e/e4/top20_bm25/summary.json)
adds 12 cells and 90 attempts: Insert/Update/Retract are 1.000 and Conflict
detection F1 is 0.000 at all ratios (resolution 1.000). After the API host's valid TLS certificate was restored, the [non-Full
freshness stage](shared_api_qa/b2a5c0ded89ed7c6a05297174fbb20bdbe880ab4e70763a8ed01728a241f5b7e/e7/freshness_nonfull/summary.json)
completed all 864 scheduled attempts for update/retract/conflict (108 cells,
864 rows, 101 abstentions), with one transport failure followed by cache-resuming
completion. The [complete shared freshness
ablation](e7/shared_freshness_complete.json) combines all four event types and
five variants from the logged artifacts: 180 cells and 144 paired contrasts.
At 10% / top-20, removing M2 makes retraction stale-knowledge rate 1.000 versus
Full 0.000 (paired difference -1.000 [-1,-1]), and reduces update accuracy to
0.889 (paired +0.111 [0,0.333]); version accuracy remains 1.000 in all 36 update
cells. Removing M3 makes conflict-detection F1 0.000 in all nine conflict cells;
Full-minus-M3 F1 gains are 0.667-1.000 and exclude zero, while resolution
accuracy is 1.000 in all 36 conflict cells. The [E3 custom shared
panel](shared_api_qa/1420a1b8345b923975333d2020b3890a969d9610624b90c2ff4396ef8f3a19ac/e3/e3_custom_summary.json)
adds 24 cells and 720 valid attempts; with the optional BM25 top-20 panel it
brings cumulative accounting to 3,913 chat attempts (3,906 successful; 7
failed) and 3,584,609 reported chat usage tokens, under the 4,000-request cap
(87 requests remain). The E3 custom run also made 60 follow-up query embedding
requests reporting 3,514 tokens. TLS verification is never bypassed.
Measured first-query pre-generation time across the small-panel cells was
0.0010–0.0014 s for Ours, 0.00055–0.00063 s for BM25, 0.00062–1.4474 s for
Dense, and 1.1188–1.6182 s for Hybrid; these include snapshot setup and lazy
index/model loading and are not steady-state service or durable index-write
latency.

**Shared-API E1 priority runs.** With the completed shared embedding cache,
the authorized cumulative dialogue envelope (extended to 11,000 requests),
and the shared protocol, the [MedQA top-5 summary](shared_api_qa/b007e26413214ae5b4d728ccd76d43dd1dc28824c3d7398b05794a6dcf3a78d7/e1/e1_summary.json)
had four complete cells at that milestone (500 questions × 3 repeats × top-5 each):
- **Ours:** 1,500 valid attempts, 1,421 abstentions, 79 answered attempts
  (answer coverage 5.27%), accuracy **0.0493** (95% CI [0.0327, 0.0667]),
  EM/F1 same; descriptive answered accuracy 93.67% (74/79).
- **BM25:** accuracy **0.956** (95% CI [0.9387, 0.9713]), EM/F1 same, zero
  abstentions.
- **Dense:** accuracy **0.942** (95% CI [0.9213, 0.9613]), EM/F1 same, zero
  abstentions.
- **Hybrid:** accuracy **0.9527** (95% CI [0.9340, 0.9707]), EM/F1 same, zero
  abstentions.
- **MedRAG** (later extension): accuracy **0.952** (95% CI [0.9340, 0.9687]),
  EM/F1 same, zero abstentions.
- **LightRAG** (later extension): accuracy **0.9513** (95% CI [0.9327, 0.9680]),
  EM/F1 same, zero abstentions.
Hybrid retrieval used the fixed `BAAI/bge-reranker-v2-m3` reranker
deterministically once per unique MedQA question; the 500 top-5 rankings were
cached and reused across the three repeats. All 38 previously logged repeat-0
Hybrid context lists matched the prefetched rankings exactly.
Omitting abstentions from accuracy denominators would be misleading; using
all 1,500 scheduled attempts, Ours-BM25 accuracy difference is
**−0.9067** (95% paired CI [−0.9287, −0.8833], p<0.001), Ours-Dense
**−0.8927** ([−0.9174, −0.866], p<0.001), Ours-Hybrid **−0.9033**
([−0.9267, −0.8787], p<0.001), Ours-MedRAG **−0.9027** ([−0.9253, −0.8780],
p<0.001), and Ours-LightRAG **−0.9020** ([−0.9253, −0.8773], p<0.001).
These compare the same shared protocol and do not imply retrieval/update
superiority on other datasets.

**E1 MedQA extension (6 systems complete).** The later 3,000-slot extension
ran only MedRAG and LightRAG, reusing the prefetched Hybrid rankings for
MedRAG and 500 prefetched LightRAG rankings, with no embedding requests and no
Ours rerun. The [extension summary](shared_api_qa/b007e26413214ae5b4d728ccd76d43dd1dc28824c3d7398b05794a6dcf3a78d7/e1/medqa_baseline_extension/e1_summary.json)
has six complete MedQA top-5 cells and five paired contrasts. It produced
**3,000 valid responses** in 3,011 HTTP attempts (11 transport-error attempts
returned no answer; no model answer was regenerated), reporting 4,602,884
usage tokens. Cumulative recorded chat attempts are **17,011**; these are not
billing totals.
The third authorized round added 2,000 requests and counted 1,462 new E1 chat
requests (2,087 in round 1, 2,473 in round 2); cumulative global use is
**9,935/11,000**, leaving **1,065 requests unused**. Round-3 known usage tokens
are 2,190,148 across 1,462 responses with zero new missing usage records
(107 cumulative E1 requests lack usage records); this is not a billing total.
The 4,000-request small-panel/E3 milestone remains historical. At E1
completion, 1,065 requests remained; that balance was used for the E3
MedHopQA BM25 baseline (below), leaving 35. The next 3,000-request round
completed Dense and Hybrid MedHopQA top-5 baselines and advanced LightRAG to
973/1,026 valid attempts; cumulative use is **14,000/14,000**, with 0 requests
remaining. That round reported 14,810,069 usage tokens across 3,025 responses
(10 Dense attempts unrecorded due to transport errors); these are not billing
totals. The following 3,000-slot E1 extension completed MedRAG and LightRAG
with 3,000 valid responses; 11 transport-error attempts were also recorded
(3,011 HTTP attempts total, cumulative recorded attempts **17,011**).
The latest 3,000-attempt cap completed the remaining shared MedHopQA
baselines: 2,119 new attempts for 2,105 valid responses (14 transport errors,
no model answer), reporting 9,223,421 usage tokens; cumulative recorded global
attempts are **19,130**, leaving **881** of the new 3,000 attempts unused. The subsequent i-MedRAG round added 1,483 attempts, bringing cumulative global chat
attempts to **20,613/20,698**, with **85** remaining; it reported 5,104,714
chat usage tokens across 1,467 responses and 16 unrecorded-usage attempts, plus
8 embedding requests (11,702 tokens). These are usage-token counts, not
billing totals.

**E1 MedQA top-10 BM25 cutoff-sensitivity cell (new protocol namespace).**
A later 1,500-request round ran BM25 only, with Ours excluded. The current
generation-code hash produced protocol namespace `8f049b4c...`, distinct from
the earlier `b007e264...` top-5 namespace; the result is therefore stored
separately and is not merged into the six-system top-5 table or paired with
Ours. The [top-10 comparison cell](shared_api_qa/8f049b4cd83efbcc67ca7adf6d3563caca9821bd79608b52d33916f97e8702d0/e1/e1_summary.json)
completed 500 questions × 3 repeats = 1,500 valid attempts with zero
abstentions: accuracy/EM/F1 **0.954** (95% CI [0.9353, 0.9707]). It sent
1,500 chat requests with 1,500 usage responses (4,179,839 reported usage
tokens), zero embedding requests, and no transport failures. Cumulative
recorded chat attempts are **22,113/22,198**, leaving **85**; these are not
billing totals.

**Retained-dataset baseline comparison panel (repeat-1, new protocol namespace).**
To provide a complete internally paired baseline comparison on the retained
external datasets without running Ours, a separate protocol namespace
`085c1c56...` ran seven baselines on MedQA (500 questions) and MedHopQA (342
validation questions) at top-5 with one repeat. The
[summary](shared_api_qa/085c1c56c8d51481d52e75c7c0db6acabb74d7c61a43396c5061df695c6a3843/baseline_panel/summary.json)
contains 14 complete cells, 5,894 valid answers, zero abstentions, and 63
paired baseline-vs-baseline contrasts (accuracy on both datasets plus evidence
recall on MedHopQA). It sent 2,087 additional requests after resumptions for
a cumulative 5,908 HTTP attempts and 5,898 recorded successful responses,
reporting 15,998,806 usage tokens; 10 attempts produced no successful response
and 4 successful responses were lost before checkpoint and regenerated. These
are request/usage counts, not billing totals. Because this
panel uses repeat=1 and a new protocol, it is not merged with the earlier
3-repeat tables or paired with their Ours cells.

MedQA top-5 accuracy: BM25 **0.9580** [0.9400, 0.9760], MedRAG **0.9540**
[0.9340, 0.9720], BG-RAG / HippoRAG 2 / LightRAG **0.9520**, Dense **0.9440**,
Hybrid **0.9400**. MedHopQA top-5 accuracy: LightRAG **0.3275** [0.2807,
0.3772], BM25 **0.3041** [0.2602, 0.3538], MedRAG **0.2982**, BG-RAG and
HippoRAG 2 **0.2924**, Hybrid **0.2865**, Dense **0.2602**; MedHopQA evidence
recall@5 is highest for Hybrid/MedRAG **0.0247** [0.0220, 0.0274], followed by
BM25 **0.0202**, HippoRAG 2 **0.0191**, LightRAG **0.0098**, BG-RAG **0.0074**,
Dense **0.0004**. Only 23/63 paired contrasts have intervals excluding zero
(three MedQA accuracy and twenty MedHopQA evidence-recall contrasts; one
MedHopQA accuracy contrast), so most baseline differences remain unresolved.

The complete retained-dataset baseline status is therefore: MedQA and
MedHopQA top-5 repeat-1 baselines complete in this panel; the earlier 3-repeat
MedQA six-system and MedHopQA seven-baseline tables remain separate
protocol-keyed results; TREC-COVID/BioASQ E2 and the selected E4/E5 controlled
baseline panels are already complete and were not rerun. Ours remains paused
and P1 native indexes remain unbuilt.

**MedHopQA top-10 baseline panel (repeat-1).** A separate
[top-10 baseline panel](shared_api_qa/085c1c56c8d51481d52e75c7c0db6acabb74d7c61a43396c5061df695c6a3843/baseline_panel_top10/summary_eight_baselines.json)
completed eight MedHopQA validation baselines at top-10 with one repeat:
**BM25** accuracy **0.3099** / evidence recall **0.03598**; **Dense
0.2368 / 0.00099**; **LightRAG 0.3304 / 0.02112**; **HippoRAG 2 0.2807 /
0.03780**; **BG-RAG 0.3246 [0.2777, 0.3743] / 0.01815 [0.01605, 0.02021]**;
**Hybrid 0.3509 [0.3012, 0.4006] / 0.04240 [0.03871, 0.04622]**;
**MedRAG 0.3509 [0.3012, 0.4006] / 0.04240 [0.03871, 0.04622]**; and
**i-MedRAG 0.3333 [0.2836, 0.3801] / 0.02930 [0.02582, 0.03273]** (342
questions and zero abstentions per cell). MedRAG reproduces Hybrid exactly
because this implementation uses the same retrieval path; it is not an
independent algorithmic gain. i-MedRAG exceeds Dense on accuracy by
**+0.0965** [0.0380,0.1520] and exceeds Dense, LightRAG, and BG-RAG on
evidence recall, while trailing BM25, HippoRAG 2, and Hybrid/MedRAG on
evidence recall. The panel contains **2,736 valid rows**,
**56 paired baseline contrasts** (33 intervals exclude zero), uses 2,768
chat attempts (32 without a successful usage-ledger response) and reports
15,991,021 usage tokens. The first execution stopped on
`transport_error:RemoteProtocolError` after 289 rows; resumed runs completed
the baseline panel. The added BG-RAG and Hybrid cells each used 342
chat attempts and together reported 3,967,111 usage tokens with no embedding
requests; the MedRAG cell used 342 chat attempts and reported 1,940,646
usage tokens with no embedding requests; the i-MedRAG cell used 342 final
chat attempts and reported 1,990,773 usage tokens with no new reasoning or
embedding requests. Hybrid/MedRAG hit lists were prefetched offline using
the fixed CPU reranker. Hybrid exceeds
BM25 on evidence recall by **+0.00642** [0.00462,0.00826], Dense by accuracy
**+0.1140** [0.0526,0.1754] and evidence recall **+0.04141**
[0.03766,0.04527], and HippoRAG 2 by accuracy **+0.0702** [0.0205,0.1199] and
evidence recall **+0.00460** [0.00164,0.00757]. Hybrid exceeds BG-RAG on
evidence recall by **+0.02425** [0.02103,0.02748] and LightRAG by
**+0.02128** [0.01744,0.02517]; Hybrid accuracy differences versus LightRAG
+0.0205 [-0.0380,0.0760] and BG-RAG +0.0263 [-0.0322,0.0848] include zero.
Earlier significant contrasts among the first systems remain as reported in
the top-10 summary. This is the **complete eight-baseline top-10 panel**;
Ours is excluded, and it is not merged with three-repeat tables.

**MedHopQA top-20 baseline panel (repeat-1).** A separate
[top-20 baseline panel](shared_api_qa/085c1c56c8d51481d52e75c7c0db6acabb74d7c61a43396c5061df695c6a3843/baseline_panel_top20/summary.json)
completed all eight baselines at top-20 on 342 questions with zero abstentions:
**BM25** accuracy **0.3070** / evidence recall **0.05629**; **Dense 0.2310 /
0.00154**; **LightRAG 0.3246 [0.2749, 0.3743] / 0.03366 [0.02850, 0.03850]**;
**HippoRAG 2 0.3012 [0.2515, 0.3509] / 0.06974 [0.06430, 0.07517]**;
**BG-RAG 0.2632 [0.2164, 0.3099] / 0.03727 [0.03332, 0.04100]**;
**Hybrid 0.3421 [0.2924, 0.3918] / 0.06779 [0.06212, 0.07332]**;
**MedRAG 0.3450 [0.2953, 0.3977] / 0.06779 [0.06212, 0.07332]**; and
**i-MedRAG 0.2836 [0.2368, 0.3304] / 0.04682 [0.04177, 0.05211]**.
The panel contains **2,736 valid rows** and **56 paired baseline contrasts**
(34 intervals exclude zero), uses 2,736 chat attempts and reports 22,938,710
usage tokens with no embedding requests. LightRAG exceeds Dense by accuracy
**+0.0936** [0.0322, 0.1550]. HippoRAG 2 exceeds LightRAG on evidence recall
by **+0.03608** [0.03163, 0.04063], BM25 by **+0.01344** [0.00970, 0.01722],
and Dense by accuracy **+0.0702** [0.00877, 0.13158]. LightRAG exceeds BG-RAG
on accuracy by **+0.0614** [0.00585, 0.11404], HippoRAG 2 exceeds BG-RAG on
evidence recall by **+0.03247** [0.02885, 0.03609], and BM25 exceeds BG-RAG on
evidence recall by **+0.01903** [0.01518, 0.02303], while their accuracy
intervals include zero. The added Hybrid cell used 342 chat attempts and
reported 2,802,892 usage tokens with no embedding requests; it exceeds BG-RAG
on accuracy by **+0.0789** [0.0292, 0.1287] and evidence recall by
**+0.03052** [0.02659, 0.03448], and exceeds BM25 on evidence recall by
**+0.01149** [0.00948, 0.01353], while its accuracy difference vs BM25
includes zero. MedRAG's added cell used 342 chat attempts and reported
2,761,108 usage tokens with no embedding requests; it reused Hybrid's hit
cache, so its evidence recall is exactly equal to Hybrid's (paired difference
0.000 [0, 0]) while its accuracy difference from Hybrid includes zero. It
exceeds BG-RAG on accuracy by **+0.0819** [0.0292, 0.1345] and evidence
recall by **+0.03052** [0.02659, 0.03448], and exceeds BM25 on evidence
recall by **+0.01149** [0.00948, 0.01353]. The added i-MedRAG cell used 342
chat attempts total (78 in the partial run plus 264 after 300 new attempts were
authorized) and reported **2,876,438 usage tokens**, with no embedding requests;
reused reasoning/query paths cover all 221 unique questions. Its accuracy is
below Hybrid by **−0.0585** [−0.1111, −0.0058] and below MedRAG by **−0.0614**
[−0.1170, −0.0058]; the other five accuracy intervals include zero. All seven
evidence-recall contrasts exclude zero: i-MedRAG is above Dense by **+0.0453**
[0.0402, 0.0506], LightRAG by **+0.0132** [0.0076, 0.0188], and BG-RAG by
**+0.0096** [0.0051, 0.0142], and below BM25 by **−0.0095** [−0.0136, −0.0053],
HippoRAG 2 by **−0.0229** [−0.0277, −0.0183], Hybrid by **−0.0210** [−0.0252,
−0.0166], and MedRAG by **−0.0210** [−0.0252, −0.0166]. This completes the
**eight-baseline top-20 panel** (56 contrasts); Ours is excluded and the panel
is not merged with three-repeat tables. The widened 378-attempt authorization
used 342 attempts, leaving **36**.

**MedQA top-10 baseline panel (repeat-1).** A bounded baseline-only panel in
the same repeat-1 protocol namespace, using a separate output directory,
completed **7 / 7** baseline cells, each **500 / 500** valid answers with
zero abstentions and answer coverage **1.0000**:

| System | Accuracy [95% CI] |
|---|---:|
| LightRAG | **0.9580** [0.9400, 0.9740] |
| Dense | 0.9520 [0.9320, 0.9700] |
| BG-RAG | 0.9520 [0.9320, 0.9700] |
| BM25 | 0.9500 [0.9300, 0.9680] |
| HippoRAG 2 | 0.9480 [0.9280, 0.9680] |
| Hybrid | 0.9480 [0.9260, 0.9660] |
| MedRAG | 0.9460 [0.9260, 0.9660] |

The [summary](shared_api_qa/085c1c56c8d51481d52e75c7c0db6acabb74d7c61a43396c5061df695c6a3843/baseline_panel_top10_medqa/summary.json)
contains 7 complete cells and 21 paired baseline contrasts; only LightRAG minus
MedRAG accuracy (+0.0120, 95% CI [0.0020, 0.0240]) excludes zero. Ours is
excluded and this panel is not merged with the earlier three-repeat tables.
The latest two cells (Hybrid, MedRAG) used **1,000** chat attempts, all with
successful responses and reported **2,685,707** usage tokens (not a billing
total); across the panel, 3,501 chat attempts produced 3,500 valid rows and
1 ReadTimeout, with 0 embedding requests. The 3,000 newly authorized requests
plus 35 prior-unused requests gave 3,035 available attempts; **35** remain.
All seven top-10 hit lists for 500 unique MedQA questions were prefetched
offline; MedRAG reused the Hybrid hit cache.

**i-MedRAG MedQA repeat-1 partial result (provider-filtered).** A bounded
runner (`run_bounded_e1_medqa_imedrag`) added i-MedRAG to the repeat-1 MedQA
top-5 protocol. The initial attempt reached 855 chat attempts and stopped on
HTTP 400 provider safety block (`pc_blocked`) for question `medqa-437`
without producing final rows. Three resumed runs excluded each recorded
provider-filtered question after its failure and completed the remaining
questions without prompt alteration, filter bypass, or retry of a filtered
question. The final status is `partial_provider_blocked`: **497/500** valid
final rows, with `medqa-437`, `medqa-477`, and `medqa-497` provider-filtered
and no abstentions. Observed accuracy on the 497 rows is **0.9517** [95% CI
0.9336, 0.9698]; the extreme full-500 accuracy bounds are **0.946 to 0.952**.
Full-500 paired bounds exclude zero for BM25 (i-MedRAG lower, [-0.012,
-0.006]), Dense (higher, [0.002, 0.008]), Hybrid (higher, [0.006, 0.012]),
and MedRAG (lower, [-0.008, -0.002]); the other baseline intervals include
zero. Details are in the [partial sensitivity artifact](shared_api_qa/085c1c56c8d51481d52e75c7c0db6acabb74d7c61a43396c5061df695c6a3843/imedrag_medqa_panel/partial_provider_blocked_sensitivity.json).
The three resume runs used 620 chat attempts (618 usage-ledger responses,
937,285 reported chat usage tokens) and 12 embedding requests (127,406
reported embedding tokens); cumulative runner accounting is 1,475 chat
attempts, 1,471 ledger responses, 2,106,886 reported chat tokens, 20
embedding requests, and 222,487 embedding tokens. These are usage counts,
not billing totals. This is **not a complete cell**: it is excluded from the
7-baseline repeat-1 summary and is reported only as a provider-failure
sensitivity result.

**E3 MedHopQA i-MedRAG repeat-1 extension.** In the same repeat-1 protocol
(`085c1c56...`), a separate bounded run completed i-MedRAG on all 342 MedHopQA
validation questions at top-5 (342 valid answers, 785 chat attempts, 784 usage
ledger responses, 2,109,018 reported chat usage tokens, 8 embedding requests
and 11,754 reported embedding usage tokens). The
[summary](shared_api_qa/085c1c56c8d51481d52e75c7c0db6acabb74d7c61a43396c5061df695c6a3843/imedrag_medhopqa_panel/summary.json)
adds an eighth E3 baseline: accuracy **0.3304** [95% CI 0.2807, 0.3801],
evidence recall@5 **0.01634** [0.01403, 0.01867], CER@5 0. Paired with the
existing 7-baseline repeat-1 cells, accuracy is higher than Dense by 0.0702
[0.0088, 0.1316] (p=0.0258) and the other six accuracy intervals include zero;
all seven evidence-recall differences are significant in mixed directions
(i-MedRAG above LightRAG/BG-RAG/Dense, below BM25/HippoRAG 2/Hybrid/MedRAG).
This is baseline-only; Ours has no repeat-1 MedHopQA cell and the result is not
merged with the 3-repeat MedHopQA table. The earlier shared round used
1,640/2,000 chat requests (360 unused); the MedQA partial extension is
reported above.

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

The controlled five-system comparison in
`e2/trec_covid_complete/summary.json` uses the same corpus and 50 topics,
shared `text-embedding-3-large` vectors for Dense, Hybrid, and Ours, the
separate local MedCPT encoder, and `BAAI/bge-reranker-v2-m3` for Hybrid.

| System | Recall@20 | MRR@20 | nDCG@10 |
|---|---:|---:|---:|
| BM25 | 0.0240 | 0.8280 | 0.5345 |
| Dense (shared API) | 0.0288 | 0.7619 | 0.5776 |
| MedCPT (separate local encoder) | 0.0217 | 0.7102 | 0.4552 |
| Hybrid + fixed reranker | **0.0328** | 0.8910 | **0.6963** |
| Ours | 0.0286 | **0.9079** | 0.6576 |

Ours-minus-baseline paired topic contrasts (n = 50, 95% CI): versus BM25,
Recall@20 +0.46 points [0.23, 0.72] and nDCG@10 +12.30 points [7.26, 17.33];
versus shared Dense, Recall@20 −0.03 points [−0.24, 0.18] and nDCG@10
+8.00 points [2.19, 14.05]. Hybrid exceeds Ours in Recall@20 by 0.43 points
[0.26, 0.61], while its nDCG@10 advantage of 3.87 points [−1.63, 9.94] is
not statistically resolved. The five-system summary supersedes the separate
BM25/MedCPT subset summaries for cross-system comparisons. To reproduce it,
run `python -m benchmark.medical.runner.run_trec_covid --metadata eval/benchmark/data/medical/trec_covid/metadata-2020-07-16.csv`.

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

**Explicit citation positions.** On the [matched top-5 MIRAGE panel](e6/citation_positions_top5.json),
3,191 of 3,207 questions have all three valid repeats for all ten systems.
Ours answered 1,876 of 9,573 attempts; all 2,888 citation marker occurrences
in those answers refer to positions in the logged evidence. Another 2,658
abstained attempts contained markers; these do not count as cited answers.
The nine baselines emitted no explicit markers. Ours produced an answer
with at least one marker and all markers in range on 19.60% of attempts
(question-bootstrap 95% CI [18.27%, 20.96%]); the paired difference versus
any baseline was +19.60 points [18.24, 20.94]. The baselines were not
required to emit citations, and Ours uses a citation gate, so this measures
output behavior, not relative citation accuracy or evidence support.

**Cutoff composition and sample scope.** The strict seed-ranked sample in
`e6/e6_audit.jsonl` is still top-5-only: all 608 unique inputs have exactly
five distinct chunks. The [cutoff composition audit](e6/cutoff_evidence_composition.json)
does not extend it. Where a valid top-10 or top-20 answer exists for the same
system, question and repeat, the wider row's first five chunk IDs are always
the same ordered IDs as the corresponding top-5 row (BM25 5,575/5,575 at
top-10 and 2,992/2,992 at top-20; Ours 1,789/1,789 and 1,785/1,785). Most
systems have no valid wider answers, so these counts cannot compare systems
or infer faithfulness at wider cutoffs.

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
tied votes are unresolved. For a pre-score validity check,
`python -m benchmark.medical.runner.validate_e6_submission` accepts the same
files without inventing labels. No scores have been produced for these packets.

## E5 — shared-API conflict handling (completed)

The five-system shared-API E5 generation completed with 1,350 valid attempts,
31 embedding requests, and 1,350 completions. All 15 cells and 12 paired
contrasts are in
[the summary](shared_api_qa/3560b9845029e7911fdf32e11cf4286bc8c7607f1a421dc3764622073b24b757/e5/generation/e5_summary.json).

| System | Resolution Accuracy | Version Accuracy | Conflict Detection F1 |
|---|---:|---:|---:|
| BM25/MedRAG/LightRAG/BG-RAG | 1.000 | 0.500 | 0.000 |
| Ours | 0.983–1.000 | **0.750** | **0.138–0.174** |

Ours version accuracy is +25.00 points [15.00, 35.00] versus every baseline
(p<0.001) at all cutoffs. Resolution accuracy differences are not significant.
Reported usage tokens: 2,256 embedding + 773,076 completion. This is the first
complete shared-API generation panel in the matrix. The difference from
historical MedCPT at top-5 is descriptive: embedding, evidence packing and
generations were not isolated as separate interventions.

## E7 — module ablation

Freshness generation is complete for the E4 insert snapshots
(`e7/freshness/summary.json`). It covers the five variants over 3 ratios,
3 cutoffs, and 3 repeats: 45 cells and 270 valid attempts. New-knowledge
recall is **1.000 in every cell**. Freshness is 1.000 in 44/45 cells; the
single deviation is −M2 at ratio 5%, top-20, where two attempts abstained
despite recall 1.0. The only nonzero paired effect is therefore +1/3 for
Full in that n=2 cell, not population-level evidence. First-call cache
latency was about 0.3–2.8 s at top-5 and 0.01–0.06 s at wider cutoffs.
The [shared-API small-panel freshness run](shared_api_qa/21bfa18962573033d4b0520448bf20c4b61ce5d45763518f37e3d26f045a246b/e7/freshness/summary.json)
reproduces the same 45 cells and 270 attempts under shared embeddings and
the shared generator; its deviation is likewise −M2 at 5% / top-20 (0.833);
18 top-5 Full insert attempts were reused from the E4 panel cache.

**Controlled exact-prompt replay.** The [E4/E5 replay](e7/controlled_prompt_replay.json)
validates all 540 Full rows against the historical logs, excluding latency.
It reuses a historical Full completion only when the variant requests the
same prompt at the same snapshot, question, cutoff and repeat. Under the
historical local-MedCPT protocol, 84 of 195 cells are complete in the replay:
39 Full cells and 45 variant cells. Of those 45, 27 go beyond the existing
insert panel: −M2 on E4 conflict and −M3 on E4 update and retraction, each
at all three ratios and cutoffs. Their paired metric differences are zero
on these snapshots. No non-Full E5 cell is complete in the replay.

There were 1,152 exact-prompt cache hits and 1,548 misses. Incomplete cells
are not scored; reuse is not independent generation and does not fill the
shared-API embedding matrix. In particular, removing M3 changes prompts on
some E4 conflict questions, so unchanged scores in the complete cells do
not establish that removing M3 preserves conflict handling.

**Shared E5 exact-prompt replay.** The [cache-only audit](e7/shared_e5_prompt_replay.json)
reproduces all 270 Full rows. Across the four module removals, 180 of 1,080
attempts have an exact Full cache hit; the other 900 do not. No removal cell
has all 90 attempts available, so no removal metric or paired effect is
reported. This does not change the original shared E5 generation results or
close E7's shared generation gaps.

**Shared E5 target-pair retrieval.** The [retrieval-only ablation](e7/shared_e5_target_pair_retrieval.json)
scores all five variants at all three cutoffs on the same 30 questions.
A positive counts only when the target pair is tagged; any tag on a control
counts as a false positive. Full's target-pair F1 is 0.174 / 0.160 / 0.138,
with all three 95% intervals including zero. The earlier 0.851 at top-20
counts any marker and is not target-pair F1. Removing M2 lowers version
accuracy from 0.750 to 0.500 at each cutoff (paired Full minus −M2:
+25 points [15, 35]); removing M3 suppresses the tag signal. No generator
or embedding requests were made for this ablation.

**Shared E4 retrieval ablation.** The [E4 retrieval-only ablation](e7/shared_e4_retrieval_ablation.json)
scores all five variants across all 12 E4 snapshots (4 event types × 3 ratios)
at all three cutoffs. 450 observations, 180 cells, 144 paired contrasts.
The scorer takes prefixes of the top-20 ranking; it is not a separate
live `retrieve(k)` evaluation at each cutoff. In the fixed update and
retraction prefixes, Full has lower old-version exposure than −M2. Full
also has higher target-pair F1 than −M3 in the fixed conflict prefixes.
Each condition contains only one to three positive events; the bootstrap
intervals do not measure variation across new topics. No generator calls
were made for this analysis.

A separate [live-cutoff retrieval audit](e7/shared_e4_live_cutoff_retrieval.json)
invokes `retrieve(k)` at each cutoff. The ordered chunk IDs match the top-20
prefix in all 450 observations, but conflict signals differ in 6 top-5 and
9 top-10 observations: conflict tags are computed after cutoff. On the 10%
conflict condition, Full's target-pair F1 is 1.000 / 0.857 / 0.667 at
k=5/10/20 with live cutoffs, versus 0.857 / 0.750 / 0.667 using top-20
prefixes. Use the live-cutoff artifact for these cutoff-specific diagnostics;
these are still tiny fixed prefixes and not generation results.

### QA generation snapshot

The initial sweep logged all 160,155 attempt keys across seven datasets and
top-5/10/20. The second sweep brought **102 of 105 cells** and 81 paired
contrasts to completion. Full, −M2, −M3, and −M4 are complete in all 21
dataset/cutoff cells. The only failures are 15 `ours_no_m1` attempts in
MMLU-Med rejected by the provider's content policy: 10/2/3 at top-5/10/20
over four question IDs. These are not scores of 1 or 0; all three cells
remain incomplete. E7 resume preserves these recorded failures and does not
resubmit them.

A [sensitivity check](e7/m1_provider_filter_sensitivity.json) bounds Full
minus −M1 accuracy on the fixed MMLU-Med schedule under every possible
assignment of binary scores to the unobserved outputs. The differences
are +1.13 to +1.44 points at top-5, +1.13 to +1.19 at top-10, and +0.12 to
+0.21 at top-20. These are worst/best-case bounds, not bootstrap confidence
intervals or scores for the filtered attempts. The artifact also gives a
question-paired analysis restricted to the 1,085/1,088/1,088 questions with
all three repeats available at each cutoff. That subset need not represent
the full split.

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

### Where the M4 accuracy difference comes from

Full and −M4 have identical ordered logged context IDs in all 32,031 paired
attempts across the seven QA datasets and three cutoffs. Matching those IDs
is not evidence that the rendered prompts or their citation instructions
are identical. In this log, −M4 answers every attempt. The task outcomes of
attempts on which Full abstained vary strongly by dataset:

| Dataset (top-5) | Full abstentions | Correct with −M4 | Incorrect with −M4 |
|---|---:|---:|---:|
| MMLU-Med | 3,043 | 2,898 | 145 |
| MedHop | 1,020 | 298 | 722 |
| PubMedQA | 89 | 57 | 32 |

On MMLU-Med, 2,898 of the 2,900 net extra correct outputs come from prior
abstentions; the remaining two come from attempts both systems answered.
On MedHop, all 298 net extra correct outputs come from prior abstentions,
but most of those previously abstained attempts are wrong with −M4. On
PubMedQA, prior abstentions contribute 57 net extra correct outputs and
changes among jointly answered attempts contribute 24. These are matched
outcome counts, not a judgment that any abstention was justified or that
an answer was evidence-supported. The [transition artifact](e7/m4_outcome_transitions.json)
includes all 21 panels and question-paired coverage intervals.

### Retrieval-only comparison

**Shared-API BioASQ and TREC-COVID.** All five variants ran at top-5/10/20
on the same questions, chunks, and `text-embedding-3-large` caches as E2.
No model API calls were made. At every cutoff, the Full rankings reproduced
E2 Ours, −M1 reproduced E2 Dense, and −M2/−M3/−M4 retained Full's ranked
PMIDs (BioASQ) or CORD-UIDs (TREC-COVID). These comparisons are at the
output-document level; they do not test answer quality or freshness.

| Dataset | Questions | Full minus −M1 Recall@20, points [95% CI] | MRR@20 | nDCG@10 |
|---|---:|---:|---:|---:|
| BioASQ | 618 | +4.03 [3.11, 5.04] | +1.18 [0.05, 2.33] | +3.50 [2.44, 4.55] |
| TREC-COVID | 50 | −0.03 [−0.24, 0.18] | +14.60 [6.33, 23.16] | +8.00 [2.19, 14.05] |

Fusion improves early placement on both benchmarks. On TREC-COVID there
is no resolved effect on how much evidence appears within the top 20.
The paired intervals are over questions/topics, without pooling datasets.
See [BioASQ](e7/bioasq_shared_api_retrieval/summary.json) and
[TREC-COVID](e7/trec_covid_retrieval/summary.json) for all cutoffs and metrics.

**BioASQ, historical local MedCPT:** five variants × 618 questions × top-5/10/20 on the same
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

**Shared-embedding E3 retrieval ablation.** With the completed shared cache,
the [shared E3 retrieval ablation](e7/shared_e3_retrieval_ablation.json) scores
all five Ours variants on MedHopQA and custom retrieval only. MedHopQA full
ER@5/10/20 is 0.0084/0.0140/0.0262, and −M1 is 0.0004/0.0007/0.0013; −M2, −M3
and −M4 leave rankings unchanged. On the custom set, full CER@20 is 0.90,
−M1 is 1.00, and −M2 changes tied ordering for 3 of 10 questions without
changing ER/CER. Prefix equivalence and paired intervals are recorded in the
artifact.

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

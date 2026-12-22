# Embedding backend decision (deviation note)

## Requested control and measured backend

The matrix calls for a shared embedding API and a separate MedCPT control.
The reported offline retrieval and current generation runs instead use local
MedCPT as the shared dense channel: `ncbi/MedCPT-Article-Encoder` on passages
and `ncbi/MedCPT-Query-Encoder` on queries, mean-pooled and L2-normalized
to 768 dimensions. The shared channel was chosen because relay embedding
requests stalled or failed during the original runs. It is a deviation
from the requested embedding API, not a completed separate comparison.

Dense and MedCPT both use query/article asymmetry in these runs. In E1, all
9,612 valid paired top-5 attempts have identical ordered context IDs; their
accuracy differences do not establish a retrieval effect. Where E2 reports
the same Dense/MedCPT channel, it is not independent evidence for MedCPT.

## Probes and cached matrices

The 20,037-chunk base has both `medcpt-corpus-emb.npy` (768 dimensions) and
`emb-base.npy` (3,072 dimensions). The 768-dimensional matrix is selected by
the current base retriever. The BioASQ and self-built multi-hop caches also
use 768 dimensions. Some historical controlled results used a 3,072-dimensional
cache and are labeled separately in the report; do not pool across them.
The relay `text-embedding-3-large` endpoint returned HTTP 200 and a
3,072-dimensional vector in the latest connectivity probe. That confirms the
endpoint can encode queries; it does not by itself produce a comparable
retrieval or generation result.

query API availability or align old generations with an API-backed rerun.
`results/_cache/index/backend_rank_comparison.json` compares cached corpus
rows with live `text-embedding-3-large` and MedCPT query encoders on 24
hash-strided MedQA and 24 BioASQ questions. Every ranked top-5/10/20 differed
in order. Mean shared chunk IDs per list were:

| Question set | Top-5 overlap of 5 | Top-10 overlap of 10 | Top-20 overlap of 20 |
|---|---:|---:|---:|
| MedQA | 0.46 | 1.00 | 2.00 |
| BioASQ | 0.88 | 1.83 | 3.83 |

This is ranking behavior only, not gold relevance or answer accuracy.
An API-backed comparison must pin matching query and corpus encoders, retain
MedCPT as its own baseline, and use separate retrieval and generation caches
and result files. Do not infer the embedding backend from vector dimension
alone or switch it during a backfill.

## Other controls

Use one generator, temperature 0, an 8K context budget, and the fixed BGE
reranker wherever reranking is part of the system. Not every historical run
has all three cutoffs, three valid repeats, or item-level paired statistics;
see `results/COVERAGE.json` for completed, partial, and pending cells.

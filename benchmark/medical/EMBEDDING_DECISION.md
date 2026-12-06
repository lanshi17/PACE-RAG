# Embedding backend decision (deviation note)

## Constraint
The shared embedding API (`text-embedding-3-large` via the relay) is
rate-limited to the point that embedding the full corpus (20,037 chunks, 627
batches) takes multiple hours and stalls under load. This is an external
infrastructure constraint, not a design choice.

## Decision
The corpus dense embedding uses the **MedCPT article encoder run locally**
(`ncbi/MedCPT-Article-Encoder`, 768-dim, mean-pooled + L2-normalized) as the
shared embedding for the Dense / Hybrid / MedRAG / agentic / Ours systems.
This satisfies the unified-controls fairness requirement — **every** system
uses the *same* embedding — because retrieval differences then come from the
retrieval algorithm, not the embedding.

## Consequence for the MedCPT baseline
Because the shared embedding is itself MedCPT, the `medcpt` baseline is not
distinguished by embedding quality. It is instead evaluated as the MedCPT
paper's retrieval configuration (query/article asymmetric encoding, pure dense
ranking) versus the generic dense baseline's symmetric use. In practice the two
are close; this is documented honestly rather than hidden.

## Ideal (future) configuration
With an unthrottled embedding API, the shared embedding should be
`text-embedding-3-large` and MedCPT should be the distinct professional control,
exactly as the matrix specifies. The framework supports this by switching the
encoder backend in `retrievers/base.py`; the cached index is keyed per backend.

## What is NOT compromised
- Generator is the single shared LLM (temp 0) for all systems.
- Reranker fixed, context budget 8K, top-K 5/10/20, ≥3 repeats, paired bootstrap.
- BM25 baseline is embedding-independent and fully validated.

## Addendum (post hoc verification)

The relay `text-embedding-3-large` corpus embedding (emb-base.npy, 20037×3072)
DID complete before quota exhaustion — verified valid (unit norms throughout).
However, **query** embedding through the relay API is blocked alongside generation
(401). Because retrieval requires encoding queries at runtime, the canonical relay
configuration cannot operate while the account is exhausted, even though its corpus
vectors exist. The MedCPT local backend is therefore not merely preferable but the
only functional path under this blocker; it is dimensionally consistent end-to-end
(768-dim corpus + query). If quota is restored, switching `embeddings()`/
`embed_query()` back to the relay backend restores the canonical matrix
configuration exactly; both backends' corpus vectors are cached.

# PACE RRF context candidate — executable specification

Status: autonomous implementation in progress; the user authorized continued
gold- and experiment-driven iteration. No separate approval of this document
was obtained, so the result will be reported as lower-confidence evidence.

## Scope

Build an offline, reproducible PACE context candidate from the frozen 50-question
set. For each question, retrieve BM25 top-32 and cached-vector top-32, fuse those
two ranked lists with the required RRF policy (`k=60`), fragment the resulting
anchors with the existing 900-token fragmenter, and apply the existing joint
selector under the 8,192-token evidence budget. The ReMe comparison context and
the answer-generation prompts remain unchanged. The candidate can be used by a
new paired preflight; this change does not execute a formal model request or
promote a production deployment.

## Executable acceptance criteria

1. Given BM25 ranking `[1, 2]` and vector ranking `[2, 3]`, the fusion helper
   returns a deterministic RRF order with the shared anchor first; it requires
   both ranking arguments and uses `k=60` by default.
2. For all 50 frozen questions, the builder reads the pinned embedding cache,
   vector index, and expanded evidence store. It fails if a query vector is
   missing or if the vector index, evidence store, dataset, or base comparison
   does not match the recorded source inputs.
3. Candidate selection uses only question text, BM25/vector rankings, source
   text, and the frozen role rules. Gold source IDs and must-have statements are
   read only after all 50 selections have been frozen, for post-hoc diagnostics.
4. The output records input hashes, per-question channel rankings, RRF
   parameters, selected fragments, token counts, and the post-hoc gold metrics.
   Every selected context stays within 8,192 tokens.
5. The output preserves every ReMe context and the shared 50-question set; only
   PACE-selected context changes. The output is refused if its destination
   already exists.
6. No network requests, new dependencies, or changes to the active v28 run are
   allowed. The production retrieval contract remains mandatory BM25 + vector
   RRF; graph may only add after that base fusion.

## Setup and verification plan

- Files: `benchmark/pace_research/rrf_context_candidate.py`,
  `tests/test_rrf_context_candidate.py`, and a new versioned output under
  `benchmark/results/pace_research/context_candidates/`.
- Dependencies: none; use repository Python modules and the existing embedding
  cache.
- Workspace: use the authorized project workspace and isolated versioned output
  paths. Preserve existing dirty changes and do not overwrite frozen runs.
- Verify targeted tests for RRF ordering and selector budget, run the candidate
  builder on the real 50-question inputs, validate gold isolation and hashes,
  run the paired framework's offline preflight only, and run `git diff --check`.
- Do not execute the preflighted candidate until v28 completes and the frozen
  600-second relay interval is satisfied.

## Known limits

Lexical facet overlap and source recall are retrieval proxies; they do not prove
semantic entailment, answer correctness, clinical safety, or superiority to
ReMe. The cached vectors come from the pinned 2026-09 LightRAG index; the bridge
must report any expanded-store anchors that have no vector projection.

## Revision 1 — retrieval-depth sweep

Offline gold-aware diagnostics compared `k ∈ {4, 6, 8, 10, 12, 16, 32, 48}`
anchors per channel while keeping the RRF constant fixed at 60 and the same
fragmenter and joint selector. The top-8 variant had the best selected-context
lexical coverage: 0.8866 question-macro mean and 177/180 claims at or above 0.4,
while every question retained at least one gold source and mean selected gold
source recall was 0.96. Top-32 retained higher mean source recall (0.99) but had
lower context coverage (0.862 macro). No retrieval metric established
per-question superiority over the best single channel.

The formal candidate adds a configurable retrieval depth in
`benchmark/pace_research/rrf_context_candidate.py`; the reproducible sweep and
frozen results live in `benchmark/pace_research/rrf_depth_sweep.py` and
`benchmark/results/pace_research/context_candidates/20261125-rrf-retrieval-depth-sweep-v2.json`.
A separate v32 top-8 run has passed preflight. The v31 top-32 files stay frozen.
The fusion method and RRF constant do not change; generation remains gold-blind;
execution remains held until v28 completes and the shared 600-second spacing is
satisfied. The v32 result can overtake v31 only if the formal paired Judge results
support it.

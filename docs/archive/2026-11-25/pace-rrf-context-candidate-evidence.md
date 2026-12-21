# PACE RRF context candidate — evidence report

The candidate was built under the executable scope in
[`pace-rrf-context-candidate-spec.md`](pace-rrf-context-candidate-spec.md).
The spec was not separately approved; work proceeded under the user's
authorization to continue iteration, so this is autonomous evidence rather than
independent approval.

## Acceptance evidence

| Requirement | Evidence |
|---|---|
| Fuse the required BM25 and vector rankings with deterministic RRF (`k=60`). | `tests/test_rrf_context_candidate.py::test_fuse_anchor_rankings_uses_both_channels_and_is_deterministic`; existing RRF contract tests. |
| Refuse unavailable channels and invalid limits. | Parameterized missing-channel and limit tests in `tests/test_rrf_context_candidate.py`. |
| Build all 50 contexts from the pinned vector cache, vector projection, expanded evidence store, and frozen role rules. | Real execution at top-32 and top-8; both outputs record input SHA-256 values and per-question channel rankings. |
| Keep selection gold-blind and inspect gold only after freezing contexts. | Builder control flow; output `selection_gold_isolation`; paired preflight reports `all_generation_prompts_exclude_gold=true`. |
| Preserve ReMe contexts and stay within the 8,192-token budget. | Builder asserts unchanged ReMe records; output reports all 50 contexts in budget, maximum 7,879 tokens; paired preflight passed. |
| Make no external requests and preserve active v28. | Both candidate outputs and v31/v32 preflights report `external_requests=0`; v28 continued independently under its frozen 600-second interval. |

## Final checks

- Targeted regression suite after adding configurable retrieval depth and the sweep runner: **84 passed** across the RRF candidate/sweep tests, RRF contract tests, paired runner tests, and ReMe adapter tests.
- `ruff check` and `ruff format --check`: passed for the changed Python files.
- `pyright`: **0 errors, 0 warnings** for the new builder and tests.
- `compileall` and `git diff --check`: passed.
- Three manual mutation probes were each killed: removing vector fusion failed the ordering test; allowing `k=0` failed the zero-limit test; failing to reject a missing vector ranking failed the missing-channel test. Each mutation was restored before the final tests.
- The real top-32, top-8, and eight-depth sweep builders were run after their final source edits; top-32 and top-8 JSON outputs matched their frozen artifacts, and the sweep recorded 50 questions and zero external requests. All eight sweep code hashes were rechecked against their source files.
- v31 paired preflight: **passed**, 50 questions, 206 maximum requests, GPT-4.1-mini generation, GPT-5 Judge, `$50` cap, `$7.856265` reserved-cost upper bound, 600-second interval, 8,192-token and gold-blind checks passed, zero external requests.
- v32 paired preflight (`top-8`): **passed**, 50 questions, 206 maximum requests, same generation/Judge models and prompts, `$50` cap, `$7.826481` reserved-cost upper bound, 600-second interval, 8,192-token and gold-blind checks passed, zero external requests.
- Final non-baseline suite: **1,395 passed, 5 failed, 13 errors** in 228.18 seconds. The five failures are in existing Eval-05 frozen hashes/runtime behavior. The 13 errors share setup in `tests/test_pace_diag_02b.py`; its offline builder returned `status=failed, writes=0, problems=[]`. None is in the candidate builder or RRF contract tests. A full collection including archived baseline tests also stops on missing optional packages `igraph`, `cachetools`, and `ollama`.
- Source state: base `HEAD` was `bb48119de3271292d36e10e7ed0cbc33b1c8ae2e`; the workspace already contained unrelated modifications. Final candidate builder SHA-256: `df6640dd959d046676c3b15c5defc522d84481a7cdb30722832ad6c896d34da0`; sweep runner: `31874a726d5a85941d5480e986a9b33b547f7cb582b832b2f96ad5b8045131ba`; sweep tests: `6b708ad46910d3b19e0e675162576b12f75040e729be0db3eeb291824a7800ff`; RRF tests: `505d04026de683845cf9bbc46c7be74d5b921414d5a4fef130b618f360cd3977`; sweep artifact: `b2a916877bf0eb42c52dd69a18bf9673949318ecbc5342725e633ac9c69e87f7`; top-32 context artifact: `c9c5119a0918668c721333e7c58dc07809b18e52fa771d57fb050413a2618820`; top-8 context artifact: `b5f49725f7df73842a97462b38afd3105c628bf44a0616d279c6d050c82f6bbe`.

## Retrieval result and limits

On 50 questions, BM25+vector RRF (`k=60`, top-32 per channel) produced source
recall `0.99`, source precision `0.1254`, and gold-facet lexical recall `0.9407`.
Against the per-question best single retriever, paired 95% bootstrap intervals
were `[0.0, 0.0]` for source recall, `[-0.0238, -0.0048]` for source precision,
and `[-0.0084, 0.0024]` for facet-term recall. Thus the current evidence does
not support a claim that RRF beats every single retriever on every retrieval
metric.

The selected RRF context improved question-macro must-have lexical overlap over
the BM25-only top-16 control by `0.1109` (95% CI `[0.079, 0.1429]`; 42 wins, 1
tie, 7 losses). Pooled claim overlap was `0.8542` versus `0.7362`, and 175/180
claims reached 0.4 lexical overlap. These are retrieval proxies, not semantic
support, answer correctness, clinical safety, or a PACE-over-ReMe result.

### Retrieval-depth follow-up

The reproducible gold-aware sweep is implemented in
`benchmark/pace_research/rrf_depth_sweep.py`; its frozen result is
`benchmark/results/pace_research/context_candidates/20261125-rrf-retrieval-depth-sweep-v2.json`.
The artifact records input hashes and hashes for the eight retrieval, selector,
and metric code inputs used by the sweep.

With the RRF method and `k=60` constant unchanged, an offline depth sweep found
that top-8 per channel gave the strongest selected-context lexical proxy among
the evaluated depths. After the frozen selector, top-8 retained at least one
gold source for all 50 questions, had mean gold-source recall `0.96`, mean
question-macro claim overlap `0.8866`, and 177/180 must-have claims at or above
0.4. Top-32 had higher mean gold-source recall (`0.99`) and lower macro claim
overlap (`0.862`). Top-8 raw top-k source precision was `0.31` versus `0.2739`
for BM25 and `0.29` for vector; paired bootstrap against the per-question best
single still crossed zero. This is a candidate tradeoff, not a proven universal
RRF win.

The configurable offline builder produced a separate top-8 context artifact.
The new v32 formal preflight passed for all 50 questions with zero external
requests, contexts within 8,192 tokens, generation prompts excluding gold, a
`$50` cap, a `$7.826481` reserved-cost upper bound, and the same frozen
600-second interval and Judge/generation models as v31. v31 remains frozen at
top-32; v32 has not been executed while v28 remains active.

## Known limits

The full non-baseline test suite still has pre-existing failures in frozen
diagnostic inputs and missing reading-record fixtures. The old archived baseline
tests also require optional packages absent from the environment. Mutation
testing used three manual probes because no mutation-testing tool is installed;
coverage measurement and independent verification were not run. No production
promotion or superiority claim is made.

# ReMe+ continuation and scheduler update

- cont37, cont38 and cont39 each terminated on the relay's `APIConnectionError` / `SSLEOFError` during a GPT-5 Judge request. The errors occurred before an HTTP response, so actual gateway billing is unknown; each append-only ledger retains its reservation.
- cont39 tried the previously unattempted `PU-L4-003/ReMe` first, confirming the new continuation schedule, then stopped on the TLS error. No successful new score was obtained.
- `paired_framework_run.py` now prioritizes parent rows with `not_attempted`, then `request_error`, then `judge_contract_error`, while keeping the original counterbalanced PACE/ReMe order for ties. It reuses scored rows and never resends them.
- Tests: `tests/test_paired_framework_run.py` and `tests/test_pace_endpoint_binding.py` pass; the new scheduling test verifies unfinished work is prioritized.

The latest complete 44-pair result remains below the promotion gate: four-axis PACE minus ReMe mean −0.0061, bootstrap CI [−0.0350, 0.0254], exact sign-test p=0.348889, with faithfulness and relevance regressing. No claim that PACE exceeds ReMe is justified.

Accounting snapshot: cont38 reported combined exposure `$9.4299577`; cont39 adds a `$0.1138775` reserved upper bound for the unknown-status request. Adding the documented `$0.0398848` recovery-ledger correction gives approximately `$9.5837200` for this descendant chain. These are OpenAI-list-price-derived risk figures, not the relay invoice and not a complete project-wide accounting ledger.

## Offline generation-contract iteration

The paired diagnosis showed that PACE's visible “分面覆盖清单/证据映射” added output length without reliably improving Judge coverage. A new registered candidate, `pace-v11-compact-facet-contract`, keeps the atomic source-fidelity rules but explicitly makes the checklist internal, requires one direct answer followed by one item per independent requirement, and preserves qualifiers such as time, units, thresholds, exceptions and triggers. The runtime `ReMePlusPipelineResult.generation_messages()` now uses this candidate by default; callers can pass an explicit prompt for reproducible ablations. This is an implementation change, not quality evidence: it still needs a fair paired model/Judge run after the relay is healthy.

A request-free full-50 preflight is frozen at `benchmark/results/pace_research/paired_framework/20261118-pacev11-compact-facet-full50-preflight/`. It binds PACE-v11 against ReMe-v2, the same gpt-4.1-mini generation and gpt-5 quote Judge, the same dataset/context renderer, and a 60-second request interval. The preflight passed with 206 planned requests and a worst-case official-price reservation of `$13.732898`; `external_requests=0` and all generation prompts exclude gold fields. This is ready for execution only after the relay's TLS transport is healthy; it is not a quality result.

## v11 execution and transport verification

A full-50 same-context PACE-v11/ReMe-v2 evaluation was started from the frozen no-request preflight. Initial generation received a TLS EOF after 11 successful answers; continuation runs preserve successful outputs and do not resend them. The repeated EOF was traced to inherited `ALL_PROXY`/`HTTPS_PROXY`/`HTTP_PROXY` variables in the remote HTTP client. A TLS-verified direct `httpx` GET (`trust_env=False`) to the configured relay returned HTTP 200. `benchmark/pace_research/llm_client.py` now defaults to direct TLS, leaves certificate validation enabled, and supports proxy use only through explicit `RAG_USE_ENV_PROXY=true`. Endpoint, metering and paired-run tests pass.

The resumed full-50 run is now at `20261118-pacev11-compact-facet-full50-cont7`: all 100 generation rows are complete. Judge scoring is in progress (as of this update: 8 rows, 6 scored, 2 verbatim-quote contract errors); all four L4 safety assessments have not yet been re-run in this new protocol. Requests remain serial at 120-second spacing. The latest run's own ledger reports `$0.40318145` actual official-price cost plus `$0.114025` reserved for an open request. Its parent-chain exposure is `$0.408016`, so current v11-chain exposure is approximately `$0.92522245`. Together with the earlier ReMe+ chain estimate of `$9.58372`, known cross-branch project exposure is approximately `$10.50894` before any new usage. Figures are list-price-derived risk accounting, not gateway invoice data.

Validation record: the focused suite covering paired runner/transport, budget metering, prompt versions, ReMe+ pipeline and promotion gate completed successfully. Re-running the whole non-baseline suite still yields 8 failures and 13 setup errors. The failures include legacy tests asserting fixed citation-routing counts, frozen EVAL-05 hashes/counts inconsistent with the current modified worktree (31 hash differences, including historical runtime files), and a local hard-stop assertion; `test_pace_diag_02b.py` fixtures fail during setup with `status=failed, writes=0, problems=[]`. These legacy-suite failures are separate from the passing focused suite and remain unresolved.

## Interim v11 output-shape check (gold-blind)

Before judging, a local comparison confirmed byte-identical 50 question IDs, question text and both-arm evidence contexts between v11 and cont37. Across 50 completed answers per arm, PACE-v11 median answer length is 744.5 characters (mean 784.5), versus 919.0 (mean 1040.2) for the previous PACE facet-contract prompt; v11 is shorter on 44/50 paired questions, with median per-question change −193.5 characters. ReMe lengths are similar across these runs (median 659.0 before, 726.0 v11-run ReMe). This suggests the compact instruction reduced answer expansion under the same question/context, but does not establish answer-quality improvement. Six of 50 PACE-v11 answers still visibly emit a question checklist or evidence map, so the instruction is only partially followed. The independent Judge remains necessary to determine whether omitted detail or retained qualifiers affected quality.

At the latest scoring checkpoint, 14/100 answer Judge rows have been attempted: 10 scored and four failed the frozen verbatim-source-quote contract because GPT-5 returned a `context_quote` that was not an exact substring. These are contract failures, not transport failures. The exact-substring rule remains unchanged; any invalid Judge row is excluded from promotion and may only be retried as a separately budgeted continuation request under the same frozen protocol.

## Latest v11 checkpoint and regression test

The request transport change now has a regression test proving remote clients ignore inherited `HTTP_PROXY`/`HTTPS_PROXY`/`ALL_PROXY` by default and honor proxies only with `RAG_USE_ENV_PROXY=true`; TLS verification remains enabled. `tests/test_pace_endpoint_binding.py`, `tests/test_paired_framework_run.py` and `tests/test_pace_budget_metering.py` pass after this addition.

At the current v11 Judge checkpoint, 20/100 rows are recorded: 15 scored and five exact-context-quote contract failures. Six questions have complete scored pairs; their preliminary PACE-minus-ReMe four-axis mean is +0.0013, with axis means faithfulness +0.0567, relevance −0.0133, completeness −0.0667 and correctness +0.0283. This is a tiny interim subset with five contract failures and must not be interpreted as evidence of superiority. Current v11 chain exposure is parent `$0.408016` plus cont7 actual `$0.74719395` = `$1.15520995`; adding the earlier ReMe+ chain estimate `$9.58372` yields approximately `$10.73893` cross-branch exposure. Gateway billing remains unknown.

The next checkpoint reached 26/100 Judge rows (18 scored, eight quote-contract failures) and seven complete pairs. Their provisional axis means are faithfulness +0.0486, relevance −0.0114, completeness −0.0614, correctness +0.0243, composite 0.0000. The composite remains exactly flat on this small, early subset; the completeness deficit is a signal to inspect missed requested details, not a result that generalizes to the 50-question evaluation.

A within-question Judge consistency check found a material measurement concern in this early subset: for PU-L1-001, PACE and ReMe receive the identical must-have verdict vector (`supported, wording_difference, not_expressed, not_expressed`) and near-identical reasons, yet completeness scores are 0.5 versus 1.0. For PU-L1-004, verdict counts are also identical (one supported, one not expressed, one wording difference), while completeness is 0.55 versus 0.85. These discrepancies make the tiny interim aggregate especially noisy; they are preserved as Judge evidence and are not corrected by hand. Before claiming superiority, the final evaluation needs a reliability audit and, if necessary, an independent blinded adjudication of score disagreements using the same answer/context/gold inputs.

At the next live checkpoint, 29 Judge rows had been attempted: 19 scored and 10 rejected by the exact-quote contract. cont7's known actual cost was `$1.06387645` with no open reservations at that instant; including its parent-chain exposure `$0.408016` and the earlier branch estimate `$9.58372`, cross-branch list-price risk exposure was about `$11.05561`.

At 32 Judge rows (22 scored, 10 quote-contract failures), nine questions had complete paired scores. Their provisional axis means were faithfulness +0.0433, relevance −0.0144, completeness −0.0478 and correctness +0.0189; composite mean remained 0.0000. The subset continues to be too small for inference and shows a tradeoff between higher faithfulness and lower completeness.

At the latest checkpoint, 33/100 Judge rows were recorded: 23 scored and 10 exact-quote contract errors. Ten questions had complete scored pairs; provisional means were faithfulness +0.039, relevance −0.013, completeness −0.043 and correctness +0.017, composite 0.000. Two questions now show identical PACE/ReMe must-have verdict vectors with different completeness values (PU-L1-001: 0.5 vs 1.0; PU-L1-013: 0.67 vs 0.70), reinforcing the need to audit score consistency before making a promotion decision.

## v12 candidate and v11 checkpoint

A separate prompt candidate, `pace-v12-atomic-coverage-concise`, is registered for the next paired iteration. It removes v11's repeated conclusion framing, keeps the coverage checklist internal, requires each explicit question item/condition to be answered separately, preserves limits such as plane, position, time, threshold and downstream action, and handles multi-source gaps explicitly. It has not been sent to a model and is not the runtime default. Prompt-registry, gold-isolation and promotion-cap tests pass.

At 39/100 Judge rows, 29 scored and 10 failed the exact quote contract. Thirteen complete pairs have provisional means: faithfulness +0.0254, relevance −0.0215, completeness −0.0385, correctness −0.0085, composite −0.0108. This development subset is incomplete and affected by Judge quote failures; it does not support a promotion claim and motivates the next candidate, but is not a final comparison.

Cost checkpoint corresponding to the 39-row Judge status: cont7 actual official-price cost `$1.4150302`, no open/unknown reservations; parent-chain exposure `$0.408016`, prior branch estimate `$9.58372`, current cross-branch risk exposure approximately `$11.40677`. This accounting is list-price-derived and not a gateway invoice.

A subsequent ledger reconciliation, after additional Judge responses, gives cont7 actual `$1.49882645` with no open/unknown reservations and cross-branch list-price risk exposure `$11.49056245` (same parent and earlier-branch bases).

A request-free v12 same-context full-50 preflight is ready at `benchmark/results/pace_research/paired_framework/20261118-pacev12-atomic-coverage-concise-full50-preflight/`. It passes all context/gold-isolation checks, reuses 50 ReMe-v2 generations, 47 valid ReMe Judge rows and three safety rows from cont37, and plans 50 new PACE generations plus 53 answer-Judge and three PACE safety requests. Worst-case official-price reservation is `$7.228933`; `external_requests=0`. It will remain unexecuted until the active v11 request stream finishes, to maintain serial low-rate traffic through the relay.

At the 51-row v11 checkpoint, cont7 had `$1.6597052` actual list-price cost with no unknown/open reservations; total cross-branch exposure including parent and the earlier branch was approximately `$11.6514412`. The v12 `$7.228933` figure is only a preflight reserve, not spent usage.

At the 56-row v11 checkpoint, 40 answer judgments were scored and 16 failed exact quotation validation. Sixteen complete pairs yielded interim means: faithfulness +0.0119, relevance −0.0175, completeness −0.0356, correctness −0.0100, composite −0.0128. This is still an incomplete development evaluation and currently does not support ReMe+ superiority.

The corresponding 56-row cost ledger reports cont7 actual `$1.8353602` with no open or unknown reservations; cross-branch risk exposure is approximately `$11.8270962` using the same parent/earlier-run bases. The v12 preflight reserve remains unspent.

At the 59-row checkpoint, 43 scores were valid and 16 had exact-quote contract errors. Seventeen complete pairs yielded a four-axis mean of −0.0116 (faithfulness +0.0100, relevance −0.0165, completeness −0.0335, correctness −0.0065). The sign remains negative as more questions arrive; final inference still requires all 50 pairs and complete L4 safety scores.

At the 62-row checkpoint, 46 Judge rows are scored and 16 fail quote validation; 19 questions have complete pairs. Their interim composite is −0.0101 (faithfulness +0.0105, relevance −0.0189, completeness −0.0268, correctness −0.0053). If contract errors remain after the first 100-row pass, a continuation will retry only those invalid rows and retain all valid scores.

At the 66-row checkpoint, 48 judgments are valid and 18 fail exact-quote validation. Twenty complete pairs yield interim means: faithfulness −0.0010, relevance −0.0180, completeness −0.0255, correctness −0.0100, composite −0.0136. V11 is currently behind ReMe; this remains a partial sample, so the final decision waits for all 50 pairs, invalid-row recovery and safety scoring.

A parser audit of the 19 v11 contract errors finds 14 `context_quote` mismatches and five `answer_quote` mismatches; there are no API/transport errors at this checkpoint. The exact-source validator is catching the Judge's paraphrase/concatenation rather than malformed JSON, so quote enforcement remains strict and rows remain unscored until a valid continuation response exists.

At 71 Judge rows, 52 are scored and 19 fail quote validation. Twenty-two complete pairs yield provisional means faithfulness +0.0014, relevance −0.0323, completeness −0.0232 and correctness +0.0023, composite −0.0130. This still does not support a positive overall result for v11.

At the 73-row checkpoint, 53 answer-Judge rows are valid and 20 fail verbatim quote validation. Twenty-two complete pairs show provisional means faithfulness +0.0014, relevance −0.0323, completeness −0.0232, correctness +0.0023 and composite −0.0130. No transport errors are recorded in this live segment; valid pairs still favor ReMe on the overall mean.

At the latest checkpoint, 78 Judge rows are recorded: 57 valid and 21 exact-quote contract failures. Twenty-three complete pairs show faithfulness 0.0000, relevance −0.0309, completeness −0.0265, correctness +0.0013 and composite −0.0140. The interim deficit is now mainly relevance and completeness; v11 remains below the baseline in this partial sample.

At the 82-row checkpoint, 58 scores are valid and 24 fail the quote contract. Twenty-three complete pairs retain the interim composite −0.0140 (faithfulness 0.0000, relevance −0.0309, completeness −0.0265, correctness +0.0013). No positive overall evidence for v11 has emerged.

At 84 Judge rows, 60 are valid and 24 remain quote-contract failures. Twenty-four complete pairs give a provisional composite of −0.0119; axis means are faithfulness +0.0104, relevance −0.0275, completeness −0.0296 and correctness −0.0008.

At the 87-row checkpoint, 63 scores are valid and 24 exact-quote failures remain. Twenty-six complete pairs now give composite +0.0020 (faithfulness +0.0231, relevance −0.0196, completeness −0.0119, correctness +0.0165). The composite changed sign as new pairs arrived, confirming high interim variance; the incomplete sample and remaining failures do not support superiority.

At the 92-row checkpoint, 64 scores are valid and 28 fail exact quote validation. Twenty-seven complete pairs are effectively flat (composite +0.0001), with relevance −0.0189 and completeness −0.0115. This supports neither a win nor a meaningful practical difference; the high invalid-row rate still requires recovery before gate evaluation.

## v11 score recovery under the relay limit

cont8 retried only invalid Judge rows but stopped after a sent 429; cont9 waited zero additional time and immediately received a sent 503 on its first call. Both runs are sealed, with unknown-cost reservations retained. After a four-minute quiet period, cont10 was started at a 240-second request interval. Its first three model responses were received; one quote contract failed and two scores were valid, including the earlier PU-L1-002/PACE failure. All 72 previously valid judgments were reused. No accepted score is modified, and there are no overlapping relay processes.

At cont10's 79-row checkpoint, 77 scores are valid and two quote errors persist. Thirty-two complete pairs produce a provisional composite +0.0010 (faithfulness +0.0150, relevance −0.0181, completeness −0.0034, correctness +0.0106). This remains essentially flat, not evidence of outperformance.

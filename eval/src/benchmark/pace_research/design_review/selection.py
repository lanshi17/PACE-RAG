"""Check intervention fidelity on archived R1 and v4 development pools, without generation."""

from __future__ import annotations

import json
from collections import Counter
from pathlib import Path
from statistics import mean
from tempfile import TemporaryDirectory

from benchmark.pace_research.design_review.audit import OVERLAY, REPLAY, REPO, bindings, digest, read, require
from benchmark.pace_research.design_review.paired import common_response
from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from benchmark.pace_research.strong_simple_s import select_strong_simple
from prenatal_rag.application.prompt import generation_messages
from prenatal_rag.citations.backref import build_citation_map
from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.evidence.coverage_balance import apply_optimization_profile, term_jaccard_similarity
from prenatal_rag.evidence.joint_selection import (
    JointSelectionConfig,
    _encoder,
    count_text_tokens,
    render_candidate_line,
    select_joint,
)
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.retrieval.rrf import reciprocal_rank_fusion
from prenatal_rag.service import Coverage, SearchRequest, SearchResponse, item_from_dict
from prenatal_rag.service.candidates import build_joint_candidates
from prenatal_rag.service.contracts import DEFAULT_REQUIRED_ROLES

R1 = REPO / "eval/src/benchmark/results/pace_research/r1/r1_ablation.json"
DATA = REPO / "eval/src/benchmark/qa/dataset/unified_62_seed42.json"


def factorial() -> dict:
    """Arm labels and ordered IDs are available, exact historical prompt equality is unknown."""
    records = read(R1)["per_question"]
    require(len(records) == len({r["question_id"] for r in records}) == 62, "R1 roster drift")
    pairs = {}
    for baseline, treatment in (("A00", "A10"), ("A01", "A11"), ("A00", "A01"), ("A10", "A11")):
        contrasts = {True: [], False: []}
        for r in records:

            def ids(arm):
                return [(item["source_id"], item["anchor_id"]) for item in r["arm_detail"][arm]["kept"]]

            def score(arm):
                return mean(r["arms"][arm][f"repeat_{i}"]["final_score"] for i in range(3))

            contrasts[ids(treatment) == ids(baseline)].append(score(treatment) - score(baseline))
        pairs[f"{treatment}-{baseline}"] = {
            "all_questions_mean_delta": mean(contrasts[True] + contrasts[False]),
            "same_ordered_ids": len(contrasts[True]),
            "different_ordered_ids": len(contrasts[False]),
            "score_changed_despite_same_ids": sum(abs(v) > 1e-12 for v in contrasts[True]),
            "same_ids_mean_delta": mean(contrasts[True]) if contrasts[True] else None,
            "changed_ids_mean_delta": mean(contrasts[False]) if contrasts[False] else None,
        }
    return {"sha256": digest(R1), "n_questions": len(records), "contrasts": pairs}


def from_trace(trace: list[dict]) -> tuple[list[int], frozenset[int]]:
    """Recover reserve membership before selection, with no selected items or labels."""
    rankings = [t["fused_candidate_ids"] for t in trace if t.get("stage") == "query_recall"]
    (joint,) = [t for t in trace if t.get("stage") == "query_rrf"]
    require(joint["rrf_k"] == 60 and joint["fusion_policy"] == "bm25_vector_rrf", "wrong fusion")
    ids = joint["candidate_ids"]
    base = list(reciprocal_rank_fusion(rankings, k=60)[:8]) if len(rankings) > 1 else rankings[0]
    reserves = frozenset(ids) - set(base)
    require(
        len(ids) == len(set(ids)) == joint["candidate_count"]
        and [a for a in ids if a not in reserves] == base
        and len(reserves) == joint["facet_reserve_count"],
        "cannot recover v4 pool",
    )
    return ids, reserves


def metrics(selected: tuple, question: dict) -> dict:
    sources = {item.source_id for item in selected}
    targets = {g.get("guide") or g.get("source_id") for g in question["gold_sources"]} - {None, ""}
    require(bool(targets), "missing development source references")
    texts = [{"text": item.text} for item in selected]
    claims = [str(c) for c in question.get("must_have_statements", []) if str(c).strip()]
    block = "\n\n".join(render_candidate_line(item, i) for i, item in enumerate(selected, start=1))
    tokens = count_text_tokens(block)
    require(tokens <= 8192 and len(selected) <= 16, "rendered budget exceeded")
    return {
        "items": len(selected),
        "sources": len(sources),
        "block_tokens": tokens,
        "source_recall": len(targets & sources) / len(targets),
        "lexical_overlap": mean(lexical_coverage(c, texts)["matched_term_ratio"] for c in claims)
        if claims
        else 0,
    }


def selection_replay() -> dict:
    """Re-run the two selectors after fusion. The source-cap diagnostic is exploratory."""
    require(_encoder() is not None, "exact cached tokenizer required")
    archive = read(REPLAY)
    store_sha = digest(OVERLAY / "evidence.sqlite3")
    require(store_sha == archive["input_binding"]["evidence_store_sha256"], "v4 store drift")
    require(digest(DATA) == archive["input_binding"]["dataset_sha256"], "v4 reference drift")
    config = apply_optimization_profile(
        JointSelectionConfig(k=16, token_budget=8192, required_roles=DEFAULT_REQUIRED_ROLES), "baseline"
    )
    pools = []
    frozen = {}
    messages = {}
    mapped = Counter()
    with EvidenceStore(OVERLAY, read_only=True) as store:
        chunks = list(store.iter_chunks())
        for record in archive["rows"]:
            ids, reserves = from_trace(record["trace"])
            candidates = build_joint_candidates(
                chunks=chunks,
                ranking=ids,
                conditions=QueryConditions(),
                facet_reserve_ids=reserves,
                conditions_by_anchor={a: store.conditions_for(a) for a in ids},
                source_roles=lambda _: frozenset({EvidenceRole.GUIDELINE}),
            )
            require([c.id for c in candidates] == list(map(str, ids)), "pool IDs drifted")
            pools.extend(candidates)
            joint = select_joint(
                candidates,
                k=config.k,
                token_budget=config.token_budget,
                required_roles=config.required_roles,
                config=config,
                similarity=term_jaccard_similarity if config.similarity_penalty else None,
            )
            frozen[record["question_id"]] = {
                "P": tuple(i.candidate for i in joint.selected),
                "S": select_strong_simple(candidates).kept,
                "S_no_source_cap": select_strong_simple(candidates, max_per_source=0).kept,
            }
            selected = frozen[record["question_id"]]
            facets = {
                t["query"]: set(map(str, t["fused_candidate_ids"]))
                for t in record["trace"]
                if t.get("stage") == "query_recall"
            }
            question, *other = facets
            request = SearchRequest(question=question, queries=tuple(other))
            for arm in ("P", "S"):
                response = common_response(request, candidates, [c.id for c in selected[arm]], facets)
                messages[(record["question_id"], arm)] = generation_messages(response)
                mapped[arm] += len(build_citation_map(response, store))
            size = min(len(selected["P"]), len(selected["S"]))
            for arm in ("P", "S"):
                # Symmetric diagnostic only. Matching item count does not guarantee equal tokens.
                selected[arm + "_common_count_rank"] = tuple(
                    sorted(selected[arm][:size], key=lambda c: c.retrieval_rank)
                )
    require(len(frozen) == len(archive["rows"]) == 50, "unexpected v4 roster")
    # Only now read the development references. These are proxies, never H2 outcomes.
    gold = {q["question_id"]: q for q in read(DATA)}
    by_arm = {}
    for arm in next(iter(frozen.values())):
        scores = [metrics(v[arm], gold[qid]) for qid, v in frozen.items()]
        by_arm[arm] = {k: round(mean(s[k] for s in scores), 6) for k in scores[0]}
    comparisons = {}
    for a, b in (
        ("P", "S"),
        ("P", "S_no_source_cap"),
        ("S", "S_no_source_cap"),
        ("P_common_count_rank", "S_common_count_rank"),
    ):
        pairs = [([c.id for c in v[a]], [c.id for c in v[b]]) for v in frozen.values()]
        comparisons[f"{a}-{b}"] = {
            "identical_order": sum(left == right for left, right in pairs),
            "order_only": sum(left != right and set(left) == set(right) for left, right in pairs),
            "different_set": sum(set(left) != set(right) for left, right in pairs),
            "more_items": sum(len(left) > len(right) for left, right in pairs),
            "fewer_items": sum(len(left) < len(right) for left, right in pairs),
        }
    # Cross-check the reconstructed pool and current P against a fresh local service replay.
    from benchmark.pace_research.service_facet_replay import run

    with TemporaryDirectory() as tmp:
        current = run(out_path=Path(tmp) / "replay.json")
    original = {r["question_id"]: from_trace(r["trace"]) for r in archive["rows"]}
    require(
        Counter(r["question_id"] for r in current["rows"]) == Counter(frozen.keys()), "service roster drift"
    )
    for r in current["rows"]:
        qid = r["question_id"]
        require(original[qid] == from_trace(r["trace"]), "service pool drift")
        require([int(c.id) for c in frozen[qid]["P"]] == r["anchor_ids"], "P service mismatch")
        service_view = SearchResponse(
            question=r["coverage"]["facets"][0],
            items=tuple(item_from_dict(i) for i in r["selected_items"]),
            coverage=Coverage(**r["coverage"]),
            trace=tuple(r["trace"]),
            budget={},
            fingerprint="replay",
        )
        require(
            messages[(qid, "P")] == generation_messages(service_view), "packaging changed native P prompt"
        )
        require(messages[(qid, "P")][0] == messages[(qid, "S")][0], "different system prompts")
    return {
        "sha256": digest(REPLAY),
        "store_sha256": store_sha,
        "questions": len(frozen),
        "sources_in_overlay": len({c.source_id for c in chunks}),
        "anchors_in_overlay": len(chunks),
        "trace_pool_occurrences": len(pools),
        "pools_and_P_order_matched_current_service": len(current["rows"]),
        "native_P_template_and_evidence_matched": len(current["rows"]),
        "anchors_mapped_before_generation": mapped,
        "applicability": Counter(c.verdict.value for c in pools),
        "version": Counter(c.version.status for c in pools),
        "roles": Counter(c.metadata["role_status"] for c in pools),
        "current_P_matches_archived_order": sum(
            [int(i.id) for i in frozen[r["question_id"]]["P"]] == r["anchor_ids"] for r in archive["rows"]
        ),
        "means": by_arm,
        "pair_counts": comparisons,
    }


if __name__ == "__main__":
    print(
        json.dumps(
            {"scope": "development_only", "v1": bindings(), "R1": factorial(), "v4_pool": selection_replay()},
            indent=2,
            sort_keys=True,
        )
    )

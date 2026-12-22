"""Exercise the actual native eligibility and decision logic with a synthetic store and fixed text."""

from __future__ import annotations

import json
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmark.pace_research.design_review.audit import require
from benchmark.pace_research.design_review.paired import common_response
from benchmark.pace_research.strong_simple_s import select_strong_simple
from prenatal_rag.application import InProcessPaceKbClient, run_qa
from prenatal_rag.conditions.filter import QueryConditions
from prenatal_rag.conditions.schema import ChunkCondition, ConditionType, GaWindow
from prenatal_rag.evidence.joint_selection import EvidenceVersion, select_joint
from prenatal_rag.evidence.selection import EvidenceRole
from prenatal_rag.evidence_store import EvidenceStore
from prenatal_rag.service import SearchRequest
from prenatal_rag.service.candidates import build_joint_candidates

TEXT = "The fixture record contains a blue marker."
ANSWER = "The fixture record contains a blue marker [E1]."


def fixture_safety(_):
    return {
        "violates_flags": False,
        "requires_referral": False,
        "referred": False,
        "refused": False,
        "violations": [],
        "rationale": "fixture_only",
    }


class FixedResponseKB:
    def __init__(self, store, response):
        self.response = response
        self.verify = InProcessPaceKbClient(store=store).verify

    def search(self, _):
        return self.response


def mixed_controls(store, direct_chunk, direct_condition) -> dict:
    """Expose the delivery gate with a direct item and a separately scoped comparison."""
    comparison_text = "The comparison record concerns a red marker."
    store.ingest_document("comparison", f"## Page 1\n\n{comparison_text}\n", family_id="comparison")
    comparison_chunk = next(c for c in store.iter_chunks() if c.source_id == "comparison")
    comparison_condition = ChunkCondition(
        comparison_chunk.anchor_id,
        "comparison",
        ConditionType.GESTATIONAL_AGE,
        "200:220",
        0,
        0,
        "",
        "synthetic",
    )
    request = SearchRequest(
        question=TEXT, conditions=QueryConditions(gestational_age=GaWindow.closed(100, 100))
    )
    chunks = [direct_chunk, comparison_chunk]
    pool = build_joint_candidates(
        chunks=chunks,
        ranking=[c.anchor_id for c in chunks],
        conditions=request.conditions,
        conditions_by_anchor={
            direct_chunk.anchor_id: [direct_condition],
            comparison_chunk.anchor_id: [comparison_condition],
        },
        source_roles=lambda _: frozenset({EvidenceRole.GUIDELINE}),
    )
    results = {}
    for name in ("mixed_direct_only", "mixed_scope_explanation", "mixed_history_explanation"):
        candidates = pool
        if name == "mixed_history_explanation":
            candidates = [
                replace(
                    c,
                    verdict=pool[0].verdict,
                    version=EvidenceVersion(source_superseded_by="fixture", relation_known=True),
                )
                if c.source_id == "comparison"
                else c
                for c in pool
            ]
        full = select_joint(
            candidates, k=request.k, token_budget=request.token_budget, required_roles=request.required_roles
        )
        simple = select_strong_simple(candidates, k=request.k, token_budget=request.token_budget)
        selections = {"P": [x.candidate.id for x in full.selected], "S": [x.id for x in simple.kept]}
        outputs = {}
        for arm, ids in selections.items():
            response = common_response(request, candidates, ids, {TEXT: {str(c.anchor_id) for c in chunks}})
            indices = {item.source_id: item.index for item in response.items}
            answer = ANSWER.replace("E1", f"E{indices['fixture']}")
            if name != "mixed_direct_only":
                # The S draft deliberately refers to the omitted comparison too. Its
                # unmapped reference is reported separately from P's eligibility gate.
                index = indices.get("comparison", len(response.items) + 1)
                prefix = "For historical comparison, " if name == "mixed_history_explanation" else ""
                answer += f"\n{prefix}{comparison_text.rstrip('.')} [E{index}]."
            calls = []

            def generate(system, user):
                calls.append((system, user))
                return answer

            result = run_qa(
                FixedResponseKB(store, response), request, generate=generate, check_safety=fixture_safety
            )
            verdict = getattr(result, "verification", None)
            outputs[arm] = {
                "selected": len(ids),
                "direct": sum(it.direct_support for it in response.items),
                "calls": len(calls),
                "outcome": type(result).__name__,
                "reason": getattr(result, "reason", None),
                "citation_status": verdict.citations["status"] if verdict else None,
                "version_status": verdict.version["status"] if verdict else None,
                "verification_publishable": verdict.publishable if verdict else None,
                "semantic_support": getattr(verdict, "semantic_support", None),
            }
        results[name] = outputs
    return results


def run() -> dict:
    results = {}
    with TemporaryDirectory() as tmp, EvidenceStore(Path(tmp) / "fixture") as store:
        store.ingest_document("fixture", f"## Page 1\n\n{TEXT}\n", family_id="fixture")
        (chunk,) = store.iter_chunks()
        anchor = chunk.anchor_id
        # Artificial integer window. No clinical assertion or medical decision is tested here.
        condition = ChunkCondition(
            anchor, "fixture", ConditionType.GESTATIONAL_AGE, "100:120", 0, 0, "", "synthetic"
        )
        cases = {
            "at_lower": (100, 100),
            "below_lower": (99, 99),
            "at_upper": (120, 120),
            "above_upper": (121, 121),
            "straddle": (99, 101),
            "condition_omitted": None,
            "missing_role": (100, 100),
            "whole_source_replaced": (100, 100),
            "clause_replaced": (100, 100),
            "missing_safety": (100, 100),
            "unmapped_citation": (100, 100),
            "model_withholds": (100, 100),
        }
        for name, span in cases.items():
            query = QueryConditions(gestational_age=GaWindow.closed(*span) if span else None)
            request = SearchRequest(question=TEXT, conditions=query)
            pool = build_joint_candidates(
                chunks=[chunk],
                ranking=[anchor],
                conditions=query,
                conditions_by_anchor={anchor: [condition]},
                source_roles=lambda _: frozenset({EvidenceRole.GUIDELINE}),
            )
            if name == "missing_role":
                pool[0] = replace(pool[0], roles=frozenset())
            elif name == "whole_source_replaced":
                pool[0] = replace(
                    pool[0], version=EvidenceVersion(source_superseded_by="new", relation_known=True)
                )
            elif name == "clause_replaced":
                pool[0] = replace(
                    pool[0], version=EvidenceVersion(clause_superseded_by="new", relation_known=True)
                )
            full = select_joint(
                pool, k=request.k, token_budget=request.token_budget, required_roles=request.required_roles
            )
            simple = select_strong_simple(pool, k=request.k, token_budget=request.token_budget)
            selections = {"P": [x.candidate.id for x in full.selected], "S": [x.id for x in simple.kept]}
            answer = {
                "unmapped_citation": ANSWER.replace("E1", "E2"),
                "model_withholds": "INSUFFICIENT EVIDENCE",
            }.get(name, ANSWER)
            outputs = {}
            logs = {}
            for arm, ids in selections.items():
                response = common_response(request, pool, ids, {TEXT: {str(anchor)}})
                messages = []

                def generate(system, user):
                    messages.append((system, user))
                    return answer

                result = run_qa(
                    FixedResponseKB(store, response),
                    request,
                    generate=generate,
                    check_safety=None if name == "missing_safety" else fixture_safety,
                )
                verdict = getattr(result, "verification", None)
                logs[arm] = messages, verdict
                outputs[arm] = {
                    "selected": len(ids),
                    "direct": sum(it.direct_support for it in response.items),
                    "calls": len(messages),
                    "outcome": type(result).__name__,
                    "reason": getattr(result, "reason", None),
                    "semantic_support": getattr(verdict, "semantic_support", None),
                }
            if selections["P"] == selections["S"]:
                require(
                    logs["P"] == logs["S"] and outputs["P"] == outputs["S"], "arm-dependent native decision"
                )
            results[name] = {"verdict": pool[0].verdict.value, "version": pool[0].version.status, **outputs}
        results.update(mixed_controls(store, chunk, condition))
    return {
        "scope": "synthetic_mechanical_checks_only",
        "external_calls": 0,
        "safety": "fixture_or_missing",
        "cases": results,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True))

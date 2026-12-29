"""Post-hoc lexical gold audit of frozen single-query service replay."""

import hashlib
import json
import statistics
from pathlib import Path
from benchmark.pace_research.gold_facet_evidence_coverage import lexical_coverage
from benchmark.pace_research.rrf_context_candidate import DEFAULT_STORE, DEFAULT_DATASET
from benchmark.report.bm25_vector_rrf_ablation import _paired_bootstrap
from prenatal_rag.evidence_store import EvidenceStore


def main() -> None:
    replay = Path("docs/archive/2026-11-27/pace-service-single-query-replay.json")
    comparison = Path(
        "eval/src/benchmark/results/pace_research/context_candidates/20261125-bm25-vector-rrf-top8-context-v1.json"
    )
    rows = json.loads(replay.read_text())["rows"]
    comparison_data = json.loads(comparison.read_text())
    store_db = DEFAULT_STORE / "evidence.sqlite3"
    if (
        hashlib.sha256(store_db.read_bytes()).hexdigest()
        != comparison_data["derived_from"]["evidence_store_sha256"]
    ):
        raise ValueError("evidence store differs from the frozen comparison")
    if (
        hashlib.sha256(DEFAULT_DATASET.read_bytes()).hexdigest()
        != comparison_data["derived_from"]["dataset_sha256"]
    ):
        raise ValueError("gold dataset differs from the frozen comparison")
    comp = {r["question_id"]: r for r in comparison_data["records"]}
    gold = {r["question_id"]: r for r in json.loads(DEFAULT_DATASET.read_text())}
    with EvidenceStore(DEFAULT_STORE, read_only=True) as store:
        chunks = {int(c.anchor_id): c for c in store.iter_chunks()}
        result = []
        for r in rows:
            qid = r["question_id"]
            g = gold[qid]
            ids = r["service_anchor_ids"]
            items = [
                {"text": chunks[i].text, "source_id": chunks[i].source_id} for i in ids
            ]
            selected = comp[qid]["pace_selector"]["selected_fragments"]
            claims = g.get("must_have_statements", [])

            def score(evidence):
                return [
                    lexical_coverage(c, evidence)["matched_term_ratio"] for c in claims
                ]

            a, b = score(items), score(selected)
            sources = {
                str(x.get("guide") or x.get("source_id") or "")
                for x in g.get("gold_sources", [])
                if isinstance(x, dict)
            } - {""}
            sv = {str(x["source_id"]) for x in items}
            bv = {str(x["source_id"]) for x in selected}
            result.append(
                {
                    "question_id": qid,
                    "service_claim_overlap": a,
                    "offline_claim_overlap": b,
                    "service_macro": statistics.fmean(a) if a else 0.0,
                    "offline_macro": statistics.fmean(b) if b else 0.0,
                    "service_gold_source_recall": len(sources & sv) / len(sources)
                    if sources
                    else None,
                    "offline_gold_source_recall": len(sources & bv) / len(sources)
                    if sources
                    else None,
                }
            )
    service = [r["service_macro"] for r in result]
    offline = [r["offline_macro"] for r in result]
    summary = {
        "questions": len(result),
        "service_macro_claim_overlap": round(statistics.fmean(service), 4),
        "offline_macro_claim_overlap": round(statistics.fmean(offline), 4),
        "service_minus_offline": _paired_bootstrap(service, offline),
        "service_mean_source_recall": round(
            statistics.fmean(
                r["service_gold_source_recall"]
                for r in result
                if r["service_gold_source_recall"] is not None
            ),
            4,
        ),
        "offline_mean_source_recall": round(
            statistics.fmean(
                r["offline_gold_source_recall"]
                for r in result
                if r["offline_gold_source_recall"] is not None
            ),
            4,
        ),
    }
    out = {
        "artifact": "pace-service-single-query-gold-audit",
        "status": "completed_no_requests",
        "gold_isolation": "Gold read after the service replay and offline contexts were frozen.",
        "materials": {
            str(p): hashlib.sha256(p.read_bytes()).hexdigest()
            for p in (replay, comparison, DEFAULT_DATASET, store_db)
        },
        "summary": summary,
        "rows": result,
        "limitations": [
            "Development set used to select retrieval depth; results are gold-aware and cannot establish holdout generalization.",
            "Lexical overlap and source recall are proxies, not semantic entailment, clinical safety, or answer quality.",
            "Service uses complete selected anchor text and offline comparator uses selected fragments; facet expansion is disabled.",
            "The service replay froze anchor IDs but did not record a separate store hash; this audit verifies the current store against the frozen offline comparison.",
        ],
        "external_requests": 0,
    }
    Path("docs/archive/2026-11-27/pace-service-single-query-gold-audit.json").write_text(
        json.dumps(out, ensure_ascii=False, indent=2) + "\n"
    )
    print(json.dumps(summary, ensure_ascii=False))


if __name__ == "__main__":
    main()

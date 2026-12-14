"""E7 retrieval-only BioASQ ablations on the historical local MedCPT corpus."""

from dataclasses import asdict
from functools import lru_cache
import json

from benchmark.medical.data_ops.datasets import load_bioasq
from benchmark.medical.evals.e2_bioasq import build_bioasq_corpus, load_gold
from benchmark.medical.evals.metrics import recall_at_k
from benchmark.medical.infra import TOP_KS
from benchmark.medical.retrievers.base import CorpusIndex, _medcpt_query_encoder
from benchmark.medical.runner.harness import RESULTS, save_results
from benchmark.medical.stats import mean_ci, paired_bootstrap
from benchmark.medical.systems.ours import build_ablations

OUT = RESULTS / "e7" / "bioasq_retrieval"


def run_bioasq_ablation() -> dict:
    chunks, chunk_pmid = build_bioasq_corpus()
    gold = load_gold()
    questions = sorted(load_bioasq(), key=lambda rec: rec.qid)
    if not questions or any(not gold.get(rec.qid) for rec in questions):
        raise ValueError("BioASQ requires PMID judgments for every question")
    if _medcpt_query_encoder() is None:
        raise RuntimeError("This historical BioASQ arm requires the local MedCPT query encoder")
    index = CorpusIndex(chunks, cache_tag="bioasq")
    if index.embeddings().shape != (len(chunks), 768):
        raise ValueError("BioASQ expected matching 768-dimensional local MedCPT corpus embeddings")
    # Query-major evaluation: all variants reuse the same underlying searches.
    index.bm25_retrieve = lru_cache(maxsize=1)(index.bm25_retrieve)
    index.dense_retrieve = lru_cache(maxsize=1)(index.dense_retrieve)
    systems = build_ablations(index)
    full = "ours_full"
    max_k = max(TOP_KS)
    recall = {name: {k: [] for k in TOP_KS} for name in systems}
    matches = {name: {k: 0 for k in TOP_KS} for name in systems}
    rows = []
    for question in questions:
        qid = question.qid
        ids = {name: [hit.chunk_id for hit in system.retrieve(question.question, max_k)]
               for name, system in systems.items()}
        for name, ranking in ids.items():
            for k in TOP_KS:
                top = ranking[:k]
                pmids = list(dict.fromkeys(chunk_pmid[cid] for cid in top))
                value = recall_at_k(pmids, gold[qid], k)
                recall[name][k].append(value)
                same = top == ids[full][:k]
                matches[name][k] += same
                rows.append({"qid": qid, "variant": name, "k": k, "chunk_ids": top, "pmids": pmids,
                             "evidence_recall": value, "same_ranked_ids_as_full": same})
    summary = {
        "eval": "e7_bioasq_retrieval", "n_questions": len(questions), "n_chunks": len(chunks),
        "embedding": "local MedCPT", "cutoff_unit": "ranked chunks before PMID deduplication",
        "top_ks": TOP_KS, "bootstrap_unit": "question",
        "systems": {name: {f"k{k}": {"evidence_recall": asdict(mean_ci(values)),
                                     "same_ranked_ids_as_full": matches[name][k]}
                           for k, values in by_k.items()}
                    for name, by_k in recall.items()},
        "paired_full_minus_ablation": {
            name: {f"k{k}": paired_bootstrap(recall[full][k], values) for k, values in by_k.items()}
            for name, by_k in recall.items() if name != full
        },
    }
    save_results(rows, OUT / "items.jsonl")
    (OUT / "summary.json").write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


if __name__ == "__main__":
    summary = run_bioasq_ablation()
    print(f"[e7-bioasq] {summary['n_questions']} questions across {len(summary['systems'])} variants", flush=True)

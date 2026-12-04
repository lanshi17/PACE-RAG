"""E3 multi-hop: full-system comparison. Runs once corpus embeddings exist.

The user's priority experiment. Compares BM25 / Dense / Hybrid / MedRAG /
i-MedRAG / LightRAG / HippoRAG2 / BG-RAG / Ours on MedHopQA multi-hop reasoning:
Answer Accuracy, Evidence Recall, Complete Evidence Recall, 3 repeats.
"""
import sys, time
sys.path.insert(0, ".")
from benchmark.medical.retrievers.base import CorpusIndex, INDEX_DIR
from benchmark.medical.evals.e3_multihop import run_e3

def embeddings_ready():
    return (INDEX_DIR / "medcpt-corpus-emb.npy").exists() or (INDEX_DIR / "emb-base.npy").exists()

def main():
    print("[e3-all] waiting for corpus embeddings...", flush=True)
    while not embeddings_ready():
        time.sleep(20)
    print("[e3-all] embeddings ready", flush=True)
    idx = CorpusIndex()
    # warm embeddings
    emb = idx.embeddings()
    print(f"[e3-all] embeddings {emb.shape}", flush=True)

    from benchmark.medical.systems.baselines import build_baselines
    from benchmark.medical.systems.agentic import build_agentic
    from benchmark.medical.systems.ours import build_ours
    systems = {}
    systems.update(build_baselines(idx))
    systems.update(build_agentic(idx))
    systems["ours"] = build_ours(idx)
    print(f"[e3-all] systems: {list(systems)}", flush=True)

    t0 = time.time()
    result = run_e3(systems, idx, ks=(5,), repeats=3, concurrency=20)
    print(f"[e3-all] DONE in {time.time()-t0:.0f}s", flush=True)
    for key, cell in result["cells"].items():
        print(key,
              "ans_acc", round(cell["answer_accuracy"]["mean"], 3),
              "ev_recall", round(cell["evidence_recall"]["mean"], 3),
              "complete_ev", round(cell["complete_evidence_recall"]["mean"], 3), flush=True)

if __name__ == "__main__":
    main()

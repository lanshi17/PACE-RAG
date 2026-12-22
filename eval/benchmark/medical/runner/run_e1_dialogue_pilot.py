"""Execute the explicitly approved 30-attempt E1 BM25 pilot, or print its plan."""

import argparse
from hashlib import sha256
import json
from pathlib import Path

import httpx

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_mirage
from benchmark.medical.infra import API_BASE, API_KEY
from benchmark.medical.retrievers.shared_api import SharedAPIIndex
from benchmark.medical.runner.harness import _record
from benchmark.medical.runner.plan_e1_dialogue_pilot import plan
from benchmark.medical.runner.run_bounded_e5 import _Models, _Stopped
from benchmark.medical.systems.baselines import BM25RAG


def _digest(value: dict) -> str:
    return sha256(json.dumps(value, sort_keys=True, ensure_ascii=False).encode()).hexdigest()


def execute(output: Path, approved: str, models: _Models) -> dict:
    proposal = plan()
    if approved != _digest(proposal) or proposal["scheduled_final_answer_attempts"] != 30:
        raise ValueError("Pilot plan changed; refuse to send requests")
    records = {(name, r.qid): r for name, values in load_mirage().items() for r in values}
    index = SharedAPIIndex(build_base_corpus(), cache_tag="medical-base")
    system = BM25RAG(index)
    if index.corpus_fingerprint != proposal["corpus_fingerprint"]:
        raise ValueError("Pilot corpus changed")
    output.mkdir(parents=True, exist_ok=False)
    (output / "plan.json").write_text(json.dumps(proposal, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    status: dict = {"status": "stopped_local_error", "plan_sha256": approved, "valid_attempts": 0}
    try:
        with (output / "items.jsonl").open("x", encoding="utf-8") as stream:
            for question in proposal["questions"]:
                record = records[question["dataset"], question["qid"]]
                hits = system.retrieve(record.question, proposal["top_k"])
                evidence, packed = system._context_and_hits(hits)
                messages = system.mcq_prompt(record, evidence)
                prompt_hash = sha256(json.dumps(messages, ensure_ascii=False).encode()).hexdigest()
                if prompt_hash != question["prompt_sha256"] or [h.chunk_id for h in packed] != question["evidence_chunk_ids"]:
                    raise ValueError(f"Pilot evidence or prompt changed: {record.qid}")
                for repeat in range(proposal["repeats"]):
                    out = system.answer_question(record, proposal["top_k"], models.complete)
                    row = _record("bm25", record, proposal["top_k"], repeat, out, None)
                    row["prompt_sha256"] = prompt_hash
                    stream.write(json.dumps(row, ensure_ascii=False) + "\n")
                    stream.flush()
                    status["valid_attempts"] += 1
        status["status"] = "complete"
    except _Stopped as exc:
        status.update(status="stopped", reason=exc.reason, http_status=exc.http_status)
    finally:
        status.update(models.accounting())
        (output / "status.json").write_text(json.dumps(status, indent=2) + "\n", encoding="utf-8")
    return status


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--execute", action="store_true", help="Send requests; requires fresh explicit authorization")
    parser.add_argument("--approve-plan", help="Exact SHA-256 from the offline plan")
    parser.add_argument("--output", type=Path, help="New output directory; existing directories are never overwritten")
    args = parser.parse_args()
    proposal = plan()
    if not args.execute:
        print(json.dumps({"plan_sha256": _digest(proposal), **proposal}, indent=2, ensure_ascii=False))
        return
    if not args.approve_plan or args.output is None:
        parser.error("--execute requires --approve-plan and a new --output directory")
    if not API_BASE or not API_KEY:
        parser.exit(2, "Shared dialogue API configuration is missing.\n")
    with httpx.Client(headers={"Authorization": f"Bearer {API_KEY}"}, timeout=httpx.Timeout(120, connect=30),
                      follow_redirects=False, transport=httpx.HTTPTransport(retries=0)) as client:
        models = _Models(client, limits={"embeddings": 0, "chat/completions": 30})
        result = execute(args.output, args.approve_plan, models)
    print(json.dumps(result, indent=2), flush=True)
    if result["status"] != "complete":
        raise SystemExit(2)


if __name__ == "__main__":
    main()

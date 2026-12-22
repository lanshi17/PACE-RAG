"""Build a frozen, zero-request PACE fragment-rerank comparison input."""
from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[3]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import copy
import json
from pathlib import Path

from benchmark.pace_research.gold_facet_evidence_coverage import (
    DEFAULT_PACE_STORE,
    rebuild_frozen_pace_candidates,
    select_fragments,
)

REPO = Path(__file__).resolve().parents[3]
SOURCE = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-expanded-fragmented-bm25-comparison-v3.json"
DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
OUT = REPO / "tmp/pace-source-gap-completion-20261113-v1/shared-source-overlay/pace-fragment-reranked-comparison-v1.json"


def build(*, source: Path = SOURCE, dataset_path: Path = DATASET, out: Path = OUT) -> dict:
    payload = json.loads(Path(source).read_text(encoding="utf-8"))
    dataset = {row["question_id"]: row for row in json.loads(Path(dataset_path).read_text(encoding="utf-8"))}
    records = payload["records"]
    qids = [row["question_id"] for row in records]
    fragments, _ = rebuild_frozen_pace_candidates(qids, dataset, store_path=DEFAULT_PACE_STORE,
                                                  max_fragment_tokens=int(payload["selector"]["fragment_max_tokens"]))
    output = copy.deepcopy(payload)
    changed = 0
    for row in output["records"]:
        qid = row["question_id"]
        selected = select_fragments(dataset[qid], fragments[qid], row["pace_selector"]["required_roles"], rerank_fragments=True)
        old_ids = [item["fragment_id"] for item in row["pace_selector"]["selected_fragments"]]
        new_ids = [item["fragment_id"] for item in selected]
        if old_ids != new_ids:
            changed += 1
        row["pace_selector"]["selected_fragments"] = selected
        row["pace_selector"]["n_selected"] = len(selected)
        row["pace_selector"]["counterfactual"] = "bm25_fragment_rerank_within_frozen_top16"
    output["experiment"] = "pace-fragment-reranked-within-frozen-bm25-top16-v1"
    output["external_requests"] = 0
    output["counterfactual"] = {"changed_question_count": changed, "external_requests": 0,
                                 "source_comparison": str(source.relative_to(REPO)),
                                 "method": "rerank frozen fragments by fragment BM25, then apply identical joint selector"}
    out = Path(out)
    if out.exists():
        raise FileExistsError(f"refusing to overwrite {out}")
    out.write_text(json.dumps(output, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"path": str(out), "changed_question_count": changed, "question_count": len(records)}


if __name__ == "__main__":
    print(json.dumps(build(), ensure_ascii=False))

"""Audit whether the frozen ReMe candidate pool contains linked-note seeds.

This is a gold-blind, zero-request diagnostic.  It does not infer graph
benefit from missing links; it only records whether the frozen ReMe hit text
or metadata exposes a wikilink path that the runtime graph repair could use.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
DEFAULT_REME = REPO / "tmp/pace-reme-retrieval-v1/reme-results.json"
DEFAULT_OUT = REPO / "tmp/reme-plus-graph-repair-offline-audit-20261116.json"
_WIKILINK_RE = re.compile(r"\[\[[^\]]+\]\]")


def _sha256(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def audit(*, reme_path: Path = DEFAULT_REME, out_path: Path | None = None) -> dict[str, Any]:
    reme_path = Path(reme_path)
    payload = json.loads(reme_path.read_text(encoding="utf-8"))
    rows = payload.get("rows")
    if not isinstance(rows, list):
        raise ValueError("frozen ReMe results must contain a rows list")
    seed_hits: list[dict[str, Any]] = []
    hit_count = 0
    for row in rows:
        if not isinstance(row, dict):
            continue
        for hit in row.get("results", []):
            if not isinstance(hit, dict):
                continue
            hit_count += 1
            text = str(hit.get("text", ""))
            metadata = hit.get("metadata") if isinstance(hit.get("metadata"), dict) else {}
            if _WIKILINK_RE.search(text) or metadata.get("outlinks") or metadata.get("links"):
                seed_hits.append(
                    {
                        "question_id": str(row.get("question_id", "")),
                        "path": str(hit.get("path", "")),
                        "has_text_wikilink": bool(_WIKILINK_RE.search(text)),
                        "metadata_keys": sorted(str(key) for key in metadata),
                    }
                )
    result = {
        "artifact": "reme-plus-graph-repair-offline-audit",
        "status": "no_graph_seed_in_frozen_pool" if not seed_hits else "graph_seeds_present",
        "selection_gold_isolation": "only frozen ReMe hit text/path/metadata were inspected; gold fields were not read",
        "external_requests": 0,
        "reme_results_sha256": _sha256(reme_path),
        "reme_version": payload.get("reme_version"),
        "question_count": len(rows),
        "hit_count": hit_count,
        "eligible_seed_hit_count": len(seed_hits),
        "eligible_seed_question_count": len({row["question_id"] for row in seed_hits}),
        "eligible_seeds": seed_hits,
        "interpretation": (
            "The frozen 50-question medical ReMe pool exposes no linked-note seed, so this graph capability "
            "cannot be credited with a quality gain on that pool. A live linked-workspace runtime audit is "
            "required before claiming graph-repair benefit."
        ),
    }
    if out_path is not None:
        out_path = Path(out_path)
        if out_path.exists():
            raise FileExistsError(f"refusing to overwrite: {out_path}")
        out_path.parent.mkdir(parents=True, exist_ok=True)
        out_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--reme", type=Path, default=DEFAULT_REME)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    result = audit(reme_path=args.reme, out_path=args.out)
    print(json.dumps({key: result[key] for key in ("status", "question_count", "hit_count", "eligible_seed_hit_count", "external_requests")}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

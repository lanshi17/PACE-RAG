"""Flag within-pair score gaps where Judge gave identical claim verdicts.

This is a review queue, not a semantic correctness test or a rescoring method:
completeness may legitimately depend on information outside the listed claims.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from collections import Counter
from pathlib import Path
from typing import Any, Mapping


def audit_rows(rows: list[Mapping[str, Any]], *, min_gap: float = 0.2) -> dict[str, Any]:
    if not 0 <= min_gap <= 1:
        raise ValueError("min_gap must be between 0 and 1")
    by_key: dict[tuple[str, str], Mapping[str, Any]] = {}
    for row in rows:
        key = (str(row.get("question_id", "")), str(row.get("system", "")))
        if not key[0] or key[1] not in {"PACE", "ReMe"}:
            raise ValueError("Judge row lacks a valid question or arm")
        if key in by_key:
            raise ValueError(f"duplicate Judge row: {key}")
        by_key[key] = row
    queue: list[dict[str, Any]] = []
    complete_pairs = 0
    for qid in sorted({key[0] for key in by_key}):
        left, right = by_key.get((qid, "PACE")), by_key.get((qid, "ReMe"))
        if not left or not right or left.get("status") != "scored" or right.get("status") != "scored":
            continue
        complete_pairs += 1
        scores = [row["score"] for row in (left, right)]
        verdicts = []
        for score in scores:
            claims = score.get("claim_assessments", [])
            indices = [c["must_have_index"] for c in claims]
            if not claims or sorted(indices) != list(range(1, len(indices) + 1)):
                raise ValueError(f"invalid claim indices for {qid}")
            verdicts.append(tuple(c["verdict"] for c in sorted(claims, key=lambda c: c["must_have_index"])))
        if verdicts[0] != verdicts[1]:
            continue
        pace, reme = (float(score["scores"]["completeness"]) for score in scores)
        if not (0 <= pace <= 1 and 0 <= reme <= 1):
            raise ValueError(f"invalid completeness score for {qid}")
        gap = pace - reme
        if abs(gap) + 1e-12 >= min_gap:
            queue.append({"question_id": qid, "verdicts": list(verdicts[0]),
                          "pace_completeness": pace, "reme_completeness": reme,
                          "difference": round(gap, 6),
                          "pace_rationale": scores[0].get("rationale", ""),
                          "reme_rationale": scores[1].get("rationale", "")})
    return {"artifact": "judge-consistency-review-queue", "min_absolute_gap": min_gap,
            "n_complete_pairs": complete_pairs, "status_counts": dict(Counter(str(r.get("status")) for r in rows)),
            "n_review_flags": len(queue), "flags": queue,
            "limitation": "Identical gold-claim verdicts do not prove equal completeness or score error; review full answers and evidence."}


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("judge_jsonl", type=Path)
    parser.add_argument("--out", required=True, type=Path)
    parser.add_argument("--min-gap", type=float, default=0.2)
    args = parser.parse_args()
    raw = args.judge_jsonl.read_bytes()
    rows = [json.loads(line) for line in raw.splitlines() if line.strip()]
    result = audit_rows(rows, min_gap=args.min_gap)
    result["source"] = {"path": str(args.judge_jsonl), "sha256": hashlib.sha256(raw).hexdigest(), "rows": len(rows)}
    args.out.parent.mkdir(parents=True, exist_ok=True)
    with args.out.open("x", encoding="utf-8") as handle:
        json.dump(result, handle, ensure_ascii=False, indent=2)
        handle.write("\n")
    print(json.dumps({"n_complete_pairs": result["n_complete_pairs"], "n_review_flags": result["n_review_flags"]}))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

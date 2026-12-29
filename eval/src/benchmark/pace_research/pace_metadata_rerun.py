"""DATA-01：带原文元数据的 50 题离线重跑与影响对比（零模型请求）。"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from collections import Counter
from datetime import datetime
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

REPO = Path(__file__).resolve().parents[4]
if str(REPO) not in sys.path:
    sys.path.insert(0, str(REPO))

from benchmark.pace_research.pace_eval import (  # noqa: E402
    ARMS,
    DEFAULT_POOL_CACHE,
    DEFAULT_SNAPSHOT,
    K,
    MMR_LAMBDA,
    MAX_PER_SOURCE,
    TOKEN_BUDGET,
    build_candidates,
    select_for_arm,
)
from benchmark.pace_research.pace_offline import (  # noqa: E402
    comparison_requested,
    required_roles_for,
)
from benchmark.pace_research.pool_cache import load_pool_inputs_cached  # noqa: E402
from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row  # noqa: E402
from benchmark.pace_research.snapshot_wide_candidates import DEFAULT_DATASET  # noqa: E402
from prenatal_rag.evidence.metadata import load_metadata  # noqa: E402
from prenatal_rag.evidence.pace_package import build_package_from_selection  # noqa: E402

DEFAULT_METADATA = REPO / "eval/src/benchmark/results/pace_research/data/pace-data01-20261029-v1"
DEFAULT_BASELINE = REPO / "eval/src/benchmark/results/pace_research/eval/pace-eval01c-20261029-v1/offline-plan.jsonl"


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def run(*, out_dir: Path, metadata_dir: Path, baseline: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True, exist_ok=True)
    rows = [
        json.loads(line)
        for line in (DEFAULT_SNAPSHOT / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    rows = [row for row in rows if row.get("vector", {}).get("ranking")]
    questions = {
        q["question_id"]: q for q in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))
    }
    inputs, cache_status = load_pool_inputs_cached(DEFAULT_POOL_CACHE)
    metadata = load_metadata(metadata_dir)
    from prenatal_rag.evidence.joint_selection import ComparisonRequirement

    comparison_requirements = {
        gid: ComparisonRequirement(
            groups={gid: tuple(sorted(sides))}, relations_verified=verified, basis=reason
        )
        for gid, (sides, verified, reason) in metadata.comparison_requirements().items()
    }
    base = {
        (rec["question_id"], rec["arm"]): rec
        for rec in (
            json.loads(line)
            for line in baseline.read_text(encoding="utf-8").splitlines()
            if line.strip()
        )
    }
    records: list[dict[str, Any]] = []
    for row in sorted(rows, key=lambda item: item["question_id"]):
        qid = row["question_id"]
        question = questions[qid]
        fused, sources = fuse_row(row)
        pool = eligible_pool(fused, inputs.vectors, sources)
        candidates = build_candidates(
            question, pool=pool, anchor_text=inputs.anchor_text, metadata=metadata
        )
        required = required_roles_for(question)
        wants_comparison = comparison_requested(question)
        group_id = metadata.comparison_group_for_question(qid)
        for arm in ARMS:
            selection, meta = select_for_arm(
                arm,
                candidates,
                required_roles=required,
                vectors=inputs.vectors,
                comparison_requested_flag=wants_comparison or bool(group_id),
                comparison_requirement=comparison_requirements.get(group_id),
                k=K,
                token_budget=TOKEN_BUDGET,
                max_per_source=MAX_PER_SOURCE,
                mmr_lambda=MMR_LAMBDA,
            )
            package = build_package_from_selection(
                question=str(question["question"]), selection=selection
            )
            prev = base[(qid, arm)]
            anchors = [int(item.anchor_id) for item in package.items]
            records.append(
                {
                    "question_id": qid,
                    "arm": arm,
                    "selected_anchors": anchors,
                    "n_selected": package.n_items,
                    "evidence_block_tokens": package.evidence_block_tokens,
                    "within_budget": package.budget["within_budget"],
                    "roles_labeled": sum(
                        1
                        for item in package.items
                        if item.role_status == "reviewed_verified"
                    ),
                    "role_status_counts": dict(
                        Counter(item.role_status for item in package.items)
                    ),
                    "version_status_counts": dict(
                        Counter(item.version_status for item in package.items)
                    ),
                    "comparison_status": package.comparison["status"],
                    "changed_vs_baseline": set(anchors) != set(prev["selected_anchors"]),
                    "order_changed_vs_baseline": anchors != prev["selected_anchors"],
                    "n_added": len(set(anchors) - set(prev["selected_anchors"])),
                    "n_removed": len(set(prev["selected_anchors"]) - set(anchors)),
                }
            )
    version_totals: Counter = Counter()
    version_unit_totals: Counter = Counter()
    role_totals: Counter = Counter()
    for record in records:
        version_totals.update(record["version_status_counts"])
        version_unit_totals.update(record["version_status_counts"].keys())
        role_totals.update(record["role_status_counts"])

    (out_dir / "per_question.jsonl").write_text(
        "\n".join(json.dumps(record, ensure_ascii=False) for record in records) + "\n",
        encoding="utf-8",
    )
    summary = {
        "artifact": "pace_metadata_rerun",
        "metadata_version": metadata.version,
        "pool_cache_status": cache_status,
        "n_records": len(records),
        "n_changed": sum(1 for r in records if r["changed_vs_baseline"]),
        "n_order_changed": sum(1 for r in records if r["order_changed_vs_baseline"]),
        "changed_by_arm": {
            arm: sum(1 for r in records if r["arm"] == arm and r["changed_vs_baseline"])
            for arm in ARMS
        },
        "n_role_labeled": sum(1 for r in records if r["roles_labeled"]),
        "mean_evidence_tokens": round(
            sum(r["evidence_block_tokens"] for r in records) / len(records), 1
        ),
        "max_evidence_tokens": max(r["evidence_block_tokens"] for r in records),
        "version_status_counts": dict(version_totals),
        "version_status_unit_counts": dict(version_unit_totals),
        "version_status_entries": sum(version_totals.values()),
        "n_selected_entries": sum(r["n_selected"] for r in records),
        "role_status_counts": dict(role_totals),
        "comparison_status_counts": dict(Counter(r["comparison_status"] for r in records)),
        "all_within_budget": all(r["within_budget"] for r in records),
    }
    (out_dir / "summary.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    manifest = {
        "artifact": "pace_metadata_rerun_manifest",
        "created_at": datetime.now(ZoneInfo("Asia/Shanghai")).isoformat(timespec="seconds"),
        "metadata_dir": str(metadata_dir),
        "metadata_files": {
            name: _sha(metadata_dir / name)
            for name in ("anchor-metadata.jsonl", "relations.jsonl", "source-catalog.jsonl", "coverage.json")
            if (metadata_dir / name).is_file()
        },
        "baseline_sha256": _sha(baseline),
        "outputs": {
            "per_question.jsonl": _sha(out_dir / "per_question.jsonl"),
            "summary.json": _sha(out_dir / "summary.json"),
        },
        "external_model_requests": 0,
    }
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"summary": summary, "manifest": manifest}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="带原文元数据的 50 题离线重跑")
    parser.add_argument("--out", type=Path, default=DEFAULT_METADATA)
    parser.add_argument("--metadata", type=Path, default=DEFAULT_METADATA)
    parser.add_argument("--baseline", type=Path, default=DEFAULT_BASELINE)
    args = parser.parse_args(argv)
    result = run(out_dir=args.out, metadata_dir=args.metadata, baseline=args.baseline)
    print(json.dumps(result["summary"], ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

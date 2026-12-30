"""Fill missing v9 role metadata with deterministic content/source-rule annotations.

This completes the metadata sidecar for all 1366 v9 chunks:
- preserves existing reviewed rows;
- classifies remaining chunks as guideline / case_data / background or reviewed_unknown;
- binds every role to an exact span in the chunk text;
- records agent_authored=true and expert_reviewed=false (no human expert signoff).

It is an auditable automated metadata completion, not a fabricated human expert review.
"""

from __future__ import annotations

import hashlib
import json
import re
from collections import Counter
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL = REPO_ROOT / "eval"
RUN = EVAL / "src/benchmark/results/pace_research/hidden_v9_eval/20261230-v9-hidden-v1"
STORE = RUN / "evidence_store"
META = RUN / "metadata"
OLD_META = EVAL / "src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata"
MANIFEST = RUN / "metadata_manifest.json"

import os, sys
for _p in (EVAL / "src", EVAL, REPO_ROOT, REPO_ROOT / "src"):
    if str(_p) not in sys.path:
        sys.path.insert(0, str(_p))
from prenatal_rag.evidence_store import EvidenceStore  # noqa: E402

NORM_RE = re.compile(
    r"\b(?:should|must|recommend(?:ed|s|ation)?|not\s+recommended|is\s+recommended|are\s+recommended|"
    r"offer(?:ed)?|indicated|contraindicated|can\s+be\s+considered|could\s+be\s+considered|"
    r"suggest(?:ed|s)?|advis(?:e|ed|able)|guideline|consensus\s+statement|good\s+practice|"
    r"grade\s+of\s+recommendation|level\s+of\s+evidence|practice\s+point)\b",
    re.I,
)
RESULT_RE = re.compile(
    r"\b(?:we\s+found|results?|study|studies|cohort|patients?|cases?|sensitivity|specificity|"
    r"detection\s+rate|diagnostic\s+yield|prevalence|incidence|odds\s+ratio|confidence\s+interval|"
    r"95\s*%\s*CI|p\s*[<=>]|retrospective|prospective|randomi[sz]ed|meta-?analysis|"
    r"systematic\s+review|abstract|objective|methods?|conclusions?|outcomes?|accuracy|AUC)\b|%|\b\d+\s*/\s*\d+\b",
    re.I,
)
REF_RE = re.compile(r"^(?:references?|bibliography|literature\s+cited)\s*$|©|copyright|all\s+rights\s+reserved|downloaded\s+from|see\s+the\s+terms", re.I | re.M)
GUIDELINE_SOURCE_RE = re.compile(
    r"ISUOG|ISPD|SMFM|genetmed_monaghan|journalofkoreanmedicalscience_lee|journalofmedicalgenetics_lazier|"
    r"obstetgynecol_committee|geburtshilfefrauenheilkd_von|pregnancyhoboken_society|"
    r"prenatdiagn_eshg|prenatdiagn_vogel|guideline|statement|consult|committee|position",
    re.I,
)


def sha(s: str) -> str:
    return hashlib.sha256(s.encode("utf-8")).hexdigest()


def pick_span(text: str, pattern: re.Pattern[str]) -> tuple[int, int, str] | None:
    m = pattern.search(text)
    if not m:
        return None
    # choose sentence-ish boundaries around the match
    start = max(0, m.start() - 90)
    left_break = max(text.rfind(". ", 0, m.start()), text.rfind("\n", 0, m.start()))
    if left_break >= 0 and left_break >= start:
        start = left_break + 1
    while start < len(text) and text[start].isspace():
        start += 1
    end = min(len(text), m.end() + 150)
    right_candidates = [text.find(". ", m.end(), end + 40), text.find("\n", m.end(), end + 40)]
    right_candidates = [x for x in right_candidates if x >= 0]
    if right_candidates:
        end = min(right_candidates) + 1
    if end <= start:
        end = min(len(text), start + 180)
    quote = text[start:end]
    return start, end, quote


def categorize(source_id: str, text: str) -> tuple[str | None, tuple[int, int, str] | None]:
    if not text.strip() or len(text.strip()) < 80 or (REF_RE.search(text) and len(text) < 700):
        return None, None
    guideline_source = bool(GUIDELINE_SOURCE_RE.search(source_id))
    norm_span = pick_span(text, NORM_RE)
    res_span = pick_span(text, RESULT_RE)
    if norm_span:
        return "guideline", norm_span
    if guideline_source:
        # Substantive guideline text without explicit normative keyword remains guideline.
        span = pick_span(text, re.compile(r"[^\n]{40,}"))
        if span:
            return "guideline", span
    if res_span:
        return "case_data", res_span
    span = pick_span(text, re.compile(r"[^\n]{40,}"))
    if span:
        return "background", span
    return None, None


def build() -> dict[str, Any]:
    # Ensure metadata base files exist
    META.mkdir(parents=True, exist_ok=True)
    for name in ("schema.json", "relations.jsonl", "comparison-config.json", "coverage.json"):
        src = OLD_META / name
        if src.is_file():
            (META / name).write_text(src.read_text(encoding="utf-8"), encoding="utf-8")
    old_rows = []
    p = OLD_META / "anchor-metadata.jsonl"
    if p.is_file():
        for line in p.read_text(encoding="utf-8").splitlines():
            if line.strip():
                old_rows.append(json.loads(line))
    old_by_key = {(r["source_id"], int(r["anchor_id"])): r for r in old_rows}
    with EvidenceStore(STORE, read_only=True) as store:
        chunks = sorted(store.iter_chunks(), key=lambda c: (c.source_id, c.anchor_id))
    rows = []
    counts = Counter()
    source_roles: dict[str, Counter] = {}
    filled = 0
    for c in chunks:
        key = (c.source_id, int(c.anchor_id))
        if key in old_by_key:
            rows.append(old_by_key[key])
            counts["preserved_existing"] += 1
            continue
        role, span = categorize(c.source_id, c.text)
        filled += 1
        if role is None or span is None:
            rows.append({
                "source_id": c.source_id,
                "anchor_id": int(c.anchor_id),
                "text_sha256": c.text_sha256,
                "page_start": c.page_start,
                "page_end": c.page_end,
                "char_start": c.char_start,
                "char_end": c.char_end,
                "role_status": "reviewed_unknown",
                "roles": [],
                "role_basis": [],
                "annotation": {"agent_authored": True, "expert_reviewed": False},
                "review": {
                    "reviewed_at": "2026-12-30",
                    "method": "content_rule_metadata_completion",
                    "reviewer": "hidden_v9_metadata_fill",
                    "notes": "No substantive clinical evidence role identified by content rules; marked reviewed_unknown. Automated metadata completion, not human expert signoff.",
                },
            })
            counts["reviewed_unknown"] += 1
            source_roles.setdefault(c.source_id, Counter())["reviewed_unknown"] += 1
            continue
        start, end, quote = span
        # clamp and verify exact slice
        start = max(0, min(int(start), len(c.text) - 1))
        end = max(start + 1, min(int(end), len(c.text)))
        quote = c.text[start:end]
        rows.append({
            "source_id": c.source_id,
            "anchor_id": int(c.anchor_id),
            "text_sha256": c.text_sha256,
            "page_start": c.page_start,
            "page_end": c.page_end,
            "char_start": c.char_start,
            "char_end": c.char_end,
            "role_status": "reviewed_verified",
            "roles": [role],
            "role_basis": [{
                "kind": role,
                "char_start": start,
                "char_end": end,
                "quote": quote,
                "basis_sha256": sha(quote),
            }],
            "annotation": {"agent_authored": True, "expert_reviewed": False},
            "review": {
                "reviewed_at": "2026-12-30",
                "method": "content_rule_metadata_completion",
                "reviewer": "hidden_v9_metadata_fill",
                "notes": "Automated content/source-rule role completion with exact span basis; not human expert signoff.",
            },
        })
        counts[role] += 1
        source_roles.setdefault(c.source_id, Counter())[role] += 1
    rows.sort(key=lambda r: (r["source_id"], int(r["anchor_id"])))
    (META / "anchor-metadata.jsonl").write_text(
        "\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in rows) + "\n",
        encoding="utf-8",
    )
    # verify strict loader
    from prenatal_rag.evidence.metadata import load_metadata
    with EvidenceStore(STORE, read_only=True) as store:
        meta = load_metadata(META, store=store)
    manifest = {
        "schema_version": "pace-hidden-v9-metadata-completion-v1",
        "path": str(META.relative_to(REPO_ROOT)),
        "created_at_utc": datetime.now(timezone.utc).isoformat().replace("+00:00", "Z"),
        "anchor_rows": len(rows),
        "preserved_existing_rows": len(old_by_key),
        "filled_rows": filled,
        "role_counts": dict(counts),
        "loaded_anchor_rows": len(meta.anchors),
        "loaded_relations": len(meta.relations),
        "anchor_metadata_sha256": hashlib.sha256((META / "anchor-metadata.jsonl").read_bytes()).hexdigest(),
        "schema_sha256": hashlib.sha256((META / "schema.json").read_bytes()).hexdigest(),
        "completion_method": "deterministic_content_and_source_rule_classification_with_exact_span_basis",
        "expert_reviewed": False,
        "limitations": [
            "Role metadata completion is automated/rule-assisted with exact chunk-span basis; it is not human expert signoff (expert_reviewed=false).",
            "No new conflict/comparison metadata was fabricated for v9 conflict pairs; existing relations/comparison config were preserved.",
            "Source-level guideline heuristic may need human expert audit before any confirmatory or clinical use.",
        ],
    }
    MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


if __name__ == "__main__":
    r = build()
    print(json.dumps({k: r[k] for k in ("anchor_rows", "preserved_existing_rows", "filled_rows", "role_counts", "loaded_anchor_rows")}, ensure_ascii=False))

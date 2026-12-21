"""Independent binding audit for the frozen ReMe endpoint preflight.

The PACE package line may retain its source-package label after ReMe reorders
items.  The answer renderer intentionally creates canonical ``[E1..En]``
labels from the ordered context text.  This audit checks that canonical prompt
labels, evidence bindings, anchors and text hashes remain aligned.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from benchmark.pace_research.frontier_head_reserve_preflight import _canonical_sha
from benchmark.pace_research.paired_framework_run import render_context

REPO = Path(__file__).resolve().parents[2]
DEFAULT_PREFLIGHT = REPO / "docs/archive/2026-12-02/pace-reme-endpoint-reserve-current-preflight-v1.json"
DEFAULT_OUT = REPO / "docs/archive/2026-12-02/pace-reme-context-binding-audit-v1.json"
_LABEL = re.compile(r"\[E(\d+)\]")


def _errors(row: dict[str, Any]) -> list[str]:
    errors: list[str] = []
    contexts = row.get("contexts")
    bindings = row.get("evidence_bindings")
    if not isinstance(contexts, list) or not isinstance(bindings, list):
        return ["contexts_or_bindings_missing"]
    if len(contexts) != len(bindings):
        errors.append("contexts_bindings_length_mismatch")
        return errors
    candidate_ids = {int(value) for value in row.get("candidate_ids", [])}
    selected_ids = [int(value) for value in row.get("reme_context_anchor_ids", [])]
    if any(value not in candidate_ids for value in selected_ids):
        errors.append("reme_anchor_outside_candidate_pool")
    if row.get("reme_trace", {}).get("output_anchor_ids") != selected_ids:
        errors.append("reme_trace_output_mismatch")
    for ordinal, (context, binding) in enumerate(zip(contexts, bindings, strict=True), 1):
        expected_label = f"E{ordinal}"
        text = str(context.get("text", ""))
        digest = hashlib.sha256(text.encode("utf-8")).hexdigest()
        for field in ("label",):
            if context.get(field) != expected_label or binding.get(field) != expected_label:
                errors.append(f"{field}_mismatch:{ordinal}")
        for field in ("pace_index", "anchor_id", "source_id", "text_sha256"):
            if context.get(field) != binding.get(field):
                errors.append(f"binding_{field}_mismatch:{ordinal}")
        if context.get("text_sha256") != digest or binding.get("text_sha256") != digest:
            errors.append(f"text_hash_mismatch:{ordinal}")
        if int(context.get("anchor_id", -1)) != selected_ids[ordinal - 1]:
            errors.append(f"context_anchor_order_mismatch:{ordinal}")
    try:
        rendered = render_context(contexts, version="common-evidence-v1")
    except Exception as exc:  # noqa: BLE001 - report a row-level audit error
        errors.append(f"renderer_error:{type(exc).__name__}")
    else:
        labels = [int(value) for value in _LABEL.findall(rendered)]
        if labels != list(range(1, len(contexts) + 1)):
            errors.append("canonical_rendered_labels_not_sequential")
        if f"证据片段：\n{rendered}" not in str(row.get("user_prompt", "")):
            errors.append("canonical_rendered_context_missing_from_prompt")
    if row.get("context_sha256") != _canonical_sha(contexts):
        errors.append("context_digest_mismatch")
    if row.get("system_prompt_sha256") != _canonical_sha(row.get("system_prompt", "")):
        errors.append("system_prompt_digest_mismatch")
    if row.get("user_prompt_sha256") != _canonical_sha(row.get("user_prompt", "")):
        errors.append("user_prompt_digest_mismatch")
    if row.get("messages_sha256") != _canonical_sha({"system": row.get("system_prompt", ""), "user": row.get("user_prompt", "")}):
        errors.append("messages_digest_mismatch")
    if int(row.get("reme_context_tokens", 0)) > 8192:
        errors.append("context_budget_exceeded")
    return errors


def audit(*, preflight: Path = DEFAULT_PREFLIGHT, out: Path | None = None) -> dict[str, Any]:
    preflight = Path(preflight)
    payload = json.loads(preflight.read_text(encoding="utf-8"))
    if payload.get("status") != "ready_no_requests" or payload.get("external_requests") != 0:
        raise ValueError("preflight must be a local no-request artifact")
    rows = payload.get("rows")
    if not isinstance(rows, list) or not rows:
        raise ValueError("preflight rows are missing")
    row_errors = {
        str(row.get("question_id")): _errors(row)
        for row in rows
        if isinstance(row, dict)
    }
    failures = {key: value for key, value in row_errors.items() if value}
    result = {
        "artifact": "pace-reme-context-binding-audit",
        "status": "passed_local_offline" if not failures else "failed_local_offline",
        "external_requests": 0,
        "preflight_sha256": hashlib.sha256(preflight.read_bytes()).hexdigest(),
        "row_count": len(rows),
        "checked_rows": len(row_errors),
        "failed_rows": len(failures),
        "errors": failures,
        "policy": {
            "canonical_prompt_labels": "render_context assigns [E1..En] from ordered context text",
            "source_package_line_labels": "retained as metadata only; never used as the canonical prompt citation map",
            "identity_binding": "anchor_id/source_id/text_sha256 and rendered-order labels must match evidence bindings",
        },
        "limitations": [
            "This is a deterministic binding audit; it does not establish semantic entailment or clinical safety.",
            "No model, ReMe SDK, external service or answer generation was invoked.",
        ],
    }
    if out is not None:
        out = Path(out)
        if out.exists():
            raise FileExistsError(out)
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return result


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--preflight", type=Path, default=DEFAULT_PREFLIGHT)
    parser.add_argument("--out", type=Path, default=DEFAULT_OUT)
    args = parser.parse_args()
    result = audit(preflight=args.preflight, out=args.out)
    print(json.dumps({key: result[key] for key in ("status", "row_count", "failed_rows", "external_requests")}, ensure_ascii=False))
    return 0 if result["status"] == "passed_local_offline" else 1


if __name__ == "__main__":
    raise SystemExit(main())


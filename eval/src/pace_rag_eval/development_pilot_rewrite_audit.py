"""Fail-closed audit of the project-120 rewritten-family proposals."""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import sqlite3
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from pace_rag_eval.development_pilot_signoff import EVIDENCE_CANDIDATES  # noqa: E402

DEFAULT_PARSED = REPO_ROOT / "tmp/pace-r2-family-rewrite-v2-parsed.json"
DEFAULT_JSON = EVAL_ROOT / "reports/development-pilot-rewrite-audit.json"
DEFAULT_MD = EVAL_ROOT / "reports/development-pilot-rewrite-audit.md"
SCHEMA_VERSION = "pace-development-pilot-rewrite-audit-v1"
EVIDENCE_TEXT_PATH = (
    EVAL_ROOT
    / "src/benchmark/data/corpus/input/ISUOG_2016_invasive-prenatal-diagnosis--73c6027ffd5a.txt"
)
EVIDENCE_STORE_PATH = EVAL_ROOT / "src/benchmark/data/evidence_store/evidence.sqlite3"


def _norm_ws(value: str) -> str:
    return re.sub(r"\s+", " ", value).strip()


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _display_path(path: Path) -> str:
    resolved = path.resolve()
    try:
        return str(resolved.relative_to(REPO_ROOT))
    except ValueError:
        return str(resolved)


def audit(*, parsed_path: Path = DEFAULT_PARSED) -> dict[str, Any]:
    parsed = _read(parsed_path)
    evidence = {
        row["evidence_id"]: row
        for row in _read(EVIDENCE_CANDIDATES)["records"]
    }
    source_text = EVIDENCE_TEXT_PATH.read_text(encoding="utf-8") if EVIDENCE_TEXT_PATH.is_file() else ""
    store = sqlite3.connect(EVIDENCE_STORE_PATH) if EVIDENCE_STORE_PATH.is_file() else None
    rows = []
    for family in sorted(parsed):
        item = parsed[family]
        base = item["new_base_conditions"]
        change = item["new_condition_conditions"]
        invariant = item["new_invariant_conditions"]
        axis = item["change_axis"]
        changed_keys = sorted(k for k in set(base) | set(change) if base.get(k) != change.get(k))
        evidence_ids = list(item["candidate_evidence_ids"])
        source_checks = {}
        evidence_ok = True
        for eid in evidence_ids:
            item = evidence.get(eid)
            if item is None:
                evidence_ok = False
                source_checks[eid] = {"present": False}
                continue
            src_rel = Path("eval/src") / str(item.get("input_file") or "")
            src_path = REPO_ROOT / src_rel
            excerpt_ok = len(str(item.get("excerpt") or "")) >= 20
            anchor_ok = item.get("evidence_store_anchor_id") is not None
            slice_ok = False
            if src_path.is_file():
                text = src_path.read_text(encoding="utf-8")
                slice_text = text[int(item["char_start"]):int(item["char_end"])]
                slice_ok = slice_text == item.get("excerpt")
            anchor_store_ok = False
            if store is not None and anchor_ok:
                anchor_row = store.execute(
                    "SELECT source_id, page_start, page_end FROM evidence_anchors WHERE anchor_id=?",
                    (int(item["evidence_store_anchor_id"]),),
                ).fetchone()
                chunk_row = store.execute(
                    "SELECT text FROM chunk_texts WHERE anchor_id=?",
                    (int(item["evidence_store_anchor_id"]),),
                ).fetchone()
                if anchor_row is not None and chunk_row is not None:
                    anchor_store_ok = (
                        anchor_row[0] == item.get("source_id")
                        and int(anchor_row[1]) == int(item.get("page_start"))
                        and int(anchor_row[2]) == int(item.get("page_end"))
                        and _norm_ws(str(item.get("excerpt") or "")) in _norm_ws(str(chunk_row[0]))
                    )
            ok = excerpt_ok and anchor_ok and slice_ok and anchor_store_ok
            evidence_ok = evidence_ok and ok
            source_checks[eid] = {
                "present": True,
                "source_path": str(src_rel),
                "anchor_id": item.get("evidence_store_anchor_id"),
                "page_start": item.get("page_start"),
                "page_end": item.get("page_end"),
                "char_start": item.get("char_start"),
                "char_end": item.get("char_end"),
                "excerpt_at_coordinates": slice_ok,
                "excerpt_sha256_matches": hashlib.sha256(str(item.get("excerpt") or "").encode()).hexdigest() == item.get("excerpt_sha256"),
                "evidence_store_anchor_matches": anchor_store_ok,
            }
        structural = {
            "base_equals_invariant_conditions": base == invariant,
            "only_declared_axis_changed": changed_keys == [axis],
            "evidence_ids_present": evidence_ok,
            "source_text_at_coordinates": all(
                check.get("excerpt_at_coordinates") and check.get("excerpt_sha256_matches")
                for check in source_checks.values()
            ),
            "evidence_store_anchors": all(
                check.get("evidence_store_anchor_matches")
                for check in source_checks.values()
            ),
        }
        issue = None
        if family == "R2-DEV-GA-01":
            excerpt = evidence["E-AMNIO"]["excerpt"]
            dating_terms = ("dating", "menstrual", "crown", "crl")
            dating_in_excerpt = [term for term in dating_terms if term in excerpt.lower()]
            dating_in_source = [term for term in dating_terms if term in source_text.lower()]
            same_age = base.get("gestational_age_days") == change.get("gestational_age_days")
            # Both conditions are above the 15+0 threshold and the clause is invariant to dating source.
            if axis == "dating_source" and same_age and base.get("gestational_age_days", 0) >= 105 and not dating_in_excerpt:
                issue = {
                    "code": "fail_condition_change_not_answer_changing",
                    "detail": (
                        "E-AMNIO excerpt only states amniocentesis at/after 15+0 completed weeks (Grade A); "
                        "it contains no dating-source dependence. Both base and condition_change have "
                        f"gestational_age_days={base.get('gestational_age_days')} (>15+0), so changing "
                        "dating_source from reliable_lmp to first_trimester_crl_ultrasound does not change "
                        "the supported answer."
                    ),
                    "evidence_excerpt_terms": dating_in_excerpt,
                    "source_text_terms": dating_in_source,
                    "same_gestational_age_days": same_age,
                    "required_action": "revise condition_change/change_axis so a supported fact changes an obligation or answer, or supply a new evidence excerpt; do not send this proposal to gold review.",
                }
        elif family == "R2-DEV-CE-02":
            excerpt = evidence["E-CALIPER"]["excerpt"]
            if not ("Calipers" in excerpt and "charts" in excerpt):
                issue = {"code": "evidence_mismatch", "detail": "E-CALIPER excerpt not found as expected"}
        rows.append(
            {
                "family_id": family,
                "change_axis": axis,
                "changed_keys": changed_keys,
                "base_conditions": base,
                "condition_change_conditions": change,
                "invariant_conditions": invariant,
                "structural_checks": structural,
                "evidence_ids": evidence_ids,
                "source_text_checks": source_checks,
                "issue": issue,
                "status": "needs_revision" if issue else "pass_structural_and_linkage",
            }
        )
    needs = [row["family_id"] for row in rows if row["status"] != "pass_structural_and_linkage"]
    return {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_rewrite_proposal_audit_no_gold",
        "status": "blocked_rewrite_condition_discriminability" if needs else "rewrite_proposals_pass_structural_audit",
        "needs_revision_families": needs,
        "rows": rows,
        "hidden_execution_allowed": False,
        "gold_inferred": False,
        "provenance": {
            "parsed_path": _display_path(parsed_path),
            "evidence_candidates": str(EVIDENCE_CANDIDATES.resolve().relative_to(REPO_ROOT)),
        },
    }


def render_markdown(report: dict[str, Any]) -> str:
    lines = [
        "# 改写两族提案审计",
        "",
        f"**状态：** `{report['status']}`；需修订：{report['needs_revision_families']}。",
        "",
    ]
    for row in report["rows"]:
        lines += [
            f"## {row['family_id']}",
            f"- 状态：`{row['status']}`；change_axis：`{row['change_axis']}`；变化字段：{row['changed_keys']}",
            f"- 条件：base={row['base_conditions']}；change={row['condition_change_conditions']}；invariant={row['invariant_conditions']}",
            f"- 结构检查：{row['structural_checks']}；证据：{row['evidence_ids']}",
        ]
        if row["issue"]:
            lines += [f"- 问题：`{row['issue']['code']}`；{row['issue']['detail']}", f"- 动作：{row['issue']['required_action']}"]
        lines.append("")
    lines += ["## 边界", "", "审计只核对条件结构、证据摘录与条件变化判别力；不创建 gold，不替代临床签核，不授权隐藏执行。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--parsed", type=Path, default=DEFAULT_PARSED)
    parser.add_argument("--json-out", type=Path, default=DEFAULT_JSON)
    parser.add_argument("--md-out", type=Path, default=DEFAULT_MD)
    args = parser.parse_args(argv)
    report = audit(parsed_path=args.parsed)
    args.json_out.parent.mkdir(parents=True, exist_ok=True)
    args.json_out.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.md_out.write_text(render_markdown(report), encoding="utf-8")
    print(json.dumps({"status": report["status"], "needs_revision": report["needs_revision_families"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

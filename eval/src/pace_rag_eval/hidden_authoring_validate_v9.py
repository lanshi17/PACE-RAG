"""Fail-closed validation for externally custodian-authored v9 hidden questions.

The repository does not author hidden questions.  This validator consumes an
external custodian-authored JSON file, checks it against the predeclared v9
60-family roster/frame, v9 source constraints, and the frozen exposure key
registry, and emits a report.  Without a submission it records a pending
0/180 authoring state and never opens hidden execution.
"""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from pace_rag_eval.hidden_candidate_frame_exposure_lock_v9 import build_exposure

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
ROSTER = R / "hidden-roster-predeclaration-v9.json"
FRAME = R / "hidden-candidate-frame-v9.json"
ALLOCATION = EVAL_DIR / "src/benchmark/qa/dataset/pace_conditions_v1/hidden_allocation.json"
V9_MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v2/corpus_manifest.json"
OUT_JSON = R / "hidden-authoring-validation-v9.json"
OUT_MD = R / "hidden-authoring-validation-v9.md"
VARIANTS = ("base", "condition_change", "invariant_control")
SCHEMA = "pace-hidden-authoring-validation-v9"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _text_key(text: str) -> str:
    return hashlib.sha256("".join(str(text).split()).lower().encode()).hexdigest()


def _allowed_sources(frame_row: dict[str, Any]) -> set[str]:
    return set(frame_row.get("candidate_sources") or [])


def _is_conflict_requirement(value: str | None) -> bool:
    return bool(value and str(value).startswith("two_sided_true_conflict_pair"))


def validate(submission_path: Path | None) -> dict[str, Any]:
    roster = _read(ROSTER)
    frame = _read(FRAME)
    allocation = _read(ALLOCATION)
    manifest = _read(V9_MANIFEST)
    source_docs = {d["source_id"]: d for d in manifest["documents"] if d.get("status") == "ok"}
    exposure = build_exposure()
    exposed_keys = exposure["keys"]
    exposed_sources = set(exposure["exposed_source_ids"])
    frame_by_family = {r["family"]: r for r in frame["rows"]}
    expected_families = {s["predeclared_family_id"]: s for s in roster["slots"]}
    planned_ids = sorted(f"{fid}-{i:02d}" for fid in expected_families for i in (1, 2, 3))
    diagnostics: list[str] = []
    authored_families = 0
    authored_questions = 0
    if submission_path is None or not submission_path.is_file():
        diagnostics.append("external hidden authoring submission not provided; 0/60 families and 0/180 questions authored")
        return {
            "schema_version": SCHEMA,
            "scope": "fail_closed_external_hidden_authoring_validation_no_repo_authored_questions",
            "status": "pending_external_custodian_authoring_0_of_180",
            "submission_provided": False,
            "planned_family_count": 60,
            "planned_question_count": 180,
            "authored_family_count": 0,
            "authored_question_count": 0,
            "checks": {
                "submission_present": False,
                "all_60_families_present": False,
                "all_180_unique_question_ids_present": False,
                "all_variants_complete": False,
                "sources_within_predeclared_frame": False,
                "sources_in_v9_manifest": False,
                "no_exposure_text_key_collisions": False,
                "no_within_hidden_duplicate_texts": False,
                "conflict_slots_have_clean_two_sided_sources": False,
            },
            "diagnostics": diagnostics,
            "planned_question_ids_sha256": hashlib.sha256(json.dumps(planned_ids, separators=(",", ":")).encode()).hexdigest(),
            "exposure_registry": {
                "keys_sha256": exposure["keys_sha256"],
                "exposed_text_count": exposure["exposed_text_count"],
                "exposed_source_count": len(exposed_sources),
            },
            "gold_frozen": False,
            "hidden_execution_allowed": False,
        }
    submission = _read(submission_path)
    families = submission.get("families") if isinstance(submission, dict) else None
    if not isinstance(families, list):
        raise ValueError("submission must contain a families list")
    seen_families = set()
    hidden_texts: dict[str, str] = {}
    question_ids: set[str] = set()
    checks_sources = True
    checks_manifest = True
    checks_conflict = True
    checks_variants = True
    checks_exposure = True
    checks_duplicate = True
    for fam in families:
        if not isinstance(fam, dict):
            diagnostics.append("family entry is not an object")
            continue
        fid = fam.get("family_id")
        if fid not in expected_families:
            diagnostics.append(f"unknown hidden family id: {fid}")
            continue
        if fid in seen_families:
            diagnostics.append(f"duplicate hidden family id: {fid}")
            continue
        seen_families.add(fid)
        authored_families += 1
        frame_row = frame_by_family[fid]
        expected_slot = expected_families[fid]
        if fam.get("coverage_dimension") != expected_slot["coverage_dimension"] or fam.get("task_id") != expected_slot["task_id"]:
            diagnostics.append(f"{fid}: coverage_dimension/task_id mismatch")
        allowed = _allowed_sources(frame_row)
        sources = fam.get("source_evidence_ids")
        if not isinstance(sources, list) or not sources or any(s not in allowed for s in sources):
            checks_sources = False
            diagnostics.append(f"{fid}: source_evidence_ids outside predeclared candidate sources {sorted(allowed)}")
        if not isinstance(sources, list) or any(s not in source_docs for s in sources):
            checks_manifest = False
            diagnostics.append(f"{fid}: source_evidence_ids missing from v9 manifest")
        if _is_conflict_requirement(frame_row.get("source_requirement")):
            if not isinstance(sources, list) or len(set(sources)) != 2:
                checks_conflict = False
                diagnostics.append(f"{fid}: conflict family must reference exactly two distinct predeclared sources")
            if any(s in exposed_sources for s in (sources or [])):
                checks_conflict = False
                diagnostics.append(f"{fid}: conflict source is exposed in development/supplementary families")
        variants = fam.get("variants")
        if not isinstance(variants, dict) or set(variants) != set(VARIANTS):
            checks_variants = False
            diagnostics.append(f"{fid}: must provide exactly base/condition_change/invariant_control variants")
            continue
        fam_texts = []
        for vt in VARIANTS:
            v = variants[vt]
            if not isinstance(v, dict) or not isinstance(v.get("question"), str) or not v["question"].strip():
                checks_variants = False
                diagnostics.append(f"{fid}/{vt}: empty question")
                continue
            qid = v.get("question_id") or f"{fid}-{VARIANTS.index(vt) + 1:02d}"
            if qid in question_ids:
                checks_duplicate = False
                diagnostics.append(f"duplicate question id: {qid}")
            question_ids.add(qid)
            authored_questions += 1
            if not isinstance(v.get("known_conditions"), dict) or not isinstance(v.get("required_obligations"), list) or not isinstance(v.get("forbidden_assertions"), list):
                checks_variants = False
                diagnostics.append(f"{fid}/{vt}: missing known_conditions/required_obligations/forbidden_assertions")
            if not isinstance(v.get("source_evidence_ids"), list) or not v.get("source_evidence_ids"):
                # source ids may be supplied at family level; keep family-level as authoritative only if omitted
                pass
            tk = _text_key(v["question"])
            if ("text:" + tk) in exposed_keys or ("text:" + tk) in hidden_texts:
                checks_exposure = False
                diagnostics.append(f"{fid}/{vt}: normalized question text collision with exposure registry or hidden set")
            hidden_texts["text:" + tk] = qid
            fam_texts.append(tk)
        if len(fam_texts) != 3 or len(set(fam_texts)) != 3:
            checks_duplicate = False
            diagnostics.append(f"{fid}: variant questions are not distinct")
    checks = {
        "submission_present": True,
        "all_60_families_present": len(seen_families) == 60,
        "all_180_unique_question_ids_present": len(question_ids) == 180 and authored_questions == 180,
        "all_variants_complete": checks_variants and authored_questions == 180,
        "sources_within_predeclared_frame": checks_sources,
        "sources_in_v9_manifest": checks_manifest,
        "no_exposure_text_key_collisions": checks_exposure,
        "no_within_hidden_duplicate_texts": checks_duplicate,
        "conflict_slots_have_clean_two_sided_sources": checks_conflict,
    }
    ready = all(checks.values())
    status = "all_60_families_180_questions_validated_for_independent_review" if ready else "authoring_submission_incomplete_or_invalid"
    return {
        "schema_version": SCHEMA,
        "scope": "fail_closed_external_hidden_authoring_validation_no_repo_authored_questions",
        "status": status,
        "submission_provided": True,
        "submission_sha256": hashlib.sha256(submission_path.read_bytes()).hexdigest(),
        "planned_family_count": 60,
        "planned_question_count": 180,
        "authored_family_count": authored_families,
        "authored_question_count": authored_questions,
        "checks": checks,
        "diagnostics": diagnostics[:200],
        "diagnostic_count": len(diagnostics),
        "planned_question_ids_sha256": hashlib.sha256(json.dumps(planned_ids, separators=(",", ":")).encode()).hexdigest(),
        "exposure_registry": {
            "keys_sha256": exposure["keys_sha256"],
            "exposed_text_count": exposure["exposed_text_count"],
            "exposed_source_count": len(exposed_sources),
        },
        "gold_frozen": False,
        "hidden_execution_allowed": False,
    }


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# v9 隐藏题外部编写校验",
        "",
        f"**状态：** `{r['status']}`；作者数 {r['authored_family_count']}/60 族，{r['authored_question_count']}/180 题；`gold_frozen=false`、`hidden_execution_allowed=false`。",
        "",
        "## 检查",
        "",
    ]
    for k, v in r["checks"].items():
        lines.append(f"- `{k}`: `{v}`")
    lines += ["", "## 诊断", ""]
    lines += [f"- {d}" for d in r.get("diagnostics", [])[:20]] or ["- 无"]
    lines += [
        "",
        "## 边界",
        "",
        "- 本校验器不编写隐藏题、不推断 gold；仅接受独立保管者在仓库外编写的提交文件并做结构化/暴露键校验。",
        "- 即使校验通过，仍需独立双审、仲裁、gold 冻结与临床/统计签核后才能打开隐藏执行门。",
        "",
    ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--submission", type=Path, default=None)
    parser.add_argument("--out", type=Path, default=OUT_JSON)
    parser.add_argument("--md-out", type=Path, default=OUT_MD)
    args = parser.parse_args(argv)
    r = validate(args.submission)
    args.out.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    args.md_out.write_text(render_md(r), encoding="utf-8")
    print(json.dumps({"status": r["status"], "families": r["authored_family_count"], "questions": r["authored_question_count"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

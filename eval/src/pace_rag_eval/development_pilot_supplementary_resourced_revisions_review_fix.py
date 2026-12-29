"""Corrected-evidence A/B review for 6 of the 8 revised families.

The first v1 revision review projects 148/149 were uploaded with the old v1
evidence locator file; reviewers therefore did not see the revised page quotes
for these 6 families.  GA-03/GA-04 evidence did not materially change and keep
their 148/149 result; these 6 need a corrected-locator review.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmark.qa import label_studio_review as ls  # noqa: E402
from pace_rag_eval.development_pilot_supplementary_resourced_double_review_package import build_config  # noqa: E402

REVISIONS = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-revisions-v1.json"
EVIDENCE = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-revisions-evidence-v1.json"
FAMILIES = ("R2-DEV-CE-05", "R2-DEV-CE-06", "R2-DEV-GA-06", "R2-DEV-PM-05", "R2-DEV-PM-06", "R2-DEV-UN-04")
OUT_A = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-revisions-review-fix-a-tasks.json"
OUT_B = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-revisions-review-fix-b-tasks.json"
OUT_XML = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-revisions-review-fix.xml"
OUT_PACKAGE = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-revisions-review-fix-package.json"
TITLES = {
    "A": "PACE R2 开发试标｜补充族修订稿来源补正双审 A（18 题）",
    "B": "PACE R2 开发试标｜补充族修订稿来源补正双审 B（18 题）",
}
DESCRIPTIONS = {
    "A": "仅限复核人 A。复核6个补充族修订稿（含更正后的修订来源 locator）；不生成 gold。",
    "B": "仅限独立复核人 B。独立复核6个补充族修订稿（含更正后的修订来源 locator）；不参考 A；不生成 gold。",
}
INSTRUCTIONS = "\n".join([
    "本任务复核6个补充族修订稿（每族 base/condition_change/invariant_control，共18题）；source_evidence_text为修订后的正确页码/引文与修订原因。",
    "请核对：1) 题面与冻结来源locator/quote一致；2) base与invariant语义等价；3) condition_change只改一个来源支持事实并翻转答案/义务；4) 是否符合coverage_dimension；5) 必需义务、禁止断言与评分口径。",
    "必填：scope_validity、required_obligations、forbidden_assertions、change_axis_judgment、decision_basis、uncertainty_reason；minutes可选。",
    "请不参考另一复核人；不填写姓名或账号；提交后不回改。",
])


def _pretty(v: Any) -> bytes:
    return (json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_tasks(tag: str) -> list[dict[str, Any]]:
    revisions = json.loads(REVISIONS.read_text(encoding="utf-8"))
    evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))["by_family"]
    by_fam = {f["family_id"]: f for f in revisions["families"]}
    tasks = []
    for fid in FAMILIES:
        fam = by_fam[fid]
        locs = evidence.get(fid)
        if not locs:
            raise ValueError(f"missing revised evidence for {fid}")
        for v in fam["variants"]:
            code = f"rw-rev2fix-{fid.replace('R2-DEV-','').lower()}-{v['variant_type']}-{tag.lower()}-01"
            source_text = json.dumps({
                "source_evidence_ids": fam["source_evidence_ids"],
                "reference_kind": fam["reference_kind"],
                "intended_change_axis": fam["intended_change_axis"],
                "axis_changed_from_proposal": fam["axis_changed_from_proposal"],
                "axis_changed_reason": fam.get("axis_changed_reason"),
                "revision_reason": fam["revision_reason"],
                "source_locators": locs,
            }, ensure_ascii=False, indent=2, sort_keys=True)
            tasks.append({"data": {
                "worksheet_code": code,
                "family_id": fid,
                "variant_type": v["variant_type"],
                "question": v["question"],
                "conditions_text": json.dumps(v["known_conditions"], ensure_ascii=False, sort_keys=True),
                "source_evidence_text": source_text,
                "instructions_text": INSTRUCTIONS,
            }})
    if len(tasks) != 18:
        raise ValueError("expected 18 corrected-review tasks per reviewer")
    return tasks


def write_local_package() -> dict[str, Any]:
    tasks_a = build_tasks("A")
    tasks_b = build_tasks("B")
    config = build_config()
    ls._validate_config(config)
    OUT_A.write_text(json.dumps(tasks_a, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    OUT_B.write_text(json.dumps(tasks_b, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    OUT_XML.write_text(config, encoding="utf-8")
    pkg = {
        "schema_version": "pace-dev-pilot-supplementary-resourced-revisions-review-fix-package",
        "scope": "development_only_revision_corrected_evidence_a_b_package",
        "status": "local_package_ready_pending_upload_and_a_b_review",
        "families": 6,
        "variants_per_reviewer": 18,
        "files": {
            "tasks_a": str(OUT_A.relative_to(REPO_ROOT)),
            "tasks_b": str(OUT_B.relative_to(REPO_ROOT)),
            "label_config": str(OUT_XML.relative_to(REPO_ROOT)),
        },
        "hashes": {
            "tasks_a_sha256": hashlib.sha256(OUT_A.read_bytes()).hexdigest(),
            "tasks_b_sha256": hashlib.sha256(OUT_B.read_bytes()).hexdigest(),
            "label_config_sha256": hashlib.sha256(OUT_XML.read_bytes()).hexdigest(),
        },
        "platform_uploaded": False,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
    }
    OUT_PACKAGE.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return pkg


def upload_review(api_base: str, token: str, tag: str) -> dict[str, Any]:
    tasks = json.loads((OUT_A if tag == "A" else OUT_B).read_text(encoding="utf-8"))
    config = OUT_XML.read_text(encoding="utf-8")
    title = TITLES[tag]
    desc = DESCRIPTIONS[tag]
    ls._validate_config(config)
    query = ls.parse.urlencode({"title": title, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + query)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("Narrow title before creating corrected review batch")
    matches = [p for p in listing["results"] if p["title"] == title]
    if len(matches) > 1:
        raise ValueError("ambiguous corrected review title")
    project = matches[0] if matches else ls.create_project(api_base, token, title, desc, config, maximum_annotations=1, first_read=True)
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        meta = {
            "id": project_id, "title": title, "description": desc, "label_config": config,
            "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False,
            "show_collab_predictions": False, "show_annotation_history": False,
            "total_annotations_number": 0, "total_predictions_number": 0,
        }
        if any(details.get(k) != v for k, v in meta.items()) or details.get("expert_instruction"):
            raise ValueError("corrected review config differs or review begun")
        res = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows = res["tasks"]
        if res["total"] != len(rows) or details["task_number"] != len(rows) or any(
            t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count")
            for t in rows
        ):
            raise ValueError("incomplete or previously reviewed corrected batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks[:9])
        ls.import_tasks(api_base, token, project_id, tasks[9:])
        rows = read_back()
    if len(rows) != 18:
        raise ValueError("corrected review export must contain 18 tasks")
    expected = {t["data"]["worksheet_code"]: t["data"] for t in tasks}
    roster = {}
    for task in rows:
        d = task.get("data") or {}
        code = d.get("worksheet_code")
        if code not in expected or code in roster or ls._id(task.get("project")) != project_id or d != expected[code]:
            raise ValueError("corrected review project/task drift")
        roster[code] = ls._id(task.get("id"))
    receipt = {
        "schema_version": f"pace-dev-pilot-supplementary-resourced-revisions-review-fix-{tag.lower()}-upload-v1",
        "project_id": project_id, "tasks": 18,
        "task_id_by_worksheet_code": dict(sorted(roster.items())),
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": f"development_only_corrected_revision_review_{tag.lower()}",
        "maximum_annotations": 1, "human_labels_uploaded": 0,
        "gold_inferred": False, "hidden_execution_allowed": False,
    }
    dest = REPO_ROOT / "tmp" / f"pace-r2-supplementary-resourced-review-rev2fix-{tag.lower()}-project.json"
    ls._private_write(dest, _pretty(receipt))
    return {"project_id": project_id, "tasks": 18, "receipt": str(dest), "reviewer_path": f"/projects/{project_id}/data?labeling=1"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    pkg = write_local_package()
    out = {}
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit("Set LABEL_STUDIO_TOKEN")
        access = ls._api_token(args.api_base, token)
        for tag in ("A", "B"):
            out[tag] = upload_review(args.api_base, access, tag)
        pkg["platform_uploaded"] = True
        pkg["status"] = "platform_uploaded_pending_independent_a_b_review"
        pkg["upload_receipts"] = {tag.lower(): {"project_id": out[tag]["project_id"], "tasks": 18, "receipt": str(Path(out[tag]["receipt"]).relative_to(REPO_ROOT))} for tag in ("A", "B")}
        OUT_PACKAGE.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": pkg["status"], "uploaded": out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

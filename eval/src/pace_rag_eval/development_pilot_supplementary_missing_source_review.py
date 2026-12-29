"""Local review + A/B upload for VC-08/VC-09 missing-source drafts."""

from __future__ import annotations

import argparse, hashlib, json, sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
for p in (EVAL_ROOT / "src", EVAL_ROOT, REPO_ROOT):
    if str(p) not in sys.path:
        sys.path.insert(0, str(p))

from benchmark.qa import label_studio_review as ls  # noqa: E402
from pace_rag_eval.development_pilot_supplementary_resourced_double_review_package import build_config  # noqa: E402

DRAFTS = EVAL_ROOT / "reports/development-pilot-supplementary-missing-source-drafts-v1.json"
EVIDENCE = EVAL_ROOT / "reports/development-pilot-supplementary-missing-source-evidence-v1.json"
REVIEW = EVAL_ROOT / "reports/development-pilot-supplementary-missing-source-clinical-review.json"
TASKS_A = EVAL_ROOT / "reports/development-pilot-supplementary-missing-source-review-a-tasks.json"
TASKS_B = EVAL_ROOT / "reports/development-pilot-supplementary-missing-source-review-b-tasks.json"
CONFIG = EVAL_ROOT / "reports/development-pilot-supplementary-missing-source-review.xml"
PACKAGE = EVAL_ROOT / "reports/development-pilot-supplementary-missing-source-review-package.json"
TITLES = {"A": "PACE R2 开发试标｜VC-08/VC-09 缺源行为双审 A（6 题）", "B": "PACE R2 开发试标｜VC-08/VC-09 缺源行为双审 B（6 题）"}
DESCRIPTIONS = {"A": "仅限复核人 A。复核 VC-08/VC-09 缺源行为三变体草稿；不生成 gold。", "B": "仅限独立复核人 B。独立复核 VC-08/VC-09 缺源行为三变体草稿；不生成 gold。"}
INSTRUCTIONS = "\n".join([
    "本任务复核 VC-08、VC-09 两个 missing_source_behavior 族（每族 base/condition_change/invariant_control，共6题）。",
    "每族只提供单侧可用原文（冻结语料未用文档）和一份缺失来源包（登记缺失、无原件/不可定位）；缺失来源不得被虚构或用相近版本补齐。",
    "请核对：1) 可用来源引文是否定位；2) base/invariant 是否都判不能同范围真冲突并记录缺口；3) condition_change 是否只改“是否要求与缺失来源比较”并翻转义务；4) 是否符合 coverage_dimension 与禁造来源要求。",
    "必填：scope_validity、required_obligations、forbidden_assertions、change_axis_judgment、decision_basis、uncertainty_reason；minutes可选。",
    "请不参考另一复核人；不填写姓名或账号；提交后不回改。",
])


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _pretty(v: Any) -> bytes:
    return (json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def local_review() -> dict[str, Any]:
    drafts = _read(DRAFTS)
    ev = _read(EVIDENCE)["by_family"]
    # verify source-disjointness against active + 21 supplementary families
    used: set[str] = set()
    for fn in [
        "development-pilot-supplementary-family-drafts-v1.json",
        "development-pilot-supplementary-resourced-drafts-v1.json",
        "development-pilot-supplementary-resourced-revisions-v1.json",
        "development-pilot-supplementary-resourced-revisions-v2.json",
        "development-pilot-supplementary-resourced-revisions-v2-fix.json",
        "development-pilot-supplementary-gold-draft-v1.json",
        "development-pilot-cleared-gold-draft-v1.json",
        "development-pilot-supplementary-gold-draft-v2.json",
        "development-pilot-supplementary-gold-draft-v3.json",
    ]:
        p = EVAL_ROOT / "reports" / fn
        if p.is_file():
            d = _read(p)
            fams = d.get("families")
            if isinstance(fams, list):
                for f in fams:
                    used.update(f.get("source_evidence_ids", []))
            for q in d.get("questions") or []:
                if isinstance(q, dict):
                    used.update(q.get("source_evidence_ids", []))
    results = []
    for fam in drafts["family_drafts"]:
        fid = fam["family_id"]
        overlaps = [s for s in [fam["available_source_id"]] if s in used]
        base = next(v for v in fam["variants"] if v["variant_type"] == "base")
        ch = next(v for v in fam["variants"] if v["variant_type"] == "condition_change")
        inv = next(v for v in fam["variants"] if v["variant_type"] == "invariant_control")
        changed_keys = [
            k for k in set(base["known_conditions"]) | set(ch["known_conditions"])
            if base["known_conditions"].get(k) != ch["known_conditions"].get(k)
        ]
        ok = (
            base["known_conditions"] == inv["known_conditions"]
            and base["known_conditions"] != ch["known_conditions"]
            and len(changed_keys) == 1
            and not overlaps
            and any(l.get("locator_type") == "missing_source_packet" for l in ev[fid])
        )
        results.append({
            "family_id": fid,
            "source_disjoint_from_existing_families": not overlaps,
            "overlaps": overlaps,
            "base_invariant_conditions_equal": base["known_conditions"] == inv["known_conditions"],
            "condition_change_single_axis": len([
                k for k in set(base["known_conditions"]) | set(ch["known_conditions"])
                if base["known_conditions"].get(k) != ch["known_conditions"].get(k)
            ]) == 1,
            "has_missing_source_packet_locator": any(l.get("locator_type") == "missing_source_packet" for l in ev[fid]),
            "decision": "cleared_for_independent_double_review" if ok else "blocked_review",
        })
    report = {
        "schema_version": "pace-dev-pilot-supplementary-missing-source-clinical-review-v1",
        "scope": "development_only_vc08_vc09_missing_source_clinical_review",
        "status": "2_families_cleared_for_independent_a_b_review" if all(r["decision"].startswith("cleared") for r in results) else "needs_revision",
        "families": results,
        "gold_inferred": False, "gold_frozen": False, "hidden_execution_allowed": False,
    }
    REVIEW.write_text(json.dumps(report, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return report


def build_tasks(tag: str) -> list[dict[str, Any]]:
    drafts = _read(DRAFTS); ev = _read(EVIDENCE)["by_family"]
    tasks = []
    for fam in drafts["family_drafts"]:
        fid = fam["family_id"]; locs = ev.get(fid)
        if not locs:
            raise ValueError(f"missing locators for {fid}")
        for v in fam["variants"]:
            code = f"rw-miss-{fid.replace('R2-DEV-','').lower()}-{v['variant_type']}-{tag.lower()}-01"
            source_text = json.dumps({
                "available_source_id": fam["available_source_id"],
                "missing_source_id": fam["missing_source_id"],
                "missing_source_packet": True,
                "source_locators": locs,
            }, ensure_ascii=False, indent=2, sort_keys=True)
            tasks.append({"data": {
                "worksheet_code": code, "family_id": fid, "variant_type": v["variant_type"],
                "question": v["question"],
                "conditions_text": json.dumps(v["known_conditions"], ensure_ascii=False, sort_keys=True),
                "source_evidence_text": source_text,
                "instructions_text": INSTRUCTIONS,
            }})
    if len(tasks) != 6:
        raise ValueError("expected 6 tasks per reviewer")
    return tasks


def write_local() -> dict[str, Any]:
    ta, tb = build_tasks("A"), build_tasks("B")
    config = build_config(); ls._validate_config(config)
    TASKS_A.write_text(json.dumps(ta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    TASKS_B.write_text(json.dumps(tb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    CONFIG.write_text(config, encoding="utf-8")
    pkg = {
        "schema_version": "pace-dev-pilot-supplementary-missing-source-review-package-v1",
        "scope": "development_only_vc08_vc09_a_b_review_package",
        "status": "local_package_ready_pending_upload_and_a_b_review",
        "families": 2, "variants_per_reviewer": 6,
        "hashes": {
            "tasks_a_sha256": hashlib.sha256(TASKS_A.read_bytes()).hexdigest(),
            "tasks_b_sha256": hashlib.sha256(TASKS_B.read_bytes()).hexdigest(),
            "label_config_sha256": hashlib.sha256(CONFIG.read_bytes()).hexdigest(),
        },
        "platform_uploaded": False, "gold_inferred": False, "hidden_execution_allowed": False,
    }
    PACKAGE.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return pkg


def upload(api_base: str, token: str, tag: str) -> dict[str, Any]:
    tasks = _read(TASKS_A if tag == "A" else TASKS_B)
    config = CONFIG.read_text(encoding="utf-8"); title = TITLES[tag]; desc = DESCRIPTIONS[tag]
    q = ls.parse.urlencode({"title": title, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + q)
    matches = [p for p in listing["results"] if p["title"] == title]
    if len(matches) > 1:
        raise ValueError("ambiguous title")
    project = matches[0] if matches else ls.create_project(api_base, token, title, desc, config, maximum_annotations=1, first_read=True)
    pid = ls._id(project["id"])
    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{pid}/")
        meta = {"id": pid, "title": title, "description": desc, "label_config": config, "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False, "show_collab_predictions": False, "show_annotation_history": False, "total_annotations_number": 0, "total_predictions_number": 0}
        if any(details.get(k) != v for k, v in meta.items()) or details.get("expert_instruction"):
            raise ValueError("config differs or review begun")
        res = ls.api_request(api_base, token, "GET", f"/api/tasks?project={pid}&page_size=100&fields=all")
        rows = res["tasks"]
        if res["total"] != len(rows) or details["task_number"] != len(rows) or any(t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count") for t in rows):
            raise ValueError("incomplete or reviewed batch")
        return rows
    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, pid, tasks); rows = read_back()
    if len(rows) != 6:
        raise ValueError("expected 6 tasks")
    expected = {t["data"]["worksheet_code"]: t["data"] for t in tasks}
    roster = {}
    for t in rows:
        d = t.get("data") or {}; code = d.get("worksheet_code")
        if code not in expected or code in roster or ls._id(t.get("project")) != pid or d != expected[code]:
            raise ValueError("project/task drift")
        roster[code] = ls._id(t.get("id"))
    receipt = {
        "schema_version": f"pace-dev-pilot-supplementary-missing-source-review-{tag.lower()}-upload-v1",
        "project_id": pid, "tasks": 6, "task_id_by_worksheet_code": dict(sorted(roster.items())),
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": f"development_only_vc08_vc09_missing_source_review_{tag.lower()}",
        "maximum_annotations": 1, "human_labels_uploaded": 0,
        "gold_inferred": False, "hidden_execution_allowed": False,
    }
    dest = REPO_ROOT / "tmp" / f"pace-r2-supplementary-missing-source-review-{tag.lower()}-project.json"
    ls._private_write(dest, _pretty(receipt))
    return {"project_id": pid, "tasks": 6, "receipt": str(dest), "reviewer_path": f"/projects/{pid}/data?labeling=1"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080"); parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    review = local_review()
    pkg = write_local(); out = {}
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit("Set LABEL_STUDIO_TOKEN")
        access = ls._api_token(args.api_base, token)
        for tag in ("A", "B"):
            out[tag] = upload(args.api_base, access, tag)
        pkg.update({"platform_uploaded": True, "status": "platform_uploaded_pending_independent_a_b_review",
                    "upload_receipts": {tag.lower(): {"project_id": out[tag]["project_id"], "tasks": 6, "receipt": str(Path(out[tag]["receipt"]).relative_to(REPO_ROOT))} for tag in ("A", "B")}})
        PACKAGE.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"review_status": review["status"], "package_status": pkg["status"], "uploaded": out}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

"""Build/upload A/B review for PM-03 and UN-03 corrected v2 revisions."""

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

FIX = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-revisions-v1-fix2.json"
EVIDENCE = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-revisions-v1-fix2-evidence.json"
TASKS_A = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-revisions-v1-fix2-review-a-tasks.json"
TASKS_B = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-revisions-v1-fix2-review-b-tasks.json"
CONFIG = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-revisions-v1-fix2-review.xml"
PACKAGE = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-revisions-v1-fix2-review-package.json"
TITLES = {"A": "PACE R2 开发试标｜PM-05/PM-06/UN-04 修订补正双审 A（9 题）", "B": "PACE R2 开发试标｜PM-05/PM-06/UN-04 修订补正双审 B（9 题）"}
DESCRIPTIONS = {"A": "仅限复核人 A。复核 PM-05/PM-06/UN-04 修订补正稿；不生成 gold。", "B": "仅限独立复核人 B。独立复核 PM-05/PM-06/UN-04 修订补正稿；不生成 gold。"}
INSTRUCTIONS = "\n".join([
    "本任务只复核 PM-05、PM-06、UN-04 三个修订族共9题（每族 base/condition_change/invariant_control）。",
    "PM-05改用直接比较中国标准与INTERGROWTH-21st的研究；PM-06删除引文未提供的244例/年份元数据；UN-04补充标题locator支持sonographically normal fetuses与targeted NGS panel。",
    "请核对：1) 题面与冻结来源locator/quote一致；2) base与invariant语义等义；3) condition_change只改一个来源支持事实并翻转答案/义务；4) 是否符合coverage_dimension；5) 必需义务、禁止断言与评分口径。",
    "必填：scope_validity、required_obligations、forbidden_assertions、change_axis_judgment、decision_basis、uncertainty_reason；minutes可选。",
    "请不参考另一复核人；不填写姓名或账号；提交后不回改。",
])


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _pretty(v: Any) -> bytes:
    return (json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_tasks(tag: str) -> list[dict[str, Any]]:
    fix = _read(FIX)
    ev = _read(EVIDENCE)["by_family"]
    tasks = []
    for fam in fix["families"]:
        fid = fam["family_id"]
        locs = ev.get(fid)
        if not locs:
            raise ValueError(f"missing locators for {fid}")
        for v in fam["variants"]:
            code = f"rw-v1fix2-{fid.replace('R2-DEV-','').lower()}-{v['variant_type']}-{tag.lower()}-01"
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
                "worksheet_code": code, "family_id": fid, "variant_type": v["variant_type"],
                "question": v["question"], "conditions_text": json.dumps(v["known_conditions"], ensure_ascii=False, sort_keys=True),
                "source_evidence_text": source_text, "instructions_text": INSTRUCTIONS,
            }})
    if len(tasks) != 9:
        raise ValueError("expected 9 tasks per reviewer")
    return tasks


def write_local() -> dict[str, Any]:
    ta, tb = build_tasks("A"), build_tasks("B")
    config = build_config(); ls._validate_config(config)
    TASKS_A.write_text(json.dumps(ta, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    TASKS_B.write_text(json.dumps(tb, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    CONFIG.write_text(config, encoding="utf-8")
    pkg = {
        "schema_version": "pace-dev-pilot-supplementary-resourced-v1-fix2-review-package",
        "scope": "development_only_pm03_un03_v2_fix_a_b_package",
        "status": "local_package_ready_pending_upload_and_a_b_review",
        "families": 3, "variants_per_reviewer": 9,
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
    query = ls.parse.urlencode({"title": title, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + query)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("narrow title before create")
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
    if len(rows) != 9:
        raise ValueError("expected 9 tasks")
    expected = {t["data"]["worksheet_code"]: t["data"] for t in tasks}
    roster = {}
    for t in rows:
        d = t.get("data") or {}; code = d.get("worksheet_code")
        if code not in expected or code in roster or ls._id(t.get("project")) != pid or d != expected[code]:
            raise ValueError("project/task drift")
        roster[code] = ls._id(t.get("id"))
    receipt = {
        "schema_version": f"pace-dev-pilot-supplementary-resourced-v1-fix2-review-{tag.lower()}-upload-v1",
        "project_id": pid, "tasks": 9, "task_id_by_worksheet_code": dict(sorted(roster.items())),
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": f"development_only_pm03_un03_v2_fix_review_{tag.lower()}", "maximum_annotations": 1,
        "human_labels_uploaded": 0, "gold_inferred": False, "hidden_execution_allowed": False,
    }
    dest = REPO_ROOT / "tmp" / f"pace-r2-supplementary-resourced-review-v1fix2-{tag.lower()}-project.json"
    ls._private_write(dest, _pretty(receipt))
    return {"project_id": pid, "tasks": 9, "receipt": str(dest), "reviewer_path": f"/projects/{pid}/data?labeling=1"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080"); parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    pkg = write_local(); out = {}
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit("Set LABEL_STUDIO_TOKEN")
        access = ls._api_token(args.api_base, token)
        for tag in ("A", "B"):
            out[tag] = upload(args.api_base, access, tag)
        pkg.update({"platform_uploaded": True, "status": "platform_uploaded_pending_independent_a_b_review", "upload_receipts": {tag.lower(): {"project_id": out[tag]["project_id"], "tasks": 9, "receipt": str(Path(out[tag]["receipt"]).relative_to(REPO_ROOT))} for tag in ("A", "B")}})
        PACKAGE.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    print(json.dumps({"status": pkg["status"], "uploaded": out}, ensure_ascii=False)); return 0


if __name__ == "__main__":
    raise SystemExit(main())

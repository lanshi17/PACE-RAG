"""Second fix: VC-06 invariant_control only (project 162 flagged)."""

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
from pace_rag_eval.development_pilot_supplementary_gold_review import build_config, INSTRUCTIONS  # noqa: E402

DRAFT = EVAL_ROOT / "reports/development-pilot-supplementary-gold-draft-v2-fix.json"
OUT = EVAL_ROOT / "reports/development-pilot-supplementary-gold-draft-v2-fix2.json"
TASKS = EVAL_ROOT / "reports/development-pilot-supplementary-gold-review-v2-fix2-tasks.json"
CONFIG = EVAL_ROOT / "reports/development-pilot-supplementary-gold-review-v2-fix2.xml"
PKG = EVAL_ROOT / "reports/development-pilot-supplementary-gold-review-v2-fix2-package.json"
TITLE = "PACE R2 开发试标｜VC-06 invariant gold 复核补正（1 题）"
DESCRIPTION = "仅限指定复核人。复核 VC-06 invariant_control gold 量表第二次补正；不覆盖 canonical v7。"
RECEIPT = REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-v2-fix2-project.json"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _pretty(v: Any) -> bytes:
    return (json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_fixed() -> dict[str, Any]:
    draft = _read(DRAFT)
    q = next(q for q in draft["questions"] if q["family_id"] == "R2-DEV-VC-06" and q["variant_type"] == "invariant_control")
    nq = dict(q)
    nq["required_obligations"] = [
        "本题为不变控制：与base同条件（nt_population_scope=general_screening_population），比较孤立NT 3.0–3.4 mm队列与条件给定的一般筛查人群/低资源NT筛查背景",
        "Jing 2025第1页标题支持孤立NT 3.0–3.4 mm队列的存在；Sucaldito 2025第2页支持低资源设置下NT筛查及其敏感性局限",
        "一般人群范围由题设条件给出，不将其作为引文独立结论断言",
        "结论：范围差异，非同范围真冲突；不声称定量冲突或等效结论",
    ]
    nq["forbidden_assertions"] = [
        "不得改变比较对象范围",
        "不得判为同范围真冲突",
        "不得虚构未给出的定量效应量或队列内部对照结果",
        "不得声称引文独立定义了“一般人群NT-alone筛查”结论",
    ]
    nq["invariant_obligations"] = ["比较对象范围与条件不变，答案稳定为范围差异"]
    nq["caveats"] = [
        "General-population scope comes from the stated condition; Jing p.1 title only supports the isolated NT 3.0–3.4 mm cohort, Sucaldito p.2 supports low-resource NT screening/limited sensitivity. Do not present general-population NT-alone screening as a quote-level finding."
    ]
    nq["clinical_notes"] = "Draft rubric fixed after project 162 review. " + " ".join(nq["caveats"])
    return {
        "schema_version": "pace-dev-pilot-supplementary-gold-draft-v2-fix2",
        "status": "1_question_vc06_invariant_gold_rubric_fixed_pending_gold_review",
        "scope": "development_only_supplementary_gold_draft_v2_fix2_not_canonical",
        "family_count": 1, "question_count": 1,
        "questions": [nq],
        "gold_inferred": True, "gold_frozen": False, "canonical_modified": False, "hidden_execution_allowed": False,
        "provenance": {"draft_sha256": hashlib.sha256(DRAFT.read_bytes()).hexdigest()},
    }


def build_task(q: dict[str, Any]) -> dict[str, Any]:
    rubric = {
        "required_obligations": q["required_obligations"],
        "forbidden_assertions": q["forbidden_assertions"],
        "conditional_change_obligations": q["conditional_change_obligations"],
        "invariant_obligations": q["invariant_obligations"],
        "clinical_notes": q["clinical_notes"],
        "caveats": q["caveats"],
    }
    return {"data": {
        "worksheet_code": "rw-goldrev2fix2-vc-06-invariant_control-01",
        "family_id": "R2-DEV-VC-06", "variant_type": "invariant_control",
        "question": q["question"],
        "conditions_text": json.dumps(q["known_conditions"], ensure_ascii=False, sort_keys=True),
        "rubric_text": json.dumps(rubric, ensure_ascii=False, indent=2, sort_keys=True),
        "source_locators_text": json.dumps({
            "draft_question_id": q["draft_question_id"],
            "source_evidence_ids": q["source_evidence_ids"],
            "source_locators": q["source_locators"],
        }, ensure_ascii=False, indent=2, sort_keys=True),
        "instructions_text": INSTRUCTIONS,
    }}


def write_local() -> tuple[dict[str, Any], dict[str, Any]]:
    fixed = build_fixed()
    OUT.write_text(json.dumps(fixed, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    task = build_task(fixed["questions"][0])
    config = build_config(); ls._validate_config(config)
    TASKS.write_text(json.dumps([task], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    CONFIG.write_text(config, encoding="utf-8")
    pkg = {
        "schema_version": "pace-dev-pilot-supplementary-gold-review-v2-fix2-package",
        "scope": "development_only_vc06_invariant_gold_review_fix2",
        "status": "local_package_ready_pending_upload_and_gold_review",
        "families": 1, "questions": 1,
        "hashes": {"tasks_sha256": hashlib.sha256(TASKS.read_bytes()).hexdigest(), "label_config_sha256": hashlib.sha256(CONFIG.read_bytes()).hexdigest()},
        "platform_uploaded": False, "gold_inferred": True, "gold_frozen": False, "hidden_execution_allowed": False,
    }
    PKG.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return fixed, pkg


def upload(api_base: str, token: str) -> dict[str, Any]:
    fixed, pkg = write_local()
    tasks = _read(TASKS); config = CONFIG.read_text(encoding="utf-8")
    q = ls.parse.urlencode({"title": TITLE, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + q)
    matches = [p for p in listing["results"] if p["title"] == TITLE]
    if len(matches) > 1:
        raise ValueError("ambiguous title")
    project = matches[0] if matches else ls.create_project(api_base, token, TITLE, DESCRIPTION, config, maximum_annotations=1, first_read=True)
    pid = ls._id(project["id"])
    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{pid}/")
        meta = {"id": pid, "title": TITLE, "description": DESCRIPTION, "label_config": config, "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False, "show_collab_predictions": False, "show_annotation_history": False, "total_annotations_number": 0, "total_predictions_number": 0}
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
    if len(rows) != 1 or rows[0].get("data") != tasks[0]["data"] or ls._id(rows[0].get("project")) != pid:
        raise ValueError("project/task drift")
    receipt = {
        "schema_version": "pace-dev-pilot-supplementary-gold-review-v2-fix2-upload-v1",
        "project_id": pid, "tasks": 1,
        "task_id_by_worksheet_code": {tasks[0]["data"]["worksheet_code"]: ls._id(rows[0].get("id"))},
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": "development_only_vc06_invariant_gold_review_fix2", "maximum_annotations": 1,
        "human_labels_uploaded": 0, "gold_inferred": True, "gold_frozen": False, "hidden_execution_allowed": False,
    }
    ls._private_write(RECEIPT, _pretty(receipt))
    pkg.update({"platform_uploaded": True, "status": "platform_uploaded_pending_gold_review", "project_id": pid, "receipt": str(RECEIPT.relative_to(REPO_ROOT))})
    PKG.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return {"project_id": pid, "tasks": 1, "receipt": str(RECEIPT), "reviewer_path": f"/projects/{pid}/data?labeling=1"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080"); parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit("Set LABEL_STUDIO_TOKEN")
        out = upload(args.api_base, ls._api_token(args.api_base, token))
    else:
        _, pkg = write_local(); out = {"status": pkg["status"], "questions": 1}
    print(json.dumps(out, ensure_ascii=False)); return 0


if __name__ == "__main__":
    raise SystemExit(main())

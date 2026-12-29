"""Fix PM-06 invariant gold rubric (project 165 flagged) and upload single-question review."""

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

DRAFT = EVAL_ROOT / "reports/development-pilot-supplementary-gold-draft-v3.json"
OUT = EVAL_ROOT / "reports/development-pilot-supplementary-gold-draft-v3-fix.json"
TASKS = EVAL_ROOT / "reports/development-pilot-supplementary-gold-review-v3-fix-tasks.json"
CONFIG = EVAL_ROOT / "reports/development-pilot-supplementary-gold-review-v3-fix.xml"
PKG = EVAL_ROOT / "reports/development-pilot-supplementary-gold-review-v3-fix-package.json"
TITLE = "PACE R2 开发试标｜PM-06 invariant gold 复核补正（1 题）"
DESCRIPTION = "仅限指定复核人。复核 PM-06 invariant_control gold 量表补正；不覆盖 canonical v7。"
RECEIPT = REPO_ROOT / "tmp/pace-r2-supplementary-gold-review-v3-fix-project.json"


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _pretty(v: Any) -> bytes:
    return (json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_fixed() -> dict[str, Any]:
    draft = _read(DRAFT)
    q = next(q for q in draft["questions"] if q["family_id"] == "R2-DEV-PM-06" and q["variant_type"] == "invariant_control")
    nq = dict(q)
    nq["required_obligations"] = [
        "本题为不变控制：条件为 report_reference_compatibility=us_phenotype_and_exome_integrated（外显子测序结果与孕期/产后超声表型共同用于结构异常评估）",
        "引用第1页标题与摘要：Integrating Prenatal Exome Sequencing and Ultrasonographic Fetal Phenotyping；详细表型在孕期及产后进行，变异按HPO术语与超声所见相关性优先级排序",
        "结论：属于该研究整合方法路径；不引入样本量、诊断率或队列外推",
    ]
    nq["forbidden_assertions"] = [
        "不得声称共同使用不属于整合路径",
        "不得虚构引文未给的样本量、诊断率或孕周",
        "不得将整合结论扩展到非结构异常人群或近亲婚配队列以外已验证",
    ]
    nq["invariant_obligations"] = ["整合方法条件与判断保持不变，答案稳定为属于整合路径；义务自包含、不依赖不可见题面文本"]
    nq["caveats"] = [
        "Self-contained invariant obligations: base conditions restated explicitly (no implicit reference to base text). Quote is title + abstract only; do not assert sample size, yield, gestational window or consanguineous-cohort generalizability."
    ]
    nq["clinical_notes"] = "Draft rubric fixed after project 165 review. " + " ".join(nq["caveats"])
    return {
        "schema_version": "pace-dev-pilot-supplementary-gold-draft-v3-fix",
        "status": "1_question_pm06_invariant_gold_rubric_fixed_pending_gold_review",
        "scope": "development_only_supplementary_gold_draft_v3_fix_not_canonical",
        "family_count": 1, "question_count": 1, "questions": [nq],
        "gold_inferred": True, "gold_frozen": False, "canonical_modified": False, "hidden_execution_allowed": False,
        "provenance": {"draft_sha256": hashlib.sha256(DRAFT.read_bytes()).hexdigest()},
    }


def build_task(q: dict[str, Any]) -> dict[str, Any]:
    rubric = {
        "required_obligations": q["required_obligations"],
        "forbidden_assertions": q["forbidden_assertions"],
        "conditional_change_obligations": q["conditional_change_obligations"],
        "invariant_obligations": q["invariant_obligations"],
        "clinical_notes": q["clinical_notes"], "caveats": q["caveats"],
    }
    return {"data": {
        "worksheet_code": "rw-goldrev3fix-pm-06-invariant_control-01",
        "family_id": "R2-DEV-PM-06", "variant_type": "invariant_control",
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
    fixed = build_fixed(); OUT.write_text(json.dumps(fixed, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    task = build_task(fixed["questions"][0]); config = build_config(); ls._validate_config(config)
    TASKS.write_text(json.dumps([task], ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    CONFIG.write_text(config, encoding="utf-8")
    pkg = {
        "schema_version": "pace-dev-pilot-supplementary-gold-review-v3-fix-package",
        "scope": "development_only_pm06_invariant_gold_review_fix",
        "status": "local_package_ready_pending_upload_and_gold_review",
        "families": 1, "questions": 1,
        "hashes": {"tasks_sha256": hashlib.sha256(TASKS.read_bytes()).hexdigest(), "label_config_sha256": hashlib.sha256(CONFIG.read_bytes()).hexdigest()},
        "platform_uploaded": False, "gold_inferred": True, "gold_frozen": False, "hidden_execution_allowed": False,
    }
    PKG.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return fixed, pkg


def upload(api_base: str, token: str) -> dict[str, Any]:
    _, pkg = write_local(); tasks = _read(TASKS); config = CONFIG.read_text(encoding="utf-8")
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
        "schema_version": "pace-dev-pilot-supplementary-gold-review-v3-fix-upload-v1",
        "project_id": pid, "tasks": 1,
        "task_id_by_worksheet_code": {tasks[0]["data"]["worksheet_code"]: ls._id(rows[0].get("id"))},
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": "development_only_pm06_invariant_gold_review_fix", "maximum_annotations": 1,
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

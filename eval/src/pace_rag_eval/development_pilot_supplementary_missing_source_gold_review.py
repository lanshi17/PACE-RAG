"""Build and upload gold-rubric review for VC-08/VC-09 missing-source gold draft."""

from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
for _path in (EVAL_ROOT / "src", EVAL_ROOT, REPO_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from benchmark.qa import label_studio_review as ls  # noqa: E402
from pace_rag_eval.development_pilot_supplementary_gold_review import build_config  # noqa: E402

DRAFT = EVAL_ROOT / "reports/development-pilot-supplementary-missing-source-gold-draft-v1.json"
TASKS_OUT = EVAL_ROOT / "reports/development-pilot-supplementary-missing-source-gold-review-tasks.json"
CONFIG_OUT = EVAL_ROOT / "reports/development-pilot-supplementary-missing-source-gold-review.xml"
PACKAGE_OUT = EVAL_ROOT / "reports/development-pilot-supplementary-missing-source-gold-review-package.json"
TITLE = "PACE R2 开发试标｜VC-08/VC-09 缺源行为 gold 量表复核（6 题）"
DESCRIPTION = "仅限指定复核人。复核 VC-08/VC-09 缺源行为共6题 gold 量表草稿；不覆盖 canonical v7，不授权隐藏执行。"
INSTRUCTIONS = "\n".join([
    "本任务复核 VC-08、VC-09 两个 missing_source_behavior 开发族共6题的 gold 量表草稿。",
    "每题给出题面、条件、草稿 rubric（required_obligations、forbidden_assertions、conditional_change/invariant obligations）及冻结来源 locator（单侧可用题名级 locator + 缺失来源包登记）。",
    "请逐题核对：1) 必需义务是否完整且不超出题名级引文与缺失包登记；2) 禁止断言是否防止虚构缺失来源或外推结果；3) condition_change/invariant obligations 是否与条件变化一致；4) 是否明确标注证据缺口；5) 是否可进入最终 gold signoff。",
    "必填：rubric_decision（通过/需修改/拒绝）、required_obligations_review、forbidden_assertions_review、conditional_invariant_alignment、source_support_assessment、decision_basis、uncertainty_reason；minutes 可选。",
    "不填写姓名或账号；整题一次提交，不回改。",
])
RECEIPT = REPO_ROOT / "tmp/pace-r2-supplementary-missing-source-gold-review-project.json"


def _read(path: Path) -> Any:
    return json.loads(path.read_text(encoding="utf-8"))


def _pretty(v: Any) -> bytes:
    return (json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_tasks() -> list[dict[str, Any]]:
    draft = _read(DRAFT)
    tasks = []
    for q in draft["questions"]:
        fid = q["family_id"]
        code = f"rw-goldmiss-{fid.lower().replace('r2-dev-', '')}-{q['variant_type']}-01"
        rubric = {
            "required_obligations": q["required_obligations"],
            "forbidden_assertions": q["forbidden_assertions"],
            "conditional_change_obligations": q["conditional_change_obligations"],
            "invariant_obligations": q["invariant_obligations"],
            "clinical_notes": q["clinical_notes"],
            "caveats": q["caveats"],
        }
        tasks.append({"data": {
            "worksheet_code": code,
            "family_id": fid,
            "variant_type": q["variant_type"],
            "question": q["question"],
            "conditions_text": json.dumps(q["known_conditions"], ensure_ascii=False, sort_keys=True),
            "rubric_text": json.dumps(rubric, ensure_ascii=False, indent=2, sort_keys=True),
            "source_locators_text": json.dumps({
                "draft_question_id": q["draft_question_id"],
                "source_evidence_ids": q["source_evidence_ids"],
                "source_locators": q["source_locators"],
            }, ensure_ascii=False, indent=2, sort_keys=True),
            "instructions_text": INSTRUCTIONS,
        }})
    if len(tasks) != 6 or len({t["data"]["worksheet_code"] for t in tasks}) != 6:
        raise ValueError("expected 6 unique missing-source gold review tasks")
    ls._validate_config(build_config())
    return tasks


def write_local() -> tuple[list[dict[str, Any]], dict[str, Any]]:
    tasks = build_tasks()
    config = build_config()
    TASKS_OUT.write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    CONFIG_OUT.write_text(config, encoding="utf-8")
    pkg = {
        "schema_version": "pace-dev-pilot-supplementary-missing-source-gold-review-package",
        "scope": "development_only_vc08_vc09_missing_source_gold_review_package",
        "status": "local_package_ready_pending_upload_and_gold_review",
        "families": 2,
        "questions": 6,
        "hashes": {
            "tasks_sha256": hashlib.sha256(TASKS_OUT.read_bytes()).hexdigest(),
            "label_config_sha256": hashlib.sha256(CONFIG_OUT.read_bytes()).hexdigest(),
        },
        "platform_uploaded": False,
        "gold_inferred": True,
        "gold_frozen": False,
        "hidden_execution_allowed": False,
    }
    PACKAGE_OUT.write_text(json.dumps(pkg, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return tasks, pkg


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    tasks, pkg = write_local()
    print(json.dumps({"status": pkg["status"], "questions": len(tasks), "title": TITLE}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

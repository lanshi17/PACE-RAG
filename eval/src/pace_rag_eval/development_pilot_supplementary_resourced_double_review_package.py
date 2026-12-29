"""Build local independent double-review A/B task packages for the 19 re-sourced families."""

from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
DRAFTS = EVAL_DIR / "reports/development-pilot-supplementary-resourced-drafts-v1.json"
EVIDENCE = EVAL_DIR / "reports/development-pilot-supplementary-resourced-evidence-v1.json"
OUT_A = EVAL_DIR / "reports/development-pilot-supplementary-resourced-double-review-a-tasks.json"
OUT_B = EVAL_DIR / "reports/development-pilot-supplementary-resourced-double-review-b-tasks.json"
OUT_XML = EVAL_DIR / "reports/development-pilot-supplementary-resourced-double-review.xml"
OUT_MANIFEST = EVAL_DIR / "reports/development-pilot-supplementary-resourced-double-review-package.json"
RECEIPTS = {
    "A": REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-a-project.json",
    "B": REPO_ROOT / "tmp/pace-r2-supplementary-resourced-review-b-project.json",
}
SCHEMA_VERSION = "pace-dev-pilot-supplementary-resourced-double-review-package-v1"
INSTRUCTIONS = "\n".join([
    "本任务对19个重新选源补充开发族的三变体题面做独立复核（每族 base/condition_change/invariant_control）。",
    "请对每题核对：1) 题面与冻结来源 locator/quote 是否一致；2) base与invariant是否等义；3) condition_change是否只改一个来源支持事实并翻转答案/义务；",
    "4) 题面是否符合相应coverage_dimension；5) 必需义务、禁止断言与评分口径。",
    "必填：scope_validity、required_obligations、forbidden_assertions、change_axis_judgment、decision_basis、uncertainty_reason；minutes可选。",
    "请不参考另一复核人；不填写姓名或账号；提交后不回改。",
])


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 补充开发族重新选源独立双审"/>
  <Text name="instructions" value="$instructions_text"/>
  <Text name="worksheet_code" value="$worksheet_code"/>
  <Text name="family_id" value="$family_id"/>
  <Text name="variant_type" value="$variant_type"/>
  <Text name="question" value="$question"/>
  <Text name="conditions_text" value="$conditions_text"/>
  <Text name="source_evidence_text" value="$source_evidence_text"/>
  <TextArea name="scope_validity" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="required_obligations" toName="worksheet_code" rows="5" editable="true" required="true"/>
  <TextArea name="forbidden_assertions" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="change_axis_judgment" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="decision_basis" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="uncertainty_reason" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="worksheet_code" rows="1" editable="true" required="false"/>
</View>"""


def build_package() -> dict[str, Any]:
    drafts = json.loads(DRAFTS.read_text(encoding="utf-8"))
    evidence = json.loads(EVIDENCE.read_text(encoding="utf-8"))
    if len(drafts["families"]) != 19:
        raise ValueError("expected 19 resourced families")
    tasks_a = []
    tasks_b = []
    mapping = {}
    for fam in drafts["families"]:
        locs = evidence["by_family"].get(fam["family_id"])
        if not locs:
            raise ValueError(f"{fam['family_id']}: missing source evidence locators")
        for v in fam["variants"]:
            base = {
                "family_id": fam["family_id"],
                "variant_type": v["variant_type"],
                "question": v["question"],
                "conditions_text": json.dumps(v["known_conditions"], ensure_ascii=False, sort_keys=True),
                "source_evidence_text": json.dumps(
                    {
                        "source_evidence_ids": fam["source_evidence_ids"],
                        "reference_kind": fam["reference_kind"],
                        "intended_change_axis": fam["intended_change_axis"],
                        "axis_changed_from_proposal": fam["axis_changed_from_proposal"],
                        "source_locators": locs,
                    },
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                ),
                "instructions_text": INSTRUCTIONS,
            }
            for tag, tasks in (("a", tasks_a), ("b", tasks_b)):
                code = f"rw-{fam['family_id'].replace('R2-DEV-','').lower()}-{v['variant_type']}-{tag}-01"
                tasks.append({"data": {**base, "worksheet_code": code}})
                mapping[code] = {"family_id": fam["family_id"], "variant_type": v["variant_type"], "tag": tag}
    if len(tasks_a) != 57 or len(tasks_b) != 57:
        raise ValueError("expected 57 tasks per reviewer")
    config = build_config()
    OUT_A.write_text(json.dumps(tasks_a, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    OUT_B.write_text(json.dumps(tasks_b, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    OUT_XML.write_text(config, encoding="utf-8")
    uploads: dict[str, Any] = {}
    for tag, receipt_path in RECEIPTS.items():
        if not receipt_path.is_file():
            uploads[tag] = None
            continue
        receipt = json.loads(receipt_path.read_text(encoding="utf-8"))
        expected_schema = f"pace-dev-pilot-supplementary-resourced-double-review-{tag.lower()}-upload-v1"
        if (
            receipt.get("schema_version") != expected_schema
            or receipt.get("tasks") != 57
            or not isinstance(receipt.get("project_id"), int)
            or len(receipt.get("task_id_by_worksheet_code") or {}) != 57
        ):
            raise ValueError(f"invalid upload receipt for reviewer {tag}")
        uploads[tag] = {
            "project_id": receipt["project_id"],
            "tasks": receipt["tasks"],
            "receipt": str(receipt_path.relative_to(REPO_ROOT)),
            "receipt_sha256": hashlib.sha256(receipt_path.read_bytes()).hexdigest(),
        }
    uploaded = all(uploads[tag] is not None for tag in ("A", "B"))
    manifest = {
        "schema_version": SCHEMA_VERSION,
        "scope": "development_only_resourced_supplementary_double_review_local_package",
        "status": (
            "platform_uploaded_pending_independent_review"
            if uploaded
            else "local_package_ready_pending_platform_upload_and_independent_review"
        ),
        "families": 19,
        "variants_per_reviewer": 57,
        "reviewers": {"A": 57, "B": 57},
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
        "task_code_sample": dict(list(mapping.items())[:3]),
        "platform_uploaded": uploaded,
        "upload_receipts": uploads,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
    }
    OUT_MANIFEST.write_text(json.dumps(manifest, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    return manifest


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.parse_args(argv)
    manifest = build_package()
    print(json.dumps({"status": manifest["status"], "families": manifest["families"], "per_reviewer": manifest["variants_per_reviewer"]}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

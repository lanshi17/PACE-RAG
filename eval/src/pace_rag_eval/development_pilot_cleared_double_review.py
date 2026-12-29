"""Upload independent double-review A/B tasks for the two cleared supplementary families (VC-04, VC-05)."""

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

DRAFTS = EVAL_ROOT / "reports/development-pilot-supplementary-family-drafts-v1.json"
CONFLICT = EVAL_ROOT / "reports/development-pilot-true-conflict-result.json"
CLEARED = ("R2-DEV-VC-04", "R2-DEV-VC-05")
TITLE_A = "PACE R2 开发试标｜补充族 VC-04/VC-05 独立双审 A（2 族 6 变体）"
TITLE_B = "PACE R2 开发试标｜补充族 VC-04/VC-05 独立双审 B（2 族 6 变体）"
DESCRIPTION_A = "仅限本轮指定复核人 A。对已清理的 VC-04/VC-05 补充开发族三变体题面与真冲突范围做独立复核；不生成 gold，不授权隐藏执行。"
DESCRIPTION_B = "仅限本轮指定复核人 B。请独立复核 VC-04/VC-05 补充开发族三变体题面与真冲突范围，不参考复核 A；不生成 gold，不授权隐藏执行。"
SCHEMA_A = "pace-dev-pilot-supplementary-cleared-review-a-upload-v1"
SCHEMA_B = "pace-dev-pilot-supplementary-cleared-review-b-upload-v1"
INSTRUCTIONS = "\n".join([
    "本任务复核2个已通过来源-disjoint初筛的补充开发族：R2-DEV-VC-04（G1冲突）与R2-DEV-VC-05（G2冲突）。",
    "每题给出题面、条件、冻结来源与冲突引文。请独立判断：",
    "1) 题面是否清楚限定人群/孕周/目的/范围；2) base与invariant是否等义；3) condition_change是否只改声明事实并能判别；",
    "4) 两来源是否同范围真冲突且不是版本差异/表面范围差异；5) 必需义务/禁止断言/评分口径是否完整。",
    "全部字段必填：scope_validity、required_obligations、forbidden_assertions、change_axis_judgment、conflict_judgment、decision_basis、uncertainty_reason、minutes。",
    "请如实记录来源限制；不填写姓名或账号；提交后不回改。",
])


def _pretty(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 开发试标 · 补充族独立双审"/>
  <Text name="instructions" value="$instructions_text"/>
  <Text name="worksheet_code" value="$worksheet_code"/>
  <Header value="题面与三变体"/>
  <Text name="family_id" value="$family_id"/>
  <Text name="variant_type" value="$variant_type"/>
  <Text name="question" value="$question"/>
  <Text name="conditions_text" value="$conditions_text"/>
  <Header value="冻结来源与真冲突证据"/>
  <Text name="sources_text" value="$sources_text"/>
  <Text name="conflict_quote_text" value="$conflict_quote_text"/>
  <Header value="复核字段（全部必填）"/>
  <TextArea name="scope_validity" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="required_obligations" toName="worksheet_code" rows="5" editable="true" required="true"/>
  <TextArea name="forbidden_assertions" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="change_axis_judgment" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="conflict_judgment" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="decision_basis" toName="worksheet_code" rows="4" editable="true" required="true"/>
  <TextArea name="uncertainty_reason" toName="worksheet_code" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="worksheet_code" rows="1" editable="true" required="false"/>
</View>"""


def build_tasks(tag: str) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    drafts = json.loads(DRAFTS.read_text(encoding="utf-8"))
    conflict = json.loads(CONFLICT.read_text(encoding="utf-8"))
    fam_by_id = {f["family_id"]: f for f in drafts["families"]}
    groups = conflict["groups"]
    tasks = []
    mapping = {}
    for fid in CLEARED:
        fam = fam_by_id[fid]
        group = groups[0 if fid == "R2-DEV-VC-04" else 1]
        for variant in fam["variants"]:
            code = f"rw-{fid.replace('R2-DEV-','').lower()}-{variant['variant_type']}-{tag.lower()}-01"
            data = {
                "worksheet_code": code,
                "family_id": fid,
                "variant_type": variant["variant_type"],
                "question": variant["question"],
                "conditions_text": json.dumps(variant["known_conditions"], ensure_ascii=False, sort_keys=True),
                "sources_text": json.dumps(
                    {
                        "source_a": group["source_a"],
                        "source_b": group["source_b"],
                        "locator_a": group["locator_a"],
                        "locator_b": group["locator_b"],
                        "shared_scope": group["shared_scope"],
                        "incompatible_recommendations": group["incompatible_recommendations"],
                        "status": group["status"],
                    },
                    ensure_ascii=False,
                    indent=2,
                    sort_keys=True,
                ),
                "conflict_quote_text": json.dumps(conflict["signoff_attestation"], ensure_ascii=False, indent=2, sort_keys=True),
                "instructions_text": INSTRUCTIONS,
            }
            tasks.append({"data": data})
            mapping[code] = {"family_id": fid, "variant_type": variant["variant_type"], "question": variant["question"], "conditions": variant["known_conditions"]}
    if len(tasks) != 6:
        raise ValueError("expected 6 cleared double-review tasks")
    ls._validate_config(build_config())
    return tasks, mapping


def upload_review(api_base: str, token: str, tag: str, title: str, description: str, schema: str, tasks: list[dict[str, Any]], *, tasks_out: Path | None = None, config_out: Path | None = None, receipt_out: Path | None = None) -> dict[str, Any]:
    config = build_config()
    if tasks_out is not None:
        tasks_out.parent.mkdir(parents=True, exist_ok=True)
        tasks_out.write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if config_out is not None:
        config_out.parent.mkdir(parents=True, exist_ok=True)
        config_out.write_text(config, encoding="utf-8")
    query = ls.parse.urlencode({"title": title, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + query)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("Narrow title before creating cleared review batch")
    matches = [p for p in listing["results"] if p["title"] == title]
    if len(matches) > 1:
        raise ValueError("ambiguous cleared review title")
    project = matches[0] if matches else ls.create_project(api_base, token, title, description, config, maximum_annotations=1, first_read=True)
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        meta = {"id": project_id, "title": title, "description": description, "label_config": config, "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False, "show_collab_predictions": False, "show_annotation_history": False, "total_annotations_number": 0, "total_predictions_number": 0}
        if any(details.get(k) != v for k, v in meta.items()) or details.get("expert_instruction"):
            raise ValueError("cleared review config differs or review has begun. Do not reimport")
        result = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows = result["tasks"]
        if result["total"] != len(rows) or details["task_number"] != len(rows) or any(t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count") for t in rows):
            raise ValueError("incomplete or previously reviewed cleared batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    expected = {task["data"]["worksheet_code"]: task["data"] for task in tasks}
    if len(rows) != 6:
        raise ValueError("cleared review export must contain 6 tasks")
    roster = {}
    for task in rows:
        data = task.get("data") or {}
        code = data.get("worksheet_code")
        if code not in expected or code in roster or ls._id(task.get("project")) != project_id or data != expected[code]:
            raise ValueError("cleared review project or task drift")
        roster[code] = ls._id(task.get("id"))
    receipt = {
        "schema_version": schema,
        "project_id": project_id,
        "tasks": len(roster),
        "task_id_by_worksheet_code": dict(sorted(roster.items())),
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": f"development_only_supplementary_cleared_double_review_{tag.lower()}",
        "maximum_annotations": 1,
        "human_labels_uploaded": 0,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
    }
    if receipt_out is not None:
        ls._private_write(receipt_out, _pretty(receipt))
    return receipt


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    summaries = {}
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit("Set LABEL_STUDIO_TOKEN in the environment or ignored eval/src/benchmark/.env")
        access = ls._api_token(args.api_base, token)
        for tag, title, desc, schema, out_name in (
            ("A", TITLE_A, DESCRIPTION_A, SCHEMA_A, "pace-r2-supplementary-cleared-review-a-project.json"),
            ("B", TITLE_B, DESCRIPTION_B, SCHEMA_B, "pace-r2-supplementary-cleared-review-b-project.json"),
        ):
            tasks, _ = build_tasks(tag)
            dest = REPO_ROOT / "tmp" / out_name
            tasks_out = REPO_ROOT / "tmp" / out_name.replace("-project.json", "-tasks.json")
            config_out = REPO_ROOT / "tmp" / out_name.replace("-project.json", ".xml")
            receipt = upload_review(args.api_base, access, tag, title, desc, schema, tasks, tasks_out=tasks_out, config_out=config_out, receipt_out=dest)
            summaries[tag] = {"project_id": receipt["project_id"], "tasks": receipt["tasks"], "receipt": str(dest), "reviewer_path": f"/projects/{receipt['project_id']}/data?labeling=1"}
    print(json.dumps(summaries, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

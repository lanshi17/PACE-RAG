"""Upload re-review A/B tasks for the revised VC-04/VC-05 condition-change variants."""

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
from pace_rag_eval.development_pilot_cleared_double_review import build_config as build_cleared_config  # noqa: E402

DRAFTS = EVAL_ROOT / "reports/development-pilot-supplementary-family-drafts-v1.json"
CONFLICT = EVAL_ROOT / "reports/development-pilot-true-conflict-result.json"
CLEARED = ("R2-DEV-VC-04", "R2-DEV-VC-05")
TITLES = {
    "A": "PACE R2 开发试标｜补充族 VC-04/VC-05 条件变化修订复核 A",
    "B": "PACE R2 开发试标｜补充族 VC-04/VC-05 条件变化修订复核 B",
}
DESCRIPTIONS = {
    "A": "仅限复核人 A。复核 VC-04/VC-05 条件变化修订稿；不生成 gold。",
    "B": "仅限独立复核人 B。独立复核 VC-04/VC-05 条件变化修订稿；不生成 gold。",
}
INSTRUCTIONS = "\n".join([
    "本任务只复核 VC-04 与 VC-05 的 condition_change 修订题面：",
    "修订点：不再改动来源原文的人群描述，而改用来源 locator 明确支持的结构异常条件。",
    "请核对：题面条件是否由冻结来源支持；condition_change 是否只改一个可核事实；是否从同范围真冲突翻转为非冲突/不相容不成立；",
    "并给出 required_obligations、forbidden_assertions、change_axis_judgment、conflict_judgment、decision_basis、uncertainty_reason。",
    "所有字段必填；不填写姓名或账号；提交后不回改。",
])


def _pretty(v: Any) -> bytes:
    return (json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def build_config() -> str:
    return build_cleared_config()


def build_tasks(tag: str) -> tuple[list[dict[str, Any]], dict[str, dict[str, Any]]]:
    drafts = json.loads(DRAFTS.read_text(encoding="utf-8"))
    conflict = json.loads(CONFLICT.read_text(encoding="utf-8"))
    fam_by = {f["family_id"]: f for f in drafts["families"]}
    groups = conflict["groups"]
    tasks = []; mapping = {}
    for idx, fid in enumerate(CLEARED):
        fam = fam_by[fid]
        variant = next(v for v in fam["variants"] if v["variant_type"] == "condition_change")
        group = groups[idx]
        code = f"rw-{fid.replace('R2-DEV-','').lower()}-condition-change-rev-{tag.lower()}-01"
        data = {
            "worksheet_code": code,
            "family_id": fid,
            "variant_type": "condition_change",
            "question": variant["question"],
            "conditions_text": json.dumps(variant["known_conditions"], ensure_ascii=False, sort_keys=True),
            "sources_text": json.dumps({"source_a": group["source_a"], "source_b": group["source_b"], "locator_a": group["locator_a"], "locator_b": group["locator_b"], "shared_scope": group["shared_scope"], "incompatible_recommendations": group["incompatible_recommendations"]}, ensure_ascii=False, indent=2, sort_keys=True),
            "conflict_quote_text": json.dumps(conflict["signoff_attestation"], ensure_ascii=False, indent=2, sort_keys=True),
            "instructions_text": INSTRUCTIONS,
        }
        tasks.append({"data": data})
        mapping[code] = {"family_id": fid, "variant_type": "condition_change", "question": variant["question"], "conditions": variant["known_conditions"]}
    if len(tasks) != 2:
        raise ValueError("expected 2 revision review tasks")
    ls._validate_config(build_config())
    return tasks, mapping


def upload(api_base: str, token: str, tag: str) -> dict[str, Any]:
    tasks, _ = build_tasks(tag)
    config = build_config()
    title = TITLES[tag]
    query = ls.parse.urlencode({"title": title, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + query)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("Narrow before creating revision review batch")
    matches = [p for p in listing["results"] if p["title"] == title]
    if len(matches) > 1:
        raise ValueError("ambiguous revision review title")
    project = matches[0] if matches else ls.create_project(api_base, token, title, DESCRIPTIONS[tag], config, maximum_annotations=1, first_read=True)
    project_id = ls._id(project["id"])
    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        meta={"id":project_id,"title":title,"description":DESCRIPTIONS[tag],"label_config":config,"maximum_annotations":1,"show_skip_button":False,"enable_empty_annotation":False,"show_collab_predictions":False,"show_annotation_history":False,"total_annotations_number":0,"total_predictions_number":0}
        if any(details.get(k)!=v for k,v in meta.items()) or details.get("expert_instruction"):
            raise ValueError("revision review config differs or review begun")
        res=ls.api_request(api_base,token,"GET",f"/api/tasks?project={project_id}&page_size=100&fields=all")
        rows=res["tasks"]
        if res["total"]!=len(rows) or details["task_number"]!=len(rows) or any(t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count") for t in rows):
            raise ValueError("incomplete or already reviewed revision batch")
        return rows
    rows=read_back()
    if not rows:
        ls.import_tasks(api_base,token,project_id,tasks); rows=read_back()
    expected={t["data"]["worksheet_code"]:t["data"] for t in tasks}
    if len(rows)!=2: raise ValueError("revision export must contain 2 tasks")
    roster={}
    for t in rows:
        d=t.get("data") or {}; code=d.get("worksheet_code")
        if code not in expected or code in roster or ls._id(t.get("project"))!=project_id or d!=expected[code]:
            raise ValueError("revision project/task drift")
        roster[code]=ls._id(t.get("id"))
    receipt={"schema_version":f"pace-dev-pilot-supplementary-cleared-revision-review-{tag.lower()}-v1","project_id":project_id,"tasks":2,"task_id_by_worksheet_code":dict(sorted(roster.items())),"tasks_sha256":hashlib.sha256(_pretty(tasks)).hexdigest(),"label_config_sha256":hashlib.sha256(config.encode("utf-8")).hexdigest(),"scope":f"development_only_supplementary_cleared_condition_revision_{tag.lower()}","maximum_annotations":1,"human_labels_uploaded":0,"gold_inferred":False,"hidden_execution_allowed":False}
    out=REPO_ROOT/"tmp"/f"pace-r2-supplementary-cleared-revision-{tag.lower()}-project.json"
    ls._private_write(out,_pretty(receipt))
    return {"project_id":project_id,"tasks":2,"receipt":str(out),"reviewer_path":f"/projects/{project_id}/data?labeling=1"}


def main(argv: list[str] | None = None) -> int:
    parser=argparse.ArgumentParser(description=__doc__); parser.add_argument("--api-base",default="http://127.0.0.1:8080"); parser.add_argument("--execute",action="store_true"); args=parser.parse_args(argv)
    out={}
    if args.execute:
        token=ls._configured_label_studio_token()
        if not token: raise SystemExit("Set LABEL_STUDIO_TOKEN")
        access=ls._api_token(args.api_base,token)
        for tag in ("A","B"):
            out[tag]=upload(args.api_base,access,tag)
    print(json.dumps(out,ensure_ascii=False)); return 0
if __name__=="__main__": raise SystemExit(main())

"""Upload local 19-family re-sourced double-review A/B task packages to Label Studio."""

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

PACKAGE = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-double-review-package.json"
TASKS_A = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-double-review-a-tasks.json"
TASKS_B = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-double-review-b-tasks.json"
CONFIG = EVAL_ROOT / "reports/development-pilot-supplementary-resourced-double-review.xml"
TITLES = {
    "A": "PACE R2 开发试标｜补充族19族独立双审 A（57 题）",
    "B": "PACE R2 开发试标｜补充族19族独立双审 B（57 题）",
}
DESCRIPTIONS = {
    "A": "仅限复核人 A。复核19个重新选源补充族的三变体题面、条件与来源locator；不生成gold，不授权隐藏执行。",
    "B": "仅限独立复核人 B。独立复核19个重新选源补充族的三变体题面；不参考A；不生成gold，不授权隐藏执行。",
}


def _pretty(v: Any) -> bytes:
    return (json.dumps(v, ensure_ascii=False, indent=2, sort_keys=True) + "\n").encode("utf-8")


def upload_review(api_base: str, token: str, tag: str) -> dict[str, Any]:
    tasks_path = TASKS_A if tag == "A" else TASKS_B
    tasks = json.loads(tasks_path.read_text(encoding="utf-8"))
    config = CONFIG.read_text(encoding="utf-8")
    title = TITLES[tag]; desc = DESCRIPTIONS[tag]
    if len(tasks) != 57:
        raise ValueError("expected 57 tasks per reviewer")
    ls._validate_config(config)
    query = ls.parse.urlencode({"title": title, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + query)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("Narrow title before creating 19-family review batch")
    matches = [p for p in listing["results"] if p["title"] == title]
    if len(matches) > 1:
        raise ValueError("ambiguous 19-family review title")
    project = matches[0] if matches else ls.create_project(api_base, token, title, desc, config, maximum_annotations=1, first_read=True)
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        meta = {"id": project_id, "title": title, "description": desc, "label_config": config, "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False, "show_collab_predictions": False, "show_annotation_history": False, "total_annotations_number": 0, "total_predictions_number": 0}
        if any(details.get(k) != v for k, v in meta.items()) or details.get("expert_instruction"):
            raise ValueError("19-family review config differs or review has begun. Do not reimport")
        rows = []
        page = 1
        while True:
            res = ls.api_request(api_base, token, "GET", f"/api/tasks?project={project_id}&page={page}&page_size=100&fields=all")
            rows.extend(res["tasks"])
            if not res.get("next") and page * 100 >= res.get("total", len(rows)):
                break
            page += 1
            if page > 20:
                raise ValueError("task pagination exceeded")
        if any(t.get("annotations") or t.get("drafts") or t.get("is_labeled") or t.get("cancelled_annotations") or t.get("comment_count") for t in rows):
            raise ValueError("previously reviewed 19-family batch")
        return rows

    rows = read_back()
    if not rows:
        # Import in two batches to keep request sizes moderate.
        ls.import_tasks(api_base, token, project_id, tasks[:29])
        ls.import_tasks(api_base, token, project_id, tasks[29:])
        rows = read_back()
    expected = {task["data"]["worksheet_code"]: task["data"] for task in tasks}
    if len(rows) != 57:
        raise ValueError("19-family review export must contain 57 tasks")
    roster = {}
    for task in rows:
        data = task.get("data") or {}
        code = data.get("worksheet_code")
        if code not in expected or code in roster or ls._id(task.get("project")) != project_id or data != expected[code]:
            raise ValueError("19-family review project or task drift")
        roster[code] = ls._id(task.get("id"))
    receipt = {
        "schema_version": f"pace-dev-pilot-supplementary-resourced-double-review-{tag.lower()}-upload-v1",
        "project_id": project_id,
        "tasks": 57,
        "task_id_by_worksheet_code": dict(sorted(roster.items())),
        "tasks_sha256": hashlib.sha256(_pretty(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(config.encode("utf-8")).hexdigest(),
        "scope": f"development_only_supplementary_resourced_double_review_{tag.lower()}",
        "maximum_annotations": 1,
        "human_labels_uploaded": 0,
        "gold_inferred": False,
        "hidden_execution_allowed": False,
    }
    dest = REPO_ROOT / "tmp" / f"pace-r2-supplementary-resourced-review-{tag.lower()}-project.json"
    ls._private_write(dest, _pretty(receipt))
    return {"project_id": project_id, "tasks": 57, "receipt": str(dest), "reviewer_path": f"/projects/{project_id}/data?labeling=1"}


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080")
    parser.add_argument("--execute", action="store_true")
    args = parser.parse_args(argv)
    out = {}
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit("Set LABEL_STUDIO_TOKEN")
        access = ls._api_token(args.api_base, token)
        for tag in ("A", "B"):
            out[tag] = upload_review(args.api_base, access, tag)
    print(json.dumps(out, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

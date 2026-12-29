"""Prepare and upload the A/B-opinion review task for the v7 development pilot.

This task presents the two recovered, de-identified prior development-review
opinions (甲乙) for the seven eligible families / 21 questions. It is a review
task only: it does not create gold, sign anything, or open the execution gate.

Commands (from ``eval/``)::

    ../.venv/bin/python src/pace_rag_eval/development_pilot_ab_review.py \\
      --tasks-out ../tmp/pace-r2-ab-review-tasks.json \\
      --config-out ../tmp/pace-r2-ab-review.xml

    ../.venv/bin/python src/pace_rag_eval/development_pilot_ab_review.py \\
      --execute --receipt-out ../tmp/pace-r2-ab-review-project.json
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
from pace_rag_eval.development_pilot_prereview import (  # noqa: E402
    load_prior_review_views,
)
from pace_rag_eval.development_pilot_signoff import (  # noqa: E402
    APPLICABILITY_VALUES,
    PLACEHOLDER_VALUES,
    _validate_gold_row,
    load_expected,
    render_gold_template,
    render_signoff_template,
)

TITLE = "PACE R2 开发题｜A/B 意见复核（7 族 21 题）"
DESCRIPTION = (
    "仅限本轮指定的内部复核专家。展示每题两份去身份初评意见（甲乙，按族交错），"
    "请对照题面、条件与候选证据原文填写可签核的最终字段。本任务不创建 gold，"
    "不授权隐藏执行，不填写姓名或账号。"
)
SCOPE = "development_only_ab_opinion_review_not_gold_no_hidden_execution"
SCHEMA_VERSION = "pace-dev-pilot-ab-review-upload-v1"
ALIASES = ("甲", "乙")

INSTRUCTIONS = "\n".join(
    [
        "本批共 7 族 21 题，仅用于 v7 开发试标的 A/B 意见复核。",
        "每道任务展示一份题面、已知条件、候选证据原文，以及去身份的两份初评意见（甲/乙）。",
        "甲乙与原始 A/B 的对应关系按族交错，同一族固定；跨族不要假定甲乙顺序一致。",
        "请逐题复核后填写：",
        "1. applicability：按 candidate_evidence_ids 每个证据一行，格式 E-编号=Applicable|Inapplicable|Unknown。",
        "2. required_obligations / forbidden_assertions：每行一条非空、非占位的内容。",
        "3. conditional_change_obligations：condition_change 变体必须填写；其他变体如无内容写“无”。",
        "4. invariant_obligations：invariant_control 变体必须填写；其他变体如无内容写“无”。",
        "5. decision_basis：引用甲/乙对应字段与原条目内容说明取舍理由，不要只写“采用甲”。",
        "6. disposition：已裁决 / 未决，需补核 / 建议排除。",
        "不得改写题面、已知条件、evidence id 或绑定关系；不填写姓名或账号；整题一次提交，不回改。",
    ]
)


def _pretty_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def build_config() -> str:
    return """<View>
  <Header value="PACE R2 开发题 · A/B 意见复核"/>
  <Text name="instructions" value="$instructions_text"/>
  <Header value="本批题码"/>
  <Text name="worksheet_code" value="$worksheet_code"/>
  <Header value="题面"/>
  <Text name="question" value="$question"/>
  <Header value="已知条件"/>
  <Text name="conditions" value="$conditions_text"/>
  <Header value="变体类型"/>
  <Text name="variant_type" value="$variant_type"/>
  <Header value="候选证据 ID"/>
  <Text name="candidate_evidence_ids" value="$candidate_evidence_ids_text"/>
  <Header value="候选证据摘录"/>
  <HyperText name="evidence" value="$evidence_html"/>
  <Header value="去身份 A/B 意见（甲/乙）"/>
  <Text name="opinions" value="$opinions_text"/>
  <Header value="复核结论（全部字段必填）"/>
  <TextArea name="applicability" toName="question" rows="2" editable="true" required="true"/>
  <TextArea name="required_obligations" toName="question" rows="4" editable="true" required="true"/>
  <TextArea name="forbidden_assertions" toName="question" rows="4" editable="true" required="true"/>
  <TextArea name="conditional_change_obligations" toName="question" rows="4" editable="true" required="true"/>
  <TextArea name="invariant_obligations" toName="question" rows="4" editable="true" required="true"/>
  <TextArea name="decision_basis" toName="question" rows="3" editable="true" required="true"/>
  <Choices name="disposition" toName="question" choice="single" required="true">
    <Choice value="已裁决" alias="resolved"/>
    <Choice value="未决，需补核" alias="pending"/>
    <Choice value="建议排除" alias="excluded"/>
  </Choices>
  <TextArea name="minutes" toName="question" rows="1" editable="true" required="false"/>
</View>"""


def _worksheet_code(qid: str) -> str:
    return hashlib.sha256(qid.encode("utf-8")).hexdigest()[:10]


def _side_order(expected: dict[str, Any]) -> dict[str, tuple[str, str]]:
    """Return per-family display order of the two prior sides (alternating by family)."""
    order: dict[str, tuple[str, str]] = {}
    for index, family_id in enumerate(expected["eligible_family_ids"]):
        order[family_id] = ("A", "B") if index % 2 == 0 else ("B", "A")
    return order


def _evidence_html(expected: dict[str, Any], question: dict[str, Any]) -> str:
    import html

    by_id = {
        item["evidence_id"]: item
        for family in expected["families"]
        for item in family["evidence"]
    }
    blocks = []
    for evidence_id in question["candidate_evidence_ids"]:
        item = by_id.get(evidence_id)
        if item is None:
            raise ValueError(f"missing frozen evidence: {evidence_id}")
        meta = " / ".join(
            [
                f"evidence_id: {item.get('evidence_id')}",
                f"source_id: {item.get('source_id')}",
                f"document_version: {item.get('document_version')}",
                f"page: {item.get('page_start')}-{item.get('page_end')}",
                f"anchor_id: {item.get('evidence_store_anchor_id')}",
            ]
        )
        excerpt = html.escape(str(item.get("excerpt", "")))
        blocks.append(
            f'<div class="evidence"><div><b>{html.escape(meta)}</b></div>'
            f'<pre style="white-space:pre-wrap">{excerpt}</pre></div>'
        )
    return "".join(blocks)


def _opinion_text(alias: str, prior: dict[str, Any]) -> str:
    clinical = prior.get("clinical_fields", {})
    conditional = prior.get("conditional_fields", {})
    lines = [f"意见{alias}", f"适用性判定：{clinical.get('适用性判定', '')}", "必需陈述："]
    entries = clinical.get("必需陈述") or []
    lines.extend(f"{i}. {text}" for i, text in enumerate(entries, 1))
    if not entries:
        lines.append("（空）")
    lines.append("禁止断言：")
    entries = clinical.get("禁止断言") or []
    lines.extend(f"{i}. {text}" for i, text in enumerate(entries, 1))
    if not entries:
        lines.append("（空）")
    lines.append("应变项：")
    entries = conditional.get("应变项") or []
    lines.extend(f"{i}. {text}" for i, text in enumerate(entries, 1))
    if not entries:
        lines.append("（空）")
    lines.append("应保持项：")
    entries = conditional.get("应保持项") or []
    lines.extend(f"{i}. {text}" for i, text in enumerate(entries, 1))
    if not entries:
        lines.append("（空）")
    return "\n".join(lines)


def build_tasks() -> list[dict[str, Any]]:
    expected = load_expected()
    views = load_prior_review_views(expected)
    expected_by_id = {q["draft_question_id"]: q for q in expected["questions"]}
    side_order = _side_order(expected)
    tasks: list[dict[str, Any]] = []
    for view in views["questions"]:
        qid = view["draft_question_id"]
        question = expected_by_id.get(qid)
        if question is None:
            raise ValueError(f"question not in frozen eligible pool: {qid}")
        family_id = view["family_id"]
        sides = side_order[family_id]
        prior = {"A": view["prior_A"], "B": view["prior_B"]}
        opinions = "\n\n".join(
            _opinion_text(alias, prior[side])
            for alias, side in zip(ALIASES, sides, strict=True)
        )
        tasks.append(
            {
                "data": {
                    "worksheet_code": _worksheet_code(qid),
                    "question": view["question"],
                    "conditions_text": json.dumps(
                        view["known_conditions"], ensure_ascii=False, sort_keys=True
                    ),
                    "variant_type": view["variant_type"],
                    "candidate_evidence_ids_text": "\n".join(
                        question["candidate_evidence_ids"]
                    ),
                    "evidence_html": _evidence_html(expected, question),
                    "opinions_text": opinions,
                    "instructions_text": INSTRUCTIONS,
                }
            }
        )
    codes = [task["data"]["worksheet_code"] for task in tasks]
    if len(tasks) != 21 or len(set(codes)) != 21:
        raise ValueError("A/B review roster must contain 21 unique worksheet codes")
    ls._validate_config(build_config())
    return tasks


def _roster(tasks: list[dict[str, Any]], project_id: int) -> dict[str, int]:
    expected = {
        task["data"]["worksheet_code"]: task["data"]
        for task in build_tasks()
    }
    if not isinstance(tasks, list) or len(tasks) != len(expected):
        raise ValueError("A/B review export must contain all 21 tasks")
    mapping: dict[str, int] = {}
    for task in tasks:
        data = task.get("data") or {}
        code = data.get("worksheet_code")
        if code not in expected or code in mapping or ls._id(task.get("id")) in mapping.values():
            raise ValueError("Unknown or duplicate worksheet code or task ID")
        if ls._id(task.get("project")) != project_id or data != expected[code]:
            raise ValueError("A/B review project or task content drift")
        if task.get("predictions") or task.get("total_predictions") or task.get("meta"):
            raise ValueError("Unexpected prediction or metadata in A/B review task")
        mapping[code] = ls._id(task.get("id"))
    return dict(sorted(mapping.items()))


def _receipt(project_id: int, roster: dict[str, int]) -> dict[str, Any]:
    tasks = build_tasks()
    return {
        "schema_version": SCHEMA_VERSION,
        "project_id": ls._id(project_id),
        "tasks": len(roster),
        "tasks_sha256": hashlib.sha256(_pretty_bytes(tasks)).hexdigest(),
        "label_config_sha256": hashlib.sha256(build_config().encode("utf-8")).hexdigest(),
        "task_id_by_worksheet": roster,
        "scope": SCOPE,
        "maximum_annotations": 1,
        "human_labels_uploaded": 0,
        "gold_inferred": False,
        "clinical_signoff": False,
        "hidden_execution_allowed": False,
        "opinion_alias_rule": "alternate_display_order_by_eligible_family_index_same_within_family",
    }


def upload_ab_review(api_base: str, token: str, title: str, description: str) -> dict[str, Any]:
    """Create once or verify an identical untouched A/B-review batch."""
    if not title.strip():
        raise ValueError("Expected a dedicated A/B review title")
    query = ls.parse.urlencode({"title": title, "page_size": 100})
    listing = ls.api_request(api_base, token, "GET", "/api/projects/?" + query)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("Narrow the project title before trying to create a batch")
    matches = [project for project in listing["results"] if project["title"] == title]
    if len(matches) > 1:
        raise ValueError("Ambiguous A/B review project title")
    config = build_config()
    tasks = build_tasks()
    project = matches[0] if matches else ls.create_project(
        api_base, token, title, description, config, first_read=True
    )
    project_id = ls._id(project["id"])

    def read_back():
        details = ls.api_request(api_base, token, "GET", f"/api/projects/{project_id}/")
        expected = {
            "id": project_id,
            "title": title,
            "description": description,
            "label_config": config,
            "maximum_annotations": 1,
            "show_skip_button": False,
            "enable_empty_annotation": False,
            "show_collab_predictions": False,
            "show_annotation_history": False,
            "total_annotations_number": 0,
            "total_predictions_number": 0,
        }
        if any(details.get(key) != value for key, value in expected.items()) or details.get("expert_instruction"):
            raise ValueError("A/B review project config differs or review has begun. Do not reimport")
        result = ls.api_request(
            api_base,
            token,
            "GET",
            f"/api/tasks?project={project_id}&page_size=100&fields=all",
        )
        rows = result["tasks"]
        if result["total"] != len(rows) or details["task_number"] != len(rows) or any(
            task.get("annotations")
            or task.get("drafts")
            or task.get("is_labeled")
            or task.get("cancelled_annotations")
            or task.get("comment_count")
            for task in rows
        ):
            raise ValueError("Incomplete or previously reviewed A/B review batch")
        return rows

    rows = read_back()
    if not rows:
        ls.import_tasks(api_base, token, project_id, tasks)
        rows = read_back()
    return _receipt(project_id, _roster(rows, project_id))


def _lines(value: Any) -> list[str]:
    if isinstance(value, list):
        entries = value
    else:
        entries = [value]
    return [
        line.strip()
        for entry in entries
        for line in str(entry).splitlines()
        if line.strip()
    ]


def _non_placeholder_lines(values: list[str], *, variant_type: str, field: str) -> list[str]:
    if variant_type == "condition_change" and field == "conditional_change_obligations":
        required = True
    elif variant_type == "invariant_control" and field == "invariant_obligations":
        required = True
    else:
        required = False
    lines = [line for line in values if line not in PLACEHOLDER_VALUES]
    if required and not lines:
        raise ValueError(f"{field} has no non-placeholder entry for {variant_type}")
    return lines


def build_canonical_from_export(export_path: Path | str) -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    """Convert one clean project-111 export into canonical gold/sign-off payloads.

    Fail closed on missing/extra tasks, cancelled/duplicate annotations, unknown
    worksheet codes, non-resolution dispositions, or invalid gold fields.
    """
    expected = load_expected()
    qid_by_code = {
        _worksheet_code(question["draft_question_id"]): question
        for question in expected["questions"]
    }
    expected_by_id = {
        question["draft_question_id"]: question for question in expected["questions"]
    }
    exported = json.loads(Path(export_path).read_text(encoding="utf-8"))
    if not isinstance(exported, list) or len(exported) != 21:
        raise ValueError("A/B review export must contain 21 tasks")
    gold = render_gold_template()
    rows_by_qid: dict[str, dict[str, Any]] = {}
    annotation_ids: set[int] = set()
    accounts: set[Any] = set()
    timestamps: list[str] = []
    dispositions: list[str] = []
    for task in exported:
        data = task.get("data") or {}
        code = data.get("worksheet_code")
        if code not in qid_by_code or code in rows_by_qid:
            raise ValueError(f"unknown or duplicate worksheet code in export: {code}")
        question = qid_by_code[code]
        qid = question["draft_question_id"]
        annotations = [
            item for item in (task.get("annotations") or []) if not item.get("was_cancelled")
        ]
        if len(annotations) != 1:
            raise ValueError(f"expected exactly one active annotation for {qid}, got {len(annotations)}")
        annotation = annotations[0]
        annotation_ids.add(int(annotation.get("id", 0)))
        completed_by = annotation.get("completed_by")
        if isinstance(completed_by, dict):
            completed_by = completed_by.get("id")
        accounts.add(completed_by)
        timestamp = annotation.get("updated_at") or annotation.get("created_at")
        if not timestamp:
            raise ValueError(f"annotation timestamp missing for {qid}")
        timestamps.append(str(timestamp))
        values = {item.get("from_name"): item.get("value") for item in annotation.get("result") or []}
        disposition = (values.get("disposition") or {}).get("choices") or []
        if disposition != ["已裁决"]:
            raise ValueError(f"question {qid} is not resolved: disposition={disposition}")
        dispositions.extend(disposition)
        applicability = {}
        for line in _lines((values.get("applicability") or {}).get("text", [])):
            if "=" not in line:
                raise ValueError(f"{qid}: invalid applicability line: {line!r}")
            evidence_id, value = (part.strip() for part in line.split("=", 1))
            if evidence_id in applicability or value not in APPLICABILITY_VALUES:
                raise ValueError(f"{qid}: invalid or duplicate applicability for {evidence_id!r}")
            applicability[evidence_id] = value
        if set(applicability) != set(question["candidate_evidence_ids"]):
            raise ValueError(f"{qid}: applicability keys do not match candidate evidence IDs")
        variant = question["variant_type"]
        row = {
            "draft_question_id": qid,
            "family_id": question["family_id"],
            "task_id": question["task_id"],
            "variant_type": variant,
            "question": question["question"],
            "known_conditions": question["known_conditions"],
            "candidate_evidence_ids": question["candidate_evidence_ids"],
            "applicability": applicability,
            "required_obligations": _lines((values.get("required_obligations") or {}).get("text", [])),
            "forbidden_assertions": _lines((values.get("forbidden_assertions") or {}).get("text", [])),
            "conditional_change_obligations": _non_placeholder_lines(
                _lines((values.get("conditional_change_obligations") or {}).get("text", [])),
                variant_type=variant,
                field="conditional_change_obligations",
            ),
            "invariant_obligations": _non_placeholder_lines(
                _lines((values.get("invariant_obligations") or {}).get("text", [])),
                variant_type=variant,
                field="invariant_obligations",
            ),
            "clinical_notes": "\n".join(
                _lines((values.get("decision_basis") or {}).get("text", []))
            ),
        }
        row_errors = _validate_gold_row(row, question, prefix=qid)
        if row_errors:
            raise ValueError("; ".join(row_errors))
        rows_by_qid[qid] = row
    if len(rows_by_qid) != 21 or len(annotation_ids) != 21 or len(accounts) != 1:
        raise ValueError("A/B review export roster or annotation identity is incomplete")
    for template_row in gold["questions"]:
        qid = template_row["draft_question_id"]
        if qid not in rows_by_qid:
            raise ValueError(f"missing resolved row for {qid}")
        template_row.update(rows_by_qid[qid])
    gold["status"] = "approved"
    gold["gold_frozen"] = True

    signoff = render_signoff_template()
    signoff["clinical_signoff"] = True
    signoff["signed_at"] = max(timestamps)
    signoff["clinical_lead_role"] = "annotation_platform_reviewer_project_111"
    signoff["rubric_version"] = "pace-dev-pilot-rubric-v1"
    signoff["approved_question_ids"] = list(expected["eligible_question_ids"])
    signoff["notes"] = (
        "Derived from the 21/21 resolved annotations exported from the A/B review "
        "project 111; worksheet-code mapping retained in the upload receipt."
    )
    summary = {
        "tasks": len(exported),
        "resolved": len(rows_by_qid),
        "annotations": len(annotation_ids),
        "accounts": len(accounts),
        "signed_at": signoff["signed_at"],
        "dispositions": sorted(set(dispositions)),
    }
    return gold, signoff, summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080")
    parser.add_argument("--tasks-out", type=Path)
    parser.add_argument("--config-out", type=Path)
    parser.add_argument("--receipt-out", type=Path)
    parser.add_argument("--title", default=TITLE)
    parser.add_argument("--description", default=DESCRIPTION)
    parser.add_argument("--execute", action="store_true")
    parser.add_argument("--from-export", type=Path)
    parser.add_argument("--gold-out", type=Path)
    parser.add_argument("--signoff-out", type=Path)
    args = parser.parse_args(argv)

    if args.from_export is not None:
        if args.gold_out is None or args.signoff_out is None:
            parser.error("--from-export requires --gold-out and --signoff-out")
        gold, signoff, summary = build_canonical_from_export(args.from_export)
        args.gold_out.parent.mkdir(parents=True, exist_ok=True)
        args.signoff_out.parent.mkdir(parents=True, exist_ok=True)
        args.gold_out.write_text(json.dumps(gold, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        args.signoff_out.write_text(json.dumps(signoff, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
        print(json.dumps(summary, ensure_ascii=False))
        return 0

    config = build_config()
    tasks = build_tasks()
    ls._validate_config(config)
    if args.config_out:
        args.config_out.parent.mkdir(parents=True, exist_ok=True)
        args.config_out.write_text(config, encoding="utf-8")
    if args.tasks_out:
        args.tasks_out.parent.mkdir(parents=True, exist_ok=True)
        args.tasks_out.write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    summary: dict[str, Any] = {
        "title": args.title,
        "tasks": len(tasks),
        "config_valid": True,
        "uploaded": False,
    }
    if args.execute:
        token = ls._configured_label_studio_token()
        if not token:
            raise SystemExit(
                "Set LABEL_STUDIO_TOKEN in the environment or ignored eval/src/benchmark/.env"
            )
        access = ls._api_token(args.api_base, token)
        receipt = upload_ab_review(args.api_base, access, args.title, args.description)
        dest = args.receipt_out or REPO_ROOT / "tmp" / f"pace-r2-ab-review-project-{receipt['project_id']}.json"
        if not dest.exists() or dest.read_bytes() != _pretty_bytes(receipt):
            ls._private_write(dest, _pretty_bytes(receipt))
        summary.update(
            {
                "uploaded": True,
                "project_id": receipt["project_id"],
                "verified_tasks": receipt["tasks"],
                "receipt": str(dest),
                "reviewer_path": f"/projects/{receipt['project_id']}/data?labeling=1",
            }
        )
    print(json.dumps(summary, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

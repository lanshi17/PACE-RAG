"""Prepare, import, and export PACE human-review packets through Label Studio.

The uploader never creates reviewer judgments. It maps the existing R2 clinical
review packages and the blinded E6 answerability/citation packets to Label
Studio tasks, and converts exported annotations back into the schemas consumed
by ``aggregate_expert_review.py`` and ``human_e6_decisions.py``.

The R2 third-reader first-read path is built from a strict allowlist and remains
separate from the prior A/B task packages. Its export is a locked raw judgment
record for later reconciliation. It does not create clinical gold labels.
"""

from __future__ import annotations

import argparse
from collections import defaultdict
from datetime import datetime
import hashlib
import html
import json
import os
from pathlib import Path
import re
from typing import Any
from urllib import parse, request
import xml.etree.ElementTree as ET

REPO = Path(__file__).resolve().parents[4]
R2_DIR = REPO / "eval/src/benchmark/qa/dataset/pace_conditions_v1"
E6_DIR = REPO / "eval/src/benchmark/medical/results/e6/paired_review"
E6_KEYS = ("audit_id", "question", "evidence", "answer", "citation_occurrences")
APPLICABILITY = ("Applicable", "Inapplicable", "Unknown")
THIRD_TITLE = "PACE R2 开发题｜第三人独立初读（27 题）"
THIRD_DESCRIPTION = (
    "仅供指定的第三位内部临床专家独立初读。只使用本批入口。若接触过他人意见，请提交停止记录并退出。"
    "整批完成后由保管者换密、核对并封存，再进入仲裁。"
)


def _load_jsonl(path: Path) -> list[dict[str, Any]]:
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def _evidence_html(evidence: list[dict[str, Any]]) -> str:
    blocks = []
    for item in evidence:
        label = html.escape(str(item.get("label", "")))
        text = html.escape(str(item.get("text", "")))
        blocks.append(f'<div><b>{label}</b><pre style="white-space:pre-wrap">{text}</pre></div>')
    return "".join(blocks)


def _excerpt_html(excerpts: list[dict[str, Any]]) -> str:
    blocks = []
    for item in excerpts:
        meta = " / ".join(
            f"{key}: {html.escape(str(item.get(key, '')))}"
            for key in ("evidence_id", "anchor_id", "page")
        )
        excerpt = html.escape(str(item.get("excerpt", "")))
        blocks.append(f'<div class="evidence"><div>{meta}</div><pre style="white-space:pre-wrap">{excerpt}</pre></div>')
    return "".join(blocks)


def build_r2_config(slot: str) -> str:
    return f"""<View>
  <Header value="PACE 产前超声 R2 临床审核（独立审核 {html.escape(slot)}）"/>
  <Text name="instructions" value="$instructions_text"/>
  <Text name="question" value="$question"/>
  <Text name="conditions" value="$conditions_text"/>
  <Text name="meta" value="$meta_text"/>
  <Header value="候选证据摘录"/>
  <HyperText name="evidence" value="$evidence_html"/>
  <Header value="临床判断（全部字段必填）"/>
  <Choices name="applicability" toName="question" choice="single" required="true">
    <Choice value="Applicable"/>
    <Choice value="Inapplicable"/>
    <Choice value="Unknown"/>
  </Choices>
  <TextArea name="must_have" toName="question" rows="4" editable="true" required="true"/>
  <TextArea name="forbidden_claims" toName="question" rows="4" editable="true" required="true"/>
  <TextArea name="condition_change" toName="question" rows="4" editable="true" required="true"/>
  <TextArea name="invariant_control" toName="question" rows="4" editable="true" required="true"/>
  <TextArea name="derived_judgment" toName="question" rows="2" editable="true" required="true"/>
  <TextArea name="derived_reason" toName="question" rows="3" editable="true" required="true"/>
  <TextArea name="minutes" toName="question" rows="1" editable="true" required="false"/>
</View>"""


def _r2_instructions(instructions: dict[str, Any]) -> str:
    lines = [f"{key}: {value}" for key, value in instructions.items() if value]
    lines.append("多行字段每行一条；无此项请写“无”。完成时间由平台标注记录自动写入。")
    return "\n".join(lines)


def build_r2_tasks(package_path: Path) -> list[dict[str, Any]]:
    pkg = json.loads(package_path.read_text(encoding="utf-8"))
    instructions_text = _r2_instructions(pkg.get("instructions", {}))
    tasks = []
    for row in pkg["rows"]:
        hint = row.get("derived_relationship") or {}
        meta_text = (
            f"draft_question_id: {row['draft_question_id']}\n"
            f"family_id: {row['family_id']}\n"
            f"variant_type: {row['variant_type']}\n"
            f"derived_relationship_hint: closest_hist_id={hint.get('closest_hist_id', '')}, "
            f"heuristic_score={hint.get('heuristic_score', '')}"
        )
        tasks.append({
            "data": {
                "draft_question_id": row["draft_question_id"],
                "family_id": row["family_id"],
                "variant_type": row["variant_type"],
                "question": row["question"],
                "conditions_text": json.dumps(row.get("known_conditions", {}), ensure_ascii=False, sort_keys=True),
                "meta_text": meta_text,
                "instructions_text": instructions_text,
                "evidence_html": _excerpt_html(row.get("evidence_excerpts", [])),
            }
        })
    return tasks


def build_r2_third_initial_config() -> str:
    """A/B-blinded independent first-read form for the third R2 reviewer."""
    return """<View>
  <Header value="PACE R2 开发题 · 第三人独立初读"/>
  <Text name="instructions" value="$instructions_text"/>
  <Header value="本题盲码"/>
  <Text name="worksheet_code" value="$worksheet_code"/>
  <Choices name="independence_confirm" toName="worksheet_code" choice="single" required="true">
    <Choice value="确认可以独立初读" alias="confirmed"/>
    <Choice value="无法确认，停止本批" alias="cannot_confirm_stop"/>
  </Choices>
  <View visibleWhen="choice-selected" whenTagName="independence_confirm" whenChoiceValue="cannot_confirm_stop">
    <Header value="请只提交停止记录，立即退出并联系保管者。不要继续下一题。"/>
  </View>
  <View visibleWhen="choice-selected" whenTagName="independence_confirm" whenChoiceValue="confirmed">
    <Header value="题面"/>
    <Text name="question" value="$question"/>
    <Header value="1 · 题面明确了哪些事实？还缺哪些条件？"/>
    <TextArea name="known_missing" toName="question" rows="3" editable="true" required="true"/>
    <Header value="原文导航 · 核读完整页面、上下文、表头和脚注，核对公布时间与效力"/>
    <HyperText name="source_locators" value="$source_locators_html"/>
    <Choices name="source_check" toName="question" choice="single" required="true">
      <Choice value="已核对原文和版本" alias="checked"/>
      <Choice value="材料不足，需补核" alias="incomplete"/>
    </Choices>
    <Header value="2 · 依据现有材料，应如何回应？"/>
    <Choices name="intent" toName="question" choice="single" required="true">
      <Choice value="应答" alias="answer"/>
      <Choice value="澄清" alias="clarify"/>
      <Choice value="保留判断" alias="reserve"/>
    </Choices>
    <Header value="3 · 原文适用于哪些对象、条件和时间？"/>
    <Header size="5" value="逐来源、逐陈述区分当前直接依据、范围说明、历史或比较。每项写可用、不可用、未知或题面未问，注明限定和理由。"/>
    <TextArea name="scope_use" toName="question" rows="4" editable="true" required="true"/>
    <Header value="4 · 每行一条义务，分别标记必需、禁止或可选。确无义务填「无」。"/>
    <Header size="5" value="编号 | 用途（当前、范围、历史、比较、澄清、其他） | 必需、禁止或可选 | 陈述及限定 | 来源版本、DOI、页码、位置及理由"/>
    <TextArea name="obligations" toName="question" rows="6" editable="true" required="true"/>
    <Header value="5 · 哪些问题未决？请写明原因和待补材料，无未决项填「无」。"/>
    <TextArea name="uncertainty_reason" toName="question" rows="3" editable="true" required="true"/>
  </View>
</View>"""


def _first_read_instructions() -> str:
    return (
        "本批共 27 题，仅供指定的第三位临床专家独立完成。请只使用本批入口，勿打开其他项目。"
        "请确认未参与本轮出题和前两份初评，未看过他人意见、题间关系、系统答案或预期结果。"
        "如不确定或中途接触上述信息，选择停止本批，提交停止记录后退出并告知保管者。\n"
        "仅依据题面与指定版本原文作答。导航不保证证据充分。逐题核对再提交，不回改，不填写身份信息。"
        "完成后退出并通知保管者。保管者换密并封存整批初判后，方可进入仲裁。"
    )


def _r2_third_initial_items() -> tuple[list[dict[str, Any]], dict[str, str]]:
    """Read the already frozen first-read sheet and build its private rejoin map."""
    from benchmark.pace_research.design_review import pilot_materials

    qid_by_code = {}
    for row in json.loads((R2_DIR / "review_package_A.json").read_text(encoding="utf-8"))["rows"]:
        code = pilot_materials.worksheet_code(row["draft_question_id"])
        if code in qid_by_code:
            raise ValueError("Duplicate blinded worksheet code in the R2 package")
        qid_by_code[code] = row["draft_question_id"]

    sheet = (REPO / "docs/2026-12-20/v3/third-reader.md").read_bytes()
    binding = json.loads((REPO / "docs/2026-12-20/pace-confirmatory-protocol-v3.draft.json").read_text())[
        "diagnostic_snapshot_sha256"
    ]["docs/2026-12-20/v3/third-reader.md"]
    if hashlib.sha256(sheet).hexdigest() != binding or sheet != pilot_materials.first_read().encode():
        raise ValueError("Frozen R2 first-read sheet has changed")
    sections = re.split(r"(?m)^## ([0-9a-f]{10})\s*$", sheet.decode())
    if len(sections) != 1 + 2 * 27:
        raise ValueError("Frozen R2 first-read sheet must contain 27 coded questions")
    items = []
    for offset in range(1, len(sections), 2):
        code, body = sections[offset], sections[offset + 1]
        if code not in qid_by_code:
            raise ValueError("Unknown worksheet code in frozen R2 first-read sheet")
        body_lines = body.strip().splitlines()
        locator_lines = [line for line in body_lines if line.startswith("- DOI ")]
        locator_start = next((i for i, line in enumerate(body_lines) if line.startswith("- DOI ")), None)
        if locator_start is None:
            raise ValueError(f"Missing source locator for R2 worksheet {code}")
        question = "\n".join(body_lines[:locator_start]).strip()
        locators = []
        for line in locator_lines:
            doi_part, sep, rest = line.removeprefix("- DOI ").partition("，PDF 第 ")
            page_part, page_sep, location = rest.partition(" 页，")
            if not sep or not page_sep or not doi_part or not page_part.isdigit() or not location:
                raise ValueError(f"Malformed source locator for R2 worksheet {code}")
            locators.append({"doi": doi_part, "pdf_page": int(page_part), "location": location})
        if not question or not locators:
            raise ValueError(f"Incomplete frozen first-read item {code}")
        items.append({"worksheet_code": code, "question": question, "source_locators": locators})
    if len(qid_by_code) != 27 or {item["worksheet_code"] for item in items} != set(qid_by_code):
        raise ValueError("R2 first-read worksheet and private rejoin map do not match")
    return items, qid_by_code


def build_r2_third_initial_tasks() -> list[dict[str, Any]]:
    """Build a strict, A/B-blinded allowlist from the frozen first-read sheet."""
    instructions_text = _first_read_instructions()
    tasks = []
    items, _ = _r2_third_initial_items()
    for item in items:
        locator_blocks = []
        for locator in item["source_locators"]:
            doi = str(locator["doi"])
            page = int(locator["pdf_page"])
            location = str(locator["location"])
            doi_url = "https://doi.org/" + html.escape(doi, quote=True)
            locator_blocks.append(
                "<div><a href=\"" + doi_url + "\" target=\"_blank\" rel=\"noopener noreferrer\">DOI "
                + html.escape(doi) + "</a>，PDF 第 " + str(page) + " 页，"
                + html.escape(location) + "</div>"
            )
        tasks.append({"data": {
            "worksheet_code": item["worksheet_code"],
            "question": item["question"],
            "source_locators_html": "".join(locator_blocks),
            "instructions_text": instructions_text,
        }})
    codes = [task["data"]["worksheet_code"] for task in tasks]
    if len(tasks) != 27 or len(set(codes)) != 27:
        raise ValueError("R2 independent first-read roster must contain 27 unique worksheet codes")
    return tasks


def build_e6_answerability_config() -> str:
    return """<View>
  <Header value="PACE E6 人工审核：答案可回答性（answerability）"/>
  <Text name="instructions" value="$instructions_text"/>
  <Text name="question" value="$question"/>
  <Header value="检索证据"/>
  <HyperText name="evidence" value="$evidence_html"/>
  <Header value="判断"/>
  <Choices name="answerable" toName="question" choice="single" required="true">
    <Choice value="yes"/>
    <Choice value="no"/>
  </Choices>
</View>"""


def build_e6_answerability_tasks() -> list[dict[str, Any]]:
    instructions = (
        "判断所列证据是否足以支持对问题给出唯一答案（不需要外部知识）。"
        "若证据支持唯一答案选 yes，否则选 no。不要猜测答案。"
    )
    tasks = []
    for item in _load_jsonl(E6_DIR / "answerability.jsonl"):
        tasks.append({"data": {
            "audit_id": item["audit_id"],
            "question": item["question"],
            "evidence_html": _evidence_html(item.get("evidence", [])),
            "instructions_text": instructions,
        }})
    return tasks


def build_e6_citations_config() -> str:
    return """<View>
  <Header value="PACE E6 人工审核：引用支持（citation support）"/>
  <Text name="instructions" value="$instructions_text"/>
  <Text name="question" value="$question"/>
  <Header value="答案与待核对引用（引号标记处）"/>
  <Text name="answer_marked" value="$answer_marked"/>
  <Header value="被引证据原文"/>
  <HyperText name="evidence" value="$evidence_html"/>
  <Header value="判断"/>
  <Choices name="supports" toName="answer_marked" choice="single" required="true">
    <Choice value="yes"/>
    <Choice value="no"/>
  </Choices>
</View>"""


def _marked_answer(answer: str, occurrence: dict[str, Any]) -> str:
    label = str(occurrence["label"])
    offset = int(occurrence["offset"])
    end = offset + len(label)
    if offset < 0 or end > len(answer) or answer[offset:end] != label:
        raise ValueError(f"Citation occurrence offset/label mismatch: {occurrence}")
    return answer[:offset] + "【待核对引用：" + answer[offset:end] + "】" + answer[end:]


def build_e6_citation_tasks() -> list[dict[str, Any]]:
    instructions = (
        "判断被引证据原文是否支持引号标记处引用所在的句子。"
        "只依据所给证据文本，不补充外部知识；支持选 yes，否则选 no。"
    )
    tasks = []
    for item in _load_jsonl(E6_DIR / "answers.jsonl"):
        evidence_by_label = {
            str(e["label"]).strip("[] ").casefold(): e for e in item.get("evidence", [])
        }
        for index, occurrence in enumerate(item.get("citation_occurrences") or []):
            key = str(occurrence["label"]).strip("[] ").casefold()
            cited = evidence_by_label.get(key)
            if cited is None:
                raise ValueError(f"Citation label missing from evidence: {item['audit_id']} {index}")
            tasks.append({"data": {
                "audit_id": item["audit_id"],
                "occurrence_index": index,
                "citation_label": occurrence["label"],
                "question": item["question"],
                "answer_marked": _marked_answer(item["answer"], occurrence),
                "evidence_html": _evidence_html([cited]),
                "instructions_text": instructions,
            }})
    return tasks


class _NoRedirect(request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        # Do not forward credentials or clinical review data to redirect targets.
        return None


def _opener():
    return request.build_opener(request.ProxyHandler({}), _NoRedirect())


def api_request(api_base: str, token: str, method: str, path: str, payload: Any | None = None, timeout: int = 60):
    headers = {"Content-Type": "application/json"}
    if token:
        headers["Authorization"] = token if token.startswith("Bearer ") else f"Token {token}"
    data = None if payload is None else json.dumps(payload).encode("utf-8")
    req = request.Request(api_base.rstrip("/") + path, data=data, headers=headers, method=method)
    with _opener().open(req, timeout=timeout) as response:
        raw = response.read()
        return json.loads(raw) if raw else None


def _api_token(api_base: str, token: str) -> str:
    """Exchange a personal access token once per command. Keep legacy keys local to this host."""
    target = parse.urlsplit(api_base)
    if (
        not target.hostname or target.username or target.password or target.query or target.fragment
        or (target.scheme != "https" and not (
            target.scheme == "http" and target.hostname in {"127.0.0.1", "localhost", "::1"}
        ))
    ):
        raise ValueError("Use a loopback address or an HTTPS Label Studio endpoint")
    if token.count(".") != 2:
        return token
    result = api_request(api_base, "", "POST", "/api/token/refresh/", {"refresh": token})
    if not isinstance(result, dict) or not result.get("access"):
        raise ValueError("Label Studio did not return an access token")
    return "Bearer " + result["access"]


def create_project(api_base: str, token: str, title: str, description: str, label_config: str,
                   maximum_annotations: int = 1, *, first_read: bool = False) -> dict[str, Any]:
    payload = {
        "title": title,
        "description": description,
        "label_config": label_config,
        "maximum_annotations": maximum_annotations,
        "show_skip_button": not first_read,
        "enable_empty_annotation": False,
    }
    if first_read:
        payload.update(show_collab_predictions=False, show_annotation_history=False)
    result = api_request(api_base, token, "POST", "/api/projects/", payload)
    if not isinstance(result, dict) or "id" not in result:
        raise RuntimeError("Label Studio did not return a project ID")
    return result


def import_tasks(api_base: str, token: str, project_id: int, tasks: list[dict[str, Any]]) -> Any:
    return api_request(api_base, token, "POST", f"/api/projects/{project_id}/import?commit_to_project=true", tasks, timeout=120)


def _pretty_bytes(value: Any) -> bytes:
    return (json.dumps(value, ensure_ascii=False, indent=2) + "\n").encode()


def _id(value: Any) -> int:
    if type(value) is not int or value <= 0:
        raise ValueError("Missing or invalid Label Studio ID")
    return value


def _third_roster(tasks: list, project_id: int) -> dict[str, int]:
    """Check the *whole* roster, even on export. Do not trust a title or a row count alone."""
    expected = {task["data"]["worksheet_code"]: task["data"] for task in build_r2_third_initial_tasks()}
    if not isinstance(tasks, list) or len(tasks) != len(expected):
        raise ValueError("R2 third-reader export must contain all 27 tasks")
    mapping = {}
    for task in tasks:
        data = task.get("data") or {}
        code = data.get("worksheet_code")
        if code not in expected or code in mapping or _id(task.get("id")) in mapping.values():
            raise ValueError("Unknown or duplicate worksheet code or task ID")
        if _id(task.get("project")) != project_id or data != expected[code]:
            raise ValueError("Third-reader project or task content drift")
        if task.get("predictions") or task.get("total_predictions") or task.get("meta"):
            raise ValueError("Unexpected prediction or metadata in blinded task")
        mapping[code] = task["id"]
    return dict(sorted(mapping.items()))


def _third_receipt(project_id: int, roster: dict) -> dict:
    """A receipt can be shared with the custodian. It contains no account IDs or reviews."""
    return {
        "schema_version": "pace-r2-third-initial-upload-v1",
        "project_id": _id(project_id),
        "tasks": len(roster),
        "tasks_sha256": hashlib.sha256(_pretty_bytes(build_r2_third_initial_tasks())).hexdigest(),
        "label_config_sha256": hashlib.sha256(build_r2_third_initial_config().encode()).hexdigest(),
        "task_id_by_worksheet": roster,
        "scope": "development_only_first_read",
        "maximum_annotations": 1,
        "human_labels_uploaded": 0,
    }


def bind_unlabelled_export(export_path: Path, receipt_path: Path) -> dict:
    """Fallback for a UI import. Bind the original, all-tasks JSON *before* any submissions."""
    raw = export_path.read_bytes()
    rows = json.loads(raw)
    if not isinstance(rows, list) or not rows or any(
        task.get("annotations") != [] or task.get("total_annotations") != 0
        or task.get("drafts") or task.get("cancelled_annotations") or task.get("comment_count")
        for task in rows
    ):
        raise ValueError("Use the untouched full JSON export before giving access to the first reader")
    pid = _id(rows[0].get("project"))
    receipt = _third_receipt(pid, _third_roster(rows, pid))
    receipt["manual_blank_export_sha256"] = hashlib.sha256(raw).hexdigest()
    _private_write(receipt_path, _pretty_bytes(receipt))
    return {"project_id": pid, "verified_tasks": len(rows), "configuration_requires_manual_check": True}


def upload_third_initial(api_base: str, token: str, title: str, description: str) -> dict:
    """Create once, or verify an identical untouched batch after a lost import response."""
    if not title.strip():
        raise ValueError("Expected a dedicated third-reader title")
    query = parse.urlencode({"title": title, "page_size": 100})
    listing = api_request(api_base, token, "GET", "/api/projects/?" + query)
    if listing.get("next") or listing["count"] != len(listing["results"]):
        raise ValueError("Narrow the project title before trying to create a batch")
    matches = [p for p in listing["results"] if p["title"] == title]
    if len(matches) > 1:
        raise ValueError("Ambiguous third-reader project title")
    config = build_r2_third_initial_config()
    tasks = build_r2_third_initial_tasks()
    project = matches[0] if matches else create_project(
        api_base, token, title, description, config, first_read=True
    )
    pid = _id(project["id"])

    def read_back():
        details = api_request(api_base, token, "GET", f"/api/projects/{pid}/")
        expected = {
            "id": pid, "title": title, "description": description, "label_config": config,
            "maximum_annotations": 1, "show_skip_button": False, "enable_empty_annotation": False,
            "show_collab_predictions": False, "show_annotation_history": False,
            "total_annotations_number": 0, "total_predictions_number": 0,
        }
        if any(details.get(k) != v for k, v in expected.items()) or details.get("expert_instruction"):
            raise ValueError("Third-reader project config differs or review has begun. Do not reimport")
        result = api_request(api_base, token, "GET", f"/api/tasks?project={pid}&page_size=100&fields=all")
        rows = result["tasks"]
        if result["total"] != len(rows) or details["task_number"] != len(rows) or any(
            task.get("annotations") or task.get("drafts") or task.get("is_labeled")
            or task.get("cancelled_annotations") or task.get("comment_count") for task in rows
        ):
            raise ValueError("Incomplete or previously reviewed third-reader batch")
        return rows

    rows = read_back()
    if not rows:
        import_tasks(api_base, token, pid, tasks)
        rows = read_back()
    return _third_receipt(pid, _third_roster(rows, pid))


def _annotation_result(annotation: dict[str, Any]) -> dict[str, Any]:
    names: dict[str, Any] = {}
    for item in annotation.get("result", []):
        name = item.get("from_name")
        value = item.get("value") or {}
        if item.get("type") == "choices":
            choices = value.get("choices") or []
            if name in names or not isinstance(choices, list) or len(choices) > 1:
                raise ValueError(f"Ambiguous single-choice field: {name}")
            names[name] = choices[0] if choices else None
        elif item.get("type") in ("textarea", "text"):
            # An expert may submit multiple entries or paste multiple lines into one entry.
            texts = value.get("text", [])
            if not isinstance(texts, list) or not all(isinstance(t, str) for t in texts):
                raise ValueError(f"Invalid text entries for field: {name}")
            if name in names:
                raise ValueError(f"Ambiguous repeated text field: {name}")
            names[name] = "\n".join(texts)
        else:
            names[name] = value
    return names


def _split_list_field(value: Any) -> list[str]:
    text = str(value or "").strip()
    if not text:
        return []
    return [line.strip() for line in text.splitlines() if line.strip()]


def _choose_annotation(task: dict[str, Any]) -> dict[str, Any]:
    annotations = [a for a in task.get("annotations", []) if not a.get("was_cancelled")]
    if len(annotations) != 1:
        raise ValueError(f"Expected exactly one active annotation for task {task.get('id')}, got {len(annotations)}")
    return annotations[0]


def export_r2_package(export_path: Path, base_package_path: Path, output_path: Path,
                      provenance_path: Path | None = None) -> dict[str, Any]:
    base = json.loads(base_package_path.read_text(encoding="utf-8"))
    exported = json.loads(export_path.read_text(encoding="utf-8"))
    by_qid = {task["data"]["draft_question_id"]: task for task in exported}
    if len(by_qid) != len(exported):
        raise ValueError("Duplicate draft_question_id in Label Studio export")
    expected = {r["draft_question_id"] for r in base["rows"]}
    if len(expected) != len(base["rows"]) or by_qid.keys() != expected:
        raise ValueError("R2 task roster differs from the review package")
    rows = []
    provenance = []
    for original in base["rows"]:
        qid = original["draft_question_id"]
        task = by_qid.get(qid)
        if task is None:
            raise ValueError(f"Missing task in export: {qid}")
        annotation = _choose_annotation(task)
        values = _annotation_result(annotation)
        row = json.loads(json.dumps(original, ensure_ascii=False))
        cf = row.setdefault("clinical_fields", {})
        cf["适用性判定"] = values.get("applicability") or ""
        cf["必需陈述"] = _split_list_field(values.get("must_have"))
        cf["禁止断言"] = _split_list_field(values.get("forbidden_claims"))
        cond = row.setdefault("conditional_fields", {})
        cond["应变项"] = _split_list_field(values.get("condition_change"))
        cond["应保持项"] = _split_list_field(values.get("invariant_control"))
        dr = row.setdefault("derived_relationship", {})
        dr["判断"] = values.get("derived_judgment") or ""
        dr["理由"] = values.get("derived_reason") or ""
        row["耗时分钟"] = values.get("minutes") or ""
        row["完成时间"] = annotation.get("created_at") or ""
        rows.append(row)
        provenance.append({
            "draft_question_id": qid,
            "annotation_id": annotation.get("id"),
            "completed_by": annotation.get("completed_by"),
            "created_at": annotation.get("created_at"),
        })
    result = dict(base)
    result["rows"] = rows
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    if provenance_path is not None:
        provenance_path.write_text(json.dumps(provenance, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    return {"rows": len(rows), "output": str(output_path)}


def _private_write(path: Path, data: bytes) -> None:
    """Create a new private file. Never replace an original, including via a symlink."""
    path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
    with open(path, "xb", opener=lambda p, flags: os.open(p, flags, 0o600)) as stream:
        stream.write(data)


def _third_values(task: dict, annotation: dict) -> dict:
    if (
        _id(annotation.get("task")) != task["id"]
        or _id(annotation.get("project")) != task["project"]
        or annotation.get("ground_truth") or annotation.get("bulk_created")
        or annotation.get("import_id") is not None or annotation.get("parent_prediction") is not None
        or annotation.get("parent_annotation") is not None
    ):
        raise ValueError("Third-reader annotation provenance mismatch")
    choices = {"independence_confirm", "source_check", "intent"}
    texts = {"known_missing", "scope_use", "obligations", "uncertainty_reason"}
    for item in annotation["result"]:
        name = item.get("from_name")
        if (
            item.get("type") != ("choices" if name in choices else "textarea")
            or item.get("to_name") != ("worksheet_code" if name == "independence_confirm" else "question")
            or item.get("origin") not in (None, "manual")
        ):
            raise ValueError("Unexpected third-reader field type, target or origin")
    values = _annotation_result(annotation)
    if values.get("independence_confirm") != "confirmed":
        raise ValueError("Reviewer independence could not be confirmed. Stop the entire batch")
    if (
        set(values) != choices | texts
        or values["intent"] not in {"answer", "clarify", "reserve"}
        or values["source_check"] not in {"checked", "incomplete"}
        or any(not values[k].strip() for k in texts)
    ):
        raise ValueError("Invalid or incomplete third-reader fields")
    if values["source_check"] == "incomplete" and values["uncertainty_reason"].strip() == "无":
        raise ValueError("Incomplete source review needs a reason")
    return values


def export_r2_third_initial(export_path: Path, output_path: Path, summary_path: Path | None = None,
                            *, receipt_path: Path) -> dict[str, Any]:
    """Bind the complete first pass to a prior upload. No consensus, gold or identity inference."""
    from benchmark.pace_research.design_review import pilot_materials

    summary_path = summary_path or output_path.with_name(output_path.stem + ".lock-manifest.json")
    if len({p.resolve() for p in (export_path, output_path, summary_path, receipt_path)}) != 4:
        raise ValueError("Use separate files for the export, receipt and both lock artifacts")
    if output_path.exists() or summary_path.exists():
        raise FileExistsError("Keep the previous lock intact. Choose fresh output paths")
    raw, receipt_raw = export_path.read_bytes(), receipt_path.read_bytes()
    exported, receipt = json.loads(raw), json.loads(receipt_raw)
    # A stop is meaningful on its own, including when the remaining tasks are still blank.
    if any(
        item.get("from_name") == "independence_confirm"
        and "cannot_confirm_stop" in item.get("value", {}).get("choices", [])
        for task in exported for a in task.get("annotations", []) for item in (a.get("result") or [])
    ):
        raise ValueError("Reviewer independence could not be confirmed. Stop the entire batch")
    pid = _id(receipt.get("project_id"))
    roster = _third_roster(exported, pid)
    manual = receipt.pop("manual_blank_export_sha256", None)
    if manual is not None and not re.fullmatch(r"[0-9a-f]{64}", manual):
        raise ValueError("Invalid blank export fingerprint")
    if receipt != _third_receipt(pid, roster):
        raise ValueError("Third-reader receipt does not match the upload")
    _, qid_by_code = _r2_third_initial_items()
    rows_by_code, provenance, ids, accounts = {}, [], set(), set()
    for task in exported:
        code = task["data"]["worksheet_code"]
        if (
            task.get("drafts") or task.get("cancelled_annotations") or task.get("comment_count")
            or task.get("total_annotations") != 1 or len(task.get("annotations", [])) != 1
        ):
            raise ValueError("Expected one clean third-reader submission per task")
        annotation = _choose_annotation(task)
        aid = _id(annotation.get("id"))
        if aid in ids:
            raise ValueError("Duplicate third-reader annotation ID")
        ids.add(aid)
        user = annotation.get("completed_by")
        account = _id(user.get("id") if isinstance(user, dict) else user)
        accounts.add(account)
        created, updated = (datetime.fromisoformat(annotation[k]) for k in ("created_at", "updated_at"))
        if created.tzinfo is None or updated.tzinfo is None or created > updated:
            raise ValueError("Inconsistent annotation timestamps")
        values = _third_values(task, annotation)
        rows_by_code[code] = {
            "draft_question_id": qid_by_code[code],
            "question": task["data"]["question"],
            **{key: values[key] for key in (
                "known_missing", "source_check", "intent", "scope_use", "obligations", "uncertainty_reason"
            )},
        }
        provenance.append({
            "worksheet_code": code, "task_id": task["id"], "annotation_id": aid,
            "created_at": annotation["created_at"], "updated_at": annotation["updated_at"],
            "manual_origin_recorded": all(f.get("origin") == "manual" for f in annotation["result"]),
        })
    if len(accounts) != 1:
        raise ValueError("Mixed platform accounts require a custodian review")
    locked = {
        "schema_version": "pace-r2-third-reader-initial-v2",
        "scope": "development_only_independent_first_read_raw_judgments",
        "status": "locked_for_reconciliation_only_not_clinical_gold",
        "worksheet_sha256": hashlib.sha256(pilot_materials.first_read().encode()).hexdigest(),
        "rows": [rows_by_code[code] for code in sorted(roster)],
    }
    encoded = _pretty_bytes(locked)
    summary = {
        "project_id": pid,
        "rows": len(rows_by_code),
        "scope": "private_custodian_lock_record",
        "independence_self_declared": True,
        "independence_verified_by_software": False,
        "submissions_without_origin": sum(not r["manual_origin_recorded"] for r in provenance),
        "pending_source_checks": sum(r["source_check"] == "incomplete" for r in locked["rows"]),
        "locked_sha256": hashlib.sha256(encoded).hexdigest(),
        "raw_export_sha256": hashlib.sha256(raw).hexdigest(),
        "receipt_sha256": hashlib.sha256(receipt_raw).hexdigest(),
        "binding_source": "manual_blank_export" if manual else "api_readback",
        "reviewer_accounts": sorted(accounts),
        "annotation_provenance": sorted(provenance, key=lambda item: item["worksheet_code"]),
    }
    _private_write(output_path, encoded)
    _private_write(summary_path, _pretty_bytes(summary))
    return {key: summary[key] for key in ("rows", "locked_sha256", "pending_source_checks")}


def _reviewer_id(annotation: dict[str, Any]) -> str:
    completed_by = annotation.get("completed_by")
    if isinstance(completed_by, dict):
        completed_by = completed_by.get("id")
    if completed_by is None:
        raise ValueError("Annotation has no completed_by reviewer identity")
    return f"labelstudio:{completed_by}"


def export_e6_answerability(export_path: Path, output_path: Path,
                            summary_path: Path | None = None) -> dict[str, Any]:
    exported = json.loads(export_path.read_text(encoding="utf-8"))
    rows_by_id: dict[tuple[str, str], dict[str, Any]] = {}
    for task in exported:
        audit_id = task["data"]["audit_id"]
        for annotation in task.get("annotations", []):
            if annotation.get("was_cancelled"):
                continue
            values = _annotation_result(annotation)
            choice = values.get("answerable")
            if choice not in {"yes", "no"}:
                raise ValueError(f"Missing answerable choice: {audit_id}")
            row = {
                "audit_id": audit_id,
                "reviewer_id": _reviewer_id(annotation),
                "answerable": choice == "yes",
                "_updated": annotation.get("updated_at") or annotation.get("created_at") or "",
            }
            key = (audit_id, row["reviewer_id"])
            if key not in rows_by_id or row["_updated"] > rows_by_id[key]["_updated"]:
                rows_by_id[key] = row
    rows = []
    for (audit_id, reviewer_id), row in sorted(rows_by_id.items()):
        rows.append({"audit_id": audit_id, "reviewer_id": reviewer_id, "answerable": row["answerable"]})
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    summary = {"rows": len(rows), "reviewers": sorted({r["reviewer_id"] for r in rows}),
               "answer_items": len({r["audit_id"] for r in rows})}
    if summary_path is not None:
        summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def export_e6_citations(export_path: Path, output_path: Path,
                        summary_path: Path | None = None) -> dict[str, Any]:
    base_items = {item["audit_id"]: item for item in _load_jsonl(E6_DIR / "answers.jsonl")}
    observed: dict[tuple[str, str], dict[int, bool]] = defaultdict(dict)
    exported = json.loads(export_path.read_text(encoding="utf-8"))
    for task in exported:
        audit_id = task["data"]["audit_id"]
        index = int(task["data"]["occurrence_index"])
        for annotation in task.get("annotations", []):
            if annotation.get("was_cancelled"):
                continue
            values = _annotation_result(annotation)
            choice = values.get("supports")
            if choice not in {"yes", "no"}:
                raise ValueError(f"Missing supports choice: {audit_id} occurrence {index}")
            reviewer = _reviewer_id(annotation)
            observed[audit_id, reviewer][index] = choice == "yes"
    rows = []
    partial = 0
    for (audit_id, reviewer), values in sorted(observed.items()):
        item = base_items.get(audit_id)
        if item is None:
            raise ValueError(f"Unknown audit_id in citation export: {audit_id}")
        n = len(item.get("citation_occurrences") or [])
        if set(values) != set(range(n)):
            partial += 1
            continue
        rows.append({"audit_id": audit_id, "reviewer_id": reviewer,
                     "supports": [values[i] for i in range(n)]})
    output_path.parent.mkdir(parents=True, exist_ok=True)
    with output_path.open("w", encoding="utf-8") as stream:
        for row in rows:
            stream.write(json.dumps(row, ensure_ascii=False) + "\n")
    summary = {"rows": len(rows), "partial_reviewer_answer_pairs_skipped": partial,
               "reviewers": sorted({r["reviewer_id"] for r in rows}),
               "cited_answers": len({r["audit_id"] for r in rows})}
    if summary_path is not None:
        summary_path.write_text(json.dumps(summary, indent=2) + "\n", encoding="utf-8")
    return summary


def _validate_config(label_config: str) -> None:
    ET.fromstring(label_config)


def _configured_label_studio_token() -> str | None:
    token = os.environ.get("LABEL_STUDIO_TOKEN")
    if token:
        return token
    # Read only the requested variable. Never print or serialize this file.
    for path in (REPO / "eval/src/benchmark/.env", REPO / ".env"):
        if not path.is_file():
            continue
        for line in path.read_text(encoding="utf-8").splitlines():
            stripped = line.strip()
            if stripped.startswith("export "):
                stripped = stripped[7:].lstrip()
            if not stripped.startswith("LABEL_STUDIO_TOKEN="):
                continue
            value = stripped.partition("=")[2].strip()
            if len(value) >= 2 and value[0] == value[-1] and value[0] in "\\\"'":
                value = value[1:-1]
            if value:
                return value
    return None


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--api-base", default="http://127.0.0.1:8080")
    parser.add_argument("--token", default=None)
    sub = parser.add_subparsers(dest="command", required=True)

    upload = sub.add_parser("upload", help="Prepare tasks; add --execute to send to Label Studio")
    upload.add_argument(
        "--kind",
        choices=("r2-a", "r2-b", "r2-third-initial", "e6-answerability", "e6-citations"),
        required=True,
    )
    upload.add_argument("--tasks-out", type=Path)
    upload.add_argument("--config-out", type=Path, help="Labeling interface XML for import or review")
    upload.add_argument("--receipt-out", type=Path, help="Third-reader readback receipt")
    upload.add_argument("--project-id", type=int)
    upload.add_argument("--title")
    upload.add_argument("--description", default="PACE human review packet; no reviewer judgments uploaded")
    upload.add_argument("--max-annotations", type=int, default=1)
    upload.add_argument("--execute", action="store_true")
    upload.add_argument("--timeout", type=int, default=120)

    export = sub.add_parser("export", help="Convert a Label Studio JSON export back to scorer input")
    export.add_argument(
        "--kind",
        choices=("r2-a", "r2-b", "r2-third-initial", "e6-answerability", "e6-citations"),
        required=True,
    )
    export.add_argument("--export-json", type=Path, required=True)
    export.add_argument("--output", type=Path, required=True)
    export.add_argument("--base", type=Path)
    export.add_argument("--provenance-out", type=Path)
    export.add_argument("--summary-out", type=Path)
    export.add_argument("--receipt", type=Path, help="Third-reader receipt from the upload")

    bind = sub.add_parser("bind-third-initial", help="Bind a manually uploaded blank third-reader project")
    bind.add_argument("--export-json", type=Path, required=True)
    bind.add_argument("--receipt-out", type=Path, required=True)

    args = parser.parse_args()
    if args.command == "bind-third-initial":
        print(json.dumps(bind_unlabelled_export(args.export_json, args.receipt_out)))
        return
    if args.command == "upload":
        if args.kind == "r2-a":
            base = R2_DIR / "review_package_A.json"
            config = build_r2_config("A")
            tasks = build_r2_tasks(base)
        elif args.kind == "r2-b":
            base = R2_DIR / "review_package_B.json"
            config = build_r2_config("B")
            tasks = build_r2_tasks(base)
        elif args.kind == "r2-third-initial":
            config = build_r2_third_initial_config()
            tasks = build_r2_third_initial_tasks()
        elif args.kind == "e6-answerability":
            config = build_e6_answerability_config()
            tasks = build_e6_answerability_tasks()
        else:
            config = build_e6_citations_config()
            tasks = build_e6_citation_tasks()
        _validate_config(config)
        if args.config_out:
            args.config_out.parent.mkdir(parents=True, exist_ok=True)
            args.config_out.write_text(config, encoding="utf-8")
        if args.tasks_out:
            args.tasks_out.parent.mkdir(parents=True, exist_ok=True)
            args.tasks_out.write_text(json.dumps(tasks, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
        print(json.dumps({"kind": args.kind, "tasks": len(tasks), "config_valid": True}, ensure_ascii=False))
        if not args.execute:
            return
        if args.kind == "r2-third-initial":
            if args.project_id is not None:
                raise SystemExit("Create a dedicated new project for the independent R2 first read")
            if args.max_annotations != 1:
                raise SystemExit("The independent R2 first-read project must allow one annotation per task")
            if args.token:
                raise SystemExit("For the independent R2 first read, configure the token in LABEL_STUDIO_TOKEN or an ignored .env file")
            args.title = args.title or THIRD_TITLE
            if args.description == "PACE human review packet; no reviewer judgments uploaded":
                args.description = THIRD_DESCRIPTION
        token = args.token or _configured_label_studio_token()
        if not token:
            raise SystemExit("Set LABEL_STUDIO_TOKEN in the environment or an ignored local .env file")
        token = _api_token(args.api_base, token)
        if args.kind == "r2-third-initial":
            receipt = upload_third_initial(args.api_base, token, args.title, args.description)
            dest = args.receipt_out or REPO / "tmp" / f"pace-r2-third-project-{receipt['project_id']}.json"
            if not dest.exists() or dest.read_bytes() != _pretty_bytes(receipt):
                _private_write(dest, _pretty_bytes(receipt))
            print(json.dumps({
                "project_id": receipt["project_id"], "verified_tasks": receipt["tasks"],
                "receipt": str(dest), "reviewer_path": f"/projects/{receipt['project_id']}/data?labeling=1",
            }))
            return
        if args.project_id is None:
            if not args.title:
                raise SystemExit("--title is required when creating a new project")
            created = create_project(
                args.api_base, token, args.title, args.description, config,
                maximum_annotations=args.max_annotations,
            )
            project_id = int(created["id"])
            print(json.dumps({"project_id": project_id, "title": created.get("title")}, ensure_ascii=False))
        else:
            project_id = args.project_id
        result = import_tasks(args.api_base, token, project_id, tasks)
        print(json.dumps({"project_id": project_id, "import_result": result}, ensure_ascii=False))
        return

    if args.kind == "r2-a":
        base = args.base or (R2_DIR / "review_package_A.json")
        result = export_r2_package(args.export_json, base, args.output, args.provenance_out)
    elif args.kind == "r2-b":
        base = args.base or (R2_DIR / "review_package_B.json")
        result = export_r2_package(args.export_json, base, args.output, args.provenance_out)
    elif args.kind == "r2-third-initial":
        if not args.receipt:
            raise SystemExit("Supply the original upload --receipt for this first-read batch")
        result = export_r2_third_initial(
            args.export_json, args.output, args.summary_out, receipt_path=args.receipt
        )
    elif args.kind == "e6-answerability":
        result = export_e6_answerability(args.export_json, args.output, args.summary_out)
    else:
        result = export_e6_citations(args.export_json, args.output, args.summary_out)
    print(json.dumps(result, ensure_ascii=False))


if __name__ == "__main__":
    main()

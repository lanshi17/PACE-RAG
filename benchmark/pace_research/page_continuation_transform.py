"""Source-bound page-boundary continuation repair for paired development cases.

The repair only bridges a verified sentence continuation from the immediately
following page, only for dating questions, and applies symmetrically to both
arms. It does not alter retrieval scores or claim that neighboring evidence is
semantically relevant; the task gate and pinned source hashes make that choice
explicit and auditable.
"""
from __future__ import annotations

import copy
import hashlib
import re
import sqlite3
from pathlib import Path
from typing import Any

SOURCE_ID = "ISUOG-midtrimester-2022"
PREVIOUS_ANCHOR_ID = 264
CONTINUATION_ANCHOR_ID = 265
SOURCE_PDF_SHA256 = "182ace79c14ca6168e3776db551093ff134c273f9d056d97c601bd78c4eed97b"
PREVIOUS_DB_TEXT_SHA256 = "7fa9986b75ec91735ee49fe4f1b97a455d4a85eec0451c900fa3c81317fecf3e"
CONTINUATION_DB_TEXT_SHA256 = "babb17a04782ab79df4c65766bb388b06a37619683e0b0835be2bd63c1f63a89"
PREVIOUS_CASE_TEXT_SHA256 = "76a7acea72f8a4428a5f6b96e7de4844fcadf9590dfbe9b0c7b1ecda9cb13b85"
CONTINUATION_START = 173
CONTINUATION_END = 420
CONTINUATION_TEXT_SHA256 = "1fc65170168a1a1084829bc574a2585539757db159a13559122a6a571c32e061"


def _sha(text: str | bytes) -> str:
    payload = text.encode("utf-8") if isinstance(text, str) else text
    return hashlib.sha256(payload).hexdigest()


def load_verified_continuation(evidence_db_path: Path, pdf_path: Path) -> dict[str, Any]:
    """Load one exact adjacent-page continuation after validating DB and PDF provenance."""
    pdf_bytes = Path(pdf_path).read_bytes()
    if _sha(pdf_bytes) != SOURCE_PDF_SHA256:
        raise ValueError("continuation source PDF hash mismatch")
    connection = sqlite3.connect(f"file:{Path(evidence_db_path).resolve()}?mode=ro", uri=True)
    try:
        rows = connection.execute(
            """SELECT a.anchor_id, a.page_start, a.page_end, a.text_sha256,
                      t.text, s.pdf_sha256
               FROM evidence_anchors a
               JOIN chunk_texts t USING(anchor_id)
               JOIN source_documents s USING(source_id)
               WHERE a.source_id = ? AND a.anchor_id IN (?, ?)""",
            (SOURCE_ID, PREVIOUS_ANCHOR_ID, CONTINUATION_ANCHOR_ID),
        ).fetchall()
    finally:
        connection.close()
    by_id = {int(row[0]): row for row in rows}
    if set(by_id) != {PREVIOUS_ANCHOR_ID, CONTINUATION_ANCHOR_ID}:
        raise ValueError("expected adjacent source anchors are absent")
    previous, next_page = by_id[PREVIOUS_ANCHOR_ID], by_id[CONTINUATION_ANCHOR_ID]
    if (int(previous[1]), int(previous[2]), previous[3], previous[5]) != (
        3, 3, PREVIOUS_DB_TEXT_SHA256, SOURCE_PDF_SHA256
    ):
        raise ValueError("previous-page anchor provenance mismatch")
    if (int(next_page[1]), int(next_page[2]), next_page[3], next_page[5]) != (
        4, 4, CONTINUATION_DB_TEXT_SHA256, SOURCE_PDF_SHA256
    ):
        raise ValueError("continuation-page anchor provenance mismatch")
    next_text = str(next_page[4])
    continuation = next_text[CONTINUATION_START:CONTINUATION_END]
    if _sha(continuation) != CONTINUATION_TEXT_SHA256:
        raise ValueError("continuation span hash mismatch")
    if "may be" not in str(previous[4]) or not continuation.startswith("the most accurate predictor"):
        raise ValueError("source pages no longer form the expected sentence continuation")
    return {
        "source_id": SOURCE_ID,
        "previous_anchor_id": PREVIOUS_ANCHOR_ID,
        "continuation_anchor_id": CONTINUATION_ANCHOR_ID,
        "previous_page": 3,
        "continuation_page": 4,
        "pdf_sha256": SOURCE_PDF_SHA256,
        "previous_db_text_sha256": PREVIOUS_DB_TEXT_SHA256,
        "continuation_db_text_sha256": CONTINUATION_DB_TEXT_SHA256,
        "continuation_start": CONTINUATION_START,
        "continuation_end": CONTINUATION_END,
        "continuation_text_sha256": CONTINUATION_TEXT_SHA256,
        "text": continuation,
    }


def _is_dating_question(question: str) -> bool:
    value = str(question).casefold()
    has_dating_intent = bool(re.search(r"\b(?:gestational age|gestation|dating|date the pregnancy)\b", value)
                             or any(term in value for term in ("孕周", "孕龄", "定孕", "孕期定年")))
    has_matching_boundary = bool(re.search(r"\b14\s*weeks?\b", value) or "14周" in value)
    return has_dating_intent and has_matching_boundary


def transform_paired_cases(cases: list[dict[str, Any]], bridge: dict[str, Any]) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """Append the source continuation to both arms only for matching dating cases."""
    result = copy.deepcopy(cases)
    changes: list[dict[str, Any]] = []
    for case in result:
        if not _is_dating_question(str(case.get("question", ""))):
            continue
        systems = case.get("systems")
        if not isinstance(systems, dict) or set(systems) != {"PACE", "ReMe"}:
            raise ValueError("continuation bridge requires exactly PACE and ReMe arms")
        matches: dict[str, list[dict[str, Any]]] = {}
        for arm in ("PACE", "ReMe"):
            matches[arm] = [
                item for item in systems[arm]
                if item.get("source_id") == SOURCE_ID
                and str(item.get("candidate_id", item.get("anchor_id", ""))) == str(PREVIOUS_ANCHOR_ID)
                and _sha(str(item.get("text", ""))) == PREVIOUS_CASE_TEXT_SHA256
            ]
        if bool(matches["PACE"]) != bool(matches["ReMe"]):
            raise ValueError(f"asymmetric previous-page evidence in {case['question_id']}")
        if not matches["PACE"]:
            continue
        if len(matches["PACE"]) != 1 or len(matches["ReMe"]) != 1:
            raise ValueError(f"expected one previous-page anchor per arm in {case['question_id']}")
        for arm in ("PACE", "ReMe"):
            previous = matches[arm][0]
            if _sha(str(previous.get("text", ""))) != PREVIOUS_CASE_TEXT_SHA256:
                raise ValueError(f"case previous-page text hash mismatch for {case['question_id']}/{arm}")
            before_page_footer = str(previous["text"]).split("© 2022 International Society", 1)[0]
            if not before_page_footer.rstrip().endswith("may be"):
                raise ValueError(f"previous-page text is not truncated at the verified continuation point: {case['question_id']}/{arm}")
            already_present = [item for item in systems[arm]
                               if item.get("source_id") == SOURCE_ID
                               and str(item.get("candidate_id", item.get("anchor_id", ""))) == str(CONTINUATION_ANCHOR_ID)]
            if already_present:
                raise ValueError(f"continuation anchor already present for {case['question_id']}/{arm}")
            if arm == "PACE":
                addition = {"candidate_id": CONTINUATION_ANCHOR_ID, "fragment_id": "265:1",
                            "source_id": SOURCE_ID, "text": bridge["text"]}
            else:
                addition = {"anchor_id": CONTINUATION_ANCHOR_ID,
                            "source_id": SOURCE_ID, "text": bridge["text"]}
            previous_index = next((index for index, item in enumerate(systems[arm])
                                   if item is previous), None)
            if previous_index is None:
                raise ValueError(f"previous-page anchor disappeared for {case['question_id']}/{arm}")
            systems[arm].insert(previous_index + 1, addition)
        case.pop("generation_messages_sha256", None)
        changes.append({"question_id": case["question_id"], "source_id": SOURCE_ID,
                        "previous_anchor_id": PREVIOUS_ANCHOR_ID,
                        "continuation_anchor_id": CONTINUATION_ANCHOR_ID,
                        "continuation_page": 4, "continuation_text_sha256": bridge["continuation_text_sha256"],
                        "applied_symmetrically": True})
    return result, changes

"""Tests for the pre-signoff review package and draft validator."""

from __future__ import annotations

import hashlib
import json
from pathlib import Path

import pytest

from pace_rag_eval.development_pilot_prereview import (
    PACKAGE_FILE_NAMES,
    build_package,
    load_prior_review_views,
    main,
    validate_prereview_draft,
)
from pace_rag_eval.development_pilot_signoff import (
    DEFAULT_GOLD_PATH,
    DEFAULT_SIGNOFF_PATH,
    REPO_ROOT,
    load_expected,
    render_gold_template,
    render_signoff_template,
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _write_json(path: Path, payload: object) -> Path:
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def _filled_draft(tmp_path: Path) -> tuple[Path, Path]:
    gold = render_gold_template()
    for row in gold["questions"]:
        row["applicability"] = {
            evidence_id: "Applicable" for evidence_id in row["candidate_evidence_ids"]
        }
        row["required_obligations"] = [f"必需义务：{row['draft_question_id']}"]
        row["forbidden_assertions"] = [f"禁止断言：{row['draft_question_id']}"]
        if row["variant_type"] == "condition_change":
            row["conditional_change_obligations"] = ["条件改变后按新条件回答"]
        if row["variant_type"] == "invariant_control":
            row["invariant_obligations"] = ["等义题保持原义务"]
    gold_path = _write_json(tmp_path / "gold-draft.json", gold)

    signoff = render_signoff_template()
    signoff["approved_question_ids"] = [
        row["draft_question_id"] for row in gold["questions"]
    ]
    signoff_path = _write_json(tmp_path / "signoff-draft.json", signoff)
    return gold_path, signoff_path


def test_package_is_deterministic_and_self_contained(tmp_path: Path) -> None:
    before_gold = DEFAULT_GOLD_PATH.read_bytes()
    before_signoff = DEFAULT_SIGNOFF_PATH.read_bytes()
    first = build_package(tmp_path / "a")
    second = build_package(tmp_path / "b")

    assert set(first) == set(PACKAGE_FILE_NAMES) | {"provenance.json"}
    assert first == second
    assert {path.name for path in (tmp_path / "a").iterdir()} == set(first)
    for name, text in first.items():
        assert (tmp_path / "a" / name).read_text(encoding="utf-8") == text
    assert DEFAULT_GOLD_PATH.read_bytes() == before_gold
    assert DEFAULT_SIGNOFF_PATH.read_bytes() == before_signoff


def test_package_preserves_frozen_binding_and_carries_prior_views(
    tmp_path: Path,
) -> None:
    expected = load_expected()
    build_package(tmp_path)
    readme = (tmp_path / "README.md").read_text(encoding="utf-8")
    workbook = (tmp_path / "reviewer-workbook.md").read_text(encoding="utf-8")
    views = json.loads((tmp_path / "prior-review-views.json").read_text(encoding="utf-8"))
    provenance = json.loads(
        (tmp_path / "provenance.json").read_text(encoding="utf-8")
    )

    assert expected["question_set_sha256"] in readme
    assert expected["question_set_sha256"] in workbook
    assert "不是 gold" in readme and "不授权执行" in readme
    assert "R2-DEV-GA-01" in readme and "R2-DEV-CE-02" in readme
    assert "R2-DEV-VC-02" in readme
    for family_id in expected["eligible_family_ids"]:
        assert family_id in workbook
    for question in expected["questions"]:
        assert question["draft_question_id"] in workbook
        assert question["question"][:18] in workbook
    for family in expected["families"]:
        for evidence in family["evidence"]:
            assert evidence["excerpt_sha256"] in workbook

    assert views["schema_version"] == "pace-dev-pilot-prereview-views-v1"
    assert len(views["questions"]) == 21
    assert views["summary"] == {
        "families": 7,
        "questions": 21,
        "prior_A_rows": 21,
        "prior_B_rows": 21,
        "arbitration_recorded_questions": 0,
        "gold_inferred": False,
        "approved_gold_questions": 0,
        "clinical_signoff": False,
    }
    for row in views["questions"]:
        assert row["prior_A"]["clinical_fields"]
        assert row["prior_B"]["clinical_fields"]
        assert row["disagreement"]["arbitration_recorded"] is False

    assert provenance["schema_version"] == "pace-dev-pilot-prereview-package-v1"
    assert provenance["status"] == "pre_signoff_review_package_only_not_gold_not_approved"
    assert provenance["bound_question_set_sha256"] == expected["question_set_sha256"]
    assert provenance["approval_state"] == {
        "approved_gold_questions": 0,
        "clinical_signoff": False,
        "hidden_execution_allowed": False,
        "execution_gate_ready": False,
        "gold_inferred": False,
        "external_requests": 0,
    }
    for rel, metadata in provenance["inputs"].items():
        source = REPO_ROOT / rel
        assert source.is_file()
        assert metadata["sha256"] == _sha(source)
        assert metadata["bytes"] == source.stat().st_size
    for name, metadata in provenance["package_files"].items():
        package_file = tmp_path / name
        assert metadata["sha256"] == _sha(package_file)
        assert metadata["bytes"] == package_file.stat().st_size


def test_blank_templates_are_not_ready_for_signoff(tmp_path: Path) -> None:
    build_package(tmp_path)

    result = validate_prereview_draft(
        tmp_path / "gold-review-template.json",
        tmp_path / "signoff-review-template.json",
    )

    assert result["ready_for_clinical_signoff"] is False
    assert result["gold"]["rows_present"] == 21
    assert result["gold"]["rows_complete"] == 0
    assert result["gold"]["errors"]
    assert result["signoff"]["ready_to_sign"] is False
    assert result["signoff"]["structure_errors"]
    assert result["default_gate"]["ready"] is True
    assert result["hidden_execution_allowed"] is False


def test_filled_working_copy_passes_prereview_without_signing(tmp_path: Path) -> None:
    gold_path, signoff_path = _filled_draft(tmp_path)

    result = validate_prereview_draft(gold_path, signoff_path)

    assert result["ready_for_clinical_signoff"] is True
    assert result["gold"]["rows_complete"] == 21
    assert result["gold"]["missing_question_ids"] == []
    assert result["gold"]["status"] == "unsigned_template"
    assert result["gold"]["gold_frozen"] is False
    assert result["signoff"]["ready_to_sign"] is True
    assert result["signoff"]["ready_for_gate"] is False
    assert set(result["signoff"]["signature_pending_fields"]) == {
        "clinical_signoff",
        "signed_at",
        "clinical_lead_role",
        "rubric_version",
    }
    assert result["default_gate"]["ready"] is True
    assert result["hidden_execution_allowed"] is False


@pytest.mark.parametrize(
    ("mutate", "message"),
    [
        (
            lambda gold: gold["questions"][0]["applicability"].__setitem__(
                gold["questions"][0]["candidate_evidence_ids"][0], ""
            ),
            "must be one of",
        ),
        (
            lambda gold: gold["questions"][0].__setitem__("required_obligations", []),
            "needs at least 1",
        ),
        (
            lambda gold: gold["questions"][0].__setitem__(
                "forbidden_assertions", ["无"]
            ),
            "cannot be a placeholder",
        ),
        (
            lambda gold: gold["questions"][1].__setitem__(
                "conditional_change_obligations", []
            ),
            "conditional_change_obligations needs at least 1",
        ),
        (
            lambda gold: gold["questions"][2].__setitem__("invariant_obligations", []),
            "invariant_obligations needs at least 1",
        ),
        (
            lambda gold: gold.__setitem__("bound_question_set_sha256", "0" * 64),
            "bound_question_set_sha256",
        ),
        (
            lambda gold: gold["questions"].pop(),
            "missing approved gold",
        ),
    ],
)
def test_prereview_rejects_incomplete_gold_drafts(
    tmp_path: Path, mutate, message: str
) -> None:
    gold_path, signoff_path = _filled_draft(tmp_path)
    gold = json.loads(gold_path.read_text(encoding="utf-8"))
    mutate(gold)
    _write_json(gold_path, gold)

    result = validate_prereview_draft(gold_path, signoff_path)

    assert result["ready_for_clinical_signoff"] is False
    assert any(message in error for error in result["gold"]["errors"])


def test_prereview_rejects_missing_draft_and_incomplete_signoff(
    tmp_path: Path,
) -> None:
    missing = validate_prereview_draft(tmp_path / "missing.json")
    assert missing["ready_for_clinical_signoff"] is False
    assert missing["gold"]["present"] is False

    gold_path, signoff_path = _filled_draft(tmp_path)
    signoff = json.loads(signoff_path.read_text(encoding="utf-8"))
    signoff["approved_question_ids"] = signoff["approved_question_ids"][:-1]
    signoff["excluded_family_ids"] = []
    _write_json(signoff_path, signoff)

    result = validate_prereview_draft(gold_path, signoff_path)

    assert result["ready_for_clinical_signoff"] is False
    errors = "\n".join(result["signoff"]["structure_errors"])
    assert "must cover all 21" in errors
    assert "excluded_family_ids" in errors


def test_signed_draft_reports_ready_for_gate_but_does_not_modify_defaults(
    tmp_path: Path,
) -> None:
    before_gold = DEFAULT_GOLD_PATH.read_bytes()
    before_signoff = DEFAULT_SIGNOFF_PATH.read_bytes()
    gold_path, signoff_path = _filled_draft(tmp_path)
    signoff = json.loads(signoff_path.read_text(encoding="utf-8"))
    signoff["clinical_signoff"] = True
    signoff["signed_at"] = "2026-12-24"
    signoff["clinical_lead_role"] = "clinical_lead"
    signoff["rubric_version"] = "dev-pilot-rubric-v1"
    _write_json(signoff_path, signoff)

    result = validate_prereview_draft(gold_path, signoff_path)

    assert result["ready_for_clinical_signoff"] is True
    assert result["signoff"]["ready_for_gate"] is True
    assert result["signoff"]["signature_pending_fields"] == []
    assert result["default_gate"]["ready"] is True
    assert DEFAULT_GOLD_PATH.read_bytes() == before_gold
    assert DEFAULT_SIGNOFF_PATH.read_bytes() == before_signoff


def test_cli_generates_package_and_validates_draft(tmp_path: Path, capsys) -> None:
    package_dir = tmp_path / "package"
    assert main(["--out-dir", str(package_dir)]) == 0
    assert {path.name for path in package_dir.iterdir()} == set(PACKAGE_FILE_NAMES) | {
        "provenance.json"
    }

    assert main(["--draft-gold", str(package_dir / "gold-review-template.json")]) == 1
    capt = capsys.readouterr()
    payload = json.loads(capt.out)
    assert payload["ready_for_clinical_signoff"] is False

    gold_path, signoff_path = _filled_draft(tmp_path)
    assert main(["--draft-gold", str(gold_path), "--draft-signoff", str(signoff_path)]) == 0
    capt = capsys.readouterr()
    payload = json.loads(capt.out)
    assert payload["ready_for_clinical_signoff"] is True

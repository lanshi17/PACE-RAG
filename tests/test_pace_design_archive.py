"""Read-only checks for the archived PACE designs v1-v6 and the active v7 freeze."""

import hashlib
import json
import re
from datetime import date, timedelta
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
ARCHIVE = REPO / "docs/archive/pace-design"


def read_manifest():
    return json.loads((ARCHIVE / "manifest.json").read_text(encoding="utf-8"))


def test_archive_manifest_binds_previous_versions_without_relocation():
    manifest = read_manifest()
    assert manifest["schema_version"] == "pace-design-archive-v1"
    assert manifest["storage_mode"] == "index_by_reference"
    assert manifest["relocation_performed"] is False
    assert manifest["active_version"] == "v7"
    versions = [row["version"] for row in manifest["versions"]]
    assert versions == ["v1", "v2", "v3", "v4", "v5", "v6"]
    assert all(
        row["archived_status"] == "archived_superseded_by_v6" for row in manifest["versions"][:5]
    )
    assert manifest["versions"][-1]["archived_status"] == "archived_superseded_by_v7"
    paths = manifest["files_sha256"]
    assert len(paths) == 65
    for relative, expected in paths.items():
        path = REPO / relative
        assert path.is_file(), f"missing archived file: {relative}"
        assert hashlib.sha256(path.read_bytes()).hexdigest() == expected, f"archived file drift: {relative}"
    listed = {
        path
        for row in manifest["versions"]
        for path in (
            *row["protocol"],
            row["machine_protocol"],
            *row["reviews"],
            *row["support_materials"],
        )
    }
    assert listed == set(paths)


def test_archive_keeps_frozen_v7_distinct_and_all_links_resolve():
    manifest = read_manifest()
    active = manifest["active"]
    assert active["version"] == "v7"
    assert active["status"] == "design_frozen_unsigned_pending_signoff"
    for key in ("protocol", "machine_protocol", "review", "freeze_record"):
        assert (REPO / active[key]).is_file(), f"missing active v7 file: {active[key]}"
    record = (REPO / active["freeze_record"]).read_bytes()
    assert hashlib.sha256(record).hexdigest() == active["freeze_sha256"]
    freeze = json.loads(record)
    assert freeze["schema_version"] == "pace-design-freeze-v7"
    assert active["machine_protocol"] == active["freeze_record"]
    assert all(active[key] == freeze[key] for key in ("protocol", "review", "status"))
    previous = manifest["versions"][-1]
    assert previous["design_freeze_commit"] == freeze["parent"]["original_commit"]
    assert previous["archived_snapshot_commit"] == freeze["parent"]["release_base_commit"]
    assert previous["machine_protocol"] == freeze["parent"]["machine_file"]
    for key, value in freeze["sha256"].items():
        if key in manifest["files_sha256"]:
            assert value == manifest["files_sha256"][key]
    archived = {
        path
        for row in manifest["versions"]
        for path in (*row["protocol"], row["machine_protocol"])
    }
    assert archived.isdisjoint({active["protocol"], active["machine_protocol"]})
    for script in (
        "eval/src/benchmark/pace_research/design_review/verify_v3.py",
        "eval/src/benchmark/pace_research/design_followup/verify_v4.py",
        "eval/src/benchmark/pace_research/design_validation/verify_v5.py",
        "eval/src/benchmark/pace_research/design_v6/verify.py",
        "eval/src/benchmark/pace_research/design_v7/verify.py",
    ):
        assert (REPO / script).is_file(), f"missing verifier: {script}"
    assert re.fullmatch(r"[0-9a-f]{40}", manifest["design_freeze_commit"])
    assert not (REPO / "reme_pace_adapter").exists()
    archive_readme = (ARCHIVE / "README.md").read_text(encoding="utf-8")
    assert "index_by_reference" in archive_readme and "v6 冻结记录" in archive_readme
    assert "v7 冻结记录" in archive_readme
    for document in (
        ARCHIVE / "README.md", REPO / "docs/archive/README.md",
        REPO / active["protocol"], REPO / active["review"],
    ):
        text = document.read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)#]+)", text):
            if "://" in target:
                continue
            assert (document.parent / target).resolve().is_file(), f"broken archive link: {document}: {target}"


def test_docs_top_level_only_shows_last_fourteen_days():
    docs = REPO / "docs"

    def dated_directories(root):
        return sorted(
            p.name for p in root.iterdir() if p.is_dir() and re.fullmatch(r"\d{4}-\d\d-\d\d", p.name)
        )

    top_dates = dated_directories(docs)
    assert top_dates == [
        "2026-12-17", "2026-12-18", "2026-12-20", "2026-12-21", "2026-12-22",
        "2026-12-23",
    ]
    # Use the dated snapshot, independent of when someone checks out this revision.
    cutoff = (date.fromisoformat(top_dates[-1]) - timedelta(days=13)).isoformat()
    assert all(name >= cutoff for name in top_dates)
    archived = dated_directories(docs / "archive")
    assert len(archived) == 52
    assert all(name < cutoff for name in archived)

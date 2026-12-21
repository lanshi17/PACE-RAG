"""Read-only checks for the archived PACE design versions v1-v5."""

import hashlib
import json
import re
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
    assert manifest["active_version"] == "v6"
    versions = [row["version"] for row in manifest["versions"]]
    assert versions == ["v1", "v2", "v3", "v4", "v5"]
    assert all(
        row["archived_status"] == "archived_superseded_by_v6" for row in manifest["versions"]
    )
    paths = manifest["files_sha256"]
    assert len(paths) == 51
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


def test_archive_keeps_frozen_v6_distinct_and_all_links_resolve():
    manifest = read_manifest()
    active = manifest["active"]
    assert active["version"] == "v6"
    assert active["status"] == "design_frozen_unsigned_pending_signoff"
    for key in ("protocol", "machine_protocol", "review", "freeze_record"):
        assert (REPO / active[key]).is_file(), f"missing active v6 file: {active[key]}"
    archived = {
        path
        for row in manifest["versions"]
        for path in (*row["protocol"], row["machine_protocol"])
    }
    assert active["protocol"] not in archived
    for script in (
        "benchmark/pace_research/design_review/verify_v3.py",
        "benchmark/pace_research/design_followup/verify_v4.py",
        "benchmark/pace_research/design_validation/verify_v5.py",
        "benchmark/pace_research/design_v6/verify.py",
    ):
        assert (REPO / script).is_file(), f"missing verifier: {script}"
    assert re.fullmatch(r"[0-9a-f]{40}", manifest["design_freeze_commit"])
    assert not (REPO / "reme_pace_adapter").exists()
    archive_readme = (ARCHIVE / "README.md").read_text(encoding="utf-8")
    assert "index_by_reference" in archive_readme and "v6 冻结记录" in archive_readme
    for document in (ARCHIVE / "README.md", REPO / "docs/archive/README.md"):
        text = document.read_text(encoding="utf-8")
        for target in re.findall(r"\]\(([^)#]+)", text):
            if "://" in target:
                continue
            assert (document.parent / target).resolve().is_file(), f"broken archive link: {document}: {target}"


def test_docs_top_level_only_shows_last_thirty_days():
    cutoff = "2026-11-21"
    docs = REPO / "docs"
    top_dates = sorted(p.name for p in docs.iterdir() if p.is_dir() and re.fullmatch(r"2026-\d\d-\d\d", p.name))
    assert len(top_dates) == 16
    assert all(name >= cutoff for name in top_dates)
    archived = sorted(
        p.name for p in (docs / "archive").iterdir()
        if p.is_dir() and re.fullmatch(r"2026-\d\d-\d\d", p.name)
    )
    assert len(archived) == 40
    assert all(name < cutoff for name in archived)
    assert top_dates == [
        "2026-11-22", "2026-11-23", "2026-11-24", "2026-11-25", "2026-11-26",
        "2026-11-27", "2026-11-28", "2026-11-29", "2026-11-30", "2026-12-01",
        "2026-12-02", "2026-12-03", "2026-12-17", "2026-12-18", "2026-12-20",
        "2026-12-21",
    ]

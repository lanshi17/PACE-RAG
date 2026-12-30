#!/usr/bin/env python3
"""Snapshot and verify the Ours (PACE) pipeline at each git iteration.

Each snapshot preserves the original repository-relative layout for the Ours
pipeline code taken from every commit that touched it: the PACE core package
(``prenatal_rag`` / ``src/prenatal_rag``), the runtime adapter
(``reme_pace_adapter``, then ``pace_runtime`` / ``src/pace_runtime``), the
medical benchmark system adapter (``benchmark/medical/systems/ours.py``, later
``eval/benchmark/medical/systems/ours.py``), and ``pyproject.toml``. Snapshots
live under ``eval/src/ours/versions/`` so historical versions can be used for
ablation, baseline comparison, and reproduction without checking out old
commits.

Usage:
    python3 eval/src/ours/tools/snapshot.py build
    python3 eval/src/ours/tools/snapshot.py check
    python3 eval/src/ours/tools/snapshot.py list

Only standard-library modules and ``git`` are required.
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

OURS_DIR = Path(__file__).resolve().parents[1]
REPO = OURS_DIR.parents[2]
VERSIONS_DIR = OURS_DIR / "versions"
MANIFEST_PATH = OURS_DIR / "manifest.json"
SCHEMA = "pace-rag-ours-pipeline-snapshots-v1"

# Original pipeline files included in every snapshot. Paths are relative to
# the repository root and are written to the snapshot unchanged.
PIPELINE_PREFIXES = (
    "prenatal_rag/",
    "src/prenatal_rag/",
    "reme_pace_adapter/",
    "pace_runtime/",
    "src/pace_runtime/",
    "benchmark/medical/systems/ours.py",
    "eval/benchmark/medical/systems/ours.py",
    "eval/src/benchmark/medical/systems/ours.py",
)
PIPELINE_FILES = frozenset({"pyproject.toml"})

# Commits that touch managed paths but do not change PACE's own processing flow
# (renames, deletions, packaging/layout moves, helper refactors, transport
# adapters). They are not retained as separate snapshots; their cumulative code
# is present in the next retained full-tree snapshot.
MERGED_COMMITS = {
    "2838235": "runtime adapter rename only; PACE flow unchanged (merged into v22)",
    "26b07b6": "legacy adapter deletion and docstring cleanup only (merged into v22)",
    "3a621cd": "src/ packaging move with unchanged file contents (merged into v22)",
    "0494593": "eval/ path layout and import path updates only (merged into v22)",
}

# Non-flow commits after the last retained flow snapshot. They are recorded for
# audit but do not create a new ablation version.
OMITTED_COMMITS = {
    "8ee0885": "Phenopacket helper/constant refactor with unchanged behavior",
    "d8ce7ac": "gRPC transport adapter only; PACE QA/search flow unchanged",
    "2efc0de": "eval/src path layout and import path updates only",
}

# Curated slugs for the commits that changed the pipeline. Unmapped commits
# get a deterministic slug derived from the commit subject.
SLUGS = {
    "e9fb9b2": "conditional-retrieval",
    "3e6331e": "condition-prefilter",
    "8c38f72": "bm25-candidate-pool",
    "ddb561e": "graph-seed-anchors",
    "9e56a4c": "stage-b-eval",
    "25df753": "reme-integration",
    "bb48119": "pace-service-split",
    "5ec5bd7": "v33-minimality",
    "a9861da": "v33-retrieval-guard",
    "6195e9c": "facet-candidates",
    "2ec388b": "protected-facets",
    "e26240f": "truth-store-qa",
    "e8b2b91": "bm25-stale-failclosed",
    "06e1137": "medical-ours-e1-e7",
    "1598302": "medical-paired-stats",
    "0004560": "two-level-evidence",
    "4aa52cf": "v6-freeze",
    "15d61fe": "snapshot-regressions",
    "1721781": "phenopacket-v2",
}


def git(*args: str, binary: bool = False) -> bytes | str:
    proc = subprocess.run(
        ["git", *args],
        cwd=REPO,
        check=True,
        capture_output=True,
    )
    if binary:
        return proc.stdout
    return proc.stdout.decode("utf-8")


def slugify(text: str) -> str:
    value = re.sub(r"[^a-zA-Z0-9]+", "-", text.lower()).strip("-")
    return value or "iteration"


def pipeline_history() -> tuple[list[dict[str, str]], list[dict[str, object]]]:
    args = ["rev-list", "--reverse", "HEAD", "--", *PIPELINE_PREFIXES]
    commits = git(*args).splitlines()
    raw_items: list[dict[str, str]] = []
    for commit in commits:
        meta = git(
            "show", "--no-patch", "--format=%H%x1f%ad%x1f%s", "--date=short", commit
        ).rstrip("\n")
        full, date, subject = meta.split("\x1f", 2)
        short = full[:7]
        raw_items.append(
            {
                "commit": full,
                "commit_short": short,
                "date": date,
                "subject": subject,
                "slug": SLUGS.get(short, slugify(subject)),
            }
        )
    excluded = set(MERGED_COMMITS) | set(OMITTED_COMMITS)
    kept_raw = [item for item in raw_items if item["commit_short"] not in excluded]
    retained: list[dict[str, str]] = []
    id_by_commit: dict[str, str] = {}
    for seq, item in enumerate(kept_raw, start=1):
        version_id = f"v{seq:02d}-{item['slug']}-{item['commit_short']}"
        id_by_commit[item["commit_short"]] = version_id
        retained.append(
            {
                "sequence": seq,
                "id": version_id,
                "commit": item["commit"],
                "commit_short": item["commit_short"],
                "date": item["date"],
                "subject": item["subject"],
            }
        )
    merged: list[dict[str, object]] = []
    for index, item in enumerate(raw_items):
        short = item["commit_short"]
        if short not in MERGED_COMMITS:
            continue
        target_short = next(
            (
                later["commit_short"]
                for later in raw_items[index + 1 :]
                if later["commit_short"] not in excluded
            ),
            None,
        )
        merged.append(
            {
                "commit": item["commit"],
                "commit_short": short,
                "date": item["date"],
                "subject": item["subject"],
                "changed_files": changed_pipeline_files(item["commit"]),
                "reason": MERGED_COMMITS[short],
                "merged_into": id_by_commit.get(target_short) if target_short else None,
            }
        )
    omitted: list[dict[str, object]] = []
    for item in raw_items:
        short = item["commit_short"]
        if short not in OMITTED_COMMITS:
            continue
        omitted.append(
            {
                "commit": item["commit"],
                "commit_short": short,
                "date": item["date"],
                "subject": item["subject"],
                "changed_files": changed_pipeline_files(item["commit"]),
                "reason": OMITTED_COMMITS[short],
            }
        )
    return retained, merged, omitted


def commit_sequence() -> list[dict[str, str]]:
    return pipeline_history()[0]


def is_pipeline_path(path: str) -> bool:
    if path in PIPELINE_FILES:
        return True
    for prefix in PIPELINE_PREFIXES:
        if path == prefix or (not prefix.endswith(".py") and path.startswith(prefix)):
            return True
    return False


def tree_files(commit: str) -> list[str]:
    raw = git("ls-tree", "-r", "-z", "--name-only", commit)
    assert isinstance(raw, str)
    return sorted(path for path in raw.split("\x00") if path and is_pipeline_path(path))


def read_blob(commit: str, path: str) -> bytes:
    return git("show", f"{commit}:{path}", binary=True)


def snapshot_tree_hash(files: dict[str, bytes]) -> str:
    digest = hashlib.sha256()
    for rel in sorted(files):
        digest.update(rel.encode("utf-8"))
        digest.update(b"\x00")
        digest.update(files[rel])
    return digest.hexdigest()


def load_commit_files(commit: str) -> dict[str, bytes]:
    files: dict[str, bytes] = {}
    for path in tree_files(commit):
        files[path] = read_blob(commit, path)
    return files


def changed_pipeline_files(commit: str) -> list[str]:
    raw = git(
        "diff-tree",
        "--root",
        "--no-commit-id",
        "--name-only",
        "-r",
        commit,
    )
    assert isinstance(raw, str)
    return sorted(path for path in raw.splitlines() if path and is_pipeline_path(path))


def build_manifest() -> dict:
    retained, merged, omitted = pipeline_history()
    versions = []
    for item in retained:
        files = load_commit_files(item["commit"])
        versions.append(
            {
                **item,
                "changed_files": changed_pipeline_files(item["commit"]),
                "file_count": len(files),
                "tree_sha256": snapshot_tree_hash(files),
            }
        )

    aliases: dict[str, str] = {}
    if versions:
        aliases["latest"] = versions[-1]["id"]

    return {
        "schema": SCHEMA,
        "source_root": "repository root",
        "captured_prefixes": list(PIPELINE_PREFIXES),
        "captured_files": sorted(PIPELINE_FILES),
        "generated_from_commit": git("rev-parse", "HEAD").strip(),
        "versions": versions,
        "merged_commits": merged,
        "omitted_commits": omitted,
        "aliases": aliases,
    }


def build() -> int:
    manifest = build_manifest()
    VERSIONS_DIR.mkdir(parents=True, exist_ok=True)
    for item in manifest["versions"]:
        files = load_commit_files(item["commit"])
        target = VERSIONS_DIR / item["id"]
        tmp = Path(tempfile.mkdtemp(prefix=".snapshot-", dir=VERSIONS_DIR))
        try:
            for rel, content in files.items():
                path = tmp / rel
                path.parent.mkdir(parents=True, exist_ok=True)
                path.write_bytes(content)
            if target.exists():
                shutil.rmtree(target)
            tmp.rename(target)
        finally:
            if tmp.exists():
                shutil.rmtree(tmp)

    retained = {item["id"] for item in manifest["versions"]}
    for entry in VERSIONS_DIR.iterdir():
        if entry.is_dir() and entry.name not in retained:
            shutil.rmtree(entry)

    tmp_manifest = MANIFEST_PATH.with_suffix(".json.tmp")
    tmp_manifest.write_text(
        json.dumps(manifest, ensure_ascii=False, indent=2) + "\n", encoding="utf-8"
    )
    tmp_manifest.replace(MANIFEST_PATH)
    print(
        f"wrote {len(manifest['versions'])} pipeline snapshots to {VERSIONS_DIR} "
        f"({len(manifest['merged_commits'])} non-flow commits merged)"
    )
    return 0


def check() -> int:
    if not MANIFEST_PATH.is_file():
        print("missing manifest; run build first", file=sys.stderr)
        return 1
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if manifest.get("schema") != SCHEMA:
        print(f"unexpected schema: {manifest.get('schema')}", file=sys.stderr)
        return 1
    expected = build_manifest()
    expected_by_id = {v["id"]: v for v in expected["versions"]}
    errors: list[str] = []
    for item in manifest["versions"]:
        version_id = item["id"]
        ref = expected_by_id.get(version_id)
        if ref is None:
            errors.append(f"{version_id}: commit no longer reachable")
            continue
        for key in (
            "commit",
            "date",
            "subject",
            "changed_files",
            "file_count",
            "tree_sha256",
        ):
            if item.get(key) != ref.get(key):
                errors.append(f"{version_id}: manifest {key} mismatch")
        target = VERSIONS_DIR / version_id
        files = load_commit_files(item["commit"])
        on_disk = {
            str(p.relative_to(target)).replace("\\", "/")
            for p in target.rglob("*")
            if p.is_file()
        }
        if on_disk != set(files):
            errors.append(f"{version_id}: snapshot file set mismatch")
        else:
            hashes = {
                rel: hashlib.sha256((target / rel).read_bytes()).hexdigest()
                for rel in files
            }
            expected_hashes = {
                rel: hashlib.sha256(body).hexdigest() for rel, body in files.items()
            }
            if hashes != expected_hashes:
                errors.append(f"{version_id}: snapshot content mismatch")

    if set(expected_by_id) != {v["id"] for v in manifest["versions"]}:
        errors.append("version list differs from git history")
    if VERSIONS_DIR.is_dir():
        extras = sorted(
            entry.name
            for entry in VERSIONS_DIR.iterdir()
            if entry.is_dir() and entry.name not in expected_by_id
        )
        if extras:
            errors.append(f"unexpected directories under versions/: {extras}")
    for key in ("source_root", "captured_prefixes", "captured_files", "merged_commits", "omitted_commits"):
        if manifest.get(key) != expected.get(key):
            errors.append(f"manifest {key} mismatch")
    if manifest.get("aliases") != expected.get("aliases"):
        errors.append("aliases differ from git history")
    for alias, version_id in manifest.get("aliases", {}).items():
        if version_id not in expected_by_id:
            errors.append(f"alias {alias} points at unknown {version_id}")

    if errors:
        for error in errors:
            print(f"ERROR: {error}", file=sys.stderr)
        return 1
    print(f"ok: {len(manifest['versions'])} snapshots verified against git history")
    return 0


def list_versions() -> int:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    print(f"{'id':<48} {'date':<10} files")
    for item in manifest["versions"]:
        print(f"{item['id']:<48} {item['date']:<10} {item['file_count']}")
    if manifest.get("aliases"):
        print("\naliases:")
        for alias, version_id in manifest["aliases"].items():
            print(f"  {alias:<12} -> {version_id}")
    return 0


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("build", "check", "list"))
    args = parser.parse_args(argv)
    if args.command == "build":
        return build()
    if args.command == "check":
        return check()
    return list_versions()


if __name__ == "__main__":
    raise SystemExit(main())

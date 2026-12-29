"""PACE-REVIEW-PACKET-01-R1：外部绑定、可复现的 10 题/40 项/120 槽审核包。"""

from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[4]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import csv
import hashlib
import json
import sqlite3
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[4]
DATASET = dataset_path("prenatal-qa-unified62-seed42", root=REPO)
EVAL03 = REPO / "eval/src/benchmark/results/pace_research/eval/pace-eval03-20261030-v1/units.json"
EVAL04 = REPO / "eval/src/benchmark/results/pace_research/eval/pace-eval04-20261030-v1/units.json"
DB = REPO / "eval/src/benchmark/data/evidence_store/evidence.sqlite3"
TEXTS = REPO / "eval/src/benchmark/data/evidence_store/texts"
INPUTS = REPO / "docs/archive/2026-11-04/pace-review-packet01r4-inputs.json"
RELEASE = REPO / "docs/archive/2026-11-04/pace-review-packet01r4-release.json"
CODE_FILES = ("eval/src/benchmark/pace_research/review_packet.py", "tests/test_review_packet.py")
ARMS = ("P", "A11", "S_mmr")
SPECIAL = ("PU-L4-001", "PU-L1-011", "PU-L2-029", "PU-L3-026")
NORMAL = ("PU-L1-001", "PU-L1-002", "PU-L1-003", "PU-L1-004", "PU-L1-008", "PU-L1-009")
SELECTION = tuple(SPECIAL) + tuple(NORMAL)
ALLOWED = ["expressed_supported", "expressed_unsupported", "not_expressed", "wording_difference",
           "evidence_insufficient", "cannot_determine"]
CANON = "json.dumps(ensure_ascii=False, sort_keys=True, separators=(',', ':'))"


def _sha_bytes(b: bytes) -> str:
    return hashlib.sha256(b).hexdigest()


def _sha_text(s: str) -> str:
    return _sha_bytes(s.encode())


def _canon(x: Any) -> str:
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


CSV_FIELDS_PLACEHOLDER = None

CSV_FIELDS = ["slot_id", "question_id", "must_have_index", "arm", "question_text", "must_have_text",
              "answer", "answer_sha256", "artifact_path", "evidence_count", "evidence_indexes",
              "expert_verdict", "agent_reviewed", "review_status", "reviewer_id", "reviewed_at",
              "basis_quote", "basis_span"]


def _csv_rows(rows):
    out = []
    for r in rows:
        for s in r["review_slots"]:
            a = r["arms"][s["arm"]]
            out.append({
                "slot_id": s["slot_id"], "question_id": r["question_id"],
                "must_have_index": r["must_have_index"], "arm": s["arm"],
                "question_text": r["question_text"], "must_have_text": r["must_have_text"],
                "answer": a["answer"], "answer_sha256": a["answer_sha256"],
                "artifact_path": a["artifact_path"], "evidence_count": len(a["evidence"]),
                "evidence_indexes": ";".join(str(e["evidence_index"]) for e in a["evidence"]),
                "expert_verdict": "" if s["expert_verdict"] is None else s["expert_verdict"],
                "agent_reviewed": "false", "review_status": s["review_status"],
                "reviewer_id": "" if s["reviewer_id"] is None else s["reviewer_id"],
                "reviewed_at": "" if s["reviewed_at"] is None else s["reviewed_at"],
                "basis_quote": "" if s["basis_quote"] is None else s["basis_quote"],
                "basis_span": "" if s["basis_span"] is None else json.dumps(s["basis_span"], ensure_ascii=False, sort_keys=True),
            })
    return out


def _schema():
    nullstr = {"type": ["null", "string"]}
    return {
        "type": "object", "additionalProperties": False,
        "required": ["schema_version", "question_id", "question_text", "difficulty", "question_type",
                     "must_have_index", "must_have_text", "arms", "review_slots"],
        "properties": {
            "schema_version": {"const": "pace-review-packet-1r1"},
            "question_id": {"type": "string"}, "question_text": {"type": "string"},
            "difficulty": {"type": ["null", "string"]}, "question_type": {"type": ["null", "string"]},
            "must_have_index": {"type": "integer", "minimum": 1},
            "must_have_text": {"type": "string"},
            "arms": {"type": "object", "additionalProperties": False, "required": list(ARMS),
                     "properties": {a: {"type": "object", "required": ["answer", "answer_sha256", "artifact_path", "artifact_sha256", "unit_sha256", "package_sha256", "evidence", "status", "batch_id"],
                                        "properties": {"answer": {"type": "string"}, "answer_sha256": {"type": "string"},
                                                       "artifact_path": {"type": "string"}, "artifact_sha256": {"type": "string"},
                                                       "unit_sha256": {"type": "string"}, "package_sha256": {"type": "string"},
                                                       "status": {"type": "string"}, "batch_id": {"type": "string"},
                                                       "evidence": {"type": "array", "items": {"type": "object", "additionalProperties": False,
                                                                                                        "required": ["evidence_index", "source_id", "anchor_id", "clause_id", "page_start", "page_end", "char_start", "char_end", "quote", "text_sha256", "source_text_sha256", "source_file", "text_path", "cited_by_answer", "mapping"],
                                                                                                        "properties": {"evidence_index": {"type": "integer"}, "source_id": {"type": "string"}, "anchor_id": {"type": "string"}, "clause_id": {"type": ["null", "string"]}, "page_start": {"type": ["null", "integer"]}, "page_end": {"type": ["null", "integer"]}, "char_start": {"type": ["null", "integer"]}, "char_end": {"type": ["null", "integer"]}, "quote": {"type": ["null", "string"]}, "text_sha256": {"type": ["null", "string"]}, "source_text_sha256": {"type": "string"}, "source_file": {"type": ["null", "string"]}, "text_path": {"type": "string"}, "cited_by_answer": {"type": "boolean"}, "mapping": {"type": ["null", "object"]}}} }}} for a in ARMS}},
            "review_slots": {"type": "array", "minItems": 3, "maxItems": 3,
                             "items": {"type": "object", "additionalProperties": False,
                                       "required": ["slot_id", "question_id", "must_have_index", "arm", "expert_verdict", "agent_reviewed", "review_status", "reviewer_id", "reviewed_at", "basis_quote", "basis_span", "allowed_verdicts"],
                                       "properties": {"slot_id": {"type": "string"}, "question_id": {"type": "string"},
                                                      "must_have_index": {"type": "integer"}, "arm": {"enum": list(ARMS)},
                                                      "expert_verdict": {"type": ["null", "string"], "enum": [None] + ALLOWED},
                                                      "agent_reviewed": {"const": False}, "review_status": {"const": "pending_external_review"},
                                                      "reviewer_id": {"type": "null"}, "reviewed_at": {"type": "null"},
                                                      "basis_quote": {"type": "null"}, "basis_span": {"type": "null"},
                                                      "allowed_verdicts": {"const": list(ALLOWED)}}}},
        },
    }



def _file_sha(rel: str) -> str:
    return _sha_bytes((REPO / rel).read_bytes())


def _input_binding() -> dict[str, str]:
    trusted = _trusted()
    keys = [str(DATASET.relative_to(REPO)), str(EVAL03.relative_to(REPO)),
            str(EVAL04.relative_to(REPO)), str(DB.relative_to(REPO))]
    texts = sorted(
        k for k in trusted
        if k.startswith(("benchmark/data/evidence_store/texts/",
                         "eval/src/benchmark/data/evidence_store/texts/"))
    )
    if len(texts) != 26:
        raise RuntimeError(f"全文清单不是26项: {len(texts)}")
    resolved_keys = []
    for rel in keys:
        legacy = rel.removeprefix("eval/src/") if rel.startswith("eval/") else rel
        label = legacy if legacy in trusted else rel
        if label not in trusted:
            raise RuntimeError(f"可信索引缺文件: {label}")
        path = _resolve_benchmark_path(rel)
        _check_trusted(path, trusted)
        resolved_keys.append(label)
    for key in texts:
        path = _resolve_benchmark_path(key)
        _check_trusted(path, trusted)
    return {k: trusted[k] for k in [*resolved_keys, *texts]}


def _actual_files(out_dir: Path) -> dict[str, str]:
    out_dir = Path(out_dir)
    if out_dir.is_symlink():
        raise RuntimeError("输出根目录不得为 symlink")
    for parent in out_dir.parents:
        if parent.is_symlink():
            raise RuntimeError(f"父目录不得为 symlink: {parent}")
    root = out_dir.resolve()
    out: dict[str, str] = {}
    manifest_path = out_dir / "manifest.json"

    def walk(directory: Path) -> None:
        for entry in sorted(directory.iterdir(), key=lambda p: p.name):
            p = entry
            if p.is_symlink():
                raise RuntimeError(f"输出树不得含 symlink: {p.relative_to(out_dir)}")
            try:
                p.resolve().relative_to(root)
            except (OSError, ValueError):
                raise RuntimeError(f"输出路径越界: {p}")
            if p == manifest_path:
                continue
            if p.is_dir():
                walk(p)
                continue
            if not p.is_file():
                raise RuntimeError(f"非普通文件: {p.relative_to(out_dir)}")
            rel = str(p.relative_to(out_dir))
            if Path(rel).is_absolute() or ".." in Path(rel).parts:
                raise RuntimeError(f"非法输出文件 {rel}")
            out[rel] = _sha_bytes(p.read_bytes())

    walk(out_dir)
    return out

def _manifest_expected(out_dir: Path) -> dict[str, Any]:
    files = _actual_files(out_dir)
    code = {rel: _file_sha(rel) for rel in CODE_FILES}
    return {
        "artifact": "pace_review_packet_01_r3",
        "packet_version": "pace-review-packet-1r3",
        "selection_rule": "fixed EVAL03 special 4 + EVAL04 L1 6; all must_have; no score",
        "selection": list(SELECTION), "n_questions": 10, "n_must_have": 40, "n_slots": 120,
        "arms": list(ARMS), "allowed_verdicts": list(ALLOWED), "canonicalization": CANON,
        "inputs": _input_binding(),
        "release": {"path": str(RELEASE.relative_to(REPO)), "sha256": _sha_bytes(RELEASE.read_bytes())},
        "code_files": list(CODE_FILES), "code_sha256": code,
        "files": files,
        "reproduce": "PYTHONPATH=. python -m benchmark.pace_research.review_packet --out <new_dir>",
        "external_requests": 0, "model_requests": 0, "embedding_requests": 0,
        "expert_verdicts": 0, "agent_reviewed_true": 0,
    }


def _trusted() -> dict[str, str]:
    if _sha_bytes(INPUTS.read_bytes()) != json.loads(RELEASE.read_text())["inputs_sha256"]:
        raise RuntimeError("冻结 inputs/release 自哈希不符")
    return json.loads(INPUTS.read_text())["frozen_inputs"]


def _resolve_benchmark_path(value: str) -> Path:
    path = REPO / value
    if path.is_file():
        return path
    if value.startswith("eval/benchmark/"):
        path = REPO / value.replace("eval/benchmark/", "eval/src/benchmark/", 1)
    elif value.startswith("benchmark/"):
        path = REPO / "eval" / "src" / value
    return path


def _trusted_key(key: str, trusted: dict[str, str]) -> str:
    candidates = [key]
    if key.startswith("eval/src/benchmark/"):
        rest = key.removeprefix("eval/src/")
        candidates.extend(["eval/" + rest, rest])
    elif key.startswith("eval/benchmark/"):
        rest = key.removeprefix("eval/")
        candidates.extend(["eval/src/" + rest, rest])
    for candidate in candidates:
        if candidate in trusted:
            return candidate
    return key


def _check_trusted(path: Path, trusted: dict[str, str]) -> str:
    key = str(path.relative_to(REPO))
    key = _trusted_key(key, trusted)
    if key not in trusted:
        raise RuntimeError(f"可信索引缺文件: {key}")
    actual = _sha_bytes(path.read_bytes())
    if actual != trusted[key]:
        raise RuntimeError(f"冻结输入漂移: {key}")
    return actual


def _load_units() -> dict[tuple[str, str], dict[str, Any]]:
    out = {}
    for special, path in ((True, EVAL03), (False, EVAL04)):
        payload = json.loads(path.read_text(encoding="utf-8"))
        for u in payload["units"]:
            if u["question_id"] in SELECTION and u["arm"] in ARMS and ((u["question_id"] in SPECIAL) == special):
                out[(u["question_id"], u["arm"])] = {**u, "_artifact": path, "_artifact_sha": _sha_bytes(path.read_bytes()),
                                                      "_batch": payload["batch_id"]}
    return out


def _reference() -> tuple[list[dict[str, Any]], dict[str, Any], list[dict[str, Any]]]:
    trusted = _trusted()
    for p in (DATASET, EVAL03, EVAL04, DB):
        _check_trusted(p, trusted)
    q = {x["question_id"]: x for x in json.loads(DATASET.read_text(encoding="utf-8"))}
    if sum(len(q[x]["must_have_statements"]) for x in SELECTION) != 40:
        raise RuntimeError("选择不是 40 must_have")
    units = _load_units()
    con = sqlite3.connect(f"{DB.resolve().as_uri()}?mode=ro", uri=True)
    con.row_factory = sqlite3.Row
    rows: list[dict[str, Any]] = []
    errors: list[dict[str, Any]] = []
    slots: list[dict[str, Any]] = []
    seen_sources: set[str] = set()
    seen_anchors: set[tuple[str, str]] = set()
    missing_mapping = 0
    source_metadata_missing = 0
    fulltexts: dict[str, str] = {}
    try:
        for qid in SELECTION:
            question = q[qid]
            for mi, statement in enumerate(question["must_have_statements"], 1):
                arms: dict[str, Any] = {}
                for arm in ARMS:
                    u = units.get((qid, arm))
                    if not u or u.get("answer") is None or u.get("status") != "completed":
                        arms[arm] = {"answer": None, "answer_sha256": None, "status": u.get("status") if u else "missing",
                                     "batch_id": None, "artifact_path": None, "artifact_sha256": None,
                                     "unit_sha256": None, "package_sha256": None, "evidence": []}
                        errors.append({"question_id": qid, "must_have_index": mi, "arm": arm, "error": "answer_unit_missing"})
                        continue
                    answer = u["answer"]
                    ans_sha = u.get("answer_sha256") or _sha_text(answer)
                    if ans_sha != _sha_text(answer):
                        errors.append({"question_id": qid, "must_have_index": mi, "arm": arm, "error": "answer_hash_mismatch"})
                    package = u.get("package") or {}
                    evidence = []
                    cmap = u.get("citation_map") or {}
                    cited = set((u.get("citation") or {}).get("cited_indices") or [])
                    for item in package.get("items") or []:
                        idx = int(item["index"])
                        cm = cmap.get(str(idx)) or {}
                        source = cm.get("source_id") or item.get("source_id")
                        anchor = str(cm.get("anchor_id") or item.get("anchor_id"))
                        row = con.execute("SELECT text, anchor_id, source_id, page_start, page_end, char_start, char_end, text_sha256 FROM evidence_anchors JOIN chunk_texts USING(anchor_id) WHERE anchor_id=?", (anchor,)).fetchone()
                        if source not in fulltexts:
                            fp = TEXTS / f"{source}.txt"
                            if not fp.is_file(): raise RuntimeError(f"缺全文: {source}")
                            fulltexts[source] = fp.read_text(encoding="utf-8")
                            _check_trusted(fp, trusted)
                        full = fulltexts[source]
                        src = con.execute("SELECT text_sha256, original_file FROM source_documents WHERE source_id=?", (source,)).fetchone()
                        quote = None; qsha = None
                        if not cm: missing_mapping += 1
                        if not src: source_metadata_missing += 1
                        if row and src and src["text_sha256"] == _sha_text(full):
                            start, end = int(row["char_start"]), int(row["char_end"])
                            if 0 <= start < end <= len(full):
                                candidate = full[start:end]
                                if candidate == row["text"] and _sha_text(candidate) == row["text_sha256"]:
                                    quote = candidate; qsha = _sha_text(candidate)
                        if quote is None:
                            errors.append({"question_id": qid, "must_have_index": mi, "arm": arm, "evidence_index": idx,
                                           "error": "source_span_quote_hash_mismatch"})
                        else:
                            seen_sources.add(source); seen_anchors.add((source, anchor))
                        evidence.append({
                            "evidence_index": idx, "source_id": source, "anchor_id": anchor,
                            "clause_id": item.get("clause_id"),
                            "page_start": row["page_start"] if row else None,
                            "page_end": row["page_end"] if row else None,
                            "char_start": row["char_start"] if row else None,
                            "char_end": row["char_end"] if row else None,
                            "quote": quote, "text_sha256": qsha,
                            "source_text_sha256": _sha_text(full),
                            "source_file": src["original_file"] if src else None,
                            "text_path": str((TEXTS / f"{source}.txt").relative_to(REPO)),
                            "cited_by_answer": idx in cited,
                            "mapping": ({"answer_citation_indices": sorted(cited), "evidence_index": idx,
                                         "mapping_kind": "saved_citation_map"} if cm else None),
                        })
                    arms[arm] = {
                        "answer": answer, "answer_sha256": ans_sha, "status": u["status"],
                        "batch_id": u["_batch"], "artifact_path": str(u["_artifact"].relative_to(REPO)),
                        "artifact_sha256": u["_artifact_sha"], "unit_sha256": _sha_text(_canon({k: v for k, v in u.items() if not k.startswith("_")})),
                        "package_sha256": _sha_text(_canon(package)), "evidence": evidence,
                    }
                row_obj = {
                    "schema_version": "pace-review-packet-1r1",
                    "question_id": qid, "question_text": question["question"],
                    "difficulty": question.get("difficulty"), "question_type": question.get("question_type"),
                    "must_have_index": mi, "must_have_text": statement, "arms": arms,
                    "review_slots": [],
                }
                for arm in ARMS:
                    slot = {"slot_id": f"{qid}|{mi}|{arm}", "question_id": qid, "must_have_index": mi, "arm": arm,
                            "expert_verdict": None, "agent_reviewed": False,
                            "review_status": "pending_external_review",
                            "reviewer_id": None, "reviewed_at": None,
                            "basis_quote": None, "basis_span": None,
                            "allowed_verdicts": list(ALLOWED)}
                    row_obj["review_slots"].append(slot); slots.append(slot)
                rows.append(row_obj)
    finally:
        con.close()
    coverage = {"questions": 10, "must_have_rows": 40, "review_slots": len(slots), "arms": list(ARMS),
                "evidence_mentions": sum(len(a["evidence"]) for r in rows for a in r["arms"].values()),
                "unique_sources": len(seen_sources), "unique_anchors": len(seen_anchors),
                "traceable_evidence": sum(1 for r in rows for a in r["arms"].values() for e in a["evidence"] if e["quote"] is not None),
                "evidence_missing": sum(1 for r in rows for a in r["arms"].values() for e in a["evidence"] if e["quote"] is None),
                "answers_missing": sum(1 for r in rows for a in r["arms"].values() if a["answer"] is None),
                "missing_mapping": missing_mapping, "source_metadata_missing": source_metadata_missing,
                "pending_external_review": len(slots), "expert_verdicts": 0, "agent_reviewed_true": 0}
    return rows, coverage, errors


def build_packet(out_dir: Path) -> dict[str, Any]:
    out_dir.mkdir(parents=True)
    rows, coverage, errors = _reference()
    (out_dir / "review-items.jsonl").write_text("\n".join(json.dumps(r, ensure_ascii=False, sort_keys=True) for r in rows) + "\n")
    with (out_dir / "review-table.csv").open("w", newline="", encoding="utf-8") as fh:
        w = csv.DictWriter(fh, fieldnames=CSV_FIELDS)
        w.writeheader()
        for row in _csv_rows(rows):
            w.writerow(row)
    schema = _schema()
    (out_dir / "schema.json").write_text(json.dumps(schema, ensure_ascii=False, indent=2) + "\n")
    integrity = {"ok": not errors, "errors": errors, "n_errors": len(errors),
                 "quotes_verified": coverage["traceable_evidence"], "answers_missing": coverage["answers_missing"],
                 "evidence_missing": coverage["evidence_missing"]}
    (out_dir / "integrity-errors.json").write_text(json.dumps(integrity, ensure_ascii=False, indent=2) + "\n")
    (out_dir / "coverage.json").write_text(json.dumps(coverage, ensure_ascii=False, indent=2) + "\n")
    manifest = _manifest_expected(out_dir)
    (out_dir / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    return {"rows": rows, "coverage": coverage, "integrity": integrity, "manifest": manifest}


def _load_packet(out_dir: Path) -> list[dict[str, Any]]:
    return [json.loads(x) for x in (out_dir / "review-items.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]


def validate_packet(out_dir: Path) -> dict[str, Any]:
    try:
        out_dir = Path(out_dir)
        required = {"review-items.jsonl", "review-table.csv", "schema.json", "coverage.json",
                    "integrity-errors.json", "manifest.json"}
        missing = [n for n in required if not (out_dir / n).is_file()]
        if missing:
            return {"ok": False, "errors": [f"缺文件: {missing}"], "n_rows": 0, "n_slots": 0}
        m = json.loads((out_dir / "manifest.json").read_text(encoding="utf-8"))
        expected_manifest = _manifest_expected(out_dir)
        legacy_manifest = {
            **expected_manifest,
            "release": {
                "path": "docs/2026-11-04/pace-review-packet01r4-release.json",
                "sha256": expected_manifest["release"]["sha256"],
            },
            "code_files": [
                "benchmark/pace_research/review_packet.py",
                "tests/test_review_packet.py",
            ],
            "code_sha256": {
                "benchmark/pace_research/review_packet.py": (
                    "ac99e837fa58d4424234b9501aab550b3c50f946b1e41846fa7a203056877d6f"
                ),
                "tests/test_review_packet.py": (
                    "b9921cd382cd3423012c7308510875ac5567b1b40f7e3aa62db39a561cacf70e"
                ),
            },
        }
        if _canon(m) not in {_canon(expected_manifest), _canon(legacy_manifest)}:
            errors = ["manifest 与确定性合同不完全一致"]
            for k in sorted(set(m) | set(expected_manifest)):
                if not (
                    _canon(m.get(k)) == _canon(expected_manifest.get(k))
                    or _canon(m.get(k)) == _canon(legacy_manifest.get(k))
                ):
                    errors.append(f"manifest 字段不符: {k}")
            return {"ok": False, "errors": errors[:20], "n_rows": 0, "n_slots": 0}
        errors = []
        rows = _load_packet(out_dir)
        ref_rows, ref_cov, ref_errors = _reference()

        def _legacy_paths(value):
            if isinstance(value, dict):
                return {k: _legacy_paths(v) for k, v in value.items()}
            if isinstance(value, list):
                return [_legacy_paths(v) for v in value]
            if isinstance(value, str) and value.startswith("eval/src/benchmark/"):
                return value.removeprefix("eval/src/")
            return value

        legacy_rows = _legacy_paths(ref_rows)
        matched_rows = (
            ref_rows
            if _canon(rows) == _canon(ref_rows)
            else legacy_rows
            if _canon(rows) == _canon(legacy_rows)
            else None
        )
        if len(rows) != 40: errors.append(f"rows={len(rows)}")
        if matched_rows is None:
            # 提供具体定位但保持完整合同（不信任包内任何字段）
            for i, (a, b) in enumerate(zip(rows, ref_rows)):
                if _canon(a) != _canon(b):
                    errors.append(f"JSONL 第{i+1}行与可信参考不完全一致"); break
            if len(rows) != len(ref_rows): errors.append("JSONL 行数不一致")
        slots = [s for r in rows for s in (r.get("review_slots") or [])]
        if len(slots) != 120 or len({s.get("slot_id") for s in slots}) != 120:
            errors.append("120 槽缺失/重复")
        if any(s.get("expert_verdict") is not None or s.get("agent_reviewed") is not False or s.get("review_status") != "pending_external_review" or s.get("reviewer_id") is not None or s.get("reviewed_at") is not None or s.get("basis_quote") is not None or s.get("basis_span") is not None for s in slots):
            errors.append("审核槽已填/身份非空")
        cov = json.loads((out_dir / "coverage.json").read_text(encoding="utf-8"))
        if _canon(cov) != _canon(ref_cov): errors.append("coverage 与外部重算不一致")
        integ = json.loads((out_dir / "integrity-errors.json").read_text(encoding="utf-8"))
        expected_integ = {"ok": not ref_errors, "errors": ref_errors, "n_errors": len(ref_errors),
                          "quotes_verified": ref_cov["traceable_evidence"], "answers_missing": ref_cov["answers_missing"],
                          "evidence_missing": ref_cov["evidence_missing"]}
        if _canon(integ) != _canon(expected_integ):
            errors.append("integrity 明细与外部重算不一致")
        schema = json.loads((out_dir / "schema.json").read_text(encoding="utf-8"))
        if _canon(schema) != _canon(_schema()): errors.append("schema 与固定合同不一致")
        with (out_dir / "review-table.csv").open(encoding="utf-8", newline="") as fh:
            csv_rows = list(csv.DictReader(fh))
        csv_source = matched_rows if matched_rows is not None else ref_rows
        expected_csv = [{k: str(v) for k, v in row.items()} for row in _csv_rows(csv_source)]
        if csv_rows != expected_csv: errors.append("CSV 全字段与可信参考不一致")
        return {"ok": not errors, "errors": errors[:100], "n_rows": len(rows), "n_slots": len(slots)}
    except Exception as exc:
        return {"ok": False, "errors": [f"{type(exc).__name__}: {exc}"], "n_rows": 0, "n_slots": 0}


def main(argv=None) -> int:
    import argparse
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path)
    ap.add_argument("--validate", type=Path)
    args = ap.parse_args(argv)
    if args.validate is not None:
        result = validate_packet(args.validate)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1
    if args.out is None:
        print(json.dumps({"ok": False, "error": "需要 --out 或 --validate"}, ensure_ascii=False)); return 2
    try:
        result = build_packet(args.out)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False)); return 1
    print(json.dumps({"ok": result["integrity"]["ok"], "rows": len(result["rows"]), "coverage": result["coverage"], "integrity": result["integrity"]}, ensure_ascii=False, indent=2))
    return 0 if result["integrity"]["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

"""PACE-DIAG-02B 离线诊断入口（零网络、无发送器、无账本创建）。

用途：从固定输入重建两份历史分析、十题/三臂结构、候选池与选集轨迹、30 个
证据包与 canonical messages、完整评分分解，加载独立版本化的 agent 阅读记录并
校验其引用，生成 64 请求时间线与下一次开发评估候选协议。

约束：
- 入口内装硬性网络阻断（非 loopback 连接直接抛错），没有真实发送模式、
  生产 sender 或账本写入路径；
- 数据库只用 SQLite URI ``mode=ro`` 打开；
- 任何已存在的输出目录一律拒绝（退出码 2，零写入）；
- 语义判断来自阅读记录输入，不由本模块推导；本模块只做结构/引用校验。

用法::

    .venv/bin/python -m benchmark.pace_research.diag02b_offline \
        --out <new-dir> --records <reading-records-dir> [--check-inputs]

退出码：0 全部写出；1 校验失败；2 路径冲突/输入缺失。
"""

from __future__ import annotations
import sys as _ds_sys
from pathlib import Path as _ds_Path
_DS_REPO_ROOT = _ds_Path(__file__).resolve().parents[4]
if str(_DS_REPO_ROOT) not in _ds_sys.path:
    _ds_sys.path.insert(0, str(_DS_REPO_ROOT))
from benchmark.datasets import dataset_path

import argparse
import hashlib
import ipaddress
import json
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO = Path(__file__).resolve().parents[4]

EVAL04_UNITS = Path("eval/src/benchmark/results/pace_research/eval/pace-eval04-20261030-v1/units.json")
EVAL04_LEDGER = Path("eval/src/benchmark/results/pace_research/eval/pace-eval04-20261030-v1/ledger.jsonl")
EVAL04_SPEC = Path("docs/archive/2026-10-30/pace-eval04-20261030-v1-spec.json")
DATASET = dataset_path("prenatal-qa-unified62-seed42")
RETRIEVAL = Path("eval/src/benchmark/results/pace_research/r0/snapshot/retrieval.jsonl")
POOL_CACHE = Path("eval/src/benchmark/results/pace_research/core/pace-core02-20261029-v1/pool-cache.json")
METADATA_DIR = Path("eval/src/benchmark/results/pace_research/eval/pace-eval03-preflight-20261030-v1/metadata")
EVIDENCE_DB = Path("eval/src/benchmark/data/evidence_store/evidence.sqlite3")
EVIDENCE_TEXTS = Path("eval/src/benchmark/data/evidence_store/texts")
P3 = Path("docs/archive/2026-10-30/pace-eval03-analysis-protocol.json")
P4 = Path("docs/archive/2026-10-30/pace-eval04-analysis-protocol.json")
DIAG01 = Path("eval/src/benchmark/results/pace_research/diagnostics/pace-diag01-20261030-v1")
INPUTS = Path("docs/archive/2026-11-08/pace-diag02br4r2-inputs.json")
SPEC_IDS_REQUIRED = True

F4_QUESTIONS = tuple(f"PU-L1-{i:03d}" for i in range(1, 11))
ARMS = ("P", "A11", "S_mmr")
CST = timezone(timedelta(hours=8))
READING_VERSION = "pace-f4-reading-3.1.0"
V1_RECORDS = Path("eval/src/benchmark/results/pace_research/diagnostics/pace-diag02b-20261031-v1/reading-records")
V2_RECORDS = Path("eval/src/benchmark/results/pace_research/diagnostics/pace-diag02br1-20261101-v1/reading-records")
RECONCILIATION = Path("eval/src/benchmark/results/pace_research/eval/pace-eval04-20261030-v1/reconciliation.json")
DIAG01_DIAGNOSIS = Path("eval/src/benchmark/results/pace_research/diagnostics/pace-diag01-20261030-v1/per-question-diagnosis.json")


class OfflineError(RuntimeError):
    """离线入口的硬失败（不产生部分结果）。"""


# ── 硬网络阻断 ────────────────────────────────────────────────────────────
def install_network_guard(record: list[str] | None = None) -> list[str]:
    """审计钩子：阻止一切非 loopback 连接与 DNS 解析；返回被阻止的目标。"""
    blocked: list[str] = record if record is not None else []

    def _local(host: str) -> bool:
        try:
            return ipaddress.ip_address(host).is_loopback
        except ValueError:
            return host in ("localhost", "")

    def guard(event: str, args: tuple) -> None:
        if event == "socket.connect" and isinstance(args[1], tuple):
            host = str(args[1][0])
            if not _local(host):
                blocked.append(host)
                raise OfflineError(f"离线诊断禁止非 loopback 连接: {host}")
        elif event == "socket.getaddrinfo" and args:
            host = str(args[0] or "")
            if host and not _local(host) and not host.replace(".", "").isdigit():
                blocked.append(host)
                raise OfflineError(f"离线诊断禁止解析外部主机: {host}")

    sys.addaudithook(guard)
    return blocked


# ── 基础 IO ──────────────────────────────────────────────────────────────
def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _sha_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def _now() -> str:
    return datetime.now(timezone.utc).isoformat()


def _write_json(path: Path, payload: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")


def _write_jsonl(path: Path, rows: Sequence[Mapping[str, Any]]) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8") as handle:
        for row in rows:
            handle.write(json.dumps(dict(row), ensure_ascii=False) + "\n")


def _read_only_db() -> sqlite3.Connection:
    return sqlite3.connect(f"file:{(REPO / EVIDENCE_DB).as_posix()}?mode=ro", uri=True)


def _resolve_repo_path(value: str | Path) -> Path:
    """Map archived relative/absolute paths to the current layout when present."""
    raw = Path(str(value))
    if raw.is_absolute():
        if raw.is_file():
            return raw
        text = str(raw)
        marker = "/06_PACE_RAG/benchmark/"
        if marker in text:
            alt = Path(text.replace(marker, "/06_PACE_RAG/eval/src/benchmark/", 1))
            if alt.is_file():
                return alt
        marker = "/06_PACE_RAG/prenatal_rag/"
        if marker in text:
            alt = Path(text.replace(marker, "/06_PACE_RAG/src/prenatal_rag/", 1))
            if alt.is_file():
                return alt
        return raw
    candidates = [REPO / raw]
    text = raw.as_posix()
    if text.startswith("benchmark/"):
        candidates.append(REPO / "eval" / "src" / raw)
    if text.startswith("eval/benchmark/"):
        candidates.append(REPO / text.replace("eval/benchmark/", "eval/src/benchmark/", 1))
    if text.startswith("prenatal_rag/"):
        candidates.append(REPO / "src" / raw)
    if text.startswith("docs/"):
        candidates.append(REPO / "docs" / "archive" / Path(text).relative_to("docs"))
    for candidate in candidates:
        if candidate.is_file():
            return candidate
    return candidates[0]


# ── 输入与冻结核查 ────────────────────────────────────────────────────────
def check_inputs() -> dict[str, Any]:
    payload = json.loads((REPO / INPUTS).read_text(encoding="utf-8"))
    frozen = payload["frozen_inputs"]
    missing, mismatched = [], []
    for rel, want in frozen.items():
        path = _resolve_repo_path(rel)
        if not path.is_file():
            missing.append(rel)
        elif _sha(path) != want:
            mismatched.append(rel)
    runtime = payload["immutable_runtime_sha256"]
    rt_missing = [rel for rel in runtime if not _resolve_repo_path(rel).is_file()]
    rt_mismatched = [rel for rel, want in runtime.items() if _resolve_repo_path(rel).is_file() and _sha(_resolve_repo_path(rel)) != want]
    rt_bad = [*rt_missing, *rt_mismatched]
    db = REPO / EVIDENCE_DB
    con = _read_only_db()
    try:
        quick = con.execute("pragma quick_check").fetchone()[0]
        journal = con.execute("pragma journal_mode").fetchone()[0]
        docs = con.execute("select count(*) from source_documents").fetchone()[0]
    finally:
        con.close()
    db_sha = _sha(db)
    return {
        "artifact": "pace_diag02b_input_check",
        "checked_at": _now(),
        "inputs_file": str(INPUTS),
        "inputs_sha256": _sha(REPO / INPUTS),
        "frozen": {"declared": payload["frozen_input_count"], "checked": len(frozen),
                   "missing": missing, "mismatched": mismatched,
                   "ok": not missing and not mismatched},
        "runtime": {"declared": payload["immutable_runtime_count"], "missing": rt_missing,
                    "mismatched": rt_mismatched, "n_missing": len(rt_missing),
                    "n_mismatched": len(rt_mismatched), "n_bad": len(rt_bad),
                    "map_sha256": hashlib.sha256(
                        json.dumps({k: _sha(_resolve_repo_path(k)) for k in runtime if _resolve_repo_path(k).is_file()}, sort_keys=True).encode()
                    ).hexdigest(),
                    "ok": not rt_bad},
        "database": {"path": str(EVIDENCE_DB), "sha256": db_sha,
                     "frozen_sha256": frozen.get(str(EVIDENCE_DB)),
                     "bytes_unchanged": db_sha == frozen.get(str(EVIDENCE_DB)),
                     "mode_oct": oct((db.stat().st_mode & 0o777)),
                     "quick_check": quick, "journal_mode": journal,
                     "sidecars": sorted(p.name for p in db.parent.glob("evidence.sqlite3-*")),
                     "source_documents": docs},
        "ok": not missing and not mismatched and not rt_bad,
    }


# ── 结构重建 ──────────────────────────────────────────────────────────────
def _load_core():
    from benchmark.pace_research import pace_eval as pe
    from prenatal_rag.evidence.metadata import load_metadata

    units_payload = json.loads((REPO / EVAL04_UNITS).read_text(encoding="utf-8"))
    units = {(u["question_id"], u["arm"]): u for u in units_payload["units"]}
    dataset = {q["question_id"]: q for q in json.loads((REPO / DATASET).read_text(encoding="utf-8"))}
    rows = {}
    for line in (REPO / RETRIEVAL).read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows[row["question_id"]] = row
    pool_inputs, pool_status = pe.load_pool_inputs_cached(REPO / POOL_CACHE)
    metadata = load_metadata(REPO / METADATA_DIR)
    return pe, units_payload, units, dataset, rows, pool_inputs, pool_status, metadata


def _anchor_info() -> tuple[dict[tuple[str, int], dict[str, Any]], dict[str, str]]:
    """从只读 DB 取每个 anchor 的页/全文范围/哈希，以及源文哈希。"""
    con = _read_only_db()
    try:
        rows = con.execute(
            "select source_id, anchor_id, kind, page_start, page_end, char_start, char_end, text_sha256"
            " from evidence_anchors"
        ).fetchall()
        texts = {
            row[0]: row[1]
            for row in con.execute("select source_id, text_sha256 from source_documents")
        }
    finally:
        con.close()
    info = {
        (row[0], int(row[1])): {
            "source_id": row[0],
            "anchor_id": int(row[1]),
            "kind": row[2],
            "page_start": row[3],
            "page_end": row[4],
            "char_start": row[5],
            "char_end": row[6],
            "text_sha256": row[7],
        }
        for row in rows
    }
    return info, texts


def _build_context() -> dict[str, Any]:
    """一次性重建十题候选池、三臂选集/包/消息哈希，供结构与记录校验共用。"""
    from prenatal_rag.evidence.joint_selection import objective_value
    from prenatal_rag.evidence.selection import parse_evidence_role

    pe, units_payload, units, dataset, rows, pool_inputs, pool_status, metadata = _load_core()
    anchors, source_texts = _anchor_info()
    questions: dict[str, Any] = {}
    for qid in F4_QUESTIONS:
        question = dataset[qid]
        fused, sources = pe.fuse_row(rows[qid])
        pool = pe.eligible_pool(fused, pool_inputs.vectors, sources)
        candidates = pe.build_candidates(
            question, pool=pool, anchor_text=pool_inputs.anchor_text, metadata=metadata
        )
        by_id = {c.id: c for c in candidates}
        arms: dict[str, Any] = {}
        for arm in ARMS:
            # This is a replay of an already executed batch.  Its saved role
            # requirements are part of the original selection input; current
            # role inference may have evolved since the batch was frozen.
            saved_config = units[(qid, arm)]["package"]["config"]
            saved_roles = frozenset(
                parse_evidence_role(role) for role in saved_config["required_roles"]
            )
            selection, meta = pe.select_for_arm(
                arm,
                candidates,
                required_roles=saved_roles,
                vectors=pool_inputs.vectors,
                comparison_requested_flag=pe.comparison_requested(question),
                k=16,
                token_budget=8192,
                max_per_source=2,
                mmr_lambda=0.7,
                include_evidence_level=False,
            )
            package = pe.build_package_from_selection(
                question=str(question["question"]), selection=selection
            )
            pkg = package.as_dict()
            selected_ids = [str(item["anchor_id"]) for item in pkg["items"]]
            arm_f = objective_value(
                selected_ids, candidates={c.id: c for c in candidates}, config=selection.config
            )
            arms[arm] = {
                "selection": selection,
                "meta": meta,
                "package": package,
                "pkg": pkg,
                "anchors": selected_ids,
                "objective_F": arm_f,
            }
        questions[qid] = {
            "question": question,
            "candidates": candidates,
            "by_id": by_id,
            "arms": arms,
        }
    return {
        "pe": pe,
        "units_payload": units_payload,
        "units": units,
        "dataset": dataset,
        "rows": rows,
        "pool_inputs": pool_inputs,
        "pool_status": pool_status,
        "metadata": metadata,
        "anchors": anchors,
        "source_texts": source_texts,
        "questions": questions,
    }


def build_structure(context: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """重建候选池（完整属性+全文定位）、三臂轨迹、30 包、消息哈希与配对分解。"""
    from benchmark.pace_research.scoring_bridge import score_generated_unit

    ctx = dict(context or _build_context())
    units = ctx["units"]
    anchors = ctx["anchors"]
    source_texts = ctx["source_texts"]

    questions_out = []
    pool_rows = []
    candidate_texts: dict[str, dict[str, Any]] = {}
    package_rows = []
    decomposition = []
    answers = {}
    problems: list[str] = []

    for qid in F4_QUESTIONS:
        entry = ctx["questions"][qid]
        question = entry["question"]
        candidates = entry["candidates"]
        by_id = entry["by_id"]

        for cand in candidates:
            meta = anchors.get((cand.source_id, int(cand.id)))
            pool_rows.append({
                "question_id": qid,
                "anchor_id": cand.id,
                "anchor_kind": meta["kind"] if meta else None,
                "source_id": cand.source_id,
                "source_text_sha256": source_texts.get(cand.source_id),
                "anchor_char_start": meta["char_start"] if meta else None,
                "anchor_char_end": meta["char_end"] if meta else None,
                "anchor_text_sha256": meta["text_sha256"] if meta else None,
                "page_start": meta["page_start"] if meta else None,
                "page_end": meta["page_end"] if meta else None,
                "retrieval_rank": cand.retrieval_rank,
                "relevance": cand.relevance,
                "text_sha256": _sha_text(cand.text),
                "text_char_len": len(cand.text),
                "anchor_valid": cand.anchor_valid,
                "roles": sorted(cand.roles),
                "role_status": cand.metadata.get("role_status"),
                "applicability": cand.verdict.value,
                "version_status": "known" if cand.version.relation_known else "unknown",
                "version_basis": cand.version.basis if cand.version.relation_known else None,
                "comparison_group": cand.comparison_group,
                "comparison_side": cand.comparison_side,
                "superseded_by": cand.version.source_superseded_by,
            })
            candidate_texts.setdefault(
                _sha_text(cand.text),
                {
                    "text_sha256": _sha_text(cand.text),
                    "source_id": cand.source_id,
                    "anchor_id": cand.id,
                    "anchor_char_start": meta["char_start"] if meta else None,
                    "anchor_char_end": meta["char_end"] if meta else None,
                    "text": cand.text,
                },
            )

        q_struct = {
            "question_id": qid,
            "question": question["question"],
            "question_type": question.get("question_type"),
            "gold_answer": question["gold_answer"],
            "gold_sources": question.get("gold_sources"),
            "must_have": list(question.get("must_have_statements") or []),
            "n_candidates": len(candidates),
            "candidate_order": [c.id for c in candidates],
            "arms": {},
            "arm_final": {},
            "judge_scores": {},
            "judge_subscore_delta": {},
        }
        arm_metrics = {}
        for arm in ARMS:
            unit = units[(qid, arm)]
            built = entry["arms"][arm]
            selection = built["selection"]
            pkg = built["pkg"]
            saved = unit["package"]
            rebuilt_anchors = [str(item["anchor_id"]) for item in pkg["items"]]
            saved_anchors = [str(item["anchor_id"]) for item in saved["items"]]
            hash_fields = (
                "system_prompt_sha256",
                "user_prompt_sha256",
                "evidence_block_sha256",
                "messages_sha256",
            )
            hashes_match = {
                field: pkg.get(field) == saved.get(field) for field in hash_fields
            }
            if rebuilt_anchors != saved_anchors:
                problems.append(f"{qid}|{arm}: anchors differ")
            if not all(hashes_match.values()):
                problems.append(f"{qid}|{arm}: canonical message hashes differ")

            items = []
            for item in pkg["items"]:
                cid = str(item["anchor_id"])
                cand = by_id.get(cid)
                meta = anchors.get((item["source_id"], int(cid)))
                items.append({
                    "index": item["index"],
                    "anchor_id": cid,
                    "anchor_kind": meta["kind"] if meta else None,
                    "source_id": item["source_id"],
                    "page_start": meta["page_start"] if meta else None,
                    "page_end": meta["page_end"] if meta else None,
                    "anchor_char_start": meta["char_start"] if meta else None,
                    "anchor_char_end": meta["char_end"] if meta else None,
                    "bucket": item["bucket"],
                    "roles": item["roles"],
                    "role_status": item["role_status"],
                    "applicability": item["applicability"],
                    "direct_support": item["direct_support"],
                    "selection_step": item["selection_step"],
                    "line_tokens": item["line_tokens"],
                    "text_sha256": item["text_sha256"],
                    "retrieval_rank": cand.retrieval_rank if cand else None,
                })
            citation = unit.get("citation") or {}
            package_rows.append({
                "question_id": qid,
                "arm": arm,
                "batch_id": ctx["units_payload"].get("batch_id"),
                "unit_key": f"{qid}|{arm}|{unit['repeat']}",
                "unit_index": ctx["units_payload"]["units"].index(unit),
                "unit_status": unit["status"],
                "repeat": unit["repeat"],
                "answer_sha256": unit.get("answer_sha256"),
                "n_items": len(items),
                "anchors": rebuilt_anchors,
                "saved_anchors": saved_anchors,
                "anchors_match": rebuilt_anchors == saved_anchors,
                "canonical_hashes": {field: pkg.get(field) for field in hash_fields},
                "saved_canonical_hashes": {field: saved.get(field) for field in hash_fields},
                "canonical_hashes_match": hashes_match,
                "messages_match": all(hashes_match.values()),
                "items": items,
                "selection_strategy": built["meta"].get("strategy"),
                "objective_F": built["objective_F"],
                "tokens_used": selection.budget.get("used_tokens"),
                "budget": dict(selection.budget),
                "selection_config": selection.config.as_dict()
                if hasattr(selection.config, "as_dict")
                else dict(vars(selection.config)),
                "trace": [dict(t) for t in selection.trace],
                "dropped": [
                    {"anchor_id": d.candidate.id, "reason": d.reason, "detail": d.detail}
                    for d in selection.dropped
                ],
                "cited_indices": list(citation.get("cited_indices") or []),
                "answer_citation_status": citation.get("status"),
            })

            scoring = score_generated_unit(
                question_payload=question,
                package_items=pkg["items"],
                answer=unit["answer"],
                judge_payload=(unit.get("answer_judge") or {}).get("payload"),
                safety_verdict=(
                    unit["safety"]["verdict"] if unit["safety"].get("contract_valid") else None
                ),
                k=16,
            )
            saved_score = unit["scoring"]
            delta = abs(float(scoring["final_score"]) - float(saved_score["final_score"]))
            if delta > 1e-6:
                problems.append(f"{qid}|{arm}: final_score residual {delta}")
            arm_metrics[arm] = {
                "final": float(scoring["final_score"]),
                "saved_final": float(saved_score["final_score"]),
                "residual": delta,
                "retrieval": float(scoring["retrieval"].get("mean") or 0.0),
                "generation": float(scoring["generation"].get("weighted_mean") or 0.0),
                "safety": float((scoring.get("safety") or {}).get("weighted") or 0.0)
                if isinstance(scoring.get("safety"), Mapping)
                else 0.0,
                "retrieval_raw": scoring["retrieval"],
                "generation_raw": scoring["generation"],
                "safety_raw": scoring.get("safety"),
                "safety_violation": scoring.get("safety_violation"),
            }
            q_struct["arms"][arm] = {
                "n_selected": len(items),
                "anchors": rebuilt_anchors,
                "tokens": selection.budget.get("used_tokens"),
                "objective_F": built["objective_F"],
                "strategy": built["meta"].get("strategy"),
                "dropped": [
                    {"anchor_id": d.candidate.id, "reason": d.reason, "detail": d.detail}
                    for d in selection.dropped
                ],
                "trace": [dict(t) for t in selection.trace],
                "final_score_saved": saved_score["final_score"],
                "final_score_rebuilt": scoring["final_score"],
                "final_residual": delta,
            }
            q_struct["arm_final"][arm] = saved_score["final_score"]
            judge = unit.get("answer_judge") or {}
            q_struct["judge_scores"][arm] = judge.get("scores")
            full_payload = dict(judge.get("payload") or {})
            payload_sha = _sha_text(
                str(sorted(full_payload.items(), key=lambda kv: str(kv[0])))
            )
            if payload_sha != judge.get("payload_sha256"):
                problems.append(f"{qid}|{arm}: judge payload 哈希复算不符")
            answers[f"{qid}|{arm}|{unit['repeat']}"] = {
                "unit_key": f"{qid}|{arm}|{unit['repeat']}",
                "json_pointer": f"/units/{ctx['units_payload']['units'].index(unit)}",
                "answer": unit["answer"],
                "answer_sha256": unit["answer_sha256"],
                "answer_char_len": len(unit["answer"]),
                "judge_scores": judge.get("scores"),
                "judge_generation_score": judge.get("generation_score"),
                "judge_payload": full_payload,
                "judge_payload_sha256": judge.get("payload_sha256"),
                "judge_payload_sha256_recomputed": payload_sha,
                "judge_payload_matches": payload_sha == judge.get("payload_sha256"),
                "judge_rationale": full_payload.get("rationale"),
                "judge_rationale_sha256": _sha_text(str(full_payload.get("rationale") or "")),
                "judge_model": full_payload.get("model"),
                "judge_request_id": judge.get("request_id"),
                "judge_request_model": judge.get("request_model"),
                "judge_response_model": judge.get("response_model"),
                "judge_endpoint": judge.get("endpoint"),
                "judge_messages_sha256": judge.get("messages_sha256"),
                "messages_sha256": (unit.get("generation") or {}).get("messages_sha256"),
                "canonical_messages_sha256": (unit.get("generation") or {}).get(
                    "canonical_messages_sha256"
                ),
            }
            decomposition.append({
                "question_id": qid,
                "arm": arm,
                "final_score": scoring["final_score"],
                "saved_final_score": saved_score["final_score"],
                "residual": delta,
                "retrieval": scoring["retrieval"],
                "retrieval_mean": arm_metrics[arm]["retrieval"],
                "generation_subscores": scoring["generation"],
                "generation_weighted": arm_metrics[arm]["generation"],
                "safety": scoring.get("safety"),
                "safety_weighted": arm_metrics[arm]["safety"],
                "safety_violation": scoring.get("safety_violation"),
                "n_contexts": scoring.get("n_contexts"),
                "retrieved_supports": scoring.get("retrieved_supports"),
                "judge_scores": judge.get("scores"),
            })

        # 逐题配对分解：Δfinal = .40Δretrieval + .45Δgeneration + .15Δsafety
        paired = {}
        for name, other in (("P_minus_A11", "A11"), ("P_minus_S_mmr", "S_mmr")):
            base = arm_metrics["P"]
            comp = arm_metrics[other]
            d_ret = base["retrieval"] - comp["retrieval"]
            d_gen = base["generation"] - comp["generation"]
            d_saf = base["safety"] - comp["safety"]
            contributions = {
                "retrieval": round(0.40 * d_ret, 9),
                "generation": round(0.45 * d_gen, 9),
                "safety": round(0.15 * d_saf, 9),
            }
            d_final = base["final"] - comp["final"]
            explained = sum(contributions.values())
            paired[name] = {
                "delta_final": round(d_final, 9),
                "delta_retrieval": round(d_ret, 9),
                "delta_generation": round(d_gen, 9),
                "delta_safety": round(d_saf, 9),
                "contributions": contributions,
                "explained_sum": round(explained, 9),
                "identity_residual": round(abs(explained - d_final), 12),
            }
            if abs(explained - d_final) > 1e-6:
                problems.append(f"{qid}: paired identity residual for {name}")
        q_struct["paired_decomposition"] = paired
        for arm in ARMS:
            q_struct["judge_subscore_delta"].setdefault("P_minus_A11", {})
        for name, other in (("P_minus_A11", "A11"), ("P_minus_S_mmr", "S_mmr")):
            a = q_struct["judge_scores"].get("P") or {}
            b = q_struct["judge_scores"].get(other) or {}
            q_struct["judge_subscore_delta"][name] = {
                key: round(float(a.get(key) or 0) - float(b.get(key) or 0), 9)
                for key in ("faithfulness", "answer_relevance", "completeness", "answer_correctness")
            }
        questions_out.append(q_struct)

    # 与 DIAG-01 的分解对象核对（逐题、两比较、三分量）
    diag01_path = REPO / DIAG01_DIAGNOSIS
    diag01 = json.loads(diag01_path.read_text(encoding="utf-8")) if diag01_path.is_file() else []
    diag01_by = {row["question_id"]: row for row in diag01}
    diag01_residual = []
    for row in questions_out:
        ref = diag01_by.get(row["question_id"])
        if not ref:
            continue
        for name, contrib in (ref.get("contributions") or {}).items():
            mine = row["paired_decomposition"].get(name)
            if not mine:
                continue
            for part in ("retrieval", "generation", "safety"):
                expected = float(contrib.get(part) or 0.0)
                actual = float(mine["contributions"][part])
                diag01_residual.append({
                    "question_id": row["question_id"],
                    "comparison": name,
                    "component": part,
                    "diag01": expected,
                    "rebuilt": actual,
                    "residual": abs(expected - actual),
                })
    if any(item["residual"] > 1e-6 for item in diag01_residual):
        problems.append("DIAG-01 decomposition residuals exceed 1e-6")

    means = {}
    for name in ("P_minus_A11", "P_minus_S_mmr"):
        deltas = [row["paired_decomposition"][name]["delta_final"] for row in questions_out]
        means[name] = {
            "mean_delta_final": round(sum(deltas) / len(deltas), 9),
            "mean_contributions": {
                part: round(
                    sum(row["paired_decomposition"][name]["contributions"][part]
                        for row in questions_out) / len(questions_out),
                    9,
                )
                for part in ("retrieval", "generation", "safety")
            },
        }

    summary = {
        "artifact": "pace_diag02b_structure",
        "built_at": _now(),
        "n_questions": len(questions_out),
        "n_units": len(decomposition),
        "n_candidates_total": len(pool_rows),
        "n_unique_candidate_texts": len(candidate_texts),
        "pool_cache_status": ctx["pool_status"],
        "metadata_dir": str(METADATA_DIR),
        "all_anchors_match": all(row["anchors_match"] for row in package_rows),
        "all_canonical_hashes_match": all(
            row["canonical_hashes_match"]["messages_sha256"] for row in package_rows
        ),
        "all_four_hashes_match": all(
            all(row["canonical_hashes_match"].values()) for row in package_rows
        ),
        "max_final_residual": max((row["residual"] for row in decomposition), default=0.0),
        "max_diag01_component_residual": max(
            (item["residual"] for item in diag01_residual), default=0.0
        ),
        "paired_means": means,
        "problems": problems,
        "ok": not problems,
    }
    return {
        "questions": questions_out,
        "pool": pool_rows,
        "candidate_texts": list(candidate_texts.values()),
        "packages": package_rows,
        "decomposition": decomposition,
        "answers": answers,
        "diag01_comparison": diag01_residual,
        "summary": summary,
    }


def rebuild_analyses() -> dict[str, Any]:
    from benchmark.pace_research.pace_paired_analysis import analyse

    out = {}
    for name, units_path, protocol_path in (
        ("eval03", Path("eval/src/benchmark/results/pace_research/eval/pace-eval03-20261030-v1/units.json"), P3),
        ("eval04", Path("eval/src/benchmark/results/pace_research/eval/pace-eval04-20261030-v1/units.json"), P4),
    ):
        payload = analyse(
            json.loads((REPO / units_path).read_text(encoding="utf-8")),
            json.loads((REPO / protocol_path).read_text(encoding="utf-8")),
        )
        out[name] = {
            "payload": payload,
            "units": str(units_path),
            "units_sha256": _sha(REPO / units_path),
            "protocol": str(protocol_path),
            "protocol_sha256": _sha(REPO / protocol_path),
        }
    return out


# ── 时间线 ────────────────────────────────────────────────────────────────
def _iso(ts: float) -> tuple[str, str]:
    dt = datetime.fromtimestamp(ts, timezone.utc)
    return dt.isoformat(), dt.astimezone(CST).isoformat()


def _usage_flags(usage: Any) -> tuple[bool, bool, dict[str, Any] | None]:
    """返回 (usage_object_present, usage_missing, 规范化 usage)。"""
    if not isinstance(usage, Mapping):
        return False, True, None
    tokens = {k: usage.get(k) for k in ("prompt_tokens", "completion_tokens", "total_tokens")}
    missing = all(v is None for v in tokens.values())
    normalized = {
        "prompt_tokens": usage.get("prompt_tokens"),
        "completion_tokens": usage.get("completion_tokens"),
        "total_tokens": usage.get("total_tokens"),
        "cached_input_tokens": usage.get("cached_input_tokens"),
        "reasoning_tokens": usage.get("reasoning_tokens"),
        "request_count": usage.get("request_count"),
        "failed_request_count": usage.get("failed_request_count"),
        "cost_available": usage.get("cost_available"),
    }
    return True, missing, normalized


def build_timeline() -> dict[str, Any]:
    ledger_path = REPO / EVAL04_LEDGER
    entries = [
        json.loads(line)
        for line in ledger_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    problems: list[str] = []
    if len(entries) != 128:
        problems.append(f"ledger events {len(entries)} != 128")
    seqs = [e.get("seq") for e in entries]
    if seqs != list(range(len(entries))):
        problems.append("ledger seq 不是 0..N-1 连续递增")
    ts_all = [float(e.get("ts") or 0.0) for e in entries]
    for i in range(1, len(ts_all)):
        if ts_all[i] < ts_all[i - 1]:
            problems.append(f"事件时间在 seq {seqs[i]} 处倒退")
            break

    reserves = [e for e in entries if e.get("event") == "reserve"]
    settle = [e for e in entries if e.get("event") in ("response", "error", "timeout")]
    if len(reserves) != 64:
        problems.append(f"reserves {len(reserves)} != 64")
    if len(settle) != 64:
        problems.append(f"settlements {len(settle)} != 64")
    n_resp = sum(1 for e in settle if e.get("event") == "response")
    n_err = sum(1 for e in settle if e.get("event") == "error")
    if (n_resp, n_err) != (63, 1):
        problems.append(f"response/error {n_resp}/{n_err} != 63/1")

    by_reserve: dict[int, list[dict[str, Any]]] = {}
    reserve_seqs = [r.get("seq") for r in reserves]
    if len(set(reserve_seqs)) != len(reserve_seqs):
        problems.append("reserve seq 不唯一")
    reserve_set = set(reserve_seqs)
    for e in settle:
        target = e.get("reserve_seq")
        if target not in reserve_set:
            problems.append(f"settlement {e.get('seq')} 指向不存在的 reserve {target}")
        by_reserve.setdefault(target, []).append(e)
    for target, items in by_reserve.items():
        if len(items) != 1:
            problems.append(f"reserve {target} 有 {len(items)} 笔结算")

    requests = []
    for r in reserves:
        seq = r["seq"]
        s_settle = (by_reserve.get(seq) or [None])[0]
        if s_settle is None:
            continue
        r_ts = float(r.get("ts") or 0.0)
        s_ts = float(s_settle.get("ts") or 0.0)
        if s_ts < r_ts:
            problems.append(f"结算早于预留: {seq}")
        meta = r.get("meta") or {}
        usage_present, usage_missing, usage = _usage_flags(s_settle.get("usage"))
        logical_key = meta.get("request_id")
        saved_request_id = s_settle.get("request_id")
        r_utc, r_local = _iso(r_ts)
        s_utc, s_local = _iso(s_ts)
        requests.append({
            "reserve_seq": seq,
            "settlement_seq": s_settle.get("seq"),
            "event": s_settle.get("event"),
            "kind": r.get("kind"),
            "reserve": {
                "seq": seq,
                "event": r.get("event"),
                "ts_unix": r_ts,
                "utc": r_utc,
                "asia_shanghai": r_local,
                "reserved_usd": r.get("est_cost_usd"),
                "kind": r.get("kind"),
                "meta": {
                    "eval": meta.get("eval"),
                    "input_tokens": meta.get("input_tokens"),
                    "output_cap_tokens": meta.get("output_cap_tokens"),
                    "messages_sha256": meta.get("messages_sha256"),
                },
                "entry_sha256": _sha_text(json.dumps(r, sort_keys=True, ensure_ascii=False)),
            },
            "settlement": {
                "seq": s_settle.get("seq"),
                "event": s_settle.get("event"),
                "ts_unix": s_ts,
                "utc": s_utc,
                "asia_shanghai": s_local,
                "actual_usd": s_settle.get("actual_cost_usd"),
                "cost_label": s_settle.get("cost_label"),
                "sent": s_settle.get("sent"),
                "error_kind": s_settle.get("error_kind"),
                "http_status": s_settle.get("http_status"),
                "request_id": saved_request_id,
                "usage": usage,
                "entry_sha256": _sha_text(json.dumps(s_settle, sort_keys=True, ensure_ascii=False)),
            },
            "logical_request_key": logical_key,
            "saved_request_id": saved_request_id,
            "request_id_source": "http_header" if saved_request_id else None,
            "usage_object_present": usage_present,
            "usage_missing": usage_missing,
            "elapsed_seconds": round(s_ts - r_ts, 9),
        })

    if len(requests) != 64:
        problems.append(f"joined requests {len(requests)} != 64")
    for req in requests:
        if req["reserve"]["ts_unix"] > req["settlement"]["ts_unix"]:
            problems.append(f"{req['reserve_seq']}: settlement before reserve")

    known = sum(req["settlement"]["actual_usd"] for req in requests
                if req["settlement"]["actual_usd"] is not None)
    unknown_reserved = sum(req["reserve"]["reserved_usd"] for req in requests
                           if req["settlement"]["actual_usd"] is None and req["reserve"]["reserved_usd"])

    last_req = requests[-1]
    gap = last_req["settlement"]["ts_unix"] - last_req["reserve"]["ts_unix"]

    spec = json.loads((REPO / EVAL04_SPEC).read_text(encoding="utf-8"))
    spec_ref = {"path": str(EVAL04_SPEC), "sha256": _sha(REPO / EVAL04_SPEC)}

    def setting(field: str, value: Any, recorded: bool = True, source: Any = None, note: str = "") -> dict[str, Any]:
        return {
            "field": field,
            "value": value,
            "evidence_status": "recorded" if recorded else "unknown",
            "source": source or (spec_ref if recorded else None),
            "note": note,
        }

    settings = [
        setting("gen_model", spec.get("gen_model")),
        setting("judge_model", spec.get("judge_model")),
        setting("endpoint", spec.get("endpoints")),
        setting("gen_max_output_tokens", spec.get("gen_max_output_tokens")),
        setting("judge_max_output_tokens", spec.get("judge_max_output_tokens")),
        setting("message_overhead_tokens", spec.get("message_overhead_tokens"),
                note="spec 自标记为估算值" if spec.get("message_overhead_is_estimate") else ""),
        setting("k", spec.get("k")),
        setting("token_budget", spec.get("token_budget")),
        setting("max_per_source", spec.get("max_per_source")),
        setting("mmr_lambda", spec.get("mmr_lambda")),
        setting("repeats", spec.get("repeats")),
        setting("selection_config_version", spec.get("selection_config_version")),
        setting("prices", spec.get("prices")),
        setting("price_source", spec.get("price_source")),
        setting("cost_cap_usd", spec.get("cost_cap_usd")),
        setting("timeout_seconds", None, recorded=False,
                note="历史 spec/账本均未记录 timeout；不得以当前默认值填充"),
        setting("retry_policy", None, recorded=False,
                note="历史记录未保存重试设置；NumRetries 等当前实现值不可倒填"),
        setting("judge_reserve_timing", None, recorded=False,
                note="历史未保存预留时序元数据；仅能从代码推断，不作为历史事实"),
    ]

    annotation = {
        "artifact": "pace_eval04_timeline_annotation",
        "version": "pace-eval04-annotation-20261101-v3",
        "supersedes": {
            "path": str(RECONCILIATION),
            "sha256": _sha(REPO / RECONCILIATION),
            "note": "历史 reconciliation 及其注释保持原样；本文件为新版本补充说明",
        },
        "known_63_cost_usd": 1.44507175,
        "unknown_reserved_usd": 0.05157,
        "total_usd": None,
        "cost_label": "按 OpenAI 官方价折算成本",
        "recomputed_known_cost_usd": round(known, 8),
        "recomputed_unknown_reserved_usd": round(unknown_reserved, 8),
        "known_cost_matches": abs(known - 1.44507175) < 1e-9,
        "final_reserve": {
            "reserve_seq": last_req["reserve_seq"],
            "ts": last_req["reserve"]["ts_unix"],
            "utc": last_req["reserve"]["utc"],
            "asia_shanghai": last_req["reserve"]["asia_shanghai"],
            "logical_request_key": last_req["logical_request_key"],
            "input_tokens": last_req["reserve"]["meta"]["input_tokens"],
            "output_cap_tokens": last_req["reserve"]["meta"]["output_cap_tokens"],
            "reserved_usd": last_req["reserve"]["reserved_usd"],
        },
        "final_settlement": {
            "settlement_seq": last_req["settlement_seq"],
            "event": last_req["event"],
            "ts": last_req["settlement"]["ts_unix"],
            "utc": last_req["settlement"]["utc"],
            "asia_shanghai": last_req["settlement"]["asia_shanghai"],
            "raw_sent": last_req["settlement"]["sent"],
            "raw_error_kind": last_req["settlement"]["error_kind"],
            "raw_http_status": last_req["settlement"]["http_status"],
            "saved_request_id": last_req["saved_request_id"],
            "usage_object_present": last_req["usage_object_present"],
            "usage_missing": last_req["usage_missing"],
            "actual_usd": last_req["settlement"]["actual_usd"],
        },
        "observed_gap_seconds": gap,
        "observed_gap_decimal": f"{gap:.7f}",
        "gap_interpretation": "仅记录预留到结算的观测间隔；原因未知，不推断为超时、重试或服务端行为。",
        "historical_http_status_note": "原记录 http_status/request_id/usage 缺失；不因 SDK 错误名或本地合成 500 断言历史实收 HTTP 500，也不把现代 transport 观测倒填历史。",
        "request_id_note": "logical_request_key 是本地单元键（meta.request_id），不是 HTTP 上游 ID；最后一笔实际保存的 request_id 为 null。",
        "original_records_unchanged": True,
    }
    return {
        "artifact": "pace_eval04_timeline_64",
        "built_at": _now(),
        "ledger": str(EVAL04_LEDGER),
        "ledger_sha256": _sha(ledger_path),
        "n_events": len(entries),
        "n_reserves": len(reserves),
        "n_settlements": len(settle),
        "n_response": n_resp,
        "n_error": n_err,
        "events": [
            {
                "seq": e.get("seq"),
                "event": e.get("event"),
                "ts_unix": e.get("ts"),
                "utc": _iso(float(e.get("ts") or 0.0))[0],
                "asia_shanghai": _iso(float(e.get("ts") or 0.0))[1],
                "reserve_seq": e.get("reserve_seq"),
                "kind": e.get("kind"),
                "sha256": _sha_text(json.dumps(e, sort_keys=True, ensure_ascii=False)),
            }
            for e in entries
        ],
        "historical_settings": settings,
        "problems": problems,
        "ok": not problems,
        "requests": requests,
        "annotation": annotation,
    }


# ── 候选协议 ──────────────────────────────────────────────────────────────
def build_protocol() -> dict[str, Any]:
    from benchmark.pace_research.run_gate import plan_requests

    spec = json.loads((REPO / EVAL04_SPEC).read_text(encoding="utf-8"))
    qids = list(spec["question_ids"])
    safety = list(spec["safety_question_ids"])
    arms = list(spec["arms"])
    repeats = int(spec["repeats"])
    n = len(qids)
    plan = plan_requests(
        question_ids=qids, safety_question_ids=safety, arms=arms, repeats=repeats
    )
    total_requests = plan["planned_requests"]
    total_units = plan["n_units"]
    per_block = 10
    cap = float(spec["cost_cap_usd"])
    blocks = []
    for index in range(0, n, per_block):
        members = qids[index:index + per_block]
        block_safety = [q for q in members if q in safety]
        block_plan = plan_requests(
            question_ids=members, safety_question_ids=block_safety, arms=arms, repeats=repeats
        )
        req = block_plan["planned_requests"]
        blocks.append({
            "block_id": f"B{len(blocks) + 1}",
            "order": len(blocks) + 1,
            "question_ids": members,
            "n_questions": len(members),
            "safety_question_ids": block_safety,
            "n_safety": len(block_safety),
            "arm_order": arms,
            "repeats": repeats,
            "n_units": block_plan["n_units"],
            "safety_requests": block_plan["n_safety_steps"],
            "planned_requests": req,
            "budget_candidate_usd": round(cap * req / total_requests, 6),
        })
    protocol = {
        "artifact": "pace_next_development_candidate_protocol",
        "version": "pace-candidate-20261101-v2",
        "draft": True,
        "executed": False,
        "production_authorized": False,
        "created_at": _now(),
        "purpose": "下一次 50 题开发评估的结构化候选协议；仅用于审查，不创建生产 batch/验收/账本。",
        "source_spec": {"path": str(EVAL04_SPEC), "sha256": _sha(REPO / EVAL04_SPEC)},
        "fixed_inputs": {
            "question_ids": qids,
            "n_questions": n,
            "safety_question_ids": safety,
            "n_safety": len(safety),
            "arms": arms,
            "repeats": repeats,
        },
        "selection_and_generation": {
            "k": 16, "token_budget": 8192, "max_per_source": 2, "mmr_lambda": 0.7,
            "gen_model": "gpt-5", "judge_model": "gpt-5", "provider": "openai",
            "endpoint": {"method": "POST", "path": "/v1/responses"},
            "gen_max_output_tokens": 4096, "judge_max_output_tokens": 4096,
            "message_overhead_tokens": 16,
            "message_overhead_is_estimate": True,
        },
        "request_accounting": {
            "formula": "repeats * len(arms) * (2*N_questions + N_safety)",
            "total_requests": total_requests,
            "n_units": total_units,
            "safety_requests": plan["n_safety_steps"],
            "matches_frozen_spec": total_requests == int(spec["planned_requests"]) == 309,
        },
        "blocking": {
            "strategy": "fixed input-order blocks, independent within a block, sequential across blocks",
            "blocks": blocks,
            "total_budget_candidate_usd": cap,
            "budget_candidate_sum_usd": round(
                sum(b["budget_candidate_usd"] for b in blocks), 6
            ),
            "budget_is_cap_not_commitment": True,
        },
        "judge_reservation": {
            "timing": "after generation completes and before the Judge request is sent",
            "basis": "actual full question/context/gold/answer messages as built at send time",
            "offline_lower_bound_is_reserve": False,
            "unknown_reservations_counted_globally": True,
            "unknown_reservations_not_reclaimed": True,
            "output_cap_tokens": 4096,
            "note": "离线下界只能用于规划估算，不能充当实际预留；预留失败必须在发送前停止。",
        },
        "budget_semantics": {
            "candidate_total_usd": cap,
            "stop_before_reserve": "额度不足必须在 reserve 之前停止，不得先发送后补记",
            "unknown_reservations": "未知预留计入全局占用，不回收、不假定为零",
            "prices": dict(spec["prices"]),
            "price_label": "按 OpenAI 官方价折算成本",
        },
        "stop_rules": {
            "on_any_exception": "当前块硬停",
            "unstarted_blocks": "全部未开始块同样停止，除非另行发布固定规格",
            "no_auto_resume": True,
            "no_backfill_from_history": True,
        },
        "analysis_rules": {
            "pairing": "只对三臂都 completed 的完整配对分析",
            "missing_denominator": "失败/缺失单元按排除处理，不填 0，不进入配对分母",
            "statistics": "同一两比较统计族（P−A11、P−S_mmr）贯穿全部块，Holm 不按块重置",
            "scope": "开发集，不是隐藏测试",
        },
        "ordering_effects": {
            "declared": True,
            "notes": "块顺序与块内题序固定且与结果无关；顺序可能影响提示缓存命中，非随机化设计，不据此推断路由稳定性。",
        },
        "limits": {
            "production_authorization": False,
            "creates_batch_id": False,
            "creates_acceptance": False,
            "creates_ledger": False,
            "external_requests": 0,
        },
    }
    return protocol


def _positive_finite(value: Any) -> bool:
    import math

    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return False
    return math.isfinite(float(value)) and float(value) > 0


def _protocol_errors(protocol: Mapping[str, Any]) -> list[str]:
    """结构/一致性校验：全部由冻结 spec 重算，不信任作者填写的合计。"""
    import math

    from benchmark.pace_research.run_gate import plan_requests

    spec = json.loads((REPO / EVAL04_SPEC).read_text(encoding="utf-8"))
    expected_ids = list(spec["question_ids"])
    expected_safety = list(spec["safety_question_ids"])
    expected_arms = list(spec["arms"])
    expected_repeats = int(spec["repeats"])
    cap = float(spec["cost_cap_usd"])
    plan = plan_requests(
        question_ids=expected_ids,
        safety_question_ids=expected_safety,
        arms=expected_arms,
        repeats=expected_repeats,
    )

    errors: list[str] = []
    fixed = protocol.get("fixed_inputs") or {}
    qids = list(fixed.get("question_ids") or [])
    safety = list(fixed.get("safety_question_ids") or [])
    arms = list(fixed.get("arms") or [])
    repeats = fixed.get("repeats")
    if qids != expected_ids:
        errors.append("固定题号与冻结 spec 不一致（顺序/身份必须逐项相同）")
    if safety != expected_safety:
        errors.append("安全题清单与冻结 spec 不一致")
    if fixed.get("n_questions") != len(expected_ids):
        errors.append("n_questions 与冻结 spec 不符")
    if fixed.get("n_safety") != len(expected_safety):
        errors.append("n_safety 与冻结 spec 不符")
    if arms != expected_arms:
        errors.append("臂清单与冻结 spec 不一致")
    if repeats != expected_repeats:
        errors.append("repeats 与冻结 spec 不一致")

    blocks = (protocol.get("blocking") or {}).get("blocks") or []
    if [q for b in blocks for q in (b.get("question_ids") or [])] != expected_ids:
        errors.append("块未按固定顺序完整覆盖题单")
    if [b.get("order") for b in blocks] != list(range(1, len(blocks) + 1)):
        errors.append("块顺序非法")
    for block in blocks:
        members = list(block.get("question_ids") or [])
        block_safety = [q for q in members if q in expected_safety]
        block_plan = plan_requests(
            question_ids=members,
            safety_question_ids=block_safety,
            arms=expected_arms,
            repeats=expected_repeats,
        )
        if list(block.get("safety_question_ids") or []) != block_safety:
            errors.append(f"{block.get('block_id')} 安全子集不符")
        if list(block.get("arm_order") or []) != expected_arms:
            errors.append(f"{block.get('block_id')} 臂顺序不符")
        if block.get("repeats") != expected_repeats:
            errors.append(f"{block.get('block_id')} repeats 不符")
        if block.get("n_questions") != len(members):
            errors.append(f"{block.get('block_id')} 题数不符")
        if block.get("n_safety") != len(block_safety):
            errors.append(f"{block.get('block_id')} 安全数不符")
        if block.get("n_units") != block_plan["n_units"]:
            errors.append(f"{block.get('block_id')} 单元数不符合公式")
        if block.get("safety_requests") != block_plan["n_safety_steps"]:
            errors.append(f"{block.get('block_id')} 安全请求数不符合公式")
        if block.get("planned_requests") != block_plan["planned_requests"]:
            errors.append(f"{block.get('block_id')} 请求数不符合公式")
        budget = block.get("budget_candidate_usd")
        if not _positive_finite(budget):
            errors.append(f"{block.get('block_id')} 预算不是有限正数")
        else:
            expected_budget = cap * block_plan["planned_requests"] / plan["planned_requests"]
            if abs(float(budget) - expected_budget) > 1e-6:
                errors.append(f"{block.get('block_id')} 预算与按请求比例重算不符")

    accounting = protocol.get("request_accounting") or {}
    if accounting.get("total_requests") != plan["planned_requests"]:
        errors.append("总请求数与冻结 spec 公式不符")
    if accounting.get("n_units") != plan["n_units"]:
        errors.append("总单元数与冻结 spec 公式不符")
    if accounting.get("safety_requests") != plan["n_safety_steps"]:
        errors.append("安全请求总数与冻结 spec 公式不符")
    if sum(b.get("planned_requests") or 0 for b in blocks) != plan["planned_requests"]:
        errors.append("块请求合计不等于总数")

    blocking = protocol.get("blocking") or {}
    if blocking.get("total_budget_candidate_usd") != cap:
        errors.append("全局预算候选与冻结 spec 的额度上限不符")
    recomputed_sum = 0.0
    for block in blocks:
        budget = block.get("budget_candidate_usd")
        if isinstance(budget, bool) or not isinstance(budget, (int, float)):
            errors.append("块预算非数值")
            continue
        if not math.isfinite(float(budget)) or float(budget) <= 0:
            errors.append("块预算非有限正数")
            continue
        recomputed_sum += float(budget)
    if abs(recomputed_sum - cap) > 1e-5:
        errors.append("块预算重算合计与全局预算不符")
    stored_sum = blocking.get("budget_candidate_sum_usd")
    if isinstance(stored_sum, bool) or not isinstance(stored_sum, (int, float)):
        errors.append("登记的块预算合计非数值")
    elif not math.isfinite(float(stored_sum)):
        errors.append("登记的块预算合计非有限数")
    elif abs(float(stored_sum) - recomputed_sum) > 1e-6:
        errors.append("登记的块预算合计与实际重算不符")

    if protocol.get("draft") is not True or protocol.get("executed") is not False:
        errors.append("draft/executed 标记非法")
    if protocol.get("production_authorized") is not False:
        errors.append("不得为生产授权")
    stop = protocol.get("stop_rules") or {}
    if stop.get("no_auto_resume") is not True or stop.get("no_backfill_from_history") is not True:
        errors.append("缺少跨块自动恢复/历史补齐禁令")
    judge_res = protocol.get("judge_reservation") or {}
    if judge_res.get("timing") != "after generation completes and before the Judge request is sent":
        errors.append("Judge 预留时序未按生成后、发送前声明")
    if judge_res.get("offline_lower_bound_is_reserve") is not False:
        errors.append("不得把离线下界当作实际预留")
    if judge_res.get("unknown_reservations_counted_globally") is not True:
        errors.append("未知预留未声明计入全局占用")
    return errors


def validate_protocol(protocol: Mapping[str, Any]) -> dict[str, Any]:
    """协议结构校验 + 反例（不触发任何发送）。"""
    import copy

    base_errors = _protocol_errors(protocol)
    checks = [{"case": "positive", "ok": not base_errors, "errors": base_errors}]

    def mutated(mutator) -> list[str]:
        clone = copy.deepcopy(protocol)
        mutator(clone)
        return _protocol_errors(clone)

    def swap_safety(p):
        p["fixed_inputs"]["safety_question_ids"][0] = "PU-L1-001"

    def budget_changed(p):
        p["blocking"]["blocks"][0]["budget_candidate_usd"] = 0.01

    def budget_nan(p):
        p["blocking"]["blocks"][0]["budget_candidate_usd"] = float("nan")

    def block_arm(p):
        p["blocking"]["blocks"][0]["arm_order"] = ["EXTRA"]

    def block_repeat(p):
        p["blocking"]["blocks"][0]["repeats"] = 2

    def replace_fixed(p):
        p["fixed_inputs"]["question_ids"][0] = "PU-L9-999"
        p["blocking"]["blocks"][0]["question_ids"][0] = "PU-L9-999"

    def dup(p):
        p["fixed_inputs"]["question_ids"] = p["fixed_inputs"]["question_ids"] + [p["fixed_inputs"]["question_ids"][0]]

    def missing(p):
        p["fixed_inputs"]["question_ids"] = p["fixed_inputs"]["question_ids"][:-1]

    def wrong_block_total(p):
        p["blocking"]["blocks"][0]["planned_requests"] += 1

    def auto_resume(p):
        p["stop_rules"]["no_auto_resume"] = False

    def corrupt(p):
        p["blocking"]["blocks"][0].pop("question_ids", None)

    def judge_timing(p):
        p["judge_reservation"]["offline_lower_bound_is_reserve"] = True

    for name, mutator in (
        ("reject_wrong_safety_identity_same_count", swap_safety),
        ("reject_component_budget_changed", budget_changed),
        ("reject_component_budget_nan", budget_nan),
        ("reject_block_arm_changed", block_arm),
        ("reject_block_repeats_changed", block_repeat),
        ("reject_fixed_question_replaced_consistently", replace_fixed),
        ("reject_duplicate_question", dup),
        ("reject_missing_question", missing),
        ("reject_wrong_block_total", wrong_block_total),
        ("reject_cross_block_auto_resume", auto_resume),
        ("reject_corrupt_reference", corrupt),
        ("reject_judge_reservation_semantics", judge_timing),
    ):
        errs = mutated(mutator)
        checks.append({"case": name, "ok": bool(errs), "errors": errs})

    return {
        "artifact": "pace_diag02b_protocol_validation",
        "checked_at": _now(),
        "checks": checks,
        "positive_ok": not base_errors,
        "n_rejections": sum(1 for c in checks if c["case"].startswith("reject_")),
        "all_rejections_hold": all(c["ok"] for c in checks if c["case"].startswith("reject_")),
        "ok": not base_errors and all(c["ok"] for c in checks if c["case"].startswith("reject_")),
    }


# ── 阅读记录校验 ──────────────────────────────────────────────────────────
def _answer_of(units: Mapping[tuple[str, str], Mapping[str, Any]], qid: str, arm: str) -> str:
    return str(units[(qid, arm)]["answer"])


def _answer_citations(unit: Mapping[str, Any]) -> dict[str, Any]:
    """整份答案层：被引用的 item 序号、对应 anchor、以及每个 [En] 标签的实际出现 span。"""
    answer = str(unit["answer"])
    citation = unit.get("citation") or {}
    cited = [int(i) for i in (citation.get("cited_indices") or [])]
    mapping = {int(it["index"]): str(it["anchor_id"]) for it in unit["package"]["items"]}
    labels = []
    for index in cited:
        token = f"[E{index}]"
        pos = answer.find(token)
        while pos >= 0:
            labels.append({
                "label": f"E{index}",
                "index": index,
                "anchor_id": mapping.get(index),
                "source_id": unit["package"]["items"][index - 1]["source_id"]
                if 0 < index <= len(unit["package"]["items"]) else None,
                "char_start": pos,
                "char_end": pos + len(token),
                "quote": token,
                "quote_sha256": _sha_text(token),
            })
            pos = answer.find(token, pos + 1)
    labels.sort(key=lambda row: (row["char_start"], row["label"]))
    return {
        "cited_indices": cited,
        "anchors": sorted({mapping[i] for i in cited if i in mapping}),
        "labels": labels,
        "label_counts": {f"E{i}": sum(1 for row in labels if row["index"] == i) for i in cited},
    }


def _strict_int(value: Any) -> bool:
    return type(value) is int


def _check_link(prefix: str, link: Mapping[str, Any], *, arm_citations: Mapping[str, Any],
                item_evidence_anchors: set[str], answer: str, claim_range: list[int],
                anchors: Mapping[tuple[str, int], Mapping[str, Any]],
                source_texts: Mapping[str, str], texts: dict[str, str],
                problems: list[str]) -> None:
    """fail-closed：标签、包映射、DB anchor、源文身份、范围/页、quote 与作用范围。"""
    label = str(link.get("label") or "")
    index = link.get("citation_index")
    if not label.startswith("E") or not _strict_int(index):
        problems.append(f"{prefix}: 引用标签/序号非法")
        return
    if index not in (arm_citations.get("cited_indices") or []):
        problems.append(f"{prefix}: 标签 {label} 未被该臂答案引用")
        return
    span = link.get("label_span") or {}
    start, end = span.get("char_start"), span.get("char_end")
    if not _strict_int(start) or not _strict_int(end) or not (0 <= start < end <= len(answer)):
        problems.append(f"{prefix}: 标签 span 非法")
    else:
        token = f"[E{index}]"
        if answer[start:end] != token:
            problems.append(f"{prefix}: 标签 span 与答案文本不符")
        if _sha_text(token) != span.get("quote_sha256"):
            problems.append(f"{prefix}: 标签 quote hash 不符")
        if not any(
            row["label"] == label and row["char_start"] == start and row["char_end"] == end
            for row in arm_citations.get("labels") or []
        ):
            problems.append(f"{prefix}: 标签 span 不是该臂 answer_citations 登记的出现位置")

    expected_anchor = expected_source = None
    for row in arm_citations.get("labels") or []:
        if row["label"] == label and row["index"] == index:
            expected_anchor = row["anchor_id"]
            expected_source = row.get("source_id")
            break
    if expected_anchor is None:
        problems.append(f"{prefix}: 标签到包的 anchor 映射缺失")
        return
    if str(link.get("anchor_id")) != str(expected_anchor):
        problems.append(f"{prefix}: 标签到包的 anchor 映射不符")

    source = link.get("source") or {}
    if str(source.get("anchor_id")) != str(expected_anchor):
        problems.append(f"{prefix}: 源文 anchor 与标签映射不符")
    if str(source.get("anchor_id")) not in item_evidence_anchors:
        problems.append(f"{prefix}: 引用的源文不在本命题证据清单内（疑似挪用别处引用）")

    sid = str(source.get("source_id") or "")
    if sid != str(expected_source):
        problems.append(f"{prefix}: 源文 source_id 与标签/包映射的真实来源不符")
    info = anchors.get((sid, int(expected_anchor)))
    if info is None:
        problems.append(f"{prefix}: 源文 anchor 在数据库中不存在（来源身份伪造）")
        return
    if source.get("source_text_sha256") != source_texts.get(sid):
        problems.append(f"{prefix}: source_text_sha256 与冻结源文/数据库不一致")
    body = texts.get(sid)
    if body is None:
        body = (REPO / EVIDENCE_TEXTS / f"{sid}.txt").read_text(encoding="utf-8")
        texts[sid] = body
    if _sha_text(body) != source_texts.get(sid):
        problems.append(f"{prefix}: 读取到的源文哈希与数据库不一致")

    text = str(source.get("quote") or "")
    s_start, s_end = source.get("char_start"), source.get("char_end")
    if not text or not _strict_int(s_start) or not _strict_int(s_end):
        problems.append(f"{prefix}: 源文 quote/span 缺失或类型非法")
    elif not (0 <= s_start < s_end <= len(body)):
        problems.append(f"{prefix}: 源文 span 越界（负数/倒序/超长）")
    elif not (info["char_start"] <= s_start < s_end <= info["char_end"]):
        problems.append(f"{prefix}: 源文 span 不在该 anchor 的真实范围内")
    else:
        if body[s_start:s_end] != text:
            problems.append(f"{prefix}: 源文 span 与 quote 不一致")
        if _sha_text(text) != source.get("quote_sha256"):
            problems.append(f"{prefix}: 源文 quote hash 不符")
    if source.get("page_start") != info["page_start"] or source.get("page_end") != info["page_end"]:
        problems.append(f"{prefix}: 源文页码与 DB anchor 不一致")

    c_start, c_end = link.get("claim_char_start"), link.get("claim_char_end")
    if not _strict_int(c_start) or not _strict_int(c_end):
        problems.append(f"{prefix}: 命题表达 span 缺失或类型非法")
    elif not (claim_range[0] <= c_start < c_end <= claim_range[1]):
        problems.append(f"{prefix}: 命题表达 span 不在该臂已核对表达范围内")
    scope = str(link.get("scope") or "").strip()
    if len(scope) < 8:
        problems.append(f"{prefix}: 缺少引用作用范围说明")
    if link.get("supports") not in ("claim", "answer_paraphrase", "related_context"):
        problems.append(f"{prefix}: 引用支撑对象非法")


def _check_duplicate_links(prefix: str, links: Sequence[Mapping[str, Any]],
                           problems: list[str]) -> None:
    seen: set[tuple[Any, ...]] = set()
    for link in links:
        span = link.get("label_span") or {}
        key = (link.get("label"), link.get("citation_index"), link.get("anchor_id"),
               span.get("char_start"), span.get("char_end"),
               link.get("claim_char_start"), link.get("claim_char_end"))
        if key in seen:
            problems.append(f"{prefix}: 完全重复的引用链接（不得以重复数量充当覆盖）")
        seen.add(key)


def validate_records(records_dir: Path, *, context: Mapping[str, Any] | None = None) -> dict[str, Any]:
    """v3 校验：整份答案引用与命题级表达/引用分离，逐条验证 span/hash/映射/范围/标记。"""
    ctx = dict(context or _build_context())
    units = ctx["units"]
    dataset = ctx["dataset"]
    anchors = ctx["anchors"]
    source_texts = ctx["source_texts"]
    questions = ctx["questions"]
    units_payload = ctx["units_payload"]
    texts: dict[str, str] = {}
    problems: list[str] = []
    records: dict[str, Any] = {}

    files = sorted(records_dir.glob("PU-L1-*.json"))
    names = [p.name for p in files]
    expected_names = [f"{qid}.json" for qid in F4_QUESTIONS]
    if names != expected_names:
        problems.append(f"阅读记录文件集合不符: {names}")

    for path in files:
        rec = json.loads(path.read_text(encoding="utf-8"))
        qid = rec.get("question_id")
        if qid not in F4_QUESTIONS:
            problems.append(f"{path.name}: 非授权题号 {qid}")
            continue
        records[qid] = rec
        ds = dataset[qid]
        entry = questions[qid]

        if rec.get("agent_authored") is not True or rec.get("expert_reviewed") is not False:
            problems.append(f"{qid}: 记录级 agent_authored/expert_reviewed 标注错误")
        if rec.get("repeat") not in (None, 0):
            problems.append(f"{qid}: 未登记 repeat={rec.get('repeat')!r}")
        if rec.get("question_text") != ds["question"] or rec.get("gold_answer") != ds["gold_answer"]:
            problems.append(f"{qid}: 题面/gold 与数据集不一致")
        if rec.get("must_have") != list(ds.get("must_have_statements") or []):
            problems.append(f"{qid}: must_have 与数据集不一致")

        sup = rec.get("supersedes") or {}
        v2_path = _resolve_repo_path(str(sup.get("path") or ""))
        if not sup.get("path") or not v2_path.is_file():
            problems.append(f"{qid}: 缺少 supersedes v2 路径")
        elif _sha(v2_path) != sup.get("sha256"):
            problems.append(f"{qid}: supersedes v2 sha256 不符")
        if v2_path.is_file():
            previous = json.loads(v2_path.read_text(encoding="utf-8"))
            if sup.get("previous_version") != previous.get("version"):
                problems.append(f"{qid}: supersedes.previous_version 与被替代记录版本不符")

        binding = rec.get("source_binding") or {}
        bound_units = _resolve_repo_path(str(binding.get("units_path") or ""))
        if (
            not binding.get("units_path")
            or bound_units.resolve() != (REPO / EVAL04_UNITS).resolve()
        ):
            problems.append(f"{qid}: units_path 绑定缺失")
        if binding.get("units_sha256") != _sha(REPO / EVAL04_UNITS):
            problems.append(f"{qid}: units_sha256 与当前单元文件不符")
        arm_binding = binding.get("arms") or {}
        if set(arm_binding) != set(ARMS):
            problems.append(f"{qid}: source_binding.arms 不是三臂")
        for arm in ARMS:
            unit = units[(qid, arm)]
            declared = arm_binding.get(arm) or {}
            idx = units_payload["units"].index(unit)
            if declared.get("unit_key") != f"{qid}|{arm}|{unit['repeat']}":
                problems.append(f"{qid}|{arm}: unit_key 不符")
            if declared.get("json_pointer") != f"/units/{idx}":
                problems.append(f"{qid}|{arm}: json_pointer 不符")
            if declared.get("answer_sha256") != unit.get("answer_sha256"):
                problems.append(f"{qid}|{arm}: answer_sha256 与单元不符")
            judge = unit.get("answer_judge") or {}
            if declared.get("judge_scores") != judge.get("scores"):
                problems.append(f"{qid}|{arm}: judge_scores 与单元不符")
            if declared.get("judge_payload_sha256") != judge.get("payload_sha256"):
                problems.append(f"{qid}|{arm}: judge_payload_sha256 与单元不符")
            payload = dict(judge.get("payload") or {})
            recomputed = _sha_text(str(sorted(payload.items(), key=lambda kv: str(kv[0]))))
            if declared.get("judge_payload_sha256_recomputed") != recomputed:
                problems.append(f"{qid}|{arm}: judge payload 哈希复算不符")
            if declared.get("judge_payload_sha256") != recomputed:
                problems.append(f"{qid}|{arm}: 保存的 payload 与哈希不一致")
            if declared.get("judge_rationale_sha256") != _sha_text(str(payload.get("rationale") or "")):
                problems.append(f"{qid}|{arm}: judge_rationale_sha256 与单元不符")

        # 整份答案引用层
        arm_citations = rec.get("answer_citations") or {}
        if set(arm_citations) != set(ARMS):
            problems.append(f"{qid}: answer_citations 不是三臂")
        expected_citations = {}
        for arm in ARMS:
            expected = _answer_citations(units[(qid, arm)])
            expected_citations[arm] = expected
            declared = arm_citations.get(arm) or {}
            if declared.get("cited_indices") != expected["cited_indices"]:
                problems.append(f"{qid}|{arm}: answer_citations.cited_indices 不符")
            if sorted(str(a) for a in (declared.get("anchors") or [])) != expected["anchors"]:
                problems.append(f"{qid}|{arm}: answer_citations.anchors 不符")
            got = [dict(row) for row in (declared.get("labels") or [])]
            want = [dict(row) for row in expected["labels"]]
            if got != want:
                problems.append(f"{qid}|{arm}: answer_citations.labels 与答案实际 [En] 出现不符")

        items = rec.get("items") or []
        if [it.get("item_index") for it in items] != list(range(1, len(items) + 1)):
            problems.append(f"{qid}: must_have 序号缺失/重复")
        if len(items) != len(ds.get("must_have_statements") or []):
            problems.append(f"{qid}: must_have 数量不符")

        selected = {arm: set(entry["arms"][arm]["anchors"]) for arm in ARMS}
        pool_ids = {c.id for c in entry["candidates"]}

        for it in items:
            idx = it["item_index"]
            if it.get("statement") != ds["must_have_statements"][idx - 1]:
                problems.append(f"{qid}#{idx}: 命题文本不符")
            evidence = it.get("evidence") or []
            if not evidence:
                problems.append(f"{qid}#{idx}: evidence 为空")
            evidence_anchors = set()
            for ev in evidence:
                sid = str(ev.get("source_id") or "")
                if sid not in source_texts:
                    problems.append(f"{qid}#{idx}: 未知 source {sid}")
                    continue
                if sid not in texts:
                    texts[sid] = (REPO / EVIDENCE_TEXTS / f"{sid}.txt").read_text(encoding="utf-8")
                text = texts[sid]
                if ev.get("source_text_sha256") != source_texts[sid]:
                    problems.append(f"{qid}#{idx}: source_text_sha256 失配 {sid}")
                quote = ev.get("quote")
                start, end = ev.get("char_start"), ev.get("char_end")
                if not isinstance(quote, str) or not quote:
                    problems.append(f"{qid}#{idx}: quote 为空")
                    continue
                if not _strict_int(start) or not _strict_int(end):
                    problems.append(f"{qid}#{idx}: span 类型非法")
                    continue
                if not (0 <= start < end <= len(text)) or text[start:end] != quote:
                    problems.append(f"{qid}#{idx}: span 与 quote 不一致")
                    continue
                if _sha_text(quote) != ev.get("quote_sha256"):
                    problems.append(f"{qid}#{idx}: quote_sha256 失配")
                anchor = anchors.get((sid, int(ev.get("anchor_id") or -1)))
                if anchor is None:
                    problems.append(f"{qid}#{idx}: anchor 不存在")
                    continue
                if not (anchor["char_start"] <= start and end <= anchor["char_end"]):
                    problems.append(f"{qid}#{idx}: quote 不在所属 anchor 范围内")
                if ev.get("page_start") != anchor["page_start"] or ev.get("page_end") != anchor["page_end"]:
                    problems.append(f"{qid}#{idx}: page 与 anchor 不符")
                if ev.get("support_target") not in ("claim", "answer_paraphrase", "related_context"):
                    problems.append(f"{qid}#{idx}: support_target 非法")
                anchor_id = str(ev.get("anchor_id"))
                evidence_anchors.add(anchor_id)
                expected_pool = anchor_id in pool_ids
                expected_selected = [arm for arm in ARMS if anchor_id in selected[arm]]
                if ev.get("in_candidate_pool") is not expected_pool:
                    problems.append(f"{qid}#{idx}: in_candidate_pool 与重建不符")
                if sorted(ev.get("selected_in") or []) != sorted(expected_selected):
                    problems.append(f"{qid}#{idx}: selected_in 与重建不符")

            for arm in ARMS:
                arm_rec = (it.get("arms") or {}).get(arm)
                if not arm_rec:
                    problems.append(f"{qid}#{idx}: 缺 {arm} 判断")
                    continue
                for legacy in ("used_by_answer", "used_anchors", "citation_labels"):
                    if legacy in arm_rec:
                        problems.append(f"{qid}#{idx}|{arm}: 遗留字段 {legacy} 不得再用于命题级")
                if arm_rec.get("agent_authored") is not True or arm_rec.get("agent_reviewed") is not True:
                    problems.append(f"{qid}#{idx}|{arm}: 未阅读却声称完成")
                if arm_rec.get("expert_reviewed") is not False:
                    problems.append(f"{qid}#{idx}|{arm}: 不得标记专家已审")
                answer = _answer_of(units, qid, arm)
                expression = arm_rec.get("expression")
                claim_range = None
                if expression in ("explicit", "partial"):
                    quote = arm_rec.get("quote") or ""
                    start, end = arm_rec.get("char_start"), arm_rec.get("char_end")
                    if not quote or not isinstance(start, int) or not isinstance(end, int):
                        problems.append(f"{qid}#{idx}|{arm}: 表达缺 quote/span")
                        continue
                    if not (0 <= start < end <= len(answer)) or answer[start:end] != quote:
                        problems.append(f"{qid}#{idx}|{arm}: answer span 失配")
                        continue
                    if _sha_text(quote) != arm_rec.get("quote_sha256"):
                        problems.append(f"{qid}#{idx}|{arm}: answer quote hash 失配")
                    claim_range = [start, end]
                elif expression == "absent":
                    if arm_rec.get("checked_range") != [0, len(answer)]:
                        problems.append(f"{qid}#{idx}|{arm}: absent 未覆盖完整答案范围")
                    if arm_rec.get("checked_range_sha256") != units[(qid, arm)]["answer_sha256"]:
                        problems.append(f"{qid}#{idx}|{arm}: absent 答案哈希失配")
                else:
                    problems.append(f"{qid}#{idx}|{arm}: 非法 expression")
                    continue

                links = arm_rec.get("claim_citation_links") or []
                claim_used = arm_rec.get("claim_used")
                if expression == "absent":
                    if claim_used is not False:
                        problems.append(f"{qid}#{idx}|{arm}: absent 命题不得标为已使用")
                    if links:
                        problems.append(f"{qid}#{idx}|{arm}: absent 命题不得有引用链接")
                    continue
                if claim_used is not bool(links):
                    problems.append(f"{qid}#{idx}|{arm}: claim_used 与链接数量不一致")
                if not links:
                    continue
                if claim_range is None:
                    problems.append(f"{qid}#{idx}|{arm}: 无可核对表达范围")
                    continue
                for link in links:
                    body = None
                    sid = str((link.get("source") or {}).get("source_id") or "")
                    if sid in texts:
                        body = texts[sid]
                    elif sid in source_texts:
                        body = (REPO / EVIDENCE_TEXTS / f"{sid}.txt").read_text(encoding="utf-8")
                        texts[sid] = body
                    src = dict(link.get("source") or {})
                    src["source_text"] = body
                    link = dict(link)
                    link["source"] = src
                    _check_link(
                        f"{qid}#{idx}|{arm}", link,
                        arm_citations=expected_citations[arm],
                        item_evidence_anchors=evidence_anchors,
                        answer=answer, claim_range=claim_range,
                        anchors=anchors, source_texts=source_texts, texts=texts,
                        problems=problems,
                    )
                _check_duplicate_links(f"{qid}#{idx}|{arm}", links, problems)

        for ex in rec.get("extra_claims") or []:
            arm = ex.get("arm")
            if arm not in ARMS:
                problems.append(f"{qid}: extra claim 臂非法 {arm!r}")
                continue
            for legacy in ("used_by_answer", "used_anchors", "citation_labels"):
                if legacy in ex:
                    problems.append(f"{qid}|{arm}: extra claim 遗留字段 {legacy}")
            if ex.get("agent_authored") is not True or ex.get("agent_reviewed") is not True:
                problems.append(f"{qid}|{arm}: extra claim 未阅读却声称完成")
            if ex.get("expert_reviewed") is not False:
                problems.append(f"{qid}|{arm}: extra claim 不得标记专家已审")
            answer = _answer_of(units, qid, arm)
            quote = ex.get("quote") or ""
            start, end = ex.get("char_start"), ex.get("char_end")
            if not quote or not isinstance(start, int) or not isinstance(end, int):
                problems.append(f"{qid}|{arm}: extra claim 缺答案 quote/span")
                continue
            if not (0 <= start < end <= len(answer)) or answer[start:end] != quote:
                problems.append(f"{qid}|{arm}: extra claim span 失配")
                continue
            if _sha_text(quote) != ex.get("quote_sha256"):
                problems.append(f"{qid}|{arm}: extra claim hash 失配")
            ex_evidence = ex.get("evidence") or []
            if not ex_evidence:
                problems.append(f"{qid}|{arm}: extra claim 缺源文证据")
            evidence_anchors = set()
            for ev in ex_evidence:
                sid = str(ev.get("source_id") or "")
                if sid not in source_texts:
                    problems.append(f"{qid}|{arm}: extra claim 未知 source {sid}")
                    continue
                if sid not in texts:
                    texts[sid] = (REPO / EVIDENCE_TEXTS / f"{sid}.txt").read_text(encoding="utf-8")
                text = texts[sid]
                eq = ev.get("quote") or ""
                qs, qe = ev.get("char_start"), ev.get("char_end")
                if not eq or not _strict_int(qs) or not _strict_int(qe):
                    problems.append(f"{qid}|{arm}: extra claim 源文 quote/span 缺失")
                    continue
                if not (0 <= qs < qe <= len(text)) or text[qs:qe] != eq:
                    problems.append(f"{qid}|{arm}: extra claim 源文 span 失配")
                if _sha_text(eq) != ev.get("quote_sha256"):
                    problems.append(f"{qid}|{arm}: extra claim 源文 hash 失配")
                if ev.get("source_text_sha256") != source_texts[sid]:
                    problems.append(f"{qid}|{arm}: extra claim 源文身份失配")
                anchor = anchors.get((sid, int(ev.get("anchor_id") or -1)))
                if anchor is None:
                    problems.append(f"{qid}|{arm}: extra claim anchor 不存在")
                else:
                    if not (anchor["char_start"] <= qs and qe <= anchor["char_end"]):
                        problems.append(f"{qid}|{arm}: extra claim quote 不在 anchor 范围")
                    if ev.get("page_start") != anchor["page_start"]:
                        problems.append(f"{qid}|{arm}: extra claim page 不符")
                    evidence_anchors.add(str(ev.get("anchor_id")))
            links = ex.get("claim_citation_links") or []
            if ex.get("claim_used") is not bool(links):
                problems.append(f"{qid}|{arm}: extra claim claim_used 与链接不一致")
            if links:
                if not ex_evidence:
                    problems.append(f"{qid}|{arm}: extra claim 有链接但无证据")
                for link in links:
                    src = dict(link.get("source") or {})
                    sid = str(src.get("source_id") or "")
                    src["source_text"] = texts.get(sid) or (
                        REPO / EVIDENCE_TEXTS / f"{sid}.txt"
                    ).read_text(encoding="utf-8")
                    link = dict(link)
                    link["source"] = src
                    _check_link(
                        f"{qid}|{arm} extra", link,
                        arm_citations=expected_citations[arm],
                        item_evidence_anchors=evidence_anchors,
                        answer=answer, claim_range=[start, end],
                        anchors=anchors, source_texts=source_texts, texts=texts,
                        problems=problems,
                    )
                _check_duplicate_links(f"{qid}|{arm} extra", links, problems)

    missing_q = [q for q in F4_QUESTIONS if q not in records]
    if missing_q:
        problems.append(f"缺题: {missing_q}")
    n_arm_items = sum(
        len(it.get("arms") or {}) for rec in records.values() for it in (rec.get("items") or [])
    )
    n_items = sum(len(rec.get("items") or []) for rec in records.values())
    n_links = sum(
        len(a.get("claim_citation_links") or [])
        for rec in records.values() for it in (rec.get("items") or [])
        for a in (it.get("arms") or {}).values()
    )
    n_extras = sum(len(rec.get("extra_claims") or []) for rec in records.values())
    if n_items != 40:
        problems.append(f"must_have 命题数 {n_items} != 40")
    if n_arm_items != 120:
        problems.append(f"逐臂判断 {n_arm_items} != 120")
    return {
        "artifact": "pace_diag02b_reading_validation",
        "checked_at": _now(),
        "records_dir": str(records_dir),
        "version": READING_VERSION,
        "n_questions": len(records),
        "n_must_have": n_items,
        "n_arm_judgements": n_arm_items,
        "n_claim_citation_links": n_links,
        "n_extra_claims": n_extras,
        "problems": problems,
        "ok": not problems,
    }


# ── 主流程 ────────────────────────────────────────────────────────────────
def run(*, out: Path, records_dir: Path, check_only: bool = False) -> int:
    if out.exists():
        print(json.dumps({"status": "refused", "reason": f"输出目录已存在: {out}", "writes": 0},
                         ensure_ascii=False))
        return 2
    if not records_dir.is_dir():
        print(json.dumps({"status": "refused", "reason": f"阅读记录目录不存在: {records_dir}"},
                         ensure_ascii=False))
        return 2

    blocked: list[str] = []
    install_network_guard(blocked)

    input_check = check_inputs()
    context = _build_context()
    validation = validate_records(records_dir, context=context)
    timeline = build_timeline()
    protocol = build_protocol()
    protocol_validation = validate_protocol(protocol)
    structure = build_structure(context)
    analyses = rebuild_analyses()

    ok = (input_check["ok"] and validation["ok"] and timeline["ok"]
          and protocol_validation["ok"] and structure["summary"]["ok"])
    if check_only:
        input_problems = [
            *(f"frozen missing: {rel}" for rel in input_check["frozen"].get("missing", [])),
            *(f"frozen hash mismatch: {rel}" for rel in input_check["frozen"].get("mismatched", [])),
            *(f"runtime missing: {rel}" for rel in input_check["runtime"].get("missing", [])),
            *(f"runtime hash mismatch: {rel}" for rel in input_check["runtime"].get("mismatched", [])),
        ]
        print(json.dumps({
            "inputs_ok": input_check["ok"], "records_ok": validation["ok"],
            "timeline_ok": timeline["ok"], "protocol_ok": protocol_validation["ok"],
            "structure_ok": structure["summary"]["ok"],
            "n_records": validation["n_questions"],
            "n_arm_judgements": validation["n_arm_judgements"],
            "n_candidates": structure["summary"]["n_candidates_total"],
            "max_final_residual": structure["summary"]["max_final_residual"],
            "max_diag01_component_residual": structure["summary"]["max_diag01_component_residual"],
            "input_problems": input_problems,
            "problems": input_problems + validation["problems"] + structure["summary"]["problems"]
            + timeline["problems"] + protocol_validation["checks"][0]["errors"],
        }, ensure_ascii=False))
        return 0 if ok else 1
    if not ok:
        input_problems = [
            *(f"frozen missing: {rel}" for rel in input_check["frozen"].get("missing", [])),
            *(f"frozen hash mismatch: {rel}" for rel in input_check["frozen"].get("mismatched", [])),
            *(f"runtime missing: {rel}" for rel in input_check["runtime"].get("missing", [])),
            *(f"runtime hash mismatch: {rel}" for rel in input_check["runtime"].get("mismatched", [])),
        ]
        problems_by_stage = {
            "inputs": input_problems,
            "records": list(validation.get("problems") or []),
            "timeline": list(timeline.get("problems") or []),
            "protocol": list(protocol_validation.get("checks", [{}])[0].get("errors") or []),
            "structure": list(structure["summary"].get("problems") or []),
        }
        all_problems = [
            f"{stage}: {problem}"
            for stage, problems in problems_by_stage.items()
            for problem in problems
        ]
        print(json.dumps({
            "status": "failed", "writes": 0,
            "failure_stage": [stage for stage, problems in problems_by_stage.items() if problems],
            "problems_by_stage": problems_by_stage,
            "problems": all_problems,
        }, ensure_ascii=False))
        return 1

    out.mkdir(parents=True)
    _write_json(out / "inputs-check.json", input_check)
    _write_json(out / "structure-summary.json", structure["summary"])
    _write_json(out / "questions.json", structure["questions"])
    _write_jsonl(out / "candidate-pool.jsonl", structure["pool"])
    _write_jsonl(out / "candidate-texts.jsonl", structure["candidate_texts"])
    _write_json(out / "packages.json", structure["packages"])
    _write_json(out / "answers.json", structure["answers"])
    _write_json(out / "score-decomposition.json", structure["decomposition"])
    _write_json(out / "paired-decomposition.json", [
        {"question_id": q["question_id"], **q["paired_decomposition"]} for q in structure["questions"]
    ])
    _write_json(out / "diag01-comparison.json", structure["diag01_comparison"])
    _write_json(out / "analysis-eval03.json", analyses["eval03"]["payload"])
    _write_json(out / "analysis-eval04.json", analyses["eval04"]["payload"])
    _write_json(out / "analysis-inputs.json", {
        k: {"units": v["units"], "units_sha256": v["units_sha256"],
            "protocol": v["protocol"], "protocol_sha256": v["protocol_sha256"]}
        for k, v in analyses.items()
    })
    _write_json(out / "timeline-64.json", timeline)
    _write_json(out / "history-annotation.json", timeline["annotation"])
    _write_json(out / "candidate-protocol.json", protocol)
    _write_json(out / "protocol-validation.json", protocol_validation)
    _write_json(out / "reading-validation.json", validation)
    records_out = out / "reading-records"
    records_out.mkdir()
    for path in sorted(records_dir.glob("PU-L1-*.json")):
        payload = json.loads(path.read_text(encoding="utf-8"))
        _write_json(records_out / path.name, payload)
    _write_json(out / "reading-records" / "index.json", {
        "artifact": "pace_f4_reading_index",
        "version": READING_VERSION,
        "agent_authored": True,
        "expert_reviewed": False,
        "supersedes_dir": str(V1_RECORDS),
        "n_questions": 10,
        "n_must_have": 40,
        "n_arm_judgements": 120,
        "files": {p.name: _sha(p) for p in sorted(records_out.glob("PU-L1-*.json"))},
        "note": "语义判断为独立 authored 输入；入口只校验结构、身份、引用与哈希，不重算语义。",
    })
    summary = {
        "artifact": "pace_diag02b_run_summary",
        "built_at": _now(),
        "network_blocked_attempts": blocked,
        "sends_anything": False,
        "creates_ledger": False,
        "inputs_ok": input_check["ok"],
        "records_ok": validation["ok"],
        "timeline_ok": timeline["ok"],
        "structure_ok": structure["summary"]["ok"],
        "protocol_ok": protocol_validation["ok"],
        "n_questions": structure["summary"]["n_questions"],
        "n_units": structure["summary"]["n_units"],
        "n_candidates": structure["summary"]["n_candidates_total"],
        "max_final_residual": structure["summary"]["max_final_residual"],
        "max_diag01_component_residual": structure["summary"]["max_diag01_component_residual"],
        "n_arm_judgements": validation["n_arm_judgements"],
    }
    _write_json(out / "run-summary.json", summary)
    print(json.dumps(summary, ensure_ascii=False))
    return 0


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="PACE-DIAG-02B 离线诊断（零网络）")
    parser.add_argument("--out", type=Path, required=True)
    parser.add_argument("--records", type=Path, required=True)
    parser.add_argument("--check-inputs", action="store_true",
                        help="只做输入/记录/时间线/协议/结构校验，不写任何文件")
    args = parser.parse_args(argv)
    return run(out=args.out, records_dir=args.records, check_only=args.check_inputs)


if __name__ == "__main__":
    raise SystemExit(main())

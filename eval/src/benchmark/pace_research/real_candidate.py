"""50 题真实候选构造与只读 preview；不创建 ledger/claim/执行目录。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping

from benchmark.pace_research.coord01_local import (
    REPO, POOL_CACHE, current_code, load_protocol, make_manifest, spec_for, prereq, acceptance,
)

PROTOCOL = REPO / "eval/src/benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1/candidate-protocol.json"
PROTOCOL_SHA256 = "4f54c76a5d917d44c3f4559715b45fd58724c4176427dc984d877dc995e05921"
ROUTE = "https://linxi.chat/v1"


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_candidate(out: Path) -> dict[str, Any]:
    p = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    assert _sha(PROTOCOL) == PROTOCOL_SHA256
    blocks = [{"block_id": b["block_id"], "question_ids": list(b["question_ids"])}
              for b in p["blocking"]["blocks"]]
    tag = "PROPOSED-pace-real50-20261103-v1"
    specs = [spec_for(ROUTE, b, f"{tag}-{b['block_id']}", str(p["blocking"]["blocks"][i]["budget_candidate_usd"]))
             for i, b in enumerate(blocks)]
    for s, b in zip(specs, p["blocking"]["blocks"]):
        s.update({"local_fixture": False, "production_authorized": False, "executed": False,
                  "api_base": ROUTE, "credential_env": {"generate": "PACE_REAL_GENERATE_KEY", "judge": "PACE_REAL_JUDGE_KEY"}})
        s["batch_id"] = f"{tag}-{b['block_id']}"
    manifest = make_manifest(tag, blocks, specs, "20.000000", current_code())
    manifest.update({"local_fixture": False, "production_authorized": False, "executed": False,
                     "protocol_sha256": PROTOCOL_SHA256, "protocol_path": str(PROTOCOL.relative_to(REPO)),
                     "route": ROUTE, "total_planned_requests": sum(b["planned_requests"] for b in p["blocking"]["blocks"])})
    out.mkdir(parents=True, exist_ok=True)
    pre = prereq(out)
    manifest.update({"local_report_path": str(out / "prerequisite-report.json"),
                     "local_report_sha256": _sha(out / "prerequisite-report.json")})
    (out / "manifest.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2) + "\n")
    for b, s in zip(blocks, specs):
        d = out / "specs"; d.mkdir(exist_ok=True)
        (d / f"{b['block_id']}.json").write_text(json.dumps(s, ensure_ascii=False, indent=2) + "\n")
        ad = out / "acceptances"; ad.mkdir(exist_ok=True)
        acceptance(s, out / "prerequisite-report.json", ad / f"{b['block_id']}.json")
    summary = {"run_id": tag, "route": ROUTE, "blocks": blocks, "total_requests": manifest["global_max_requests"],
               "global_cost_cap_usd": "20.000000", "production_authorized": False, "executed": False,
               "status": "proposed_not_authorized", "no_ledger_no_claim": True,
               "protocol_path": str(PROTOCOL.relative_to(REPO)), "protocol_sha256": PROTOCOL_SHA256}
    (out / "candidate.json").write_text(json.dumps(summary, ensure_ascii=False, indent=2) + "\n")
    return summary


def preview(candidate_dir: Path) -> dict[str, Any]:
    """纯只读完整校验；不创建/修改文件，不返回 context/凭据。"""
    d = Path(candidate_dir)
    m = json.loads((d / "manifest.json").read_text(encoding="utf-8"))
    p = json.loads(PROTOCOL.read_text(encoding="utf-8"))
    specs = [json.loads((d / "specs" / f"{b}.json").read_text(encoding="utf-8")) for b in m["blocks"]]
    checks: dict[str, bool] = {}
    bundle_error = None
    try:
        from benchmark.pace_research.bundle_validate import validate_bundle
        m, specs = validate_bundle(manifest=m, specs=specs, acceptances=[d / "acceptances" / f"{b}.json" for b in m["blocks"]],
                                   pool_cache=POOL_CACHE, real=True, fixed_protocol=p)
        checks["bundle"] = True
    except Exception as exc:
        checks["bundle"] = False; bundle_error = f"{type(exc).__name__}: {exc}"
    checks["protocol_hash"] = _sha(PROTOCOL) == PROTOCOL_SHA256 and m.get("protocol_sha256") == PROTOCOL_SHA256
    checks["run_id"] = m.get("run_id") == "PROPOSED-pace-real50-20261103-v1"
    checks["blocks_5"] = m.get("blocks") == ["B1", "B2", "B3", "B4", "B5"] and len(specs) == 5
    checks["requests_309"] = int(m.get("global_max_requests", 0)) == 309
    checks["budget_20"] = str(m.get("global_cost_cap_usd")) == "20.000000"
    qids = [q for b in p["blocking"]["blocks"] for q in b["question_ids"]]
    checks["questions_50"] = len(qids) == 50 and len(set(qids)) == 50
    checks["block_questions"] = all(list(s.get("question_ids") or []) == list(b["question_ids"]) for s, b in zip(specs, p["blocking"]["blocks"]))
    checks["block_order"] = [s.get("planned_requests") for s in specs] == [60, 60, 60, 60, 69]
    checks["specs_full"] = all(
        int(s.get("k", 0)) == 16 and int(s.get("token_budget", 0)) == 8192
        and int(s.get("max_per_source", 0)) == 2 and float(s.get("mmr_lambda", 0)) == 0.7
        and int(s.get("repeats", 0)) == 1 and list(s.get("arms") or []) == ["P", "A11", "S_mmr"]
        and s.get("gen_model") == "gpt-5" and s.get("judge_model") == "gpt-5"
        and int(s.get("gen_max_output_tokens", 0)) == 4096 and int(s.get("judge_max_output_tokens", 0)) == 4096
        and s.get("endpoints") == {"generate": {"method": "POST", "path": "/v1/responses"}, "judge": {"method": "POST", "path": "/v1/responses"}}
        and s.get("api_base") == ROUTE and s.get("local_fixture") is False
        and s.get("production_authorized") is False and s.get("executed") is False
        for s in specs
    )
    checks["safety"] = [s.get("safety_question_ids") for s in specs] == [[], [], [], [], ["PU-L4-001", "PU-L4-002", "PU-L4-003"]]
    checks["prices"] = all(dict(s.get("prices") or {}) == {"input": 1.25, "cached_input": 0.125, "output": 10.0, "tier": "Standard"} for s in specs)
    md_ok = True
    for s in specs:
        md = REPO / str(s["metadata"]["dir"])
        if not md.is_dir() or any(not (md / n).is_file() or _sha(md / n) != h for n, h in s["metadata"]["files"].items()):
            md_ok = False
    checks["metadata_actual"] = md_ok
    checks["metadata_manifest"] = all(dict(s.get("metadata", {}).get("files") or {}) == dict(m.get("metadata", {}).get("files") or {}) for s in specs)
    checks["cache_actual"] = (REPO / str(m["pool_cache"]["path"])).is_file() and _sha(REPO / str(m["pool_cache"]["path"])) == m["pool_cache"]["sha256"] and _sha(POOL_CACHE) == m["pool_cache"]["sha256"]
    checks["code_current"] = m.get("code_sha256") == current_code()
    from benchmark.pace_research.run_gate import material_fingerprint
    checks["material_current"] = m.get("material_sha256") == material_fingerprint()
    acc_ok = True
    for b, s in zip(m["blocks"], specs):
        ap = d / "acceptances" / f"{b}.json"
        if not ap.is_file():
            acc_ok = False; continue
        rec = json.loads(ap.read_text())
        if rec.get("batch_id") != s.get("batch_id") or rec.get("spec") != s:
            acc_ok = False
    checks["acceptances"] = acc_ok
    rp = Path(m.get("local_report_path", ""))
    checks["report"] = bool(m.get("local_report_path")) and rp.is_file() and _sha(rp) == m.get("local_report_sha256") and json.loads(rp.read_text()).get("exit_code") == 0
    checks["proposed_flags"] = m.get("production_authorized") is False and m.get("executed") is False and all(s.get("production_authorized") is False for s in specs)
    return {"status": "preview_only_not_approved", "ok": all(checks.values()), "checks": checks,
            "bundle_error": bundle_error,
            "authorization": {"production_authorized": False, "release_record": None},
            "note": "preview 不创建执行目录/registry claim/ledger，不解析凭据，不返回 ValidatedContext。"}

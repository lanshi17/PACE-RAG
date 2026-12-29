"""PACE-COORD-INTEGRATION-01-R1：不可伪造的公共协调上下文。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

from benchmark.pace_research.coord_ledger import CoordRun, validate_manifest

_TOKEN = object()


def _sha(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


class ValidatedContext:
    """只有本模块 `validate_and_build` 能构造；run_gated 拒绝手工 bool/裸协调对象。"""

    __slots__ = ("_token", "run", "manifest", "specs", "acceptances", "real",
                 "_identity", "_acceptances", "_failed", "_failure")

    def __init__(self, token: object, run: CoordRun, manifest: Mapping[str, Any],
                 specs: Sequence[Mapping[str, Any]], acceptances: Sequence[Path], real: bool = False,
                 identity: Mapping[str, Any] | None = None) -> None:
        if token is not _TOKEN:
            raise TypeError("ValidatedContext 只能由公共 validate_and_build 构造")
        self._token = token
        self.run = run
        self.manifest = dict(manifest)
        self.specs = [dict(s) for s in specs]
        self.acceptances = [Path(p) for p in acceptances]
        self.real = bool(real)
        self._identity = json.loads(json.dumps(identity, sort_keys=True)) if identity is not None else None
        self._acceptances = [_sha(p) for p in self.acceptances]
        self._failed = False
        self._failure: dict[str, Any] | None = None

    def valid(self) -> bool:
        return self._token is _TOKEN and not self._failed and self.run.snapshot()["status"] == "open"

    def _latch(self, reason: str, cause: BaseException | None = None) -> None:
        self._failed = True
        self._failure = {"reason": reason, "error": repr(cause) if cause else None,
                         "halt_error": None, "acceptance_sha256": list(self._acceptances)}
        try:
            self.run.halt(reason)
        except BaseException as exc:  # 停机失败也必须保持内存闩锁
            self._failure["halt_error"] = f"{type(exc).__name__}: {exc}"
        if cause is not None:
            raise PermissionError(f"context 已永久锁定: {reason}") from cause
        raise PermissionError(f"context 已永久锁定: {reason}")

    def _check_release(self) -> None:
        if not self.real:
            return
        if self._failed:
            raise PermissionError(f"context 已永久锁定: {self._failure.get('reason') if self._failure else 'unknown'}")
        from benchmark.pace_research.production_release import release_identity

        try:
            ident = release_identity(self.manifest, self.specs, self.acceptances)
            actual = [_sha(p) for p in self.acceptances]
            expected = (self._identity or {}).get("acceptance_sha256")
            if self._identity is None or ident != self._identity or actual != expected or actual != self._acceptances:
                self._latch("approval_identity_changed")
        except PermissionError as exc:
            if self._failed:
                raise
            self._latch("approval_invalid_or_unavailable", exc)
        except BaseException as exc:
            self._latch("approval_invalid_or_unavailable", exc)

    def preflight(self, block: str, spec: Mapping[str, Any]) -> None:
        self._check_release()
        self.run.preflight(block, spec)

    def reserve(self, **kwargs: Any) -> str:
        self._check_release()
        return self.run.reserve(**kwargs)

    def bind_local(self, *args: Any, **kwargs: Any) -> None:
        self.run.bind_local(*args, **kwargs)

    def settle(self, *args: Any, **kwargs: Any) -> None:
        self.run.settle(*args, **kwargs)

    def retain_unknown(self, *args: Any, **kwargs: Any) -> None:
        self.run.retain_unknown(*args, **kwargs)

    def halt(self, reason: str) -> None:
        self.run.halt(reason)

    def seal_block(self, block: str) -> None:
        self.run.seal_block(block)

    def seal(self, *args: Any, **kwargs: Any) -> None:
        self.run.seal(*args, **kwargs)

    def snapshot(self) -> dict[str, Any]:
        return self.run.snapshot()


def validate_and_build(*, run_dir: Path, manifest: Mapping[str, Any],
                       specs: Sequence[Mapping[str, Any]], acceptances: Sequence[Path],
                       pool_cache: Path, real: bool = False) -> ValidatedContext:
    """先验证全部块/验收/身份/材料，再创建任何协调目录或账本。"""
    from benchmark.pace_research.run_gate import (
        code_fingerprint, material_fingerprint, verify_run_gate,
    )

    if len(specs) != len(acceptances):
        raise ValueError("spec/acceptance 数量不一致")
    import copy
    from benchmark.pace_research.bundle_validate import validate_bundle

    specs = [copy.deepcopy(dict(x)) for x in specs]
    acceptances = [Path(x) for x in acceptances]
    m, specs = validate_bundle(manifest=manifest, specs=specs, acceptances=acceptances,
                               pool_cache=pool_cache, real=real)
    v = validate_manifest(m)
    blocks = v["blocks"]
    if len(specs) != len(blocks):
        raise ValueError("spec 数量与 manifest 块不一致")
    current_code = code_fingerprint()
    if m.get("code_sha256") != current_code:
        raise ValueError("manifest code 漂移")
    if m.get("material_sha256") != material_fingerprint():
        raise ValueError("manifest 材料漂移")
    if real:
        if m.get("local_fixture") is not False:
            raise ValueError("顶层真实模式 local_fixture 非法")
    elif m.get("local_fixture") is not True or m.get("production_authorized") is not False:
        raise ValueError("顶层本地/生产标志非法")
    from benchmark.pace_research.pace_eval import _validate_run_spec, DEFAULT_SNAPSHOT
    from benchmark.pace_research.coord01_local import request_order, load_protocol, REPO

    protocol = load_protocol()
    safety_ids = set(protocol["fixed_inputs"]["safety_question_ids"])
    from benchmark.pace_research.pace_eval import DEFAULT_DATASET, DEFAULT_SNAPSHOT

    protocol_qids = set(protocol["fixed_inputs"]["question_ids"])
    dataset_qids = {str(q["question_id"]) for q in json.loads(DEFAULT_DATASET.read_text(encoding="utf-8"))}
    snapshot_qids = {
        str(json.loads(line)["question_id"])
        for line in (DEFAULT_SNAPSHOT / "retrieval.jsonl").read_text(encoding="utf-8").splitlines()
        if line.strip()
    }
    seen_qids: set[str] = set()
    pool = m.get("pool_cache") or {}
    pool_path = (REPO / str(pool.get("path", ""))).resolve()
    if not pool_path.is_file() or _sha(pool_path) != pool.get("sha256"):
        raise ValueError("pool_cache 文件/hash 漂移")
    if Path(pool_cache).resolve() != pool_path or _sha(pool_cache) != pool.get("sha256"):
        raise ValueError("pool_cache 参数路径/hash 与 manifest 不一致")
    metadata_root = (REPO / str(m.get("metadata", {}).get("dir", ""))).resolve()
    if not metadata_root.is_dir():
        raise ValueError("metadata.dir 不存在")
    for block, spec in zip(blocks, specs):
        _validate_run_spec(spec, snapshot=DEFAULT_SNAPSHOT, allow_production=real)
        qids = list(spec.get("question_ids") or [])
        if not qids:
            raise ValueError(f"{block} question_ids 为空")
        for qid in qids:
            if qid not in protocol_qids or qid not in dataset_qids or qid not in snapshot_qids:
                raise ValueError(f"{block} 未知题号: {qid}")
            if qid in seen_qids:
                raise ValueError(f"跨块重复题号: {qid}")
            seen_qids.add(qid)
        if qids != list(m["block_questions"][block]):
            raise ValueError(f"{block} 题号与 manifest 不符")
        if str(spec.get("metadata", {}).get("dir")) != str(m.get("metadata", {}).get("dir")):
            raise ValueError(f"{block} metadata.dir 与 manifest 不符")
        if list(spec.get("arms") or []) != list(m["arms"]):
            raise ValueError(f"{block} arms 与 manifest 不符")
        if int(spec.get("repeats", 0)) != int(m["repeats"]):
            raise ValueError(f"{block} repeats 与 manifest 不符")
        if list(m["request_order"][block]) != request_order({"block_id": block, "question_ids": list(spec["question_ids"])}, safety_ids):
            raise ValueError(f"{block} 请求顺序与 manifest 不符")
        if dict(spec.get("prices") or {}) != dict(m.get("prices") or {}):
            raise ValueError(f"{block} 价格与 manifest 不符")
        if spec.get("metadata", {}).get("files") != m.get("metadata", {}).get("files"):
            raise ValueError("metadata 与 manifest 不符")
        md_dir = REPO / str(spec["metadata"]["dir"])
        for name, digest in spec["metadata"]["files"].items():
            path = md_dir / name
            if not path.is_file() or _sha(path) != digest:
                raise ValueError(f"metadata 文件漂移: {name}")
        if spec.get("analysis_protocol", {}).get("sha256") != m.get("protocol_sha256"):
            raise ValueError("protocol 与 manifest 不符")
        ppath = REPO / str(spec["analysis_protocol"]["path"])
        if not ppath.is_file() or _sha(ppath) != m.get("protocol_sha256"):
            raise ValueError("protocol 文件漂移")
        if spec.get("pool_policy") != m.get("pool_cache", {}).get("policy"):
            raise ValueError("pool policy 与 manifest 不符")
    for block, spec, acc in zip(blocks, specs, acceptances):
        if spec.get("batch_id") != m["block_batches"][block]:
            raise ValueError(f"{block} batch 不符")
        if spec.get("planned_requests") != m["block_max_requests"][block]:
            raise ValueError(f"{block} 请求数不符")
        if spec.get("cost_cap_usd") != m["block_caps_usd"][block]:
            raise ValueError(f"{block} cap 不符")
        from benchmark.pace_research.llm_client import is_loopback_url

        if real:
            if spec.get("local_fixture") is not False:
                raise ValueError(f"{block} 真实模式 local_fixture 非法")
        else:
            if spec.get("local_fixture") is not True or spec.get("production_authorized") is not False:
                raise ValueError(f"{block} 生产/本地标志非法")
            if not is_loopback_url(str(spec.get("api_base") or "")):
                raise ValueError(f"{block} 非 loopback 路由")
        record = verify_run_gate(acceptance_path=acc, spec=spec, pool_cache=pool_cache)
        local = record.get("local_acceptance") or {}
        report = Path(local.get("report_path", ""))
        if not report.is_absolute():
            report = Path.cwd() / report
        if not report.is_file() or _sha(report) != local.get("report_sha256"):
            raise ValueError("先决报告 hash 不符")
    identity = None
    if real:
        from benchmark.pace_research.production_release import release_identity

        identity = release_identity(m, specs, acceptances)
    run = CoordRun(run_dir, manifest=m)
    for block, spec in zip(blocks, specs):
        run.register_block(block, spec)
    return ValidatedContext(_TOKEN, run, m, specs, acceptances, real=real, identity=identity)

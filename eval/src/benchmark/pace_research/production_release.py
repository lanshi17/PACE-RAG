"""固定源码登记的 reviewer release 验证；不提供自动批准入口。"""

from __future__ import annotations

import hashlib
import json
from pathlib import Path
from typing import Any, Mapping, Sequence

REPO = Path(__file__).resolve().parents[4]
# 固定登记位置；本轮必须不存在有效文件
RELEASE_ROOT = REPO / "eval/src/benchmark/results/pace_research/runtime/production-releases"
# 固定 registry 摘要（空目录的规范摘要）；评审方登记时同时更新此常量
REGISTRY_DIGEST = "44136fa355b3678a1146ad16f7e8649e94fb4fc21fe77e8310c060f61caaff8a"


def _sha_file(path: Path) -> str:
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def _canon(obj: Any) -> str:
    return json.dumps(obj, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def release_path() -> Path:
    return RELEASE_ROOT / "release.json"


def load_release(manifest: Mapping[str, Any], specs: Sequence[Mapping[str, Any]],
                 acceptances: Sequence[Path] | None = None) -> dict[str, Any]:
    from decimal import Decimal
    index_path = RELEASE_ROOT / "index.json"
    path = release_path()
    if not index_path.is_file() or not path.is_file():
        raise PermissionError("无 reviewer release index/记录，真实模式拒绝")
    index = json.loads(index_path.read_text(encoding="utf-8"))
    expected = index.get(str(manifest.get("run_id")))
    if expected != _sha_file(path):
        raise PermissionError("release 未登记或内容 hash 不符")
    data = json.loads(path.read_text(encoding="utf-8"))
    if data.get("status") != "approved":
        raise PermissionError("release 未批准")
    if data.get("run_id") != manifest.get("run_id"):
        raise PermissionError("release run_id 漂移")
    if data.get("manifest_sha256") != hashlib.sha256(_canon(manifest).encode()).hexdigest():
        raise PermissionError("release manifest 漂移")
    if list(data.get("spec_sha256") or []) != [hashlib.sha256(_canon(s).encode()).hexdigest() for s in specs]:
        raise PermissionError("release spec 漂移")
    actual_acceptance = [ _sha_file(Path(p)) for p in (acceptances or []) ]
    if acceptances is None or len(actual_acceptance) != len(specs):
        raise PermissionError("release 未绑定全部 acceptance")
    if list(data.get("acceptance_sha256") or []) != actual_acceptance:
        raise PermissionError("release acceptance 摘要不符")
    if data.get("route") != manifest.get("route"):
        raise PermissionError("release route 不符")
    if int(data.get("max_requests", -1)) != int(manifest.get("global_max_requests", -2)):
        raise PermissionError("release 请求数不符")
    try:
        budget = Decimal(str(data.get("budget_usd")))
    except Exception:
        raise PermissionError("release 额度非法") from None
    if budget != Decimal(str(manifest.get("global_cost_cap_usd"))):
        raise PermissionError("release 额度不符")
    for key in ("code_sha256", "material_sha256"):
        if data.get(key) != manifest.get(key):
            raise PermissionError(f"release {key} 漂移")
    report = data.get("report_sha256")
    if not report or report != manifest.get("local_report_sha256"):
        raise PermissionError("release 报告漂移")
    rp = Path(manifest.get("local_report_path", ""))
    if not rp.is_file() or _sha_file(rp) != report:
        raise PermissionError("release 报告文件实际 hash 不符")
    return data


def release_identity(manifest: Mapping[str, Any], specs: Sequence[Mapping[str, Any]],
                     acceptances: Sequence[Path]) -> dict[str, Any]:
    """返回批准身份（index/release/acceptance 实际摘要），供 context 初始化时固定。"""
    data = load_release(manifest, specs, acceptances)
    index_path = RELEASE_ROOT / "index.json"
    return {
        "data": data,
        "index_sha256": _sha_file(index_path),
        "release_sha256": _sha_file(release_path()),
        "acceptance_sha256": [_sha_file(Path(p)) for p in acceptances],
    }

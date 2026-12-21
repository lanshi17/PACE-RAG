"""PACE 内部专家审核接受路径：固定内部 reviewer roster 公钥锚。

与 `expert_sidecar` 的区别只在信任根：本模块把 roster 路径与 SHA-256 钉在代码里
（内部信任锚），并允许 R4 包缺失 `created_at` 时跳过“早于包构建时间”的下界检查。
对外/正式路径仍走 `expert_sidecar`，默认无 roster，fail-closed 不变。
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmark.pace_research import expert_sidecar as es

REPO = Path(__file__).resolve().parents[2]
ROSTER_PATH = REPO / "docs/archive/2026-11-13/pace-reviewer-roster-20261113.json"
ROSTER_SHA256 = "99ccd0a860323b8db424dcef34bc9f1c27f05bf3b6a3a98ae33d515c2445004f"


def validate(packet: Path, sidecar: Path) -> dict:
    return es.validate_sidecar(packet, sidecar, roster_path=ROSTER_PATH,
                               roster_sha256=ROSTER_SHA256, require_build_time=False)


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PACE 内部专家审核 sidecar 校验（固定内部 roster）")
    ap.add_argument("--validate", type=Path, required=True)
    ap.add_argument("--sidecar", type=Path, required=True)
    args = ap.parse_args(argv)
    result = validate(args.validate, args.sidecar)
    print(json.dumps(result, ensure_ascii=False, indent=2))
    return 0 if result["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())

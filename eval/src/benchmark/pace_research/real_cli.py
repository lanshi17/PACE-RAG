"""真实候选 preview / 将来获批准后的协调入口；本轮不发送生产请求。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from benchmark.pace_research.real_candidate import build_candidate, preview
from benchmark.pace_research.production_release import load_release


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("command", choices=("build", "preview", "run"))
    ap.add_argument("--candidate", type=Path, required=True)
    ap.add_argument("--acceptance-dir", type=Path)
    args = ap.parse_args(argv)
    if args.command == "build":
        print(json.dumps(build_candidate(args.candidate), ensure_ascii=False, indent=2)); return 0
    if args.command == "preview":
        result = preview(args.candidate)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0 if result["ok"] else 1
    # run: 固定 release 路径，无 --approved/--release 参数
    m = json.loads((args.candidate / "manifest.json").read_text(encoding="utf-8"))
    specs = [json.loads((args.candidate / "specs" / f"{b}.json").read_text(encoding="utf-8")) for b in m["blocks"]]
    if args.acceptance_dir is None:
        raise SystemExit("run 需要 --acceptance-dir")
    accs = [args.acceptance_dir / f"{b}.json" for b in m["blocks"]]
    # 先于执行目录/凭据/HTTP 拒绝：release 必须绑定全部 acceptance 实际 hash
    try:
        load_release(m, specs, accs)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1
    from benchmark.pace_research.coord_coordinator import validate_and_build
    from benchmark.pace_research.coord01_local import POOL_CACHE
    from benchmark.pace_research.pace_eval import run_gated

    ctx = validate_and_build(run_dir=args.candidate / "run", manifest=m, specs=specs,
                             acceptances=accs, pool_cache=POOL_CACHE, real=True)
    total = 0
    for b, s, a in zip(m["blocks"], specs, accs):
        out = ctx.run.run_dir / "blocks" / b
        r = run_gated(spec=s, acceptance_path=a, out_dir=out, coordination=ctx,
                      block_id=b, request_index_base=total)
        total += r["actual_requests"]
        if r["hard_stop"]:
            ctx.seal("halted", abnormal=True); return 2
        ctx.seal_block(b)
    ctx.seal("finished")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

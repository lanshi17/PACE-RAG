"""PACE-MANUAL-BINARY-01：本地人工是/否判断题 CLI。

只读固定 R4 审核包；不生成正式专家 sidecar，不写评分/生产链。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import sys
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Callable, Iterable, Mapping

REPO = Path(__file__).resolve().parents[4]
PACKET = REPO / "eval/src/benchmark/results/pace_research/diagnostics/pace-review-packet01r4-20261104-v1"
MANIFEST_SHA256 = "3a047e886a8ad72e2b61efd9ec780aa2428b862afdadc22676da962187f343d4"
SCHEMA = "pace-manual-binary-1"
KIND = "manual_binary_judgment"
FIELDS = {"schema_version", "kind", "package_manifest_sha256", "slot_id", "question_id",
          "must_have_index", "arm", "answer_sha256", "evidence_digest", "judgment",
          "recorded_at", "expert_signoff"}
TIME_RE = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z$")
PROTECTED = [PACKET, REPO / "eval/src/benchmark/data", REPO / "eval/src/benchmark/qa",
             REPO / "eval/src/benchmark/results", REPO / "docs"]


def _sha_text(s: str) -> str:
    return hashlib.sha256(s.encode()).hexdigest()


def _canon(x: Any) -> str:
    return json.dumps(x, ensure_ascii=False, sort_keys=True, separators=(",", ":"))


def _evidence_digest(evidence: list[Mapping[str, Any]]) -> str:
    return _sha_text(_canon(evidence))


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
        return True
    except (OSError, ValueError):
        return False


def _safe_output(path: Path) -> None:
    p = Path(path)
    if p.exists() and p.is_dir():
        raise ValueError("输出路径不能是目录")
    if ".." in p.parts:
        raise ValueError("输出路径不能包含 ..")
    cur = p
    while True:
        if cur.is_symlink():
            raise ValueError(f"输出路径不能含 symlink: {cur}")
        if cur.parent == cur:
            break
        cur = cur.parent
    for root in PROTECTED:
        if _inside(p, root):
            raise ValueError("输出路径不能位于冻结材料/原包/证据库路径")


def _load_slots(packet: Path = PACKET) -> list[dict[str, Any]]:
    from benchmark.pace_research import review_packet as rp

    check = rp.validate_packet(packet)
    if not check.get("ok"):
        raise ValueError("R4 包校验失败: " + "; ".join(check.get("errors", [])[:5]))
    mp = packet / "manifest.json"
    actual = hashlib.sha256(mp.read_bytes()).hexdigest()
    if actual != MANIFEST_SHA256:
        raise ValueError(f"R4 manifest hash 不符: {actual}")
    rows = [json.loads(x) for x in (packet / "review-items.jsonl").read_text(encoding="utf-8").splitlines() if x.strip()]
    slots = []
    for row in rows:
        for slot in row["review_slots"]:
            arm = row["arms"][slot["arm"]]
            slots.append({
                "slot_id": slot["slot_id"], "question_id": row["question_id"],
                "question_text": row["question_text"], "must_have_text": row["must_have_text"],
                "must_have_index": row["must_have_index"], "arm": slot["arm"],
                "answer": arm["answer"], "answer_sha256": arm["answer_sha256"],
                "evidence": arm["evidence"], "evidence_digest": _evidence_digest(arm["evidence"]),
            })
    if len(slots) != 120 or len({s["slot_id"] for s in slots}) != 120:
        raise ValueError("R4 不是完整120槽")
    return slots


def _parse_existing(path: Path, slots: dict[str, dict[str, Any]]) -> dict[str, dict[str, Any]]:
    if not path.exists():
        return {}
    if path.is_symlink():
        raise ValueError("输出文件不能是 symlink")
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise ValueError(f"读取输出失败: {exc}") from exc
    out: dict[str, dict[str, Any]] = {}
    now = datetime.now(timezone.utc)
    for no, line in enumerate(text.splitlines(), 1):
        if not line.strip():
            raise ValueError(f"第{no}行为空/损坏")
        try:
            rec = json.loads(line, parse_constant=lambda x: (_ for _ in ()).throw(ValueError("NaN")))
        except Exception as exc:
            raise ValueError(f"第{no}行 JSON 损坏: {exc}") from exc
        if not isinstance(rec, dict) or set(rec) != FIELDS:
            raise ValueError(f"第{no}行字段不完整/多余")
        if rec.get("schema_version") != SCHEMA or rec.get("kind") != KIND:
            raise ValueError(f"第{no}行 schema/kind 不支持")
        if rec.get("package_manifest_sha256") != MANIFEST_SHA256:
            raise ValueError(f"第{no}行包 hash 不符")
        sid = rec.get("slot_id")
        if not isinstance(sid, str) or sid not in slots:
            raise ValueError(f"第{no}行 slot 不存在")
        if sid in out:
            raise ValueError(f"第{no}行重复 slot")
        s = slots[sid]
        if type(rec.get("must_have_index")) is not int or rec["must_have_index"] != s["must_have_index"]:
            raise ValueError(f"第{no}行索引不符")
        for key in ("question_id", "arm", "answer_sha256", "evidence_digest"):
            if rec.get(key) != s[key]:
                raise ValueError(f"第{no}行 {key} 不符")
        if type(rec.get("judgment")) is not bool:
            raise ValueError(f"第{no}行 judgment 不是 bool")
        if rec.get("expert_signoff") is not False:
            raise ValueError(f"第{no}行 expert_signoff 必须为 false")
        raw = rec.get("recorded_at")
        if not isinstance(raw, str) or not TIME_RE.fullmatch(raw):
            raise ValueError(f"第{no}行 recorded_at 非规范 UTC")
        try:
            dt = datetime.fromisoformat(raw.replace("Z", "+00:00"))
        except ValueError:
            raise ValueError(f"第{no}行 recorded_at 日历非法")
        if dt > now:
            raise ValueError(f"第{no}行 recorded_at 在未来")
        out[sid] = rec
    return out


def _append(path: Path, rec: Mapping[str, Any]) -> None:
    line = json.dumps(rec, ensure_ascii=False, sort_keys=True) + "\n"
    prefix = ""
    try:
        if path.is_file() and path.stat().st_size:
            with path.open("rb") as fh:
                fh.seek(-1, os.SEEK_END)
                if fh.read(1) != b"\n":
                    prefix = "\n"
        path.parent.mkdir(parents=True, exist_ok=True)
        with path.open("a", encoding="utf-8") as fh:
            fh.write(prefix + line)
            fh.flush()
            os.fsync(fh.fileno())
    except OSError as exc:
        raise RuntimeError(f"保存失败，已硬停: {exc}") from exc


def _show(slot: Mapping[str, Any], index: int, total: int) -> None:
    print(f"\n[{index}/{total}] 题目：{slot['question_text']}")
    print(f"待核对命题：{slot['must_have_text']}")
    print(f"当前答案（{slot['arm']}）：\n{slot['answer']}")
    print("原文证据：")
    for n, ev in enumerate(slot["evidence"], 1):
        print(f"  [{n}] source: {ev.get('source_id')} / anchor: {ev.get('anchor_id')} / 页: {ev.get('page_start')}-{ev.get('page_end')} / 字符: {ev.get('char_start')}-{ev.get('char_end')}")
        print(ev.get("quote") if ev.get("quote") is not None else "(无原文)")
    print("该答案是否表达了这条命题，且得到所列原文支持？ [y=是 / n=否 / s=跳过 / q=保存退出]")


def _parse_input(raw: str) -> str | None:
    v = raw.strip().lower()
    if v in {"y", "是", "1"}:
        return "yes"
    if v in {"n", "否", "0"}:
        return "no"
    if v == "s":
        return "skip"
    if v == "q":
        return "quit"
    return None


def main(argv: list[str] | None = None, *, input_func: Callable[[str], str] | None = None) -> int:
    ap = argparse.ArgumentParser(description="PACE 本地人工是/否判断题（不要求专家身份/签名）")
    ap.add_argument("--output", type=Path, required=True, help="独立 JSONL 输出路径（例如 tmp/my-manual-judgments.jsonl）")
    ap.add_argument("--question-id", help="只做指定题目，例如 PU-L1-001")
    ap.add_argument("--arm", choices=("P", "A11", "S_mmr"), help="只做指定臂")
    try:
        args = ap.parse_args(argv)
        _safe_output(args.output)
        all_slots = _load_slots()
        if args.question_id and args.question_id not in {s["question_id"] for s in all_slots}:
            raise ValueError(f"未知 question-id: {args.question_id}")
        selected = [s for s in all_slots if (not args.question_id or s["question_id"] == args.question_id)
                    and (not args.arm or s["arm"] == args.arm)]
        if not selected:
            raise ValueError("过滤后没有可判断题")
        existing = _parse_existing(args.output, {s["slot_id"]: s for s in all_slots})
    except ValueError as exc:
        print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
        return 2
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 2
    ask = input_func or input
    skipped = 0
    try:
        for n, slot in enumerate(selected, 1):
            sid = slot["slot_id"]
            if sid in existing:
                continue
            _show(slot, n, len(selected))
            while True:
                try:
                    raw = ask("你的判断 > ")
                except EOFError:
                    print("\n已保存，退出。")
                    return _summary(existing, all_slots, skipped)
                except KeyboardInterrupt:
                    print("\n已保存，退出。")
                    return _summary(existing, all_slots, skipped)
                choice = _parse_input(raw)
                if choice is None:
                    print("请输入 y/是/1、n/否/0、s 或 q。")
                    continue
                if choice == "quit":
                    return _summary(existing, all_slots, skipped)
                if choice == "skip":
                    skipped += 1
                    break
                rec = {
                    "schema_version": SCHEMA, "kind": KIND, "package_manifest_sha256": MANIFEST_SHA256,
                    "slot_id": sid, "question_id": slot["question_id"], "must_have_index": slot["must_have_index"],
                    "arm": slot["arm"], "answer_sha256": slot["answer_sha256"], "evidence_digest": slot["evidence_digest"],
                    "judgment": choice == "yes",
                    "recorded_at": datetime.now(timezone.utc).isoformat(timespec="seconds").replace("+00:00", "Z"),
                    "expert_signoff": False,
                }
                try:
                    _append(args.output, rec)
                except RuntimeError as exc:
                    print(json.dumps({"ok": False, "error": str(exc)}, ensure_ascii=False))
                    return 1
                existing[sid] = rec
                break
        return _summary(existing, all_slots, skipped)
    except Exception as exc:
        print(json.dumps({"ok": False, "error": f"{type(exc).__name__}: {exc}"}, ensure_ascii=False))
        return 1


def _summary(existing: Mapping[str, Any], all_slots: list[Mapping[str, Any]], skipped: int) -> int:
    answered = len(existing)
    remaining = max(0, 120 - answered)
    print(f"\n人工判断已回答 {answered}/120；剩余 {remaining}；本次跳过 {skipped}。")
    print("说明：这是本地人工判断结果，不是正式专家签核/accepted sidecar。")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

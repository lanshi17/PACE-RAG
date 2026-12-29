"""Prepare an independent source census. Never show prior metadata, exposure, or system output."""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from random import SystemRandom
import re

from benchmark.pace_research.design_review.audit import R2, REPO, digest, read, require
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_validation import (
    arbitration,
    encode,
    handoff,
    isolation,
)
from benchmark.qa import label_studio_review as ls

TITLE = "PACE 开发资料｜原文版本与逐页角色核对"
GUIDE = """按盲码打开对应 PDF。只使用获准原文和本项目，不参考检索结果、机器赋值、题目答案或他人意见。
请确认未参与这批机器标记的制作，未见上述信息。意外接触即提交停止记录并退出。请勿录入身份信息。
一份文档提交一次。按 PDF 文件实际页序逐页阅读，结合前后文、表头和脚注。不能核定的内容填待核并写明缺什么。"""
ROLES = ("指南", "病例资料", "背景", "混合", "待核")
TEXT = {
    "edition": "文题、机构、版本、标识符和原文位置。无法核定时写出缺项。",
    "dates": "分列正式公开、卷期、当前文件可获取、生效、失效日期及原文依据。年不推定为完整日期。缺项填待核。",
    "pages": "每页一行「物理页码 | 指南、病例资料、背景、混合或待核（选一） | 具体位置、用途及限制」。混合页分项说明，含纯参考文献页。",
    "relations": "核清整文或条款替代。若有疑似冲突，列双方盲码、页和段落，核对象、条件、时间、目标、动作与能否并存。缺少另一侧和未发现均如实记录。",
    "minutes": "核对实际用时（分钟，可含小数），无法核实时填「未知」。",
}
FIELDS = ("independence_confirm", "status", *TEXT)


def config():
    xml = """<View>
  <Header value="原文版本与逐页角色核对"/>
  <Text name="guide" value="$guide"/>
  <Text name="worksheet_code" value="$worksheet_code"/>
  <Choices name="independence_confirm" toName="worksheet_code" choice="single" required="true">
    <Choice value="确认可独立复核" alias="confirmed"/>
    <Choice value="无法确认，停止本批" alias="cannot_confirm_stop"/>
  </Choices>
  <View visibleWhen="choice-selected" whenTagName="independence_confirm" whenChoiceValue="cannot_confirm_stop">
    <Header value="请只提交停止记录，立即退出并联系保管者。"/>
  </View>
  <View visibleWhen="choice-selected" whenTagName="independence_confirm" whenChoiceValue="confirmed">
    <Text name="question" value="$question"/>"""
    for key, label in TEXT.items():
        rows = 12 if key == "pages" else 1 if key == "minutes" else 4
        xml += f'\n    <Header size="5" value="{label}"/>'
        xml += f'\n    <TextArea name="{key}" toName="question" rows="{rows}" editable="true" required="true"/>'
    xml += """
    <Choices name="status" toName="question" choice="single" required="true">
      <Choice value="已逐页核对，提交复核" alias="read"/>
      <Choice value="仍有待核内容" alias="incomplete"/>
    </Choices>
  </View>
</View>"""
    ls._validate_config(xml)
    return xml


def settings():
    return dict(
        isolation.settings(),
        title=TITLE,
        description="仅供指定内部审核人使用。按 PDF 物理页逐页核对。请勿填写身份资料。",
        label_config=config(),
    )


def _manifest():
    evidence = read(R2 / "evidence_candidates.json")
    path = REPO / evidence["manifest_path"]
    require(digest(path) == evidence["manifest_sha256"], "changed source manifest")
    docs = {x["pdf_sha256"]: x for x in read(path)["documents"] if x["status"] == "ok"}
    verified = read(encode.PLAN.parent / "time-audit.json")["inventory"]
    require(
        len(docs) == len(verified["records"]) == 26
        and {h: d["page_count"] for h, d in docs.items()}
        == {d["pdf_sha256"]: d["pages"] for d in verified["records"]},
        "different source inventory",
    )
    return docs


def _render(key, docs):
    require(
        len(key) == len(dict(key)) == len(docs)
        and {h for _, h in key} == docs.keys()
        and all(re.fullmatch(r"D[1-9][0-9]{4}", c) for c, _ in key),
        "source map mismatch",
    )
    return [
        {
            "data": {
                "guide": GUIDE,
                "worksheet_code": code,
                "question": f"请核对 {code}.pdf，共 {docs[h]['page_count']} 页。",
            }
        }
        for code, h in key
    ]


def _seal(root, docs):
    return {
        "scope": "internal_development_source_review_prepared",
        "tasks": len(docs),
        "pages": sum(r["page_count"] for r in docs.values()),
        "files": {
            k: digest(root / k)
            for k in ("tasks.json", "form.xml", "custodian-only.json")
        },
        "clinical_signoff": False,
        "published_by_preparation": False,
    }


def prepare(root):
    docs = _manifest()
    key = isolation._draw(docs, "D", SystemRandom())
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    for code, h in key:
        original = REPO / "eval/src/benchmark/data/raw" / docs[h]["pdf_file"]
        require(digest(original) == h, "PDF original drift")
        ls._private_write(root / "pdf" / (code + ".pdf"), original.read_bytes())
    ls._private_write(root / "tasks.json", ls._pretty_bytes(_render(key, docs)))
    ls._private_write(root / "form.xml", config().encode())
    ls._private_write(root / "custodian-only.json", ls._pretty_bytes(key))
    seal = _seal(root, docs)
    ls._private_write(root / "prepared.json", ls._pretty_bytes(seal))
    return inspect(root, seal)


def inspect(root, seal):
    docs = _manifest()
    key = read(root / "custodian-only.json")
    require(
        seal == read(root / "prepared.json") == _seal(root, docs)
        and read(root / "tasks.json") == _render(key, docs)
        and (root / "form.xml").read_bytes() == config().encode()
        and {p.name: digest(p) for p in (root / "pdf").iterdir()}
        == {c + ".pdf": h for c, h in key},
        "bound source task, configuration, or controlled PDF changed",
    )
    return seal


def parse_pages(value, n):
    result = {}
    for row in ls._split_list_field(value):
        cells = [s.strip() for s in row.split("|", 2)]
        require(
            len(cells) == 3
            and re.fullmatch(r"[1-9][0-9]*", cells[0])
            and int(cells[0]) not in result
            and cells[1] in ROLES
            and cells[2],
            "invalid page role or missing basis",
        )
        result[int(cells[0])] = cells[1]
    require(set(result) == set(range(1, n + 1)), "missing or extra physical pages")
    return result


def collect(root, seal, source, *, receipt_sha256):
    saved, converted = handoff.submissions(
        root,
        seal,
        source,
        receipt_sha256=receipt_sha256,
        inspect=inspect,
        xml=config(),
        fields=FIELDS,
    )
    docs = _manifest()
    counts = Counter()
    pending = 0
    for code, h in read(root / "custodian-only.json"):
        r = saved[code]
        pages = parse_pages(r["pages"], docs[h]["page_count"])
        require(
            r["status"] in ("read", "incomplete")
            and (r["status"] == "incomplete" or "待核" not in pages.values()),
            "missing source status or unresolved page",
        )
        pending += r["status"] == "incomplete"
        counts.update(pages.values())
    record = {
        "original_sha256": digest(source),
        "receipt_sha256": receipt_sha256,
        "rows": saved,
        "conversions": converted,
        "metadata_updated": False,
        "clinical_signoff": False,
    }
    ls._private_write(root / "source-read-lock.json", ls._pretty_bytes(record))
    return {
        "documents": len(saved),
        "pending_documents": pending,
        "declared_page_roles": dict(counts),
        "metadata_updated": False,
        "clinical_signoff": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("command", choices=("prepare", "verify", "publish", "collect"))
    parser.add_argument("--directory", type=Path, required=True)
    parser.add_argument("--seal")
    parser.add_argument("--handover", type=Path)
    parser.add_argument("--receipt-sha256")
    parser.add_argument("--source", type=Path)
    args = parser.parse_args()
    if args.command == "prepare":
        output = prepare(args.directory)
    else:
        snapshot = read(args.directory / "prepared.json")
        require(
            args.seal == fingerprint(snapshot),
            "separate preparation fingerprint required",
        )
        if args.command == "publish":
            token = ls._configured_label_studio_token()
            require(
                token and args.handover,
                "local platform configuration and handover required",
            )
            output = handoff.publish(
                args.directory,
                snapshot,
                arbitration.api_for(token),
                handover=read(args.handover),
                inspect=inspect,
                settings=settings(),
            )
        elif args.command == "collect":
            output = collect(
                args.directory,
                snapshot,
                args.source,
                receipt_sha256=args.receipt_sha256,
            )
        else:
            output = inspect(args.directory, snapshot)
    print(json.dumps(output, ensure_ascii=False, sort_keys=True, indent=2))

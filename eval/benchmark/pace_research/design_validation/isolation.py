"""Prepare and bind a fresh internal comparison of stems without model or reviewer cues.

Only tasks.json and form.xml are reviewer-facing. A separate private key maps
the random worksheet and history codes back to the exposed development set.
"""

from __future__ import annotations

import argparse
from collections import Counter
import json
from pathlib import Path
from random import SystemRandom
import re

from benchmark.pace_research.design_followup import contract
from benchmark.pace_research.design_review.audit import source_path, R2, REPO, digest, read, require
from benchmark.pace_research.design_review.sampling import fingerprint, text_key
from benchmark.pace_research.design_validation import arbitration, handoff
from benchmark.qa import label_studio_review as ls

TITLE = "PACE R2 开发题｜题干关系独立复核"
DESCRIPTION = (
    "仅供本轮指定的内部审核人使用。请只使用本项目题面，提交后退出。请勿录入姓名或账号。"
)
FIELDS = ("independence_confirm", "relation", "links", "basis", "minutes")
GUIDE = """本批有 27 道待核题，每题均附全部 98 道历史题干。只比对题干，不回答医学问题。
请确认未参与本批出题和既往评审，未接触系统结果、题间匹配提示或既往评审意见。只使用本项目。
若曾看到或意外接触上述材料，请立即提交停止记录并退出。请勿填写身份资料，提交后不回改。
题目主题相同不一定复用同一推理。逐题核对对象、条件、目标、所需条款和推理路径，列出所有可能有关的历史盲码。"""


def config():
    xml = """<View>
  <Header value="题干关系独立复核"/>
  <Text name="guide" value="$guide"/>
  <Text name="worksheet_code" value="$worksheet_code"/>
  <Choices name="independence_confirm" toName="worksheet_code" choice="single" required="true">
    <Choice value="确认可独立复核" alias="confirmed"/>
    <Choice value="无法确认，停止本批" alias="cannot_confirm_stop"/>
  </Choices>
  <View visibleWhen="choice-selected" whenTagName="independence_confirm" whenChoiceValue="cannot_confirm_stop">
    <Header value="请只提交停止记录，立即退出并告知保管者。"/>
  </View>
  <View visibleWhen="choice-selected" whenTagName="independence_confirm" whenChoiceValue="confirmed">
    <Header value="本题"/>
    <Text name="question" value="$question"/>
    <Header value="历史题干全集（可滚动查阅）"/>
    <View style="height: 340px; overflow-y: auto; border: 1px solid #aaa; padding: 8px">
      <Text name="history" value="$history"/>
    </View>
    <Header value="查阅全集后请选择"/>
    <Choices name="relation" toName="question" choice="single" required="true">
      <Choice value="未发现同义、衍生或复用" alias="clear"/>
      <Choice value="发现关联" alias="linked"/>
      <Choice value="存在疑点或材料不足" alias="uncertain"/>
    </Choices>
    <Header size="5" value="所有相关或可疑历史盲码，每行一个。没有填「无」。"/>
    <TextArea name="links" toName="question" rows="2" editable="true" required="true"/>
    <Header size="5" value="逐码说明同义、衍生、条款组合、推理模板或疑点。无关联也需写明区分依据和未能判断的范围。"/>
    <TextArea name="basis" toName="question" rows="4" editable="true" required="true"/>
    <Header size="5" value="本题实际核对用时（分钟，可含小数）。集中录入时沿用事前记录，无法核实时填「未知」。"/>
    <TextArea name="minutes" toName="question" rows="1" editable="true" required="true"/>
  </View>
</View>"""
    ls._validate_config(xml)
    return xml


def material():
    history = {}
    paths = set()
    records = (
        read(R2 / "legacy_exposure_inventory.json")["records"]
        + read(R2.parent / "manifest.json")["datasets"]
    )
    for item in records:
        path = source_path(item["path"])
        require(digest(path) == item["sha256"], "history changed")
        paths.add(path)
        for row in read(path):
            require(
                history.setdefault(row["question_id"], row["question"])
                == row["question"],
                "ambiguous ID",
            )
    targets = {v["draft_question_id"]: v["question"] for _, v in contract._variants()}
    require(
        len(paths) == 6
        and len(history) == len({text_key(x) for x in history.values()}) == 98
        and len(targets) == len({text_key(x) for x in targets.values()}) == 27,
        "stem roster changed",
    )
    all_questions = {**targets, **history}
    require(
        len(all_questions) == 125
        and all(
            not re.search(
                r"(?i)answer[:：]|答案|相似度|评审|http|www\.|\b(?:id|qid)[:：]|[<>$\n\r]",
                q,
            )
            and not any(key in q for key in all_questions)
            for q in all_questions.values()
        ),
        "review stem display manually for possible cues",
    )
    return targets, history


def _draw(ids, prefix, rng):
    order = sorted(ids)
    rng.shuffle(order)
    codes = rng.sample(range(10000, 100000), len(order))
    return [[prefix + str(c), q] for q, c in zip(order, codes, strict=True)]


def _render(mapping):
    targets, history = material()
    require(set(mapping) == {"target", "history"}, "unexpected mapping fields")
    for name, roster, prefix in (("target", targets, "Q"), ("history", history, "H")):
        pairs = mapping[name]
        require(
            len(pairs) == len(dict(pairs)) == len(roster)
            and {k for _, k in pairs} == roster.keys()
            and all(re.fullmatch(prefix + r"[1-9][0-9]{4}", c) for c, _ in pairs),
            "changed codes or missing stem",
        )
    catalog = "\n\n".join(c + "　" + history[k] for c, k in mapping["history"])
    return [
        {
            "data": {
                "worksheet_code": c,
                "question": targets[k],
                "history": catalog,
                "guide": GUIDE,
            }
        }
        for c, k in mapping["target"]
    ]


def prepare(root):
    targets, history = material()
    rng = SystemRandom()
    key = {"target": _draw(targets, "Q", rng), "history": _draw(history, "H", rng)}
    tasks = _render(key)
    root.mkdir(mode=0o700, parents=True, exist_ok=False)
    ls._private_write(root / "tasks.json", ls._pretty_bytes(tasks))
    ls._private_write(root / "form.xml", config().encode())
    ls._private_write(root / "custodian-only.json", ls._pretty_bytes(key))
    seal = {
        "scope": "development_only_unhinted_stem_review_prepared",
        "tasks": len(tasks),
        "reference_stems_per_task": len(history),
        "display_fields": sorted(tasks[0]["data"]),
        "files": {
            k: digest(root / k)
            for k in ("form.xml", "tasks.json", "custodian-only.json")
        },
        "publication_inferred": False,
        "isolation_verified": False,
        "clinical_gold": 0,
    }
    ls._private_write(root / "prepared.json", ls._pretty_bytes(seal))
    return inspect(root, seal)


def inspect(root, seal):
    key = read(root / "custodian-only.json")
    tasks = _render(key)
    require(
        seal == read(root / "prepared.json")
        and seal["files"]
        == {
            k: digest(root / k)
            for k in ("form.xml", "tasks.json", "custodian-only.json")
        }
        and (root / "form.xml").read_bytes() == config().encode()
        and read(root / "tasks.json") == tasks
        and seal["tasks"] == 27
        and seal["reference_stems_per_task"] == 98
        and seal["display_fields"] == sorted(tasks[0]["data"])
        and seal["publication_inferred"] is seal["isolation_verified"] is False
        and seal["clinical_gold"] == 0,
        "worksheet, key, task, or seal drift",
    )
    return seal


def settings():
    return {
        "title": TITLE,
        "description": DESCRIPTION,
        "label_config": config(),
        "maximum_annotations": 1,
        "show_skip_button": False,
        "enable_empty_annotation": False,
        "show_collab_predictions": False,
        "show_annotation_history": False,
    }


def publish(root, seal, api, *, handover):
    return handoff.publish(
        root, seal, api, handover=handover, inspect=inspect, settings=settings()
    )


def collect(root, seal, source, *, receipt_sha256):
    """Retain uncertain decisions and every submitted reason, never a derived gold label."""
    saved, converted = handoff.submissions(
        root,
        seal,
        source,
        receipt_sha256=receipt_sha256,
        inspect=inspect,
        xml=config(),
        fields=FIELDS,
    )
    history = dict(read(root / "custodian-only.json")["history"])
    for data in saved.values():
        require(
            data["relation"] in ("clear", "linked", "uncertain"), "invalid relation"
        )
        links = ls._split_list_field(data["links"])
        links = [] if links == ["无"] else links
        require(
            len(set(links)) == len(links)
            and set(links) <= history.keys()
            and (data["relation"] != "clear" or not links)
            and (data["relation"] != "linked" or links),
            "unknown codes or inconsistent decision",
        )
    record = {
        "original_sha256": digest(source),
        "receipt_sha256": receipt_sha256,
        "rows": saved,
        "conversions": converted,
        "isolation_verified": False,
        "gold_created": False,
    }
    ls._private_write(root / "unhinted-lock.json", ls._pretty_bytes(record))
    return {
        "locked": len(saved),
        "decisions": dict(Counter(r["relation"] for r in saved.values())),
        "isolation_verified": False,
        "clinical_gold": 0,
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
            output = publish(
                args.directory,
                snapshot,
                arbitration.api_for(token),
                handover=read(args.handover),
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

"""Private, offline second assignment. Never publish A/B opinions before the whole initial lock."""

from __future__ import annotations

import argparse
import json
from pathlib import Path
from random import SystemRandom
from tempfile import TemporaryDirectory

from benchmark.pace_research.design_review import pilot_materials as pm
from benchmark.pace_research.design_review.analysis import VARIANTS
from benchmark.pace_research.design_review.audit import REPO, digest, read, require
from benchmark.pace_research.design_review.recovery import FIELDS, RECOVERED
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_review.verify_v3 import DRAFT as V3
from benchmark.qa import label_studio_review as ls

RECEIPT = REPO / "docs/2026-12-21/pace-r2-third-reader-upload.json"
RECEIPT_SHA256 = "f6c7b91a69b3aff0bd419951a99f2b54dcd93304e9d4d1e8f841dde30fc75e67"
INTENT = {"answer": "应答", "clarify": "澄清", "reserve": "保留判断"}
FIELDS_TO_REVIEW = {
    "scope": "逐题写明已知、缺失条件，应答、澄清或保留判断。逐来源说明允许用途、版本、页码、位置与限制，回应待补核项。",
    "concepts": "给每个独立陈述编号，写出完整陈述、原文依据及理由。逐题列出必需、禁止、可选概念编号和严重风险。",
    "mapping": "用行号回接每一项旧意见与概念。可合并连续行、拆分一行。未采用、未决和“无”均列行号及理由。",
    "change": "对照锁定初判与两份意见，解释分歧和改判。列出条件改变时保持、替换、新增和失效的概念。核查等义题是否能共用同一量表。",
    "rationale": "说明整组处置和理由，列出仍待补充的材料。未决时保留已判内容，缺项写明原因。",
}


def config():
    blocks = [
        "<View>",
        '  <Header value="PACE R2 开发题 · 初判锁定后的整组仲裁"/>',
        '  <Text name="group" value="$group"/>',
        '  <Text name="guide" value="$guide"/>',
    ]
    for i in (1, 2, 3):
        blocks += [
            f'  <Header value="第 {i} 题"/>',
            f'  <Text name="q{i}" value="$q{i}"/>',
            f'  <Text name="first{i}" value="$first{i}"/>',
            f'  <Text name="opinions{i}" value="$opinions{i}"/>',
        ]
    for key, prompt in FIELDS_TO_REVIEW.items():
        blocks += [
            f'  <Header size="5" value="{prompt}"/>',
            f'  <TextArea name="{key}" toName="group" rows="6" editable="true" required="true"/>',
        ]
    blocks.extend(
        [
            '  <Choices name="disposition" toName="group" choice="single" required="true">',
            '    <Choice value="未决，需补核" alias="pending"/>',
            '    <Choice value="建议排除" alias="excluded"/>',
            '    <Choice value="建议采用，送临床负责人复核" alias="resolved"/>',
            "  </Choices>",
            "</View>",
        ]
    )
    result = "\n".join(blocks)
    ls._validate_config(result)
    return result


def _verify_initial(raw, initial, manifest, receipt):
    """Reproduce all bindings from the original export before opening the clinical opinions."""
    require(
        len({p.resolve() for p in (raw, initial, manifest, receipt)}) == 4,
        "use distinct files",
    )
    with TemporaryDirectory() as tmp:
        reproduced = Path(tmp) / "initial.json"
        summary = Path(tmp) / "summary.json"
        ls.export_r2_third_initial(raw, reproduced, summary, receipt_path=receipt)
        require(
            digest(initial) == digest(reproduced)
            and digest(manifest) == digest(summary),
            "custody copies differ from original export",
        )
        return read(reproduced), read(summary)


def _opinions():
    bindings = read(V3)["diagnostic_snapshot_sha256"]
    packages = {}
    for side in "AB":
        path = RECOVERED / f"review_package_{side}_annotated.json"
        require(
            digest(path) == bindings[str(path.relative_to(REPO))],
            "R2 recovered opinions drift",
        )
        packages[side] = {r["draft_question_id"]: r for r in read(path)["rows"]}
    return packages


def _first_text(row):
    return "\n".join(
        (
            "第三人锁定初判",
            f"条件及缺失　{row['known_missing']}",
            "原文　"
            + {"checked": "已核对", "incomplete": "待补核"}[row["source_check"]],
            f"回应　{INTENT[row['intent']]}",
            f"允许用途　{row['scope_use']}",
            f"义务　{row['obligations']}",
            f"未决　{row['uncertainty_reason']}",
        )
    )


def _render(locked, order, offset):
    """Alternate the first displayed side across families. Preserve it within each family."""
    initial = {r["draft_question_id"]: r for r in locked["rows"]}
    sources, _ = ls._r2_third_initial_items()
    navigation = {r["worksheet_code"]: r["source_locators"] for r in sources}
    ledger = pm.ledger()
    require(
        set(order) == set(ledger["families"]) and len(order) == 9 and offset in (0, 1),
        "unexpected family order",
    )
    opinions = _opinions()
    require(
        initial.keys() == opinions["A"].keys() == opinions["B"].keys(),
        "unpaired reviews",
    )
    tasks, key, positions, empty = [], {}, 0, 0
    for i, fid in enumerate(order):
        group = f"仲裁组 {i + 1:02d}"
        sides = "AB" if (i + offset) % 2 == 0 else "BA"
        data = {
            "group": group,
            "guide": "依次为原题、单一条件改变、等义改写。请使用完整原文。甲乙为组内代号，跨组可能不同。"
            "旧意见按本组行号引用。请核对三题后一次提交，不填写身份，不用重新登录旧项目。"
            "此处只作临床仲裁，题目衍生关系另审。",
        }
        links = {}
        for j, variant in enumerate(VARIANTS, 1):
            case = ledger["families"][fid]["cases"][variant]
            qid = case["question_id"]
            row = initial[qid]
            locators = navigation[case["worksheet"]]
            data[f"q{j}"] = "\n".join(
                [
                    row["question"],
                    *(
                        f"DOI {x['doi']}，PDF 第 {x['pdf_page']} 页，{x['location']}"
                        for x in locators
                    ),
                ]
            )
            data[f"first{j}"] = _first_text(row)
            lines, found = [], set()
            for alias, side in zip("甲乙", sides, strict=True):
                old = opinions[side][qid]
                require(
                    old["family_id"] == fid
                    and old["variant_type"] == variant
                    and old["question"] == row["question"],
                    "clinical opinion assigned to the wrong variant",
                )
                lines.append(
                    f"意见{alias}　原适用性判定　{old['clinical_fields']['适用性判定']}"
                )
                for field, (category, label) in FIELDS.items():
                    for k, text in enumerate(old[category][label], 1):
                        number = str(len(links) + 1)
                        ref = f"{side}/{field}/{k}"
                        links[number] = [variant, ref]
                        found.add(ref)
                        lines.append(f"{number}　{alias}　{label}　{text}")
                        positions += 1
                        empty += text == "无"
            require(found == case["mapping"].keys(), "lost a list position")
            data[f"opinions{j}"] = "\n".join(lines)
        key[group] = {"family": fid, "first_side": sides[0], "positions": links}
        tasks.append({"data": data})
    require(
        (positions, empty) == (449, 54),
        "unexpected opinion count or missing placeholders",
    )
    return tasks, key


def prepare(
    raw: Path, initial: Path, manifest: Path, output: Path, *, handover_reviewed: bool
):
    """No upload. The operator verifies handover, password change, provenance and free text privately."""
    require(
        handover_reviewed is True,
        "review custody and independence before a second assignment",
    )
    require(digest(RECEIPT) == RECEIPT_SHA256, "original upload receipt changed")
    locked, summary = _verify_initial(raw, initial, manifest, RECEIPT)
    require(summary["project_id"] == 59, "expected the original R2 initial assignment")
    rng = SystemRandom()
    order = list(pm.ledger()["families"])
    rng.shuffle(order)
    tasks, key = _render(locked, order, rng.randrange(2))
    xml = config().encode()
    output.mkdir(mode=0o700, exist_ok=False)
    ls._private_write(output / "tasks.json", ls._pretty_bytes(tasks))
    ls._private_write(output / "form.xml", xml)
    ls._private_write(
        output / "custodian-only.json",
        ls._pretty_bytes(
            {
                "scope": "development_only_second_read_not_gold",
                "locked_sha256": summary["locked_sha256"],
                "manifest_sha256": digest(manifest),
                "tasks_sha256": digest(output / "tasks.json"),
                "config_sha256": digest(output / "form.xml"),
                "private_key": key,
                "ledger_template_fingerprint": fingerprint(pm.ledger()),
                "pending_source_checks": summary["pending_source_checks"],
            }
        ),
    )
    return {
        "prepared_locally": len(tasks),
        "positions": 449,
        "pending_source_checks": summary["pending_source_checks"],
        "uploaded": False,
        "gold_created": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("raw", "initial", "manifest", "output"):
        parser.add_argument("--" + name, type=Path, required=True)
    parser.add_argument("--handover-reviewed", action="store_true")
    print(json.dumps(prepare(**vars(parser.parse_args())), indent=2))

"""Locate R2 excerpts on local PDF pages and prepare an unscored third-reader worksheet."""

from __future__ import annotations

import argparse
import hashlib
import json
import subprocess
import unicodedata
from collections import Counter
from pathlib import Path

from benchmark.pace_research.design_review.audit import R2, REPO, digest, load_bundle, read, require
from benchmark.pace_research.design_review.recovery import FIELDS, RECOVERED

# Regions in reading order, measured from the top left in PDF points. The table
# rows must join the row label to the value, not to the next label in column 1.
REGIONS = {
    "E-AMNIO": ("右栏第一节首项", [(300, 292, 559, 332)]),
    "E-MRI17": ("右栏孕周小节首段", [(300, 630, 559, 698)]),
    "E-MRI23": ("左栏孕周小节首段", [(40, 165, 297, 232)]),
    "E-NIPT": ("右栏第二节，连读范围与后续限定", [(300, 291, 559, 360)]),
    "E-NEURO": ("右栏总则首项", [(300, 552, 559, 627)]),
    "E-TWIN": ("左栏末两项续右栏首段", [(40, 666, 295, 769), (300, 55, 559, 108)]),
    "E-CALIPER": ("右栏测量方法段中部", [(300, 164, 559, 207)]),
    "E-CERVIX-PREP": ("表 1 的 Pre-exam 行", [(40, 96, 135, 107), (135, 96, 559, 107)]),
    "E-CERVIX-LANDMARK": ("表 1 的 Required structures 行", [(40, 158, 135, 169), (135, 158, 559, 169)]),
    "E-CERVIX-REPEAT": ("表 1 的 Repetition 行", [(40, 200, 135, 211), (135, 200, 559, 211)]),
    "E-GROWTH": ("右栏首段中部", [(300, 235, 559, 300)]),
    "E-REPORT": ("右栏报告清单内 EFW 项", [(300, 169, 559, 199)]),
}


def _key(text: str) -> str:
    """Match layout only. Discard line breaks, punctuation and discretionary hyphenation."""
    return "".join(
        ch for ch in unicodedata.normalize("NFKC", text).casefold() if ch.isalnum() or ch in "+<>="
    )


def _region_text(tsv: str, page: int, regions: list[tuple]) -> str:
    words = []
    for line in tsv.splitlines():
        fields = line.split("\t", 11)
        if fields[0] != "5":
            continue
        require(int(fields[1]) == page and len(fields) == 12, "unexpected PDF word record")
        x, y, w, h = map(float, fields[6:10])
        words.append((x + w / 2, y + h / 2, fields[11]))
    selected = []
    for left, top, right, bottom in regions:
        region = [t for x, y, t in words if left <= x <= right and top <= y <= bottom]
        require(bool(region), "empty PDF region")
        selected.extend(region)
    return " ".join(selected)


def locate() -> dict:
    """Bind the original PDF, the raw Unicode slice and the normalized PDF word locations."""
    bundle = load_bundle(R2)
    doc = bundle["evidence"]
    manifest = REPO / doc["manifest_path"]
    require(digest(manifest) == doc["manifest_sha256"], "corpus manifest changed")
    sources = {r["source_id"]: r for r in read(manifest)["documents"] if r["status"] == "ok"}
    require(Counter(r["evidence_id"] for r in doc["records"]) == Counter(REGIONS.keys()), "R2 span drift")
    pages, matched = {}, []
    for row in doc["records"]:
        eid = row["evidence_id"]
        source = sources[row["source_id"]]
        pdf = REPO / "eval/src/benchmark/data/raw" / source["pdf_file"]
        text = REPO / row["input_file"]
        page = row["page_start"]
        require(
            page == row["page_end"]
            and source["pdf_sha256"] == row["pdf_sha256"] == digest(pdf)
            and source["page1_doi"] == row["doi"]
            and digest(text) == row["input_text_sha256"]
            and text.read_text(encoding="utf-8")[row["char_start"] : row["char_end"]] == row["excerpt"]
            and hashlib.sha256(row["excerpt"].encode()).hexdigest() == row["excerpt_sha256"],
            f"PDF identity or raw span changed for {eid}",
        )
        if (pdf, page) not in pages:
            pages[pdf, page] = subprocess.check_output(
                ["pdftotext", "-f", str(page), "-l", str(page), "-tsv", str(pdf), "-"], text=True
            )
        label, boxes = REGIONS[eid]
        located = _key(_region_text(pages[pdf, page], page, boxes))
        reference = _key(row["excerpt"])
        require(bool(reference) and located.count(reference) == 1, f"check layout manually for {eid}")
        matched.append(
            {
                "evidence_id": eid,
                "anchor": row["evidence_store_anchor_id"],
                "source": row["source_id"],
                "pdf_sha256": row["pdf_sha256"],
                "doi": row["doi"],
                "pdf_page": page,
                "location": label,
                "regions_pt_left_top_right_bottom": [list(box) for box in boxes],
                "raw_span": [row["char_start"], row["char_end"]],
                "raw_excerpt_sha256": row["excerpt_sha256"],
                "normalized_characters_matched": len(reference),
            }
        )
    return {
        "scope": "R2_development_layout_only",
        "matching": "raw_exact_then_NFKC_casefold_letters_digits_and_+<>=_in_PDF_regions",
        "clinical_signoff": False,
        "gold_created": False,
        "manifest_sha256": digest(manifest),
        "pdfs": len({pdf for pdf, _ in pages}),
        "pdf_pages": len(pages),
        "unique_anchors": len({r["anchor"] for r in matched}),
        "matched_spans": len(matched),
        "locations": matched,
    }


def worksheet_code(qid):
    return hashlib.sha256(qid.encode()).hexdigest()[:10]


def first_read() -> str:
    """No A/B judgments, family/variant labels, suggested roles, historical hints or model output."""
    bundle = load_bundle(R2)
    evidence = {r["evidence_id"]: r for r in bundle["evidence"]["records"]}
    questions = []
    for family in bundle["dev"]["records"]:
        for v in family["variants"]:
            locators = []
            cutoff = v["known_conditions"].get("knowledge_cutoff_year")
            for eid in family["candidate_evidence_ids"]:
                row = evidence[eid]
                # Avoid suggesting future materials in the document-year development pair.
                if cutoff is not None and int(row["document_version"]) > cutoff:
                    continue
                locators.append(f"DOI {row['doi']}，PDF 第 {row['page_start']} 页，{REGIONS[eid][0]}")
            code = worksheet_code(v["draft_question_id"])
            questions.append((code, v["question"], locators))
    require(len({q[0] for q in questions}) == len(questions) == 27, "unexpected pilot sheet roster")
    lines = [
        "# R2 开发题第三人独立初判单",
        "",
        "仅供开发复核。保管者只提供本表和相应原始文件。请在受控副本填写，切勿回传身份信息。",
        "按题面提取已知事实和缺失条件，再读完整原页、上下文、表头和脚注。以下位置只供导航，"
        "不保证足以回答。文档年份仅用于遮蔽明显晚于题面截止年的材料，实际公开日和效力需另核。",
        "先区分当前直接依据、范围说明、历史比较和证据不足。每条义务独占一行，可自行增行。"
        "无法确定时记录缺少的材料。独立锁定整批初判后再接触他人意见和家族关系。",
        "",
        "记录本批代号、表单版本、开始与结束时间、锁定指纹。下方编号只用于回接开发题，不能用于隐藏集。",
        "",
    ]
    for code, question, locators in sorted(questions):
        lines.extend(
            [
                f"## {code}",
                "",
                question,
                "",
                *(f"- {item}" for item in locators),
                "",
                "| 已知与缺失条件 | 应答、澄清或保留判断 | 适用范围与允许用途 | 未决及理由 |",
                "| --- | --- | --- | --- |",
                "| | | | |",
                "",
                "| 概念代号 | 必需、禁止或可选 | 独立陈述及限定 | 来源版本、页和位置 |",
                "| --- | --- | --- | --- |",
                "| | | | |",
                "",
            ]
        )
    return "\n".join(lines)


def ledger():
    """Private reconciliation template. Display only after the first reader's lock."""
    paths = {s: RECOVERED / f"review_package_{s}_annotated.json" for s in "AB"}
    inputs = {s: {v["draft_question_id"]: v for v in read(p)["rows"]} for s, p in paths.items()}
    families = {}
    for family in read(R2 / "dev_families.json")["records"]:
        if not family["variants"]:
            continue
        cases = {}
        for variant in family["variants"]:
            qid = variant["draft_question_id"]
            links = {
                f"{s}/{field}/{number}": {"concepts": [], "reason": None}
                for s in "AB"
                for field, (category, label) in FIELDS.items()
                for number in range(1, len(inputs[s][qid][category][label]) + 1)
            }
            cases[variant["variant_type"]] = {
                "worksheet": worksheet_code(qid),
                "question_id": qid,
                "mapping": links,
                "required": [],
                "forbidden": [],
                "intent": None,
                "scope_and_use": None,
            }
        families[family["scenario_family_id"]] = {
            "disposition": "pending",
            "rationale": None,
            "concepts": {},
            "cases": cases,
        }
    return {
        "scope": "private_development_reconciliation_only",
        "bound_files": {
            path.name: digest(path)
            for path in [*paths.values(), R2 / "dev_families.json", R2 / "evidence_candidates.json"]
        },
        "worksheet_sha256": hashlib.sha256(first_read().encode()).hexdigest(),
        "families": families,
    }


def _filled(value):
    return isinstance(value, str) and bool(value.strip())


def _concept_set(values, known):
    require(
        isinstance(values, list)
        and all(_filled(v) for v in values)
        and len(set(values)) == len(values)
        and set(values) <= known,
        "unknown or repeated concept",
    )
    return set(values)


def check_ledger(data):
    """Account for every recovered list element including explicit 'none' placeholders."""
    blank = ledger()
    require(
        set(data) == set(blank)
        and all(data[k] == blank[k] for k in blank if k != "families")
        and data["families"].keys() == blank["families"].keys(),
        "ledger inputs changed",
    )
    states = Counter()
    lines = 0
    for fid, template in blank["families"].items():
        f = data["families"][fid]
        state = f["disposition"]
        require(
            state in {"pending", "resolved", "excluded"} and f["cases"].keys() == template["cases"].keys(),
            "unknown disposition or variant",
        )
        states[state] += 1
        if state != "pending":
            require(_filled(f["rationale"]), "missing disposition rationale")
        known = f["concepts"]
        require(isinstance(known, dict), "expected a family concept dictionary")
        if state == "resolved":
            require(
                known
                and all(
                    _filled(k) and _filled(v.get("statement")) and _filled(v.get("basis"))
                    for k, v in known.items()
                ),
                "missing concept definition or basis",
            )
        obligations = {}
        for variant, ref in template["cases"].items():
            v = f["cases"][variant]
            require(
                all(v[k] == ref[k] for k in ("worksheet", "question_id"))
                and v["mapping"].keys() == ref["mapping"].keys(),
                "item lost or misassigned",
            )
            lines += len(ref["mapping"])
            if state != "resolved":
                continue
            required = _concept_set(v["required"], known.keys())
            forbidden = _concept_set(v["forbidden"], known.keys())
            require(
                required
                and not required & forbidden
                and _filled(v["scope_and_use"])
                and v["intent"] in {"answer", "clarify", "withhold_judgment"},
                "incomplete rubric or unclear intended action",
            )
            obligations[variant] = required, forbidden
            for item in v["mapping"].values():
                require(
                    _concept_set(item["concepts"], known.keys()) or _filled(item["reason"]),
                    "unaccounted original opinion",
                )
        if state == "resolved":
            require(
                obligations["base"] == obligations["invariant_control"], "different concepts for paraphrase"
            )
    return {
        "family_status": dict(states),
        "original_list_positions": lines,
        "scope": "structural_check_only",
        "clinical_signoff": False,
        "gold_created": False,
    }


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--first-read", action="store_true")
    mode.add_argument("--ledger", action="store_true")
    mode.add_argument("--check-ledger", type=Path)
    args = parser.parse_args()
    if args.first_read:
        print(first_read(), end="")
    else:
        result = (
            ledger()
            if args.ledger
            else check_ledger(read(args.check_ledger))
            if args.check_ledger
            else locate()
        )
        print(json.dumps(result, ensure_ascii=False, indent=2))

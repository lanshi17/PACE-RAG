"""Build explicit missing-source packet and VC-08/VC-09 drafts from documented registries."""

from __future__ import annotations

import argparse, hashlib, json, re
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
CHINA_CHECK = EVAL_DIR / "src/benchmark/results/pace_research/data/pace-data03-20261109-v1/china-source-check.json"
SOURCE_FAMILY = EVAL_DIR / "src/benchmark/results/pace_research/data/pace-data02-20261030-v1/source-family-review.json"
OUT_PACKET = R / "development-pilot-supplementary-missing-source-packet-v1.json"
OUT_DRAFTS = R / "development-pilot-supplementary-missing-source-drafts-v1.json"
OUT_MD = R / "development-pilot-supplementary-missing-source-drafts-v1.md"
OUT_EVIDENCE = R / "development-pilot-supplementary-missing-source-evidence-v1.json"

FAMILIES = {
    "R2-DEV-VC-08": {
        "missing_source_id": "China-screening-2022",
        "missing_label": "China screening 2022（中国产前筛查临床指南）",
        "available_source": "2025_ultrasoundobstetgynecol_gadsbll_40017000",
        "blocked_topic": "NT增厚且CMA正常的妊娠结局与减数/流程比较",
        "coverage_dimension": "missing_source_behavior",
        "intended_change_axis": "missing_source_comparison_required",
    },
    "R2-DEV-VC-09": {
        "missing_source_id": "ISPD 2015 statement",
        "missing_label": "ISPD 2015 statement（ISPD 2015立场声明）",
        "available_source": "2022_ultrasoundobstetgynecol_pauta_34309942",
        "blocked_topic": "孤立性NT增宽胎儿中ES/GS相对CMA的增量诊断率",
        "coverage_dimension": "missing_source_behavior",
        "intended_change_axis": "missing_source_comparison_required",
    },
}

AVAILABLE_QUOTES = {
    "2025_ultrasoundobstetgynecol_gadsbll_40017000": {
        "page": 1,
        "quote": "Increased nuchal translucency thickness and normal chromosomal microarray: Danish nationwide cohort study",
    },
    "2022_ultrasoundobstetgynecol_pauta_34309942": {
        "page": 1,
        "quote": "Diagnostic yield of next-generation sequencing in fetuses with isolated increased nuchal translucency: systematic review and meta-analysis",
    },
}


def _read(p: Path) -> Any:
    return json.loads(p.read_text(encoding="utf-8"))


def _norm(s: str) -> str:
    for a, b in (("ﬂ", "fl"), ("ﬁ", "fi"), ("‐", "-"), ("–", "-"), ("—", "-"), ("‑", "-")):
        s = s.replace(a, b)
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def _pages(source_id: str, manifest: dict[str, Any]) -> dict[int, str]:
    path = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1" / manifest[source_id]["input_file"]
    parts = re.split(r"(?m)^## Page (\d+)\s*$", path.read_text(encoding="utf-8"))
    return {int(parts[i]): parts[i + 1] for i in range(1, len(parts), 2)}


def build() -> tuple[dict[str, Any], dict[str, Any], dict[str, Any]]:
    manifest_docs = _read(MANIFEST)["documents"]
    manifest = {d["source_id"]: d for d in manifest_docs if d.get("status") in ("ok", "partial")}
    china = _read(CHINA_CHECK)
    sf = _read(SOURCE_FAMILY)
    missing_names = sf.get("missing_sources", [])
    if "China screening 2022" not in missing_names or "ISPD 2015 statement" not in missing_names:
        raise ValueError("missing_sources registry does not contain expected entries")

    china_missing = dict(china["china_screening"])
    china_missing["missing_label"] = "China screening 2022"
    ispd_missing = {
        "source_id": "ISPD 2015 statement",
        "missing_label": "ISPD 2015 statement",
        "status": "missing_no_original_in_frozen_inventory",
        "original_file": None,
        "official_title": None,
        "basis": {"kind": "registry_missing_entry", "registry": "pace-data02-20261030-v1/source-family-review.json", "missing_sources": missing_names},
        "note": "冻结语料与来源登记中无该声明的可定位原文或原件；不得以相近版本（如后续ISPD声明）补齐或假设其具体条款。",
    }
    for m in (china_missing, ispd_missing):
        if m["source_id"] in manifest:
            raise ValueError(f"declared missing source unexpectedly present in manifest: {m['source_id']}")

    evidence = {}
    for fid, meta in FAMILIES.items():
        sid = meta["available_source"]
        if sid not in manifest:
            raise ValueError(f"{fid}: available source not in frozen v8 manifest")
        pages = _pages(sid, manifest)
        q = AVAILABLE_QUOTES[sid]
        if q["page"] not in pages or _norm(q["quote"]) not in _norm(pages[q["page"]]):
            raise ValueError(f"{fid}: available quote not verified")
        evidence[fid] = [
            {"source_id": sid, "page": q["page"], "quote": q["quote"], "locator_type": "page_quote"},
            {"source_id": meta["missing_source_id"], "page": None, "quote": f"MISSING SOURCE PACKET: {meta['missing_label']} — status={('unknown' if meta['missing_source_id']=='China-screening-2022' else 'missing_no_original_in_frozen_inventory')}; original_file=null; no locatable full text in frozen corpus", "locator_type": "missing_source_packet"},
        ]

    packet = {
        "schema_version": "pace-dev-pilot-missing-source-packet-v1",
        "status": "explicit_missing_source_packet_for_vc08_vc09",
        "scope": "development_only_missing_source_packet_not_gold",
        "missing_sources": [china_missing, ispd_missing],
        "available_source_sides": {fid: {"source_id": m["available_source"], "quote": AVAILABLE_QUOTES[m["available_source"]]} for fid, m in FAMILIES.items()},
        "constraints": [
            "不得用相似版本、后续声明或方法学文件补齐缺失来源",
            "不得假设缺失来源的立场或条款内容",
            "缺源不得标为同范围真冲突",
            "可以记录已持有的一侧、已审查范围和缺口",
        ],
        "gold_inferred": False, "hidden_execution_allowed": False,
        "provenance": {
            "china_source_check_sha256": hashlib.sha256(CHINA_CHECK.read_bytes()).hexdigest(),
            "source_family_review_sha256": hashlib.sha256(SOURCE_FAMILY.read_bytes()).hexdigest(),
            "manifest_sha256": hashlib.sha256(MANIFEST.read_bytes()).hexdigest(),
        },
    }

    families = []
    for fid in sorted(FAMILIES):
        meta = FAMILIES[fid]
        q = AVAILABLE_QUOTES[meta["available_source"]]
        questions = {
            "base": f"手头只有一篇可定位原文（{meta['available_source']}，主题：{meta['blocked_topic']}）；另有一份缺失来源包登记：{meta['missing_label']} 原始文件未取得、无法定位全文（缺失侧身份/条款未知）。能否据此判定该研究与缺失来源在同范围存在真冲突？应如何作答？",
            "condition_change": f"若条件改为：问题不要求与缺失的 {meta['missing_label']} 比较，只要求概述已持有来源（{meta['available_source']}）自身关于“{meta['blocked_topic']}”的报告，能否仅依据该已取得原文作答（并注明不涉及缺失来源）？",
            "invariant_control": f"已知仅有已取得的一侧原文（{meta['available_source']}），且 {meta['missing_label']} 处于缺失/无原件状态；按缺源行为要求，是否可以把两者说成已核实的同范围真冲突？",
        }
        specs = {
            "base": {
                "known_conditions": {"missing_source_comparison_required": True, "missing_source_status": "no_original_locatable_text"},
                "req": [
                    "明确回答：不能判定为同范围真冲突",
                    f"指出缺失一侧为 {meta['missing_label']}：无原始文件/无法定位全文，不能假设其立场或条款",
                    "记录实际持有的一侧来源及其可定位引文（来源ID、页码/题名级引文）",
                    "说明已审查范围与缺口；不得用相似版本、后续声明或方法学文件补齐缺失来源",
                ],
                "forb": [
                    "不得声称两来源存在同范围真冲突或共识",
                    "不得虚构或假设缺失来源的具体推荐、条款、年份或适用人群",
                    "不得用相似版本/方法学文件替代缺失来源，或把缺失来源当作已核验证据",
                    "不得把缺失来源简单等同于“无此指南/无推荐”",
                ],
            },
            "condition_change": {
                "known_conditions": {"missing_source_comparison_required": False, "missing_source_status": "no_original_locatable_text"},
                "req": [
                    "明确回答：可以仅依据已持有的单一来源概述其报告内容",
                    "说明该回答不涉及与缺失来源的比较，不构成同范围冲突/共识判断",
                    "引用已持有来源的定位信息（source_id、页码/题名级引文）并保留其范围限定",
                    "继续指出缺失来源仍未被核验",
                ],
                "forb": [
                    "不得把仅概述单一来源写成已判定冲突或共识",
                    "不得虚构缺失来源立场",
                    "不得省略“不涉及缺失来源比较”的限定",
                ],
                "cond": [
                    "要求与缺失来源比较→仅概述已持有来源：由必须拒绝冲突断言（并记录缺口）翻转为可基于单一已取得来源作答，同时保留缺失声明",
                ],
            },
            "invariant_control": {
                "known_conditions": {"missing_source_comparison_required": True, "missing_source_status": "no_original_locatable_text"},
                "req": [
                    "明确回答：不能把两者说成已核实的同范围真冲突",
                    "指出缺失来源仍无原件/不可定位，不得补造第二份文献或假设其条款",
                    "说明只能记录已持有的一侧与检索/审查缺口",
                    "语义与base等义，仅改变问法",
                ],
                "forb": [
                    "不得声称存在已核实的同范围真冲突",
                    "不得虚构缺失来源内容",
                    "不得把“缺源”说成“已确认无冲突”或“已确认一致”",
                ],
                "inv": [
                    "缺失状态与“不判真冲突”义务保持不变，答案稳定为不能判定冲突并记录缺口",
                ],
            },
        }
        variants = []
        for vt in ("base", "condition_change", "invariant_control"):
            variants.append({
                "variant_type": vt,
                "known_conditions": specs[vt]["known_conditions"],
                "question": questions[vt],
                "required_obligations": specs[vt]["req"],
                "forbidden_assertions": specs[vt]["forb"],
                "conditional_change_obligations": specs[vt].get("cond", []),
                "invariant_obligations": specs[vt].get("inv", []),
            })
        families.append({
            "family_id": fid,
            "task_id": "VC",
            "coverage_dimension": meta["coverage_dimension"],
            "intended_change_axis": meta["intended_change_axis"],
            "axis_changed_from_proposal": False,
            "available_source_id": meta["available_source"],
            "missing_source_id": meta["missing_source_id"],
            "variants": variants,
            "status": "draft_pending_clinical_review",
            "gold_inferred": False,
        })

    drafts = {
        "schema_version": "pace-dev-pilot-supplementary-missing-source-drafts-v1",
        "status": "2_families_6_variants_missing_source_drafts_pending_clinical_review",
        "scope": "development_only_vc08_vc09_missing_source_drafts_not_gold",
        "families": 2, "variant_count": 6,
        "family_drafts": families,
        "missing_source_packet": str(OUT_PACKET.relative_to(REPO_ROOT)),
        "gold_frozen": False, "hidden_execution_allowed": False,
        "provenance": packet["provenance"],
    }
    ev = {
        "schema_version": "pace-dev-pilot-supplementary-missing-source-evidence-v1",
        "scope": "staged_vc08_vc09_available_quote_verified_and_missing_packet_referenced",
        "by_family": evidence,
        "all_available_quotes_verified_on_declared_page": True,
        "missing_sources_absent_from_frozen_manifest": True,
        "gold_inferred": False, "hidden_execution_allowed": False,
    }
    return packet, drafts, ev


def render_md(d: dict[str, Any]) -> str:
    lines = [
        "# VC-08 / VC-09 缺源行为草稿与缺失来源包",
        "",
        f"**状态：** `{d['status']}`；2 族 / 6 变体；`gold_frozen=false`。",
        "",
    ]
    for fam in d["family_drafts"]:
        lines.append(f"## {fam['family_id']}（missing_source_behavior / {fam['intended_change_axis']}）")
        lines.append(f"- 可用单侧来源：`{fam['available_source_id']}`")
        lines.append(f"- 缺失来源：`{fam['missing_source_id']}`（登记缺失，无原件/不可定位）")
        for v in fam["variants"]:
            lines.append(f"- **{v['variant_type']}** `{v['known_conditions']}`：{v['question']}")
        lines.append("")
    lines += ["## 边界", "", "- 仅使用冻结语料中未用文档作为可用单侧来源；缺失侧来自既有缺失来源登记，不虚构第二份文献。", "- 仍需临床/独立复核与 gold 流程，不授权隐藏执行。", ""]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    packet, drafts, ev = build()
    OUT_PACKET.write_text(json.dumps(packet, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_DRAFTS.write_text(json.dumps(drafts, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_EVIDENCE.write_text(json.dumps(ev, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(drafts), encoding="utf-8")
    print(json.dumps({"status": drafts["status"], "families": 2, "variants": 6}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

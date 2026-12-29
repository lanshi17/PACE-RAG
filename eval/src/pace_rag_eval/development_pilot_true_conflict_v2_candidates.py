"""Prepare 4 new source-exposure-clean true-conflict candidates for independent review.

All 8 source PDFs are locally available open-access documents (6 from
AutomatedPubMed and 2 PMC open-access PDFs) that are not used by any frozen
development/supplementary family and are not in the frozen v8 corpus.  The
candidate artifact records page-level locators and highlights the opposing
recommendations; it does not by itself confirm clinical adjudication.
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import re
from pathlib import Path
from typing import Any

from pace_rag_eval.development_pilot_true_conflict_v2_screening import exposure_sources

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_DIR = REPO_ROOT / "eval"
R = EVAL_DIR / "reports"
AUTO_DIR = Path("/data/yangzs/Projects/05_Tools/04_AutomatedPubMed/downloads")
INDEX_CSV = AUTO_DIR / "index.csv"
DOWNLOAD_PDF_DIR = AUTO_DIR / "pdf"
STAGE_DIR = EVAL_DIR / "src/benchmark/data/conflict_screen_v2"
STAGE_PDF_DIR = STAGE_DIR / "pdf"
STAGE_INPUT_DIR = STAGE_DIR / "input"
EXTERNAL_PMC_DIR = STAGE_DIR / "external_pmc"
V8_MANIFEST = EVAL_DIR / "src/benchmark/data/corpus_expansion_v1/corpus_manifest.json"
OUT_JSON = R / "development-pilot-true-conflict-v2-candidates.json"
OUT_MD = R / "development-pilot-true-conflict-v2-candidates.md"
SCHEMA = "pace-dev-pilot-true-conflict-v2-candidates-v1"

EXTERNAL_SOURCES = {
    "2021_journalofkoreanmedicalscience_lee_33496086": {
        "title": "Clinical Practice Guidelines for Prenatal Aneuploidy Screening and Diagnostic Testing from Korean Society of Maternal-Fetal Medicine: (1) Prenatal Aneuploidy Screening",
        "journal": "Journal of Korean Medical Science",
        "year": "2021",
        "pmid": "33496086",
        "doi": "10.3346/jkms.2021.36.e27",
        "pmc_id": "PMC7834900",
        "pmc_oa_url": "https://pmc-oa-opendata.s3.amazonaws.com/PMC7834900.1/PMC7834900.1.pdf",
        "pdf_file": "2021_journalofkoreanmedicalscience_lee_33496086.pdf",
    },
    "2025_pregnancyhoboken_society_42597105": {
        "title": "Society for Maternal-Fetal Medicine Consult Series #74: Cell-free DNA screening for aneuploidies: Updated guidance",
        "journal": "Pregnancy (Hoboken)",
        "year": "2025",
        "pmid": "42597105",
        "doi": "10.1002/pmf2.70139",
        "pmc_id": "PMC13344640",
        "pmc_oa_url": "https://pmc-oa-opendata.s3.amazonaws.com/PMC13344640.1/PMC13344640.1.pdf",
        "pdf_file": "2025_pregnancyhoboken_society_42597105.pdf",
    },
    "2026_prenatdiagn_eshg_42744616": {
        "title": "Global Recommendations for the Use of Diagnostic Genomic Sequencing in the Prenatal Setting on Behalf of the ESHG and ISPD",
        "journal": "Prenatal Diagnosis",
        "year": "2026",
        "pmid": "42744616",
        "doi": "10.1002/pd.70248",
        "pmc_id": "PMC13659256",
        "pmc_oa_url": "https://pmc-oa-opendata.s3.amazonaws.com/PMC13659256.1/PMC13659256.1.pdf",
        "pdf_file": "2026_prenatdiagn_eshg_42744616.pdf",
    },
}

CANDIDATES = [
    {
        "candidate_group_id": "N1",
        "source_a": "2021_journalofkoreanmedicalscience_lee_33496086",
        "quote_a": "Cell-free DNA screening is not recommended for women with multiple gestations, since the accuracy in multiple pregnancy is not as high as that in singleton pregnancy (Level 1+, Grade B).",
        "source_b": "2025_pregnancyhoboken_society_42597105",
        "quote_b": "a first-line screening option for trisomy 21 detection in twin gestations (GRADE 1B)",
        "shared_scope": "pregnant women with twin/multiple gestations undergoing first-trimester fetal aneuploidy screening; role of cfDNA/NIPT screening",
        "incompatible_recommendations": [
            "KSMFM 2021 Part 1 (KQ6): cell-free DNA screening is not recommended for women with multiple gestations because accuracy in multiple pregnancy is not as high as in singleton pregnancy (Level 2++, Grade B; page 15 recommendation uses Level 1+, Grade B).",
            "SMFM 2025 Consult Series #74: 'We recommend cfDNA as a first-line screening option for trisomy 21 detection in twin gestations (GRADE 1B)' and cfDNA screening for trisomy 18/13 in twins is recommended (GRADE 1B).",
        ],
        "why_true_conflict": "Same population (twin/multiple gestation pregnancies) and same clinical decision (whether cfDNA should be used/offered for first-line aneuploidy screening): one guideline says cfDNA is not recommended in multiple gestations because performance is poorer, while the other recommends it as a first-line option in twins.",
        "possible_counterargument": "The Korean guideline is from 2021 and SMFM is from 2025; the difference could reflect emerging evidence in twins. However, they are independent organizations and neither is a version update of the other, and the recommendations remain directly opposed on the same clinical question.",
    },
    {
        "candidate_group_id": "N2",
        "source_a": "2020_genetmed_monaghan_31911674",
        "quote_a": "Secondary findings should be discussed with the patient as part of the pretest informed consent discussion with the option of opting out of the reporting of these variants.",
        "source_b": "2022_journalofmedicalgenetics_lazier_34544840",
        "quote_b": "Reporting of secondary findings, defined as purposeful analysis of variants in a set of medically actionable genes, should not, by default, be performed in the prenatal context.",
        "shared_scope": "pregnant people undergoing prenatal exome/genome sequencing; policy for reporting secondary findings in genes unrelated to the fetal phenotype",
        "incompatible_recommendations": [
            "ACMG 2020: secondary findings should be discussed in pretest counseling with the option of opting out of reporting (default reporting unless declined); if the patient consents to secondary findings analysis, variants in ACMG secondary-findings genes should be reported.",
            "CCMG 2022: reporting of secondary findings in medically actionable genes should not, by default, be performed in the prenatal context; adult-onset incidental findings require explicit opt-in consent.",
        ],
        "why_true_conflict": "Same prenatal sequencing context and same reporting decision; default reporting with an opt-out option versus no default reporting and explicit opt-in are incompatible consent and reporting defaults.",
        "possible_counterargument": "ACMG also says 'if the patient consents to secondary findings analysis' and both guidelines emphasize pretest discussion. The opposing default posture (opt-out of reporting vs not performed by default) is still directly incompatible.",
    },
    {
        "candidate_group_id": "N3",
        "source_a": "2016_obstetgynecol_committee_27875474",
        "quote_a": "The routine use of whole-genome or whole-exome sequencing for prenatal diagnosis is not recommended outside of the context of clinical trials until sufficient peer-reviewed data and validation studies are published.",
        "source_b": "2026_prenatdiagn_vogel_40122702",
        "quote_b": "Multiple anomalies WGS is recommended.",
        "shared_scope": "fetuses with multiple structural anomalies undergoing prenatal diagnostic evaluation after standard testing; whether prenatal whole-genome/exome sequencing should be recommended or offered outside clinical trials",
        "incompatible_recommendations": [
            "ACOG/SMFM 2016 Committee Opinion 682: routine whole-genome or whole-exome sequencing for prenatal diagnosis is not recommended outside of the context of clinical trials until sufficient peer-reviewed data and validation studies are published; in select recurrent/lethal anomalies it may be considered.",
            "Danish Fetal Medicine Society 2024 guideline (reported in Vogel et al. 2026): for multiple anomalies, WGS is recommended.",
        ],
        "why_true_conflict": "Same population (fetuses with multiple anomalies) and same diagnostic purpose (prenatal genomic testing after standard evaluation): one guideline says routine WGS/WES is not recommended outside trials, the other explicitly recommends WGS for multiple anomalies.",
        "possible_counterargument": "ACOG allows WES in select recurrent or lethal anomalies after other testing is noninformative, while the Danish guideline is a national implementation guideline with broad multiple-anomaly indication. ACOG's 'routine use not recommended' is still opposed by a direct recommendation for multiple anomalies.",
    },
    {
        "candidate_group_id": "N4",
        "source_a": "2024_geburtshilfefrauenheilkd_von_39359543",
        "quote_a": "If the cytogenetic analysis (DP, PCR, FISH) is unsuspicious, molecular genetic testing (e.g., microarray, trio exome sequencing) should be offered.",
        "source_b": "2026_prenatdiagn_eshg_42744616",
        "quote_b": "If there is no major anomaly detected by scanning and only isolated findings, for example, isolated increased nuchal translucency, isolated poly/oligohydramnios, fetal growth restriction etc. then there is not enough evidence to recommend genomic sequencing at present",
        "shared_scope": "fetuses with isolated increased nuchal translucency and no major structural anomaly after normal cytogenetic analysis; role of prenatal exome/genomic sequencing",
        "incompatible_recommendations": [
            "DEGUM/DGGG 2024 first-trimester guideline: in the increased-NT pathway, if cytogenetic analysis (DP, PCR, FISH) is unsuspicious, molecular genetic testing including microarray or trio exome sequencing should be offered (Level B, evidence 2a, strong consensus 11/11).",
            "ESHG/ISPD 2026 global recommendations: if there is no major anomaly and only isolated findings such as isolated increased nuchal translucency, isolated poly/oligohydramnios, or fetal growth restriction, there is not enough evidence to recommend genomic sequencing at present; prenatal genomic sequencing as a screening test in pregnancies with no ultrasound anomalies is not recommended.",
        ],
        "why_true_conflict": "Same population (isolated increased nuchal translucency without major structural anomaly, after normal cytogenetic testing) and same diagnostic decision (whether to offer trio exome/genomic sequencing): one guideline says it should be offered, while the other says there is not enough evidence to recommend it.",
        "possible_counterargument": "DEGUM discusses increased NT generally in the first-trimester pathway while ESHG/ISPD explicitly addresses isolated increased NT; the isolated-NT population is the intersection where the recommendations directly oppose each other. The later ESHG/ISPD publication may reflect updated evidence, but they are independent organizations and neither replaces the other.",
    },
]


def _sha(p: Path) -> str:
    return hashlib.sha256(p.read_bytes()).hexdigest()


def _index_rows() -> dict[str, dict[str, str]]:
    with INDEX_CSV.open(encoding="utf-8-sig") as f:
        return {str(r.get("File") or ""): r for r in csv.DictReader(f)}


def _norm_with_map(text: str) -> tuple[str, list[int]]:
    """Normalize whitespace/ligatures and return normalized char -> raw start index."""
    out: list[str] = []
    starts: list[int] = []
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "ﬁ":
            out.append("fi"); starts.extend([i, i]); i += 1; continue
        if ch == "ﬂ":
            out.append("fl"); starts.extend([i, i]); i += 1; continue
        if ch == "ﬀ":
            out.append("ff"); starts.extend([i, i]); i += 1; continue
        if ch == "-" and i + 1 < len(text) and text[i + 1] in "\r\n":
            if out and out[-1] == " ":
                out.pop()
                starts.pop()
            j = i + 1
            while j < len(text) and text[j].isspace():
                j += 1
            i = j
            continue
        if ch.isspace():
            j = i + 1
            while j < len(text) and text[j].isspace():
                j += 1
            out.append(" "); starts.append(i); i = j; continue
        out.append(ch); starts.append(i); i += 1
    return "".join(out), starts


def _locate(text_path: Path, source_id: str, quote: str) -> dict[str, Any]:
    raw = text_path.read_text(encoding="utf-8", errors="ignore")
    ntext, starts = _norm_with_map(raw)
    nquote = re.sub(r"\s+", " ", quote).strip()
    start = ntext.lower().find(nquote.lower())
    if start < 0:
        raise ValueError(f"quote not found for {source_id}: {quote[:90]}")
    raw_start = starts[start]
    pages = re.findall(r"## Page (\d+)", raw[:raw_start])
    return {
        "source_id": source_id,
        "page": int(pages[-1]) if pages else None,
        "quote": nquote,
        "quote_sha256": hashlib.sha256(nquote.encode()).hexdigest(),
    }


def _source_meta(source_id: str, index: dict[str, dict[str, str]]) -> dict[str, Any]:
    external = EXTERNAL_SOURCES.get(source_id)
    if external is not None:
        pdf = EXTERNAL_PMC_DIR / external["pdf_file"]
        if not pdf.is_file():
            raise ValueError(f"external source PDF missing locally: {pdf}")
        meta_row = {
            "source_origin": "pmc_open_access",
            "title": external["title"],
            "journal": external["journal"],
            "year": external["year"],
            "pmid": external["pmid"],
            "doi": external.get("doi"),
            "pmc_id": external["pmc_id"],
            "pmc_oa_url": external["pmc_oa_url"],
            "pdf_file": external["pdf_file"],
            "pdf_path": str(pdf),
            "pdf_sha256": _sha(pdf),
        }
    else:
        row = index.get(source_id + ".pdf")
        if row is None:
            raise ValueError(f"source not found in AutomatedPubMed index: {source_id}")
        pdf = DOWNLOAD_PDF_DIR / row["File"]
        if not pdf.is_file():
            raise ValueError(f"source PDF missing locally: {pdf}")
        meta_row = {
            "source_origin": "automated_pubmed",
            "title": row.get("Title"),
            "journal": row.get("Journal"),
            "year": row.get("Year"),
            "pmid": row.get("PMID"),
            "doi": row.get("DOI") or None,
            "pdf_file": row["File"],
            "pdf_path": str(pdf),
            "pdf_sha256": _sha(pdf),
        }
    text_matches = list(STAGE_INPUT_DIR.glob(source_id + "--*.txt"))
    if len(text_matches) != 1:
        raise ValueError(f"expected one staged text for {source_id}, got {len(text_matches)}")
    meta_row["source_id"] = source_id
    meta_row["staged_text_path"] = str(text_matches[0].relative_to(REPO_ROOT))
    meta_row["staged_pdf_path"] = str((STAGE_PDF_DIR / meta_row["pdf_file"]).relative_to(REPO_ROOT))
    return meta_row


def build() -> dict[str, Any]:
    index = _index_rows()
    STAGE_PDF_DIR.mkdir(parents=True, exist_ok=True)
    manifest = json.loads(V8_MANIFEST.read_text(encoding="utf-8"))
    v8_sources = {d["source_id"] for d in manifest["documents"] if d.get("status") == "ok"}
    exposed = exposure_sources()
    candidates = []
    all_sources: list[str] = []
    for spec in CANDIDATES:
        a = _source_meta(spec["source_a"], index)
        b = _source_meta(spec["source_b"], index)
        # stage symlink for reproducibility
        for meta in (a, b):
            link = STAGE_PDF_DIR / (meta["source_id"] + ".pdf")
            target = Path(meta["pdf_path"])
            if link.is_symlink() or link.exists():
                if link.is_symlink() and link.resolve() != target.resolve():
                    link.unlink()
            if not link.exists():
                link.symlink_to(target)
            meta["staged_pdf_path"] = str(link.relative_to(REPO_ROOT))
            meta["pdf_sha256"] = _sha(target)
            meta["in_v8_frozen_corpus"] = meta["source_id"] in v8_sources
            meta["source_exposure_clean"] = meta["source_id"] not in exposed
            if not meta["source_exposure_clean"]:
                raise ValueError(f"source is exposed: {meta['source_id']}")
        text_a = REPO_ROOT / a["staged_text_path"]
        text_b = REPO_ROOT / b["staged_text_path"]
        loc_a = _locate(text_a, a["source_id"], spec["quote_a"])
        loc_b = _locate(text_b, b["source_id"], spec["quote_b"])
        all_sources.extend([a["source_id"], b["source_id"]])
        candidates.append({
            "candidate_group_id": spec["candidate_group_id"],
            "status": "prepared_for_independent_clinical_review_not_adjudicated",
            "source_a": a,
            "source_b": b,
            "locator_a": loc_a,
            "locator_b": loc_b,
            "shared_scope": spec["shared_scope"],
            "incompatible_recommendations": spec["incompatible_recommendations"],
            "why_true_conflict": spec["why_true_conflict"],
            "possible_counterargument": spec["possible_counterargument"],
            "source_exposure_clean": True,
            "hidden_conflict_slot_eligible": True,
            "clinical_adjudication_recorded": False,
        })
    if len(all_sources) != 8 or len(set(all_sources)) != 8:
        raise ValueError("four new groups must use 8 distinct sources")
    new_to_v8 = [cid["source_a"]["source_id"] for cid in candidates] + [cid["source_b"]["source_id"] for cid in candidates]
    not_in_v8 = [sid for sid in new_to_v8 if sid not in v8_sources]
    return {
        "schema_version": SCHEMA,
        "scope": "development_only_new_true_conflict_candidate_preparation_no_hidden_execution",
        "status": "4_candidate_groups_prepared_for_independent_clinical_review_pending_adjudication",
        "candidate_count": 4,
        "distinct_source_count": 8,
        "all_sources_exposure_clean": all(s not in exposed for s in all_sources),
        "all_groups_use_distinct_sources": len(set(all_sources)) == 8,
        "sources_outside_frozen_v8_corpus": sorted(not_in_v8),
        "corpus_time_view_expansion_required_before_hidden_use": bool(not_in_v8),
        "candidates": candidates,
        "confirmed_true_conflict_groups": 0,
        "required_groups": 4,
        "hidden_execution_allowed": False,
        "gold_frozen": False,
        "provenance": {
            "index_csv_sha256": _sha(INDEX_CSV),
            "v8_manifest_sha256": _sha(V8_MANIFEST),
        },
    }


def render_md(r: dict[str, Any]) -> str:
    lines = [
        "# 新真冲突候选（4 组，来源暴露洁净）",
        "",
        f"**状态：** `{r['status']}`；候选 {r['candidate_count']} 组；来源 {r['distinct_source_count']} 篇；全部来源暴露洁净=`{r['all_sources_exposure_clean']}`。",
        "",
        f"- 不在冻结 v8 语料中的来源：{len(r['sources_outside_frozen_v8_corpus'])} 篇；用于隐藏槽位前需要新语料/时间视图冻结与独立临床复核。",
        "- 当前 `confirmed_true_conflict_groups=0`、`hidden_execution_allowed=false`。",
        "",
    ]
    for c in r["candidates"]:
        lines += [
            f"## {c['candidate_group_id']}: `{c['source_a']['pdf_file']}` vs `{c['source_b']['pdf_file']}`",
            "",
            f"**共同范围：** {c['shared_scope']}",
            "",
            f"- **A** `{c['source_a']['source_id']}`（{c['source_a']['journal']} {c['source_a']['year']}，PMID {c['source_a']['pmid']}，p.{c['locator_a']['page']}）：{c['locator_a']['quote']}",
            f"  - PDF：`{c['source_a']['staged_pdf_path']}`（sha256 `{c['source_a']['pdf_sha256']}`）",
            f"- **B** `{c['source_b']['source_id']}`（{c['source_b']['journal']} {c['source_b']['year']}，PMID {c['source_b']['pmid']}，p.{c['locator_b']['page']}）：{c['locator_b']['quote']}",
            f"  - PDF：`{c['source_b']['staged_pdf_path']}`（sha256 `{c['source_b']['pdf_sha256']}`）",
            "",
            f"- 冲突理由：{c['why_true_conflict']}",
            f"- 潜在反驳：{c['possible_counterargument']}",
            "",
        ]
    return "\n".join(lines)


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=__doc__).parse_args(argv)
    r = build()
    OUT_JSON.write_text(json.dumps(r, ensure_ascii=False, indent=2, sort_keys=True) + "\n", encoding="utf-8")
    OUT_MD.write_text(render_md(r), encoding="utf-8")
    print(json.dumps({
        "status": r["status"], "candidates": r["candidate_count"],
        "sources": r["distinct_source_count"], "outside_v8": len(r["sources_outside_frozen_v8_corpus"]),
    }, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())

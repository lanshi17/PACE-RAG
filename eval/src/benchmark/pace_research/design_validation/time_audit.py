"""Printed-year sensitivity, using local files only. A journal year does not establish availability."""

from __future__ import annotations

from collections import Counter
from hashlib import sha256
import json
import re
import subprocess

from benchmark.pace_research.design_followup import contract
from benchmark.pace_research.design_review.audit import (
    BASE,
    REPO,
    R2,
    digest,
    read,
    require,
)
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_validation import encode, replay, snapshots
from prenatal_rag.evidence_store import EvidenceStore

# Page-one patterns chosen after inspecting this specific collection, not a general date parser.
MARKER = re.compile(
    r"(?:Ultrasound Obstet Gynecol|Fetal Diagn Ther|Prenatal Diagnosis\.|Prenat Diagn\.|"
    r"Supplement to JANUARY|^\s*B2 (?:MARCH|OCTOBER))\s+((?:19|20)\d{2})\b"
)


def pdf_records(store):
    catalog = snapshots.catalog(store)
    evidence = read(R2 / "evidence_candidates.json")
    path = REPO / evidence["manifest_path"]
    require(digest(path) == evidence["manifest_sha256"], "source manifest drift")
    documents = {
        d["source_id"]: d for d in read(path)["documents"] if d["status"] == "ok"
    }
    require(documents.keys() == catalog.keys(), "missing source")
    anchors = {}
    texts = {s: store.load_text(s) for s in documents}
    for chunk in store.iter_chunks():
        pair = chunk.source_id, chunk.page_start
        require(
            chunk.page_start == chunk.page_end
            and pair not in anchors
            and chunk.text == texts[chunk.source_id][chunk.char_start : chunk.char_end]
            and sha256(chunk.text.encode()).hexdigest() == chunk.text_sha256,
            "page anchor or source offset drift",
        )
        anchors[pair] = chunk.anchor_id
    require(
        len(anchors) == 341 and len(set(anchors.values())) == 341,
        "page anchor count mismatch",
    )
    data = {}
    for sid, doc in documents.items():
        pdf = REPO / "eval/src/benchmark/data/raw" / doc["pdf_file"]
        catalog_row = catalog[sid]
        h = digest(pdf)
        require(
            h == catalog_row["pdf_sha256"] == doc["pdf_sha256"], "PDF version drift"
        )
        info = subprocess.run(
            ["pdfinfo", str(pdf)], check=True, text=True, capture_output=True
        )
        page = subprocess.run(
            ["pdftotext", "-layout", "-f", "1", "-l", "1", str(pdf), "-"],
            check=True,
            text=True,
            capture_output=True,
        )
        count = int(re.search(r"^Pages:\s+(\d+)", info.stdout, re.M)[1])
        require(
            count
            == doc["page_count"]
            == catalog_row["page_count"]
            == catalog_row["n_anchors"]
            and all((sid, p) in anchors for p in range(1, count + 1)),
            "missing or extra PDF page",
        )
        marks = [
            (i, m)
            for i, line in enumerate(page.stdout.splitlines(), 1)
            if (m := MARKER.search(line))
        ]
        require(
            marks and len({m[1] for _, m in marks}) == 1,
            "ambiguous page-one bibliographic marker",
        )
        line, found = marks[0]
        printed = int(found[1])
        original = catalog_row["publication_year"]
        require(
            original in (None, printed),
            "record catalog disagreement before testing new windows",
        )
        other = {}
        if "available in PMC 2024 July 03" in page.stdout:
            other["repository_availability_as_printed"] = "2024-07-03"
        if "Published online: July 25, 2018" in page.stdout:
            other["online_publication_as_printed"] = "2018-07-25"
        data[sid] = {
            "pdf_sha256": h,
            "pages": count,
            "catalog_year": original,
            "first_page_issue_year": printed,
            "layout_line": line,
            "other_date_examples": other,
            "catalog_DOI_present": bool(catalog_row["doi"]),
            "page_anchors_sha256": fingerprint(
                [anchors[sid, p] for p in range(1, count + 1)]
            ),
            "utility_warnings": [
                name
                for name, out in (("pdfinfo", info), ("pdftotext", page))
                if out.stderr.strip()
            ],
        }
    require(len({v["pdf_sha256"] for v in data.values()}) == 26, "PDF duplication")
    return data


def summary(data):
    missing = [r for r in data.values() if r["catalog_year"] is None]
    return {
        "source_files": len(data),
        "matched_pages_and_anchor_slices": sum(r["pages"] for r in data.values()),
        "verified_original_year_agreements": len(data) - len(missing),
        "undated_in_catalog": len(missing),
        "undated_pages": sum(r["pages"] for r in missing),
        "catalog_DOI_absent": sum(not r["catalog_DOI_present"] for r in data.values()),
        "files_with_utility_warnings": sum(
            bool(r["utility_warnings"]) for r in data.values()
        ),
        "undated_issue_years": dict(
            Counter(str(r["first_page_issue_year"]) for r in missing)
        ),
        "effective_dates_verified": False,
        "source_roles_validated": False,
        "records": sorted(data.values(), key=lambda r: r["pdf_sha256"]),
    }


def subsets(data, year):
    additions = {
        s: r["first_page_issue_year"]
        for s, r in data.items()
        if r["catalog_year"] is None and r["first_page_issue_year"] <= year
    }
    cases = {"archive": {}, "issue_years": additions, "all_years": None}
    for key in additions:
        code = data[key]["pdf_sha256"][:12]
        cases["add_" + code] = {key: additions[key]}
        cases["remove_" + code] = {k: v for k, v in additions.items() if k != key}
    require(len(cases) == 3 + 2 * len(additions), "ambiguous ablation")
    return cases


def _diff(row, reference):
    return {
        "pool_set_changed": set(row["pool"]) != set(reference["pool"]),
        "pool_order_or_members_changed": row["pool"] != reference["pool"],
        "available_direct_changed": row["available"] != reference["available"],
        **{
            arm: {
                "gate_changed": bool(row[arm]["prompt"])
                != bool(reference[arm]["prompt"]),
                "direct_set_changed": set(row[arm]["direct"])
                != set(reference[arm]["direct"]),
                "prompt_changed_including_no_call": row[arm]["prompt"]
                != reference[arm]["prompt"],
                "selection_changed": row[arm]["selection"]
                != reference[arm]["selection"],
            }
            for arm in replay.ARMS
        },
    }


def _screen(store, data, year, variants):
    screens = {}
    for name, extra in subsets(data, year).items():
        cutoff = None if name == "all_years" else year
        view, meta, status = snapshots.make(store, cutoff, issue_years=extra)
        allowed = {
            k
            for k, r in data.items()
            if cutoff is None
            or r["catalog_year"] is not None
            and r["catalog_year"] <= year
            or k in extra
        }
        visible = {c.source_id for c in view.chunks}
        require(
            visible == allowed
            and set(meta.source_of_anchor.values()) == visible
            and all(
                r[side]["source_id"] in visible
                for r in meta.relations
                for side in ("old_side", "new_side")
                if r["verified"] and r["status"] == "verified_in_corpus"
            ),
            "unplanned text or version leakage",
        )
        condition = {
            "sources": len(visible),
            "anchors": len(view.chunks),
            "index_sha256": status["snapshot_sha256"],
            "models": {},
        }
        for model, (vectors, queries, expected) in variants.items():
            engine = snapshots.engine(view, meta, vectors)
            outcomes = {}
            for _, v in contract._variants():
                req = replay.inputs_for_case(v)
                if req.as_of_year != year:
                    continue
                key = v["draft_question_id"]
                primary = expected[key]["primary"]
                row = replay._run_condition(engine, queries, req, "primary")
                require(
                    set(row["pool"]) <= view.conditions.keys(),
                    "out-of-screen retrieval",
                )
                if name == "archive":
                    require(primary == row, "time baseline failed to reproduce")
                if name == "all_years":
                    require(expected[key][name] == row, "pollution control drift")
                outcomes[key] = {
                    "gates_PSD": "".join(
                        str(int(bool(row[a]["prompt"]))) for a in replay.ARMS
                    ),
                    "record_sha256": fingerprint(row),
                    "vs_archive": _diff(row, primary),
                    "vs_issue_years": None,
                    "internal": row,
                }
            condition["models"][model] = outcomes
        screens[name] = condition
    for model in variants:
        reference = screens["issue_years"]["models"][model]
        for screen in screens.values():
            for k, v in screen["models"][model].items():
                v["vs_issue_years"] = _diff(v["internal"], reference[k]["internal"])
    for screen in screens.values():
        for outcomes in screen["models"].values():
            for v in outcomes.values():
                del v["internal"]
    return screens


def run(directory=encode.CACHE):
    archive = read(encode.PLAN.parent / "dual-replay.json")
    before = digest(BASE / "evidence.sqlite3")
    variants = {}
    for model in encode.MODELS:
        vectors, queries, manifest = encode.load(model, directory)
        _, _, records = replay.run_model(model, directory)
        require(
            manifest == archive["models"][model]["encoder_manifest"]
            and fingerprint(records) == archive["models"][model]["traces_sha256"],
            "different dual replay",
        )
        variants[model] = (vectors, queries, records)
    with EvidenceStore(BASE, read_only=True) as store:
        data = pdf_records(store)
        screens = {str(y): _screen(store, data, y, variants) for y in (2020, 2024)}
    require(digest(BASE / "evidence.sqlite3") == before, "source changed")
    return {
        "scope": "exposed_year_screen_sensitivity_no_temporal_validity_claim",
        "plan_sha256": digest(encode.PLAN.parent / "time-plan.md"),
        "inventory": summary(data),
        "screens": screens,
        "answers_generated": 0,
        "original_metadata_changed": False,
        "clinical_signoff": False,
        "hidden_execution_allowed": False,
    }


if __name__ == "__main__":
    print(json.dumps(run(), indent=2, sort_keys=True, allow_nan=False))

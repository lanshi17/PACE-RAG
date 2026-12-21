"""Trace the sealed project 60 suggestions. Never infer a clinical label from a number."""

from __future__ import annotations

import json
import re
from collections import Counter, defaultdict
from pathlib import Path
from tempfile import TemporaryDirectory

from benchmark.pace_research.design_followup import reconcile, return_review
from benchmark.pace_research.design_review.analysis import VARIANTS
from benchmark.pace_research.design_review.audit import REPO, digest, read, require
from benchmark.pace_research.design_review.recovery import FIELDS
from benchmark.pace_research.design_review.sampling import fingerprint
from benchmark.pace_research.design_validation import (
    arbitration as upload,
    custody,
    expert_records,
    verify_v5,
)
from benchmark.qa import label_studio_review as ls

SQL_NAME = "project60-sql-20261221T083805Z.json"
LOCK_SHA = "426145460402c98ac3f9409393cbf393a3d48cbc428b2c2819e06dbc23c842eb"
CONCEPT = r"C[1-9][0-9]*"


def verify_return(root: Path) -> tuple[dict, dict]:
    """Verify the whole lineage, replaying normalization and collection in fresh storage."""
    verify_v5.check_private_custody(root)
    snapshot = read(verify_v5.MATERIALS / "arbitration-upload.json")
    require(upload.verify_uploaded(root, snapshot) == 60, "unexpected assignment")
    sql_path = root.parent / "project60-live" / SQL_NAME
    lock_path = root / "second-SQL-lock.json"
    require(digest(lock_path) == LOCK_SHA, "project 60 seal drift")
    lock = read(lock_path)
    trace = read(root / "second-derivation.json")
    stored = root / "second-from-sql.json"
    canonical = root / "second-canonical.json"
    final = root / "second-lock.json"
    require(
        digest(sql_path) == lock["source_SQL_sha256"]
        and digest(stored) == lock["selected_fields_sha256"] == trace["original_export_sha256"]
        and digest(root / "second-derivation.json") == lock["derivation_sha256"]
        and digest(canonical) == trace["canonical_export_sha256"]
        and digest(final) == trace["arbitration_lock_sha256"],
        "original SQL or a derivative differs from the recorded seal",
    )
    sql = read(sql_path)
    tasks = expert_records.sql_export(sql, snapshot)
    require(tasks == read(stored), "SQL fields not reproduced")
    converted, count = custody.normalize(tasks, upload.config())
    require(
        converted == read(canonical) and count == trace["exact_choice_label_conversions"],
        "choice aliases not reproduced",
    )
    with TemporaryDirectory() as tmp:
        replay = Path(tmp) / "return.json"
        return_review.collect(
            root / "second",
            root / "lock/initial.json",
            root / "lock/initial.lock-manifest.json",
            canonical,
            root / "second-receipt.json",
            root / "second-blank.json",
            replay,
        )
        require(digest(replay) == digest(final), "recommendation lock not reproduced")
    records = read(final)["records"]
    counts = Counter(item["disposition"] for item in records.values())
    require(
        counts == lock["disposition_counts"]
        and len(records) == lock["groups"] == 9
        and lock["clinical_signoff"] is False
        and lock["approved_gold"] == 0,
        "form choices or signoff state changed",
    )
    dates = [custody._sql_timestamp(a["created_at"]) for a in sql["annotations"]]
    return records, {
        "project": 60,
        "snapshot_filename_utc": "2026-12-21T08:38:05Z",
        "sql_lock_sha256": LOCK_SHA,
        "raw_sql_sha256": digest(sql_path),
        "completed_export_verified_against_second_channel": False,
        "matched_submissions": len(tasks),
        "drafts": sql["draft_count"],
        "cancelled": sum(t["cancelled_annotations"] for t in tasks),
        "predictions": sum(t["total_predictions"] for t in tasks),
        "recommendation_aliases_only": dict(counts),
        "submissions_without_lead_time": sum(a["lead_time"] is None for a in sql["annotations"]),
        "result_fields_without_origin": sum(
            part.get("origin") is None for a in sql["annotations"] for part in json.loads(a["result"])
        ),
        "insert_span_seconds": (max(dates) - min(dates)).total_seconds(),
        "inferred_review_minutes": None,
    }


def definitions(text: str) -> dict:
    """Only line-leading codes are declaration candidates. Preserve the entire field too."""
    result = {}
    for line in text.splitlines():
        match = re.match(rf"^({CONCEPT})(?!\d)", line.strip())
        if match:
            key = match[1]
            require(key not in result and line.strip()[len(key) :].strip(), "duplicate or empty definition")
            result[key] = line
    require(bool(result), "no numbered concepts")
    return result


def entries(text: str) -> tuple[dict, list]:
    """Parse the observed six list blocks conservatively. Unparsed fragments remain visible."""
    mentions = defaultdict(list)
    unparsed = []
    question = None
    for number, line in enumerate(text.splitlines(), 1):
        label = re.match(r"^第([123])题[^：]*：\s*([甲乙])\s*(.*)$", line.strip())
        continuation = re.match(r"^([甲乙])\s*(\d.*)$", line.strip())
        if label:
            question, alias, body = int(label[1]), label[2], label[3]
        elif continuation and question is not None:
            alias, body = continuation.groups()
        else:
            # Closings such as "unused lines / unresolved lines" belong to the original record.
            if "→" in line or re.search(r"\d", line):
                unparsed.append([number, line])
            question = None
            continue
        for fragment in re.split(r"；\s*(?=[0-9])", body):
            match = re.match(r"^([1-9][0-9]*)(.*)$", fragment.strip())
            if not match or "→" not in fragment:
                unparsed.append([number, fragment])
                continue
            target = fragment.rsplit("→", 1)[1].strip().rstrip("。")
            literal = re.match(rf"^({CONCEPT}(?:\+{CONCEPT})*|无)(?=$|[ （(，。])", target)
            ids = re.findall(CONCEPT, target)
            mentions[match[1]].append(
                {
                    "line": number,
                    "fragment": fragment,
                    "question": question,
                    "alias": alias,
                    "references": ids,
                    "none_target": target == "无",
                    "multiple_arrows": fragment.count("→") != 1,
                    "ambiguous_target": (
                        literal is None
                        or re.findall(CONCEPT, literal[1]) != ids
                        or len(ids) != len(set(ids))
                        or (literal[1] == "无" and target != "无")
                    ),
                }
            )
    return dict(mentions), unparsed


def flags(mentions: list, *, question: int, alias: str, original: str, declared: dict) -> list:
    reasons = set()
    if not mentions:
        reasons.add("missing")
    if len(mentions) > 1:
        reasons.add("repeated_position")
    for item in mentions:
        if item["question"] != question:
            reasons.add("different_question")
        if item["alias"] != alias:
            reasons.add("different_side")
        if (original.strip() == "无") != item["none_target"]:
            reasons.add("placeholder_mismatch")
        if item["multiple_arrows"]:
            reasons.add("multiple_arrows")
        if item["ambiguous_target"]:
            reasons.add("ambiguous_target")
        if set(item["references"]) - declared.keys():
            reasons.add("undeclared_reference")
    return sorted(reasons)


def worksheet(root: Path) -> tuple[dict, dict]:
    """Return public counts and a separate private reconciliation aid, with every decision blank."""
    records, provenance = verify_return(root)
    key = read(root / "second/custodian-only.json")["private_key"]
    initial = read(root / "lock/initial.json")
    original = {r["draft_question_id"]: r for r in initial["rows"]}
    opinions = reconcile._opinions()
    ledger = expert_records.ledger(initial, initial_sha256=digest(root / "lock/initial.json"))
    groups = {}
    counts, reasons = Counter(), Counter()
    headers = Counter()
    calendar = None
    for group, submitted in sorted(records.items()):
        mapping = key[group]
        family = mapping["family"]
        cases = ledger["AB"]["families"][family]["cases"]
        declared = definitions(submitted["concepts"])
        mentions, unparsed = entries(submitted["mapping"])
        positions = mapping["positions"]
        outside = {k: v for k, v in mentions.items() if k not in positions}
        counts.update(
            concept_declarations=len(declared),
            AB_mapping_mentions=sum(map(len, mentions.values())),
            unparsed_fragments=len(unparsed),
            out_of_roster_numbers=len(outside),
        )
        ab, third = {}, {}
        for number, (variant, ref) in positions.items():
            side, field, idx = ref.split("/")
            section, label = FIELDS[field]
            qid = cases[variant]["question_id"]
            value = opinions[side][qid][section][label][int(idx) - 1]
            alias = "甲" if mapping["first_side"] == side else "乙"
            question = VARIANTS.index(variant) + 1
            matching = mentions.get(number, [])
            problems = flags(matching, question=question, alias=alias, original=value, declared=declared)
            counts.update(
                AB_positions=1,
                AB_original_none=int(value == "无"),
                AB_seen=int(bool(matching)),
                AB_unique_mentions=int(len(matching) == 1),
                AB_flagged=int(bool(problems)),
                AB_unique_unflagged=int(not problems),
            )
            reasons.update(problems)
            ab[number] = {
                "question": question,
                "alias": alias,
                "field": label,
                "original": value,
                "ledger_key": [variant, ref],
                "mentions": matching,
                "flags": problems,
            }
        for i, variant in enumerate(VARIANTS, 1):
            case = ledger["C"][family][variant]
            qid = case["question_id"]
            items = ls._split_list_field(original[qid]["obligations"])
            for j, line in enumerate(items, 1):
                slot = f"C/{j}"
                require(case["positions"][slot]["line_sha256"] == fingerprint(line), "third row mismatch")
                third[f"{i}/{j}"] = {
                    "question": i,
                    "original": line,
                    "ledger_key": [variant, slot],
                    "flags": ["review_original_obligation_separately"],
                }
        title_pairs = re.findall(r"第\s*([1-3])\s*题·初判\s*(\d+)", submitted["scope"])
        headers.update(
            scope_question_headers=len(title_pairs),
            groups_with_only_diagonal_headers=int(title_pairs == [("1", "1"), ("2", "2"), ("3", "3")]),
            explicit_initial_position_tokens_in_mapping=len(re.findall(r"初判\s*\d+", submitted["mapping"])),
        )
        counts.update(
            C_positions_for_review=len(third),
            groups_with_AB_flags=int(any(t["flags"] for t in ab.values())),
        )
        groups[family] = {
            "original_recommendation": submitted,
            "declaration_candidates": declared,
            "AB_by_group_number": ab,
            "C_by_question_and_original_number": third,
            "unparsed": unparsed,
            "extra_references": outside,
            "initial_per_question": [original[cases[v]["question_id"]] for v in VARIANTS],
        }
        if family == "R2-DEV-GA-02":
            days = read(verify_v5.MATERIALS / "expert-audit.json")["third_read"]["calendar_control"][0]
            calendar = {
                "scope_contains_all_five_literal_dates": all(
                    d in submitted["scope"] for d in days["inclusive_days"]
                ),
                "concept_field_contains_all_five_literal_dates": all(
                    d in submitted["concepts"] for d in days["inclusive_days"]
                ),
                "intervening_day_in_change_field": "17+6" in submitted["change"],
                "clinical_interpretation_verified": False,
            }
    require(
        len(groups) == 9
        and counts["AB_positions"] == 449
        and counts["C_positions_for_review"] == 110
        and counts["AB_original_none"] == 54
        and calendar is not None,
        "unexpected worksheet inventory",
    )
    private = {
        "scope": "private_reference_only_not_a_clinical_rubric",
        "arbitration_lock_sha256": LOCK_SHA,
        "groups": groups,
    }
    summary = {
        "scope": "development_recommendations_only_no_automatic_adjudication",
        "provenance": provenance,
        "groups": len(groups),
        "questions": len(original),
        "positions": counts["AB_positions"] + counts["C_positions_for_review"],
        "structural_counts": dict(counts),
        "overlapping_AB_flags": dict(reasons),
        "initial_header_patterns": dict(headers),
        "calendar_literal_check": calendar,
        "clinical_signoff": False,
        "approved_gold": 0,
        "software_decisions": 0,
    }
    return summary, private


def prepare(root: Path, output: Path) -> None:
    """Write only outside the checkout into a new custodian-only directory."""
    require(
        output.parent.resolve() == root.parent.resolve()
        and not output.resolve().is_relative_to(REPO.resolve())
        and root.parent.stat().st_mode & 0o077 == 0,
        "use a new sibling of the protected custody directory outside the repository",
    )
    _, reference = worksheet(root)
    initial = root / "lock/initial.json"
    blank = expert_records.ledger(read(initial), initial_sha256=digest(initial))
    require(
        blank == read(root / "empty-ledger-all-three.json"),
        "private pre-arbitration template changed",
    )
    output.mkdir(mode=0o700, exist_ok=False)
    for name, payload in (("reference.json", reference), ("review.json", blank)):
        ls._private_write(output / name, ls._pretty_bytes(payload))
    ls._private_write(
        output / "receipt.json",
        ls._pretty_bytes(
            {
                "project_60_seal": LOCK_SHA,
                "reference_sha256": digest(output / "reference.json"),
                "blank_sha256": digest(output / "review.json"),
                "clinical_signoff": False,
            }
        ),
    )

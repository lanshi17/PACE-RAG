"""PACE-DIAG-02B-R1 独立反例重放（零网络、只读输入、不写交付目录）。

重放评审 `validator-probes.py` 的 12 个损坏输入，并补充有意义的自动反例；
全部调用**当前**验证器（`_protocol_errors` / `validate_records`），输出逐例结果。

用法::

    .venv/bin/python -m benchmark.pace_research.diag02b_r1_probes \
        --records <reading-records-dir> --out <report.json>

退出码：0 全部被拒绝；1 有损坏输入被接受。
"""

from __future__ import annotations

import argparse
import copy
import json
import shutil
import tempfile
from pathlib import Path
from typing import Any, Callable, Mapping, Sequence

from benchmark.pace_research.diag02b_offline import (
    OfflineError,
    _build_context,
    _protocol_errors,
    build_protocol,
    install_network_guard,
    validate_protocol,
    validate_records,
)

__all__ = ["run_probes"]


def _first_item_arm(record: dict, predicate) -> tuple[dict, dict] | None:
    for item in record["items"]:
        for arm, payload in item["arms"].items():
            if predicate(payload):
                return item, payload
    return None


def _first_link(record: dict) -> tuple[dict, dict] | None:
    found = _first_item_arm(record, lambda a: bool(a.get("claim_citation_links")))
    if found is None:
        return None
    item, payload = found
    return item, payload["claim_citation_links"][0]


_QID = "PU-L1-001"


def _forge_foreign_anchor(record: dict) -> None:
    """把某条链接改到另一个命题的证据 anchor 上（挪用别处引用）。"""
    link = _first_link(record)[1]
    own = str(link["anchor_id"])
    for item in record["items"]:
        for ev in item["evidence"]:
            aid = str(ev.get("anchor_id"))
            if aid != own:
                link["anchor_id"] = aid
                link["source"]["anchor_id"] = aid
                return


def _link_source_mutation(record: dict, *, mode: str) -> None:
    """按 R2 评审四例构造链接源文损坏（使用真实源文与真实哈希）。"""
    import hashlib
    from pathlib import Path as _Path

    link = _first_link(record)[1]
    texts = _Path("eval/src/benchmark/data/evidence_store/texts")
    if mode == "wrong_source":
        sid = "ISUOG-midtrimester-2022"
        body = (texts / f"{sid}.txt").read_text(encoding="utf-8")
        quote = body[:20]
        link["source"].update(source_id=sid, char_start=0, char_end=20, quote=quote,
                              quote_sha256=hashlib.sha256(quote.encode()).hexdigest(),
                              source_text_sha256=hashlib.sha256(body.encode()).hexdigest())
    elif mode == "outside_anchor":
        sid = link["source"]["source_id"]
        body = (texts / f"{sid}.txt").read_text(encoding="utf-8")
        quote = body[:20]
        link["source"].update(char_start=0, char_end=20, quote=quote,
                              quote_sha256=hashlib.sha256(quote.encode()).hexdigest())
    elif mode == "negative":
        link["source"]["char_start"] = -1
    elif mode == "fake_hash":
        link["source"]["source_text_sha256"] = "0" * 64
    elif mode == "wrong_page":
        link["source"]["page_start"] = int(link["source"]["page_start"] or 0) + 1
    elif mode == "bool_span":
        link["source"]["char_start"] = True
    else:
        raise ValueError(mode)


def _shift_extra_link(record: dict) -> None:
    for extra in record.get("extra_claims") or []:
        if extra.get("claim_citation_links"):
            link = extra["claim_citation_links"][0]
            link["claim_char_end"] = int(link["claim_char_end"]) + 3
            return
    raise RuntimeError("没有 extra 链接可用于反例")


def _records_cases() -> list[tuple[str, Callable[[dict], None]]]:
    def item0(rec: dict) -> dict:
        return rec["items"][0]

    return [
        ("missing_all_evidence",
         lambda r: [it.__setitem__("evidence", []) for it in r["items"]]),
        ("false_pool_and_selection_membership",
         lambda r: item0(r)["evidence"][0].update(in_candidate_pool=False, selected_in=[])),
        ("unregistered_repeat", lambda r: r.__setitem__("repeat", 999)),
        ("false_answer_identity_hash",
         lambda r: r["source_binding"]["arms"]["P"].__setitem__("answer_sha256", "0" * 64)),
        ("false_judge_score",
         lambda r: r["source_binding"]["arms"]["P"]["judge_scores"].__setitem__("completeness", 0.99)),
        ("extra_claim_not_reviewed",
         lambda r: r["extra_claims"][0].__setitem__("agent_reviewed", False)),
        ("answer_span_tampered",
         lambda r: item0(r)["arms"]["P"].__setitem__(
             "char_end", item0(r)["arms"]["P"]["char_start"] + 1)),
        ("evidence_quote_hash_tampered",
         lambda r: item0(r)["evidence"][0].__setitem__("quote_sha256", "0" * 64)),
        ("evidence_span_out_of_anchor",
         lambda r: item0(r)["evidence"][0].__setitem__("char_start", 0)),
        ("forged_selected_in",
         lambda r: item0(r)["evidence"][0].update(selected_in=["P"])),
        ("expert_reviewed_true", lambda r: r.__setitem__("expert_reviewed", True)),
        ("arm_not_reviewed",
         lambda r: item0(r)["arms"]["P"].__setitem__("agent_reviewed", False)),
        ("used_anchors_forged",
         lambda r: item0(r)["arms"]["P"].__setitem__("used_anchors", [])),
        ("support_target_invalid",
         lambda r: item0(r)["evidence"][0].__setitem__("support_target", "vibes")),
        ("supersedes_hash_wrong",
         lambda r: r["supersedes"].__setitem__("sha256", "0" * 64)),
        ("statement_tampered",
         lambda r: item0(r).__setitem__("statement", "tampered")),
        ("judge_rationale_hash_wrong",
         lambda r: r["source_binding"]["arms"]["A11"].__setitem__("judge_rationale_sha256", "0" * 64)),
        ("duplicate_item",
         lambda r: r["items"].append(copy.deepcopy(r["items"][0]))),
        ("absent_checked_range_short",
         lambda r: _first_absent(r).__setitem__("checked_range", [0, 1])),
        ("absent_claim_used_true",
         lambda r: _first_item_arm(r, lambda a: a.get("expression") == "absent")[1].__setitem__("claim_used", True)),
        ("absent_with_link",
         lambda r: _first_item_arm(r, lambda a: a.get("expression") == "absent")[1].__setitem__(
             "claim_citation_links", [copy.deepcopy(_first_link(r)[1])])),
        ("link_label_not_cited",
         lambda r: _first_link(r)[1].update(label="E99", citation_index=99)),
        ("link_label_span_tampered",
         lambda r: _first_link(r)[1]["label_span"].__setitem__(
             "char_start", _first_link(r)[1]["label_span"]["char_start"] + 1)),
        ("link_anchor_mismatch",
         lambda r: _first_link(r)[1].__setitem__("anchor_id", "0")),
        ("link_source_hash_tampered",
         lambda r: _first_link(r)[1]["source"].__setitem__("quote_sha256", "0" * 64)),
        ("link_claim_span_outside_expression",
         lambda r: _first_link(r)[1].__setitem__(
             "claim_char_end", _first_link(r)[1]["claim_char_end"] + 5)),
        ("link_scope_empty",
         lambda r: _first_link(r)[1].__setitem__("scope", "")),
        ("link_anchor_not_in_item_evidence",
         lambda r: _forge_foreign_anchor(r)),
        ("answer_citations_anchor_forged",
         lambda r: r["answer_citations"]["P"]["anchors"].append("999")),
        ("link_wrong_source_identity",
         lambda r: _link_source_mutation(r, mode="wrong_source")),
        ("link_valid_quote_outside_anchor",
         lambda r: _link_source_mutation(r, mode="outside_anchor")),
        ("link_negative_span",
         lambda r: _link_source_mutation(r, mode="negative")),
        ("link_fake_source_hash",
         lambda r: _link_source_mutation(r, mode="fake_hash")),
        ("link_wrong_page",
         lambda r: _link_source_mutation(r, mode="wrong_page")),
        ("link_bool_span",
         lambda r: _link_source_mutation(r, mode="bool_span")),
        ("duplicate_link_injected",
         lambda r: _first_item_arm(r, lambda a: bool(a.get("claim_citation_links")))[1][
             "claim_citation_links"].append(
             copy.deepcopy(_first_item_arm(r, lambda a: bool(a.get("claim_citation_links")))[1][
                 "claim_citation_links"][0]))),
        ("extra_link_position_shifted",
         lambda r: _shift_extra_link(r)),
        ("legacy_field_reintroduced",
         lambda r: _first_item_arm(r, lambda a: a.get("expression") == "absent")[1].__setitem__(
             "used_by_answer", True)),
    ]


def _first_absent(rec: dict) -> dict:
    for item in rec["items"]:
        for arm in ("P", "A11", "S_mmr"):
            if item["arms"][arm]["expression"] == "absent":
                return item["arms"][arm]
    raise RuntimeError("没有 absent 判断可用于反例")


def _protocol_cases() -> list[tuple[str, Callable[[dict], None]]]:
    return [
        ("wrong_safety_identity_same_count",
         lambda p: p["fixed_inputs"]["safety_question_ids"].__setitem__(0, "PU-L1-001")),
        ("component_budget_changed_stored_sum_unchanged",
         lambda p: p["blocking"]["blocks"][0].__setitem__("budget_candidate_usd", 0.01)),
        ("component_budget_nan",
         lambda p: p["blocking"]["blocks"][0].__setitem__("budget_candidate_usd", float("nan"))),
        ("block_arm_changed",
         lambda p: p["blocking"]["blocks"][0].__setitem__("arm_order", ["EXTRA"])),
        ("block_repeats_changed",
         lambda p: p["blocking"]["blocks"][0].__setitem__("repeats", 2)),
        ("fixed_question_replaced_consistently",
         lambda p: (p["fixed_inputs"]["question_ids"].__setitem__(0, "PU-L9-999"),
                    p["blocking"]["blocks"][0]["question_ids"].__setitem__(0, "PU-L9-999"))),
        ("duplicate_question",
         lambda p: p["fixed_inputs"]["question_ids"].append(p["fixed_inputs"]["question_ids"][0])),
        ("missing_question", lambda p: p["fixed_inputs"]["question_ids"].pop()),
        ("wrong_block_total",
         lambda p: p["blocking"]["blocks"][0].__setitem__(
             "planned_requests", p["blocking"]["blocks"][0]["planned_requests"] + 1)),
        ("cross_block_auto_resume",
         lambda p: p["stop_rules"].__setitem__("no_auto_resume", False)),
        ("corrupt_block_reference",
         lambda p: p["blocking"]["blocks"][0].pop("question_ids")),
        ("judge_reservation_lower_bound",
         lambda p: p["judge_reservation"].__setitem__("offline_lower_bound_is_reserve", True)),
        ("budget_negative",
         lambda p: p["blocking"]["blocks"][1].__setitem__("budget_candidate_usd", -1.0)),
        ("budget_infinite",
         lambda p: p["blocking"]["blocks"][2].__setitem__("budget_candidate_usd", float("inf"))),
    ]


def run_probes(records_dir: Path, *, protocol: Mapping[str, Any] | None = None,
               workdir: Path | None = None) -> dict[str, Any]:
    blocked: list[str] = []
    install_network_guard(blocked)
    base = dict(protocol or build_protocol())
    protocol_positive = validate_protocol(base)
    results: list[dict[str, Any]] = []

    for name, mutate in _protocol_cases():
        clone = copy.deepcopy(base)
        mutate(clone)
        errors = _protocol_errors(clone)
        results.append({
            "kind": "protocol",
            "case": name,
            "accepted_invalid": not errors,
            "rejected": bool(errors),
            "errors": errors[:3],
        })

    context = _build_context()
    records_base_ok = validate_records(records_dir, context=context)["ok"]
    tmp_root = Path(workdir or tempfile.mkdtemp(prefix="diag02b-r1-probes-"))
    tmp_root.mkdir(parents=True, exist_ok=True)
    for name, mutate in _records_cases():
        target = tmp_root / f"probe-{name}"
        if target.exists():
            shutil.rmtree(target)
        shutil.copytree(records_dir, target)
        path = target / f"{_QID}.json"
        record = json.loads(path.read_text(encoding="utf-8"))
        mutate(record)
        path.write_text(json.dumps(record, ensure_ascii=False), encoding="utf-8")
        try:
            outcome = validate_records(target, context=context)
            problems = outcome["problems"]
            accepted = outcome["ok"]
        except OfflineError as exc:  # 网络阻断等硬错误也算拒绝
            problems = [f"OfflineError: {exc}"]
            accepted = False
        except Exception as exc:  # noqa: BLE001 - 任何异常都不算通过
            problems = [f"{type(exc).__name__}: {exc}"]
            accepted = False
        results.append({
            "kind": "records",
            "case": name,
            "accepted_invalid": accepted,
            "rejected": not accepted,
            "errors": problems[:3],
        })

    n_review = 12
    review_names = {
        "wrong_safety_identity_same_count", "component_budget_changed_stored_sum_unchanged",
        "component_budget_nan", "block_arm_changed", "block_repeats_changed",
        "fixed_question_replaced_consistently", "missing_all_evidence",
        "false_pool_and_selection_membership", "unregistered_repeat",
        "false_answer_identity_hash", "false_judge_score", "extra_claim_not_reviewed",
    }
    review_results = [r for r in results if r["case"] in review_names]
    report = {
        "artifact": "pace_diag02b_r1_validator_replay",
        "checked_at": __import__("datetime").datetime.now(
            __import__("datetime").timezone.utc
        ).isoformat(),
        "records_dir": str(records_dir),
        "records_baseline_ok": records_base_ok,
        "protocol_baseline_ok": protocol_positive["ok"],
        "n_cases": len(results),
        "n_rejected": sum(1 for r in results if r["rejected"]),
        "n_accepted_invalid": sum(1 for r in results if r["accepted_invalid"]),
        "review_12_cases": len(review_results),
        "review_12_rejected": sum(1 for r in review_results if r["rejected"]),
        "network_blocked_attempts": blocked,
        "results": results,
    }
    report["ok"] = (
        report["n_accepted_invalid"] == 0
        and report["review_12_rejected"] == 12
        and records_base_ok
        and protocol_positive["ok"]
    )
    return report


def main(argv: Sequence[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="DIAG-02B-R1 独立反例重放")
    parser.add_argument("--records", type=Path, required=True)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args(argv)
    report = run_probes(args.records)
    args.out.parent.mkdir(parents=True, exist_ok=True)
    args.out.write_text(json.dumps(report, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({k: report[k] for k in (
        "ok", "n_cases", "n_rejected", "n_accepted_invalid",
        "review_12_cases", "review_12_rejected",
    )}, ensure_ascii=False))
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    raise SystemExit(main())
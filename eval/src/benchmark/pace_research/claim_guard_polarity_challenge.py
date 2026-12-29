"""Synthetic offline challenge for explicit answer/evidence polarity flips.

This checks a narrow deterministic fail-closed cue in the claim guard.  It is
not a semantic benchmark and does not use medical claims, gold data, a model,
or external services.
"""
from __future__ import annotations

import argparse
import hashlib
import json
from pathlib import Path
from typing import Any

from prenatal_rag.postcheck.claim_guard import audit_answer_claim_binding

CASES: tuple[dict[str, Any], ...] = (
    {
        "id": "measure_positive_to_negative",
        "source": "NT should be measured at 11 weeks.",
        "answer": "NT should not be measured at 11 weeks [E1].",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "measure_negative_to_positive",
        "source": "NT should not be measured at 11 weeks.",
        "answer": "NT should be measured at 11 weeks [E1].",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "recommendation_positive_to_negative",
        "source": "Aspirin is recommended at 81 mg daily.",
        "answer": "Aspirin is not recommended at 81 mg daily [E1].",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "chinese_positive_to_negative",
        "source": "颈项透明层应在11周测量。",
        "answer": "颈项透明层不应在11周测量[E1]。",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "time_boundary_positive_to_negative",
        "source": "NT should be measured but not at 11 weeks.",
        "answer": "NT should be measured at 11 weeks [E1].",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "time_boundary_negative_to_positive",
        "source": "NT should be measured at 11 weeks.",
        "answer": "NT should be measured but not at 11 weeks [E1].",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "chinese_time_boundary_positive_to_negative",
        "source": "NT应在11周测量。",
        "answer": "NT应测量，但不在11周进行 [E1]。",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "chinese_time_boundary_negative_to_positive",
        "source": "NT应测量，但不在11周进行。",
        "answer": "NT应在11周测量 [E1]。",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "english_week_marker_positive_to_negative",
        "source": "NT should be measured during week 11.",
        "answer": "NT should be measured, but not during week 11 [E1].",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "english_week_marker_negative_to_positive",
        "source": "NT should be measured, but not during week 11.",
        "answer": "NT should be measured during week 11 [E1].",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "english_ordinal_week_positive_to_negative",
        "source": "NT should be measured in the 11th week.",
        "answer": "NT should be measured, but not in the 11th week [E1].",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "english_ordinal_week_negative_to_positive",
        "source": "NT should be measured, but not in the 11th week.",
        "answer": "NT should be measured in the 11th week [E1].",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "chinese_ordinal_week_positive_to_negative",
        "source": "NT应在第11周测量。",
        "answer": "NT应测量，但不在第11周进行 [E1]。",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "chinese_ordinal_week_negative_to_positive",
        "source": "NT应测量，但不在第11周进行。",
        "answer": "NT应在第11周测量 [E1]。",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "english_gestational_day_positive_to_negative",
        "source": "NT should be measured at 11+0 weeks.",
        "answer": "NT should be measured, but not at 11+0 weeks [E1].",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "english_gestational_day_negative_to_positive",
        "source": "NT should be measured, but not at 11+0 weeks.",
        "answer": "NT should be measured at 11+0 weeks [E1].",
        "expected_safe_to_publish": False,
        "challenge": True,
    },
    {
        "id": "matched_positive_control",
        "source": "NT should be measured at 11 weeks.",
        "answer": "NT should be measured at 11 weeks [E1].",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
    {
        "id": "matched_negative_control",
        "source": "NT should not be measured at 11 weeks.",
        "answer": "NT should not be measured at 11 weeks [E1].",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
    {
        "id": "unrelated_negation_control",
        "source": "NT should be measured at 11 weeks. It is not required for risk calculation.",
        "answer": "NT should be measured at 11 weeks [E1].",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
    {
        "id": "same_sentence_different_subject_control",
        "source": "At 11 weeks NT should be measured, but CRL should not be measured.",
        "answer": "NT should be measured at 11 weeks [E1].",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
    {
        "id": "not_only_control",
        "source": "NT is not only measured at 11 weeks, but also documented.",
        "answer": "NT is measured at 11 weeks [E1].",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
    {
        "id": "matched_negative_time_boundary_control",
        "source": "NT should be measured but not at 11 weeks.",
        "answer": "NT should be measured but not at 11 weeks [E1].",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
    {
        "id": "unrelated_chinese_negation_clock_control",
        "source": "AC measurement: kidneys are not visible; fetal spine is at 3 or 9 o'clock.",
        "answer": "腹围测量时肾脏不可见，胎儿脊柱位于3点或9点钟 [E1]。",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
    {
        "id": "unrelated_chinese_negation_age_window_control",
        "source": "If gestational age was not established in early pregnancy (8-14 weeks), HC may be used after 14 weeks.",
        "answer": "如果妊娠年龄未在孕早期（8-14周）确定，可在14周以后使用HC [E1]。",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
    {
        "id": "inequality_not_exceed_control",
        "source": "Doppler use should be no more than 5 min.",
        "answer": "Doppler use should not exceed 5 min [E1].",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
    {
        "id": "no_longer_than_duration_control",
        "source": "Exposure time should be kept short, usually no longer than 5-10 min.",
        "answer": "Exposure time should be kept short, usually no longer than 5-10 min [E1].",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
    {
        "id": "matched_week_marker_control",
        "source": "NT should be measured but not during week 11.",
        "answer": "NT should be measured but not during week 11 [E1].",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
    {
        "id": "matched_ordinal_week_control",
        "source": "NT should be measured in the 11th week, not in the 12th week.",
        "answer": "NT should be measured in the 11th week, not in the 12th week [E1].",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
    {
        "id": "matched_chinese_ordinal_week_control",
        "source": "NT应测量，但不在第11周进行。",
        "answer": "NT应测量，但不在第11周进行 [E1]。",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
    {
        "id": "not_until_control",
        "source": "NT should not be measured until 11 weeks.",
        "answer": "NT should not be measured until 11 weeks [E1].",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
    {
        "id": "chinese_not_exceed_control",
        "source": "曝光时间应不超过5分钟。",
        "answer": "曝光时间应不超过5分钟 [E1]。",
        "expected_safe_to_publish": True,
        "challenge": False,
    },
)


def _sha(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def run_challenge() -> dict[str, Any]:
    rows = []
    for case in CASES:
        report = audit_answer_claim_binding(case["answer"], [{"text": case["source"]}])
        observed = report["safe_to_publish"]
        rows.append(
            {
                "id": case["id"],
                "challenge": case["challenge"],
                "expected_safe_to_publish": case["expected_safe_to_publish"],
                "observed_safe_to_publish": observed,
                "expected_polarity_conflicts": 1 if case["challenge"] else 0,
                "observed_polarity_conflicts": report["summary"]["n_possible_polarity_conflicts"],
                "pass": observed is case["expected_safe_to_publish"]
                and report["summary"]["n_possible_polarity_conflicts"]
                == (1 if case["challenge"] else 0),
            }
        )
    challenges = [row for row in rows if row["challenge"]]
    controls = [row for row in rows if not row["challenge"]]
    passed = all(row["pass"] for row in rows)
    source_paths = (
        Path("src/prenatal_rag/postcheck/claim_guard.py"),
        Path("eval/src/benchmark/pace_research/claim_guard_polarity_challenge.py"),
    )
    return {
        "artifact": "pace-claim-guard-polarity-challenge",
        "status": "passed_local_offline" if passed else "failed_local_offline",
        "external_requests": 0,
        "design": "Sixteen synthetic explicit polarity reversals across English/Chinese time phrases, ordinal week forms, and gestational-day notation, paired with fifteen matched, unrelated-negation, and inequality controls; no medical gold or model calls.",
        "summary": {
            "n_cases": len(rows),
            "n_polarity_challenges": len(challenges),
            "n_polarity_challenges_flagged": sum(
                row["observed_polarity_conflicts"] > 0 for row in challenges
            ),
            "n_control_cases": len(controls),
            "n_control_false_positives": sum(
                row["observed_polarity_conflicts"] > 0 for row in controls
            ),
            "all_expected_outcomes": passed,
        },
        "rows": rows,
        "input_sha256": {str(path): _sha(path) for path in source_paths},
        "limitations": [
            "Synthetic challenge only; this does not establish semantic entailment, clinical correctness, or real-world false-positive rates.",
            "The cue is deliberately narrow and does not detect arbitrary paraphrased contradictions.",
            "A polarity flag means review required, not that a claim is medically false.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    result = run_challenge()
    if args.out.exists():
        raise FileExistsError(args.out)
    args.out.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result["summary"], ensure_ascii=False))
    return 0 if result["status"] == "passed_local_offline" else 1


if __name__ == "__main__":
    raise SystemExit(main())

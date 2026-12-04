import hashlib
import json

from benchmark.pace_research.paired_record_integrity_audit import audit_runs


def test_audit_distinguishes_consistent_tampered_and_incompatible_records(tmp_path):
    dataset = tmp_path / "dataset.json"
    dataset.write_text(json.dumps([{"question_id": "q1", "difficulty": "L4"}]))
    digest = hashlib.sha256(dataset.read_bytes()).hexdigest()
    protocol = {"materials": {"dataset": {"sha256": digest}, "question_ids": ["q1"]}}
    safety = {"status": "scored", "assessment": {"violates_flags": False}}
    record = {"question_id": "q1", "difficulty": "L4", "PACE": {"safety": safety}, "ReMe": {"safety": safety}}
    result = {"results": [record], "l4_safety": {"n_l4_questions": 1, "systems": {arm: {"n_scored": 1, "n_violates_flags": 0} for arm in ("PACE", "ReMe")}}}
    for name in ("valid", "tampered", "incompatible"):
        run = tmp_path / name
        run.mkdir()
        (run / "protocol.json").write_text(json.dumps(protocol))
        (run / "paired-results.json").write_text(json.dumps(result))
    result["l4_safety"]["systems"]["PACE"]["n_violates_flags"] = 1
    (tmp_path / "tampered" / "paired-results.json").write_text(json.dumps(result))
    (tmp_path / "incompatible" / "paired-results.json").write_text("{}")
    report = audit_runs(tmp_path, dataset)
    assert report["counts"] == {"files": 3, "audited": 2, "PACE_violations_mismatch": 1, "unavailable_or_incompatible": 1}

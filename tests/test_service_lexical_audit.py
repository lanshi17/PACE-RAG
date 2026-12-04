import json
import hashlib
from types import SimpleNamespace

import pytest

from benchmark.pace_research.service_lexical_audit import audit
from benchmark.pace_research.service_facet_replay import (
    DEFAULT_CASES,
    run,
    selected_evidence,
    validate_facet_cache,
)


def test_rejects_unbound_replay_without_writing(tmp_path):
    source = tmp_path / "replay.json"
    source.write_text(json.dumps({"status": "completed_local_offline", "external_requests": 0,
                                  "input_binding": {"cases_sha256": "0" * 64}}))
    output = tmp_path / "audit.json"
    with pytest.raises(ValueError, match="cases hash mismatch"):
        audit(source, output)
    assert not output.exists()


def test_refuses_to_overwrite_existing_audit(tmp_path):
    output = tmp_path / "audit.json"
    output.write_text("existing")
    with pytest.raises(FileExistsError):
        audit(tmp_path / "unused.json", output)
    assert output.read_text() == "existing"


def test_rejects_mismatched_evidence_database(tmp_path):
    source = tmp_path / "replay.json"
    source.write_text(json.dumps({"status": "completed_no_requests", "external_requests": 0,
                                  "input_binding": {"cases_sha256": hashlib.sha256(DEFAULT_CASES.read_bytes()).hexdigest(),
                                                    "evidence_store_sha256": "0" * 64}}))
    output = tmp_path / "audit.json"
    with pytest.raises(ValueError, match="evidence store hash mismatch"):
        audit(source, output)
    assert not output.exists()


def test_replay_refuses_to_overwrite(tmp_path):
    output = tmp_path / "replay.json"
    output.write_text("existing")
    with pytest.raises(FileExistsError):
        run(out_path=output)
    assert output.read_text() == "existing"


def test_replay_rejects_cache_bound_to_different_cases(tmp_path):
    cache = tmp_path / "cache.json"
    cache.write_text(json.dumps({"cases_sha256": "0" * 64, "vectors": {}, "facets": []}))
    with pytest.raises(ValueError, match="facet cache cases hash mismatch"):
        run(cache_path=cache, out_path=tmp_path / "replay.json")


def test_replay_rejects_missing_planned_facet_before_search():
    with pytest.raises(ValueError, match="facet cache missing planned facet"):
        validate_facet_cache(
            [{"question_id": "Q1", "question": "What is fetal screening?"}],
            {"facets": []},
        )


def test_default_replay_cache_matches_cases_and_current_facets():
    from benchmark.pace_research.service_facet_replay import DEFAULT_CACHE, _load_cases

    cache = json.loads(DEFAULT_CACHE.read_text())
    assert cache["cases_sha256"] == hashlib.sha256(DEFAULT_CASES.read_bytes()).hexdigest()
    validate_facet_cache(_load_cases(DEFAULT_CASES), cache)


def test_fragment_scoring_uses_only_selected_span():
    chunk = SimpleNamespace(source_id="source", text="selected hidden claim", char_start=100, char_end=121)
    item = {"anchor_id": "1", "source_id": "source", "text": "selected", "fragment_id": "1:0",
            "fragment_char_start": 100, "fragment_char_end": 108,
            "text_sha256": hashlib.sha256(b"selected").hexdigest()}
    assert selected_evidence([item], {1: chunk}) == [{"text": "selected", "source_id": "source"}]
    item["fragment_char_end"] = 110
    with pytest.raises(ValueError, match="text mismatch"):
        selected_evidence([item], {1: chunk})

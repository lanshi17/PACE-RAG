import json

from benchmark.pace_research.alternate_contract_audit import audit


def test_contract_audit_separates_truncation_and_quote_failures(tmp_path):
    source = tmp_path / "results.jsonl"
    source.write_text(
        "\n".join(
            [
                json.dumps({"status": "scored", "request_model": "gpt-6-luna:stable", "response_model": "gpt-6-luna"}),
                json.dumps({"status": "judge_contract_error", "finish_reason": "max_output_tokens", "error": "JSONDecodeError"}),
                json.dumps({"status": "judge_contract_error", "finish_reason": "completed", "error": "ValueError: answer_quote is not an exact source substring"}),
                json.dumps({"status": "request_error", "error": "HTTP 429"}),
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    report = audit(source)
    assert report["categories"] == {
        "quote_substring_contract": 1,
        "request_error": 1,
        "scored": 1,
        "truncated_or_malformed_json": 1,
    }
    assert report["contract_error_rows"] == 2
    assert report["external_requests"] == 0

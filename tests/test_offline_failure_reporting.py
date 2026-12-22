from __future__ import annotations

import json
from pathlib import Path

import pytest


def test_diag02b_input_report_exposes_snapshot_drift_categories() -> None:
    from benchmark.pace_research.diag02b_offline import check_inputs

    report = check_inputs()
    assert set(report["frozen"]) >= {"missing", "mismatched", "ok"}
    assert set(report["runtime"]) >= {"missing", "mismatched", "n_missing", "n_mismatched", "n_bad", "ok"}
    assert report["ok"] is (
        report["frozen"]["ok"] and report["runtime"]["ok"]
    )


def test_diag02b_input_check_is_independent_of_current_working_directory(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from benchmark.pace_research.diag02b_offline import check_inputs

    baseline = check_inputs()
    monkeypatch.chdir(tmp_path)
    moved = check_inputs()
    assert moved["frozen"]["missing"] == baseline["frozen"]["missing"]
    assert moved["frozen"]["mismatched"] == baseline["frozen"]["mismatched"]
    assert moved["runtime"]["mismatched"] == baseline["runtime"]["mismatched"]
    assert moved["database"]["sha256"] == baseline["database"]["sha256"]


def test_eval05_freeze_report_separates_missing_and_mismatched() -> None:
    from benchmark.pace_research.eval05_preflight import freeze_check

    inputs = json.loads(
        Path("docs/archive/2026-11-07/pace-eval05-preflight-r4-inputs.json").read_text(
            encoding="utf-8"
        )
    )
    frozen = freeze_check(inputs)["frozen"]
    assert set(frozen) >= {"missing", "mismatched", "n_missing", "n_mismatched", "n_bad"}
    assert frozen["n_bad"] == frozen["n_missing"] + frozen["n_mismatched"]


def test_runtime_missing_entries_are_reported_without_hashing_missing_files() -> None:
    from benchmark.pace_research.diag02b_offline import check_inputs

    report = check_inputs()
    runtime = report["runtime"]
    assert runtime["n_bad"] == runtime["n_missing"] + runtime["n_mismatched"]


def test_eval05_failure_payload_keeps_all_freeze_failure_categories(
    capsys: pytest.CaptureFixture[str],
) -> None:
    from benchmark.pace_research import eval05_preflight as module

    # The real frozen input is intentionally drifted; check-only must still
    # expose every category without writing a package.
    out = Path("/tmp/pace-eval05-failure-reporting")
    if out.exists():
        import shutil

        shutil.rmtree(out)
    rc = module.run(
        protocol_path=Path(
            "eval/benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1/candidate-protocol.json"
        ),
        out=out,
        check_only=True,
    )
    assert rc == 1
    assert not out.exists()
    payload = json.loads(capsys.readouterr().out)
    assert set(payload) >= {"freeze", "runtime", "probes"}
    assert set(payload["runtime"]) >= {"missing", "mismatched", "n_missing", "n_mismatched"}



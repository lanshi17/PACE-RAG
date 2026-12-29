"""PACE-DIAG-02B / R2 回归：v3 命题级引用、完整 Judge payload、反例与零网络入口。"""

from __future__ import annotations

import json
import os
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

REPO = Path(__file__).resolve().parents[1]
MODULE = "benchmark.pace_research.diag02b_offline"
PROBES = "benchmark.pace_research.diag02b_r1_probes"
DELIVERY = REPO / "eval/src/benchmark/results/pace_research/diagnostics/pace-diag02br3-20261101-v1"
TIKTOKEN_NAME = "fb374d419588a4632f3f557e76b4b70aebbca790"


def _tiktoken_cache() -> Path:
    for candidate in (
        DELIVERY / "runtime/tiktoken-cache",
        REPO / "eval/src/benchmark/results/pace_research/diagnostics/pace-diag02ar2-20261031-v1/runtime/tiktoken-cache",
    ):
        if (candidate / TIKTOKEN_NAME).is_file():
            return candidate
    pytest.skip("缺少已缓存的 tokenizer；本任务禁止下载资产")


def _env() -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.lower().endswith("_proxy")}
    env.pop("NODE_USE_ENV_PROXY", None)
    env["TIKTOKEN_CACHE_DIR"] = str(_tiktoken_cache())
    env["LITELLM_LOCAL_MODEL_COST_MAP"] = "True"
    env["PYTHONPATH"] = str(REPO) + os.pathsep + str(REPO / "src") + os.pathsep + str(REPO / "eval")
    return env


def _records_dir() -> Path:
    target = DELIVERY / "reading-records"
    if target.is_dir() and any(target.glob("PU-L1-*.json")):
        return target
    pytest.skip("交付阅读记录不存在（应先运行本任务入口）")


def _run(out: Path, records: Path) -> subprocess.CompletedProcess:
    return subprocess.run(
        [sys.executable, "-u", "-m", MODULE, "--out", str(out), "--records", str(records)],
        cwd=REPO, env=_env(), capture_output=True, text=True, timeout=1200,
    )


@pytest.fixture(scope="session")
def built(tmp_path_factory) -> Path:
    out = tmp_path_factory.mktemp("diag02b_r2") / "out"
    proc = _run(out, _records_dir())
    assert proc.returncode == 0, proc.stdout + proc.stderr
    return out


def test_frozen_inputs_runtime_and_db(built) -> None:
    payload = json.loads((built / "inputs-check.json").read_text(encoding="utf-8"))
    assert payload["frozen"]["declared"] == payload["frozen"]["checked"] == 1459
    assert payload["frozen"]["missing"] == [] and payload["frozen"]["mismatched"] == []
    assert payload["runtime"]["declared"] == 54 and payload["runtime"]["mismatched"] == []
    assert payload["database"]["bytes_unchanged"] is True
    assert payload["database"]["quick_check"] == "ok"
    assert payload["database"]["sidecars"] == []


def test_structure_and_four_hashes(built) -> None:
    summary = json.loads((built / "structure-summary.json").read_text(encoding="utf-8"))
    assert summary["n_questions"] == 10 and summary["n_units"] == 30
    assert summary["all_anchors_match"] is True
    assert summary["all_four_hashes_match"] is True
    assert summary["max_final_residual"] <= 1e-6
    assert summary["max_diag01_component_residual"] <= 1e-6


def test_answers_judge_full_payload(built) -> None:
    answers = json.loads((built / "answers.json").read_text(encoding="utf-8"))
    assert len(answers) == 30
    for key, row in answers.items():
        assert row["unit_key"] == key
        payload = row["judge_payload"]
        assert set(payload) >= {"scores", "rationale", "model"}
        assert payload["scores"] == row["judge_scores"]
        assert payload["model"]
        assert row["judge_payload_matches"] is True
        assert row["judge_payload_sha256"] == row["judge_payload_sha256_recomputed"]
        assert row["judge_rationale_sha256"]
        assert row["judge_request_id"]


def test_reading_v3_links(built) -> None:
    payload = json.loads((built / "reading-validation.json").read_text(encoding="utf-8"))
    assert payload["ok"] is True
    assert (payload["n_questions"], payload["n_must_have"], payload["n_arm_judgements"]) == (10, 40, 120)
    assert payload["version"] == "pace-f4-reading-3.1.0"
    assert payload["n_claim_citation_links"] > 0
    index = json.loads((built / "reading-records/index.json").read_text(encoding="utf-8"))
    assert index["version"] == "pace-f4-reading-3.1.0"
    rec = json.loads((built / "reading-records/PU-L1-001.json").read_text(encoding="utf-8"))
    assert rec["supersedes"]["previous_version"] == "pace-f4-reading-3.0.0"
    assert rec["supersedes"]["path"].endswith("pace-diag02br2-20261101-v1/reading-records/PU-L1-001.json")
    assert set(rec["answer_citations"]) == {"P", "A11", "S_mmr"}


def test_absent_items_have_no_claim_links(built) -> None:
    n_absent = 0
    for path in sorted((built / "reading-records").glob("PU-L1-*.json")):
        rec = json.loads(path.read_text(encoding="utf-8"))
        for item in rec["items"]:
            for arm, payload in item["arms"].items():
                if payload["expression"] == "absent":
                    n_absent += 1
                    assert payload["claim_used"] is False
                    assert payload["claim_citation_links"] == []
                    for legacy in ("used_by_answer", "used_anchors", "citation_labels"):
                        assert legacy not in payload
                else:
                    links = payload["claim_citation_links"]
                    assert payload["claim_used"] is bool(links)
                    for link in links:
                        assert link["scope"].strip()
                        assert link["source"]["quote_sha256"]
                        assert link["label_span"]["quote"] == f"[{link['label']}]"
    assert n_absent >= 30


def test_008_accuracy_cross_page(built) -> None:
    rec = json.loads((built / "reading-records/PU-L1-008.json").read_text(encoding="utf-8"))
    ev = rec["items"][1]["evidence"]
    anchors = {e["anchor_id"] for e in ev}
    assert 264 in anchors and 265 in anchors
    page5 = [e for e in ev if e["anchor_id"] == 265][0]
    assert "the most accurate predictor" in page5["quote"]
    assert page5["selected_in"] == []


def test_003_thalami_body_support(built) -> None:
    rec = json.loads((built / "reading-records/PU-L1-003.json").read_text(encoding="utf-8"))
    quotes = [e["quote"] for e in rec["items"][4]["evidence"]]
    assert any("landmarks include" in q and "thalami" in q for q in quotes)
    assert any("transventricular and transthalamic planes" in q for q in quotes)


def test_001_research_window_is_context_only(built) -> None:
    rec = json.loads((built / "reading-records/PU-L1-001.json").read_text(encoding="utf-8"))
    ev = rec["items"][1]["evidence"]
    research = [e for e in ev if e["source_id"].startswith("Early-Detection")][0]
    assert research["support_target"] == "related_context"
    assert rec["items"][1]["arms"]["P"]["quote"] == "11–14-week scan"


def test_007_010_extra_facts(built) -> None:
    q7 = json.loads((built / "reading-records/PU-L1-007.json").read_text(encoding="utf-8"))
    claims7 = [c["claim"] for c in q7["extra_claims"]]
    assert any("保存图像" in c for c in claims7)
    assert any("干骺端" in c for c in claims7)
    assert any("入射角" in c for c in claims7)
    assert any("旧曲线" in c for c in claims7)
    for c in q7["extra_claims"]:
        assert c["agent_authored"] is True and c["agent_reviewed"] is True
        assert c["expert_reviewed"] is False
        assert c["evidence"] and c["claim_used"] is True
        assert all(link["scope"].strip() for link in c["claim_citation_links"])

    q10 = json.loads((built / "reading-records/PU-L1-010.json").read_text(encoding="utf-8"))
    claims10 = [c["claim"] for c in q10["extra_claims"]]
    assert any("宫颈" in c for c in claims10)
    assert any("颅脑" in c for c in claims10) and any("胸部" in c for c in claims10)
    stomach = [c for c in q10["extra_claims"] if c["claim"].startswith("腹部")][0]
    assert stomach["causes"] == []
    assert "270" in stomach["claim_citation_links"][0]["scope"]


def test_010_stomach_quote_is_real(built) -> None:
    rec = json.loads((built / "reading-records/PU-L1-010.json").read_text(encoding="utf-8"))
    claim = [c for c in rec["extra_claims"] if c["claim"].startswith("腹部")][0]
    ev = claim["evidence"][0]
    assert ev["source_id"] == "ISUOG-midtrimester-2022"
    assert ev["anchor_id"] == 270
    assert ev["char_start"] == 39019 and ev["char_end"] == 39106
    assert "The presence, situs and shape of the stomach" in ev["quote"]
    assert ev["quote_sha256"] == "2106361c282fb823e327cf34d5a149de8b6245dac011b16ecc3b53bcb1e89a15"
    assert claim["causes"] == []


def test_002_four_chamber_levels(built) -> None:
    rec = json.loads((built / "reading-records/PU-L1-002.json").read_text(encoding="utf-8"))
    item = rec["items"][1]
    assert item["arms"]["P"]["expression"] == "partial"
    assert item["arms"]["A11"]["expression"] == "partial"
    assert "四个腔室及其相对大小" in item["arms"]["A11"]["quote"]
    assert item["arms"]["A11"]["claim_used"] is False
    assert item["arms"]["S_mmr"]["expression"] == "partial"
    for arm in ("P", "A11", "S_mmr"):
        links = item["arms"][arm]["claim_citation_links"]
        keys = [(l["label"], l["label_span"]["char_start"], l["anchor_id"],
                 l["claim_char_start"], l["claim_char_end"]) for l in links]
        assert len(keys) == len(set(keys))


def test_review_12_and_extended_probes_rejected(tmp_path) -> None:
    sys.path.insert(0, str(REPO))
    from benchmark.pace_research.diag02b_r1_probes import run_probes

    report = run_probes(_records_dir(), workdir=tmp_path / "probes")
    assert report["ok"] is True
    assert report["review_12_cases"] == 12
    assert report["review_12_rejected"] == 12
    assert report["n_accepted_invalid"] == 0
    assert report["n_cases"] >= 52


def test_cli_rejects_mislinked_claim_without_output(tmp_path) -> None:
    src = _records_dir()
    bad = tmp_path / "bad-records"
    shutil.copytree(src, bad)
    path = bad / "PU-L1-001.json"
    rec = json.loads(path.read_text(encoding="utf-8"))
    for item in rec["items"]:
        for payload in item["arms"].values():
            if payload["claim_citation_links"]:
                payload["claim_citation_links"][0]["label_span"]["char_start"] += 1
                break
        else:
            continue
        break
    path.write_text(json.dumps(rec, ensure_ascii=False), encoding="utf-8")
    out = tmp_path / "must-not-exist"
    proc = _run(out, bad)
    assert proc.returncode == 1
    assert not out.exists()


def test_collision_refused(built) -> None:
    proc = _run(built, _records_dir())
    assert proc.returncode == 2
    payload = json.loads(proc.stdout.strip().splitlines()[-1])
    assert payload["status"] == "refused" and payload["writes"] == 0


def test_network_guard_and_no_sender(built) -> None:
    sys.path.insert(0, str(REPO))
    from benchmark.pace_research.diag02b_offline import OfflineError, install_network_guard

    blocked = install_network_guard()
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    try:
        with pytest.raises(OfflineError) as caught:
            sock.connect(("192.0.2.1", 9))
    finally:
        sock.close()
    assert "192.0.2.1" in str(caught.value) or "192.0.2.1" in blocked

    source = (REPO / "eval/src/benchmark/pace_research/diag02b_offline.py").read_text(encoding="utf-8")
    for forbidden in ("run_gated", "AsyncOpenAI", "litellm", "BudgetLedger", "requests.post"):
        assert forbidden not in source
    summary = json.loads((built / "run-summary.json").read_text(encoding="utf-8"))
    assert summary["sends_anything"] is False
    assert summary["creates_ledger"] is False

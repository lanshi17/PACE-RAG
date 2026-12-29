import hashlib
import json
from pathlib import Path

from benchmark.pace_research import eval05_preflight as m

ROOT = Path(__file__).resolve().parents[1]
R3 = ROOT / 'docs/archive/2026-11-02/pace-eval05-preflight-r3-inputs.json'
R4 = ROOT / 'docs/archive/2026-11-07/pace-eval05-preflight-r4-inputs.json'
DRIFT = {
    'eval/src/benchmark/pace_research/pace_eval.py',
    'eval/src/benchmark/pace_research/run_gate.py',
    'src/prenatal_rag/evidence/metadata.py',
    'src/prenatal_rag/evidence_store/store.py',
}

def test_r4_rebind_preserves_r3_and_current_hashes():
    r3 = json.loads(R3.read_text())
    r4 = json.loads(R4.read_text())
    assert r4['task_id'] == 'PACE-EVAL-05-PREFLIGHT-R4'
    assert r4['supersedes']['task_id'] == 'PACE-EVAL-05-PREFLIGHT-R3'
    assert len(r4['frozen_inputs']) == r4['frozen_input_count'] == 2034
    assert len(r4['immutable_runtime_sha256']) == r4['immutable_runtime_count'] == 54
    assert set(r4['supersedes']['r3_original_sha256']) == DRIFT
    for path in DRIFT:
        assert r4['supersedes']['r3_original_sha256'][path] == r3['frozen_inputs'][path]
        assert r4['frozen_inputs'][path] == hashlib.sha256((ROOT / path).read_bytes()).hexdigest()
        assert r4['immutable_runtime_sha256'][path] == r4['frozen_inputs'][path]
        assert r3['frozen_inputs'][path] != r4['frozen_inputs'][path]
    for path, digest in r3['frozen_inputs'].items():
        if path not in DRIFT:
            assert r4['frozen_inputs'][path] == digest

def test_r4_freeze_check_passes_without_writes():
    r4 = json.loads(R4.read_text())
    check = m.freeze_check(r4)
    assert check['frozen']['ok'] is True
    assert check['runtime']['ok'] is True
    assert check['probes']['ok'] is True
    assert check['database']['quick_check'] == 'ok'
    assert check['database']['opened_via'] == 'sqlite uri mode=ro'

def test_module_binds_r4_inputs():
    assert m.INPUTS == Path('docs/archive/2026-11-07/pace-eval05-preflight-r4-inputs.json')

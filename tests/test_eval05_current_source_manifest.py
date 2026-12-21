from __future__ import annotations

import hashlib
import json
import re
from pathlib import Path

from benchmark.pace_research import eval05_preflight as preflight

ROOT = Path(__file__).resolve().parents[1]
R5 = ROOT / 'docs/archive/2026-12-02/pace-eval05-preflight-r5-safety-contract-inputs.json'
STATE = ROOT / 'docs/archive/2026-12-02/pace-current-experiment-state.md'
INDEX_VERSION = re.search(
    r'pace-current-experiment-index-v(\d+)\.json', STATE.read_text(encoding='utf-8')
)
assert INDEX_VERSION is not None
CURRENT_INDEX = ROOT / f'docs/archive/2026-12-02/pace-current-experiment-index-v{INDEX_VERSION.group(1)}.json'
CURRENT_INDEX_PAYLOAD = json.loads(CURRENT_INDEX.read_text(encoding='utf-8'))
MANIFEST = ROOT / CURRENT_INDEX_PAYLOAD['items']['manifest']
SUPPLEMENT = ROOT / CURRENT_INDEX_PAYLOAD['items']['supplement']


def test_historical_r5_manifest_is_rejected_after_current_source_drift() -> None:
    payload = json.loads(R5.read_text())
    result = preflight.freeze_check(payload)
    assert result['frozen']['ok'] is False
    assert any('pace_package.py' in item for item in result['frozen']['mismatched'])


def test_current_manifest_and_pinned_supplement_cover_current_source() -> None:
    manifest_bytes = MANIFEST.read_bytes()
    supplement_bytes = SUPPLEMENT.read_bytes()
    result = preflight.validate_supplement(
        supplement_bytes,
        expected_sha256=hashlib.sha256(supplement_bytes).hexdigest(),
        inputs_bytes=manifest_bytes,
        root=ROOT,
    )
    supplement = json.loads(supplement_bytes)
    assert result == {'ok': True, 'sha256': hashlib.sha256(supplement_bytes).hexdigest(),
                      'checked': len(supplement['files_sha256'])}
    payload = json.loads(MANIFEST.read_text())
    frozen = preflight.freeze_check(payload)
    assert frozen['frozen']['ok'] is True
    assert frozen['runtime']['ok'] is True
    assert frozen['probes']['ok'] is True


def test_preflight_db_guard_is_disabled_after_run(monkeypatch, tmp_path) -> None:
    calls = []
    monkeypatch.setattr(preflight, '_run', lambda **kwargs: calls.append(kwargs) or 17)
    preflight.install_db_guard([])
    assert preflight.run(protocol_path=Path('unused'), out=tmp_path / 'out') == 17
    assert preflight.install_db_guard._active is None
    assert calls


def test_preflight_network_guard_is_disabled_after_run(monkeypatch, tmp_path) -> None:
    calls = []
    monkeypatch.setattr(preflight, '_run', lambda **kwargs: calls.append(kwargs) or 17)
    preflight.install_network_guard([])
    preflight.install_network_guard._allowed_ports.add(12345)
    assert preflight.run(protocol_path=Path('unused'), out=tmp_path / 'out') == 17
    assert preflight.install_network_guard._active is None
    assert preflight.install_network_guard._allowed_ports == set()
    assert calls

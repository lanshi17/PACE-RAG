import hashlib
import json

import pytest

from benchmark.pace_research.eval05_preflight import validate_supplement


def _make(root, manifest=b'manifest'):
    (root / 'source.py').write_text('original')
    supplement = {'artifact': 'pace-eval05-safety-contract-supplement',
                  'manifest_sha256': hashlib.sha256(manifest).hexdigest(),
                  'files_sha256': {'source.py': hashlib.sha256(b'original').hexdigest()}}
    data = json.dumps(supplement).encode()
    return data, hashlib.sha256(data).hexdigest(), manifest


def test_supplement_checks_files_and_manifest(tmp_path):
    data, digest, manifest = _make(tmp_path)
    assert validate_supplement(data, expected_sha256=digest, inputs_bytes=manifest, root=tmp_path)['checked'] == 1
    with pytest.raises(ValueError, match='manifest binding'):
        validate_supplement(data, expected_sha256=digest, inputs_bytes=b'other', root=tmp_path)
    (tmp_path / 'source.py').write_text('changed')
    with pytest.raises(ValueError, match='file hash mismatch'):
        validate_supplement(data, expected_sha256=digest, inputs_bytes=manifest, root=tmp_path)
    (tmp_path / 'source.py').unlink()
    with pytest.raises(ValueError, match='missing'):
        validate_supplement(data, expected_sha256=digest, inputs_bytes=manifest, root=tmp_path)


def test_supplement_rejects_unpinned_or_outside_path(tmp_path):
    data, digest, manifest = _make(tmp_path)
    with pytest.raises(ValueError, match='supplement hash mismatch'):
        validate_supplement(data, expected_sha256='0' * 64, inputs_bytes=manifest, root=tmp_path)
    payload = json.loads(data)
    payload['files_sha256'] = {'../escape': '0' * 64}
    altered = json.dumps(payload).encode()
    with pytest.raises(ValueError, match='repository'):
        validate_supplement(altered, expected_sha256=hashlib.sha256(altered).hexdigest(), inputs_bytes=manifest, root=tmp_path)

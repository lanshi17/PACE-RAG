import copy
import hashlib
import pytest
from benchmark.pace_research.layout_table_transform import transform


def fixture():
    text = 'prefix Table 2 Consensus-based Early FGR:\nLate FGR:\n5. artery) Doppler tail'
    payload = {'records': [{'question_id': 'Q', 'pace_selector': {'selected_fragments': [{'anchor_id': 493, 'fragment_id': '493:1', 'source_id': 'source', 'text': text}]}, 'systems': {'ReMe': 'untouched'}}]}
    layout = {'source_id': 'source', 'title': 'Title', 'columns': [{'heading': 'Early', 'verbatim': 'a'}, {'heading': 'Late', 'verbatim': 'b'}], 'footnote': 'foot'}
    return payload, layout, hashlib.sha256(text.encode()).hexdigest()


def test_transform_preserves_input_and_boundaries():
    data, layout, digest = fixture()
    original = copy.deepcopy(data)
    result, changes = transform(data, layout, digest)
    text = result['records'][0]['pace_selector']['selected_fragments'][0]['text']
    assert data == original
    assert text == 'prefix Table 2 Title\n\nEarly\na\n\nLate\nb\n\nfoot [reference 5]\nartery) Doppler tail'
    assert result['records'][0]['systems'] == original['records'][0]['systems']
    assert len(changes) == 1


def test_transform_rejects_changed_source_and_wrong_hash():
    data, layout, digest = fixture()
    with pytest.raises(ValueError): transform(data, layout, '0' * 64)
    layout['source_id'] = 'other'
    with pytest.raises(ValueError): transform(data, layout, digest)


def test_verified_loader_rejects_tampered_layout_and_pdf(tmp_path):
    import json
    from benchmark.pace_research.layout_table_transform import load_verified_layout
    data, layout, _ = fixture()
    pdf = tmp_path / 'source.pdf'; pdf.write_bytes(b'original')
    layout['source_pdf_sha256'] = hashlib.sha256(pdf.read_bytes()).hexdigest()
    source = tmp_path / 'layout.json'; source.write_text(json.dumps(layout))
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    assert load_verified_layout(source, pdf, digest) == layout
    pdf.write_bytes(b'changed')
    with pytest.raises(ValueError): load_verified_layout(source, pdf, digest)
    source.write_text('{}')
    with pytest.raises(ValueError): load_verified_layout(source, pdf, digest)

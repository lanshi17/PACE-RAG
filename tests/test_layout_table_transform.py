import copy
import hashlib
import pytest
from benchmark.pace_research.layout_table_transform import transform, transform_paired_cases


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
    with pytest.raises(ValueError):
        transform(data, layout, '0' * 64)
    layout['source_id'] = 'other'
    with pytest.raises(ValueError):
        transform(data, layout, digest)


def test_verified_loader_rejects_tampered_layout_and_pdf(tmp_path):
    import json
    from benchmark.pace_research.layout_table_transform import load_verified_layout
    data, layout, _ = fixture()
    pdf = tmp_path / 'source.pdf'
    pdf.write_bytes(b'original')
    layout['source_pdf_sha256'] = hashlib.sha256(pdf.read_bytes()).hexdigest()
    source = tmp_path / 'layout.json'
    source.write_text(json.dumps(layout))
    digest = hashlib.sha256(source.read_bytes()).hexdigest()
    assert load_verified_layout(source, pdf, digest) == layout
    pdf.write_bytes(b'changed')
    with pytest.raises(ValueError):
        load_verified_layout(source, pdf, digest)
    source.write_text('{}')
    with pytest.raises(ValueError):
        load_verified_layout(source, pdf, digest)


def test_paired_transform_corrects_both_arms_and_invalidates_message_hashes():
    data, layout, digest = fixture()
    fragment = data['records'][0]['pace_selector']['selected_fragments'][0]
    case = {'question_id': 'Q', 'systems': {'PACE': [fragment], 'ReMe': [copy.deepcopy(fragment)]},
            'generation_messages_sha256': {'PACE': 'old', 'ReMe': 'old'}}
    original = copy.deepcopy(case)
    result, changes = transform_paired_cases([case], layout, digest)
    assert case == original
    assert result[0]['systems']['PACE'][0]['text'] == result[0]['systems']['ReMe'][0]['text']
    assert 'Table 2 Title' in result[0]['systems']['PACE'][0]['text']
    assert 'generation_messages_sha256' not in result[0]
    assert {entry['system'] for entry in changes} == {'PACE', 'ReMe'}


def test_paired_transform_rejects_one_sided_or_changed_evidence():
    data, layout, digest = fixture()
    fragment = data['records'][0]['pace_selector']['selected_fragments'][0]
    case = {'question_id': 'Q', 'systems': {'PACE': [fragment], 'ReMe': []}}
    with pytest.raises(ValueError, match='asymmetric'):
        transform_paired_cases([case], layout, digest)
    case['systems']['ReMe'] = [dict(fragment, text=fragment['text'] + ' changed')]
    with pytest.raises(ValueError, match='hash mismatch'):
        transform_paired_cases([case], layout, digest)


def test_paired_transform_rejects_table_anchor_when_both_headers_disappear():
    data, layout, digest = fixture()
    fragment = data['records'][0]['pace_selector']['selected_fragments'][0]
    altered = dict(fragment, text='table extraction was truncated')
    case = {'question_id': 'Q', 'systems': {'PACE': [altered], 'ReMe': [copy.deepcopy(altered)]}}
    with pytest.raises(ValueError, match='table anchor text hash mismatch'):
        transform_paired_cases([case], layout, digest)


def test_paired_transform_can_split_verified_table_columns():
    data, layout, digest = fixture()
    fragment = data['records'][0]['pace_selector']['selected_fragments'][0]
    case = {'question_id': 'Q', 'systems': {'PACE': [dict(fragment, candidate_id=493)],
                                             'ReMe': [dict(fragment, anchor_id=493)]}}
    result, changes = transform_paired_cases([case], layout, digest, split_table_columns=True)
    for arm in ('PACE', 'ReMe'):
        texts = [row['text'] for row in result[0]['systems'][arm]]
        assert any('Early' in text for text in texts)
        assert any('Late' in text for text in texts)
        assert ''.join(texts).count('artery) Doppler tail') == 1
    assert all(change['split_columns'] for change in changes)

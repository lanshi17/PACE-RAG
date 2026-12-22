"""Apply a source-bound, layout-verified table correction to a frozen comparison.

This is an offline development transform. It does not validate clinical content,
modify retrieval, or authorize the transformed comparison for production.
"""
from __future__ import annotations

import copy
import hashlib
import json
from pathlib import Path
from typing import Any, Mapping


def load_verified_layout(layout_path: Path, pdf_path: Path, expected_layout_sha256: str) -> dict[str, Any]:
    """Read a layout transcription only if it and its source PDF match pinned hashes."""
    raw = Path(layout_path).read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected_layout_sha256:
        raise ValueError("layout transcription hash mismatch")
    layout = json.loads(raw)
    if not isinstance(layout, dict) or hashlib.sha256(Path(pdf_path).read_bytes()).hexdigest() != layout.get("source_pdf_sha256"):
        raise ValueError("source PDF hash mismatch")
    return layout


def transform(payload: Mapping[str, Any], layout: Mapping[str, Any], expected_text_sha256: str) -> tuple[dict[str, Any], list[dict[str, str]]]:
    """Replace only exact source fragments, preserving all surrounding evidence."""
    if len(layout.get('columns', [])) != 2:
        raise ValueError('expected exactly two verified columns')
    result = copy.deepcopy(payload)
    replacement = ('Table 2 ' + str(layout['title']) + '\n\n'
                   + '\n\n'.join(str(c['heading']) + '\n' + str(c['verbatim']) for c in layout['columns'])
                   + '\n\n' + str(layout['footnote']) + ' [reference 5]\n')
    changes = []
    for row in result['records']:
        for fragment in row['pace_selector']['selected_fragments']:
            if fragment.get('anchor_id') != 493 or fragment.get('fragment_id') != '493:1':
                continue
            text = fragment['text']
            digest = hashlib.sha256(text.encode('utf-8')).hexdigest()
            if fragment.get('source_id') != layout.get('source_id') or digest != expected_text_sha256:
                raise ValueError('table source or fragment hash mismatch')
            start = text.find('Table 2 Consensus-based')
            end = text.find('5. artery) Doppler')
            if start < 0 or end <= start or text.count('Early FGR:') != 1 or text.count('Late FGR:') != 1:
                raise ValueError('unexpected table boundaries')
            patched = text[:start] + replacement + text[end + 3:]
            fragment['text'] = patched
            changes.append({'question_id': row['question_id'], 'before_sha256': digest,
                            'after_sha256': hashlib.sha256(patched.encode('utf-8')).hexdigest()})
    return result, changes


def transform_paired_cases(cases: list[dict[str, Any]], layout: Mapping[str, Any],
                           expected_text_sha256: str, *, split_table_columns: bool = False) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Apply the same pinned correction to both arms of frozen-case copies.

    A paired comparison must not silently fix evidence in only one arm. ReMe
    evidence need not have fragment IDs, so match the source and exact text hash.
    Generation-message hashes are removed because changed contexts invalidate them.
    """
    result = copy.deepcopy(cases)
    changes: list[dict[str, str]] = []
    for case in result:
        systems = case['systems']
        if set(systems) != {'PACE', 'ReMe'}:
            raise ValueError('expected exactly the PACE and ReMe arms')
        matched: dict[str, list[dict[str, Any]]] = {}
        for arm in ('PACE', 'ReMe'):
            for fragment in systems[arm]:
                anchor = fragment.get('candidate_id', fragment.get('anchor_id'))
                target_fragment = (fragment.get('fragment_id') == '493:1' or
                                   (arm == 'ReMe' and str(anchor) == '493' and not fragment.get('fragment_id')))
                if target_fragment and fragment.get('source_id') == layout.get('source_id'):
                    if hashlib.sha256(str(fragment.get('text', '')).encode('utf-8')).hexdigest() != expected_text_sha256:
                        raise ValueError(f"table anchor text hash mismatch for {case['question_id']}/{arm}")
            matched[arm] = [f for f in systems[arm]
                            if f.get('source_id') == layout.get('source_id')
                            and 'Table 2 Consensus-based' in f.get('text', '')
                            and 'Early FGR:' in f.get('text', '')
                            and 'Late FGR:' in f.get('text', '')]
        if bool(matched['PACE']) != bool(matched['ReMe']):
            raise ValueError(f"asymmetric table evidence for {case['question_id']}")
        if not matched['PACE']:
            continue
        for arm in ('PACE', 'ReMe'):
            for fragment in matched[arm]:
                # Reuse the same strict source, fragment hash and boundary checks.
                proxy_fragment = dict(fragment, anchor_id=493, fragment_id='493:1')
                proxy = {'records': [{'question_id': case['question_id'],
                                      'pace_selector': {'selected_fragments': [proxy_fragment]}}]}
                patched, audit = transform(proxy, layout, expected_text_sha256)
                patched_text = patched['records'][0]['pace_selector']['selected_fragments'][0]['text']
                if not split_table_columns:
                    fragment['text'] = patched_text
                    changes.append(dict(audit[0], system=arm))
                    continue
                text = str(fragment['text'])
                start = text.find('Table 2 Consensus-based')
                replacement = patched_text[start:patched_text.find('artery) Doppler')]
                tail = patched_text[patched_text.find('artery) Doppler'):]
                before = text[:start]
                after = tail
                columns = [
                    replacement.split('\n\n', 1)[0] + '\n\n' + str(layout['columns'][0]['heading']) + '\n' + str(layout['columns'][0]['verbatim']) + '\n',
                    str(layout['columns'][1]['heading']) + '\n' + str(layout['columns'][1]['verbatim']) + '\n\n' + str(layout['footnote']) + ' [reference 5]\n',
                ]
                parts = [("prefix", before), ("early", columns[0]), ("late", columns[1]), ("suffix", after)]
                parts = [(label, value) for label, value in parts if value]
                # ``matched`` holds the original dict objects; use identity
                # rather than equality so duplicate fragments cannot cause a
                # different occurrence to be replaced.
                index = next((i for i, candidate in enumerate(systems[arm])
                              if candidate is fragment), None)
                if index is None:
                    raise ValueError(f"table fragment disappeared for {case['question_id']}/{arm}")
                replacements = []
                for label, value in parts:
                    clone = dict(fragment, text=value)
                    if fragment.get('fragment_id'):
                        clone['fragment_id'] = f"{fragment['fragment_id']}:{label}"
                    replacements.append(clone)
                systems[arm][index:index + 1] = replacements
                changes.append(dict(audit[0], system=arm, split_columns=True, n_fragments=len(replacements)))
        case.pop('generation_messages_sha256', None)
    return result, changes

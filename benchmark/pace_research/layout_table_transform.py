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

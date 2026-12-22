"""Render a hash-bound review packet as a self-contained offline HTML document."""
from __future__ import annotations

import argparse
import gzip
import hashlib
import html
import json
from pathlib import Path
from typing import Any

from benchmark.pace_research.fragment_rank_review_validate import validate


def render(packet: dict[str, Any]) -> str:
    """Render frozen text only; all content is escaped and no scripts are used."""
    validate(packet, packet)
    h = html.escape
    chunks = [
        '<!doctype html><html lang="zh-CN"><head><meta charset="utf-8">',
        '<meta name="viewport" content="width=device-width, initial-scale=1">',
        '<title>PACE 证据对照审阅</title><style>',
        'body{font:16px/1.55 system-ui,sans-serif;margin:2rem auto;max-width:1100px;padding:0 1rem;color:#17212a}',
        'nav{columns:3}section{border-top:2px solid #99aab5;margin-top:2rem}details{margin:.7rem 0}',
        'pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f4f6f8;padding:1rem}',
        'code{font-size:.9em}.claim{margin:.35rem 0}.note{background:#fff6df;padding:1rem}',
        '@media(max-width:700px){nav{columns:1}}',
        '</style></head><body><h1>PACE 证据对照审阅</h1>',
        '<p class="note">本页只展示冻结证据，审阅结论需填写配套 CSV。词面命中不代表证据支持；所有审阅项初始为待处理。</p><nav><ul>',
    ]
    for n, row in enumerate(packet['questions'], 1):
        chunks.append(f'<li><a href="#q{n}">{h(row["question_id"])}</a></li>')
    chunks.append('</ul></nav>')
    for n, row in enumerate(packet['questions'], 1):
        chunks.append(f'<section id="q{n}"><h2>{h(row["question_id"])}</h2><p>{h(row["question"])}</p><h3>待审阅声明</h3><ol>')
        for claim in row['claims']:
            chunks.append(f'<li class="claim">{h(claim["text"])}</li>')
        chunks.append('</ol><h3>各方案选中的证据</h3>')
        for arm, items in row['contexts'].items():
            chunks.append(f'<details><summary><strong>{h(arm)}</strong> — {len(items)} 个片段</summary>')
            for item in items:
                label = f"E{item['index']} · {item['source_id']} · anchor {item['anchor_id']} · fragment {item.get('fragment_id') or '完整锚点'}"
                chunks.append(f'<h4>{h(label)}</h4><pre>{h(item["text"])}</pre>')
            chunks.append('</details>')
        chunks.append('</section>')
    chunks.append('</body></html>')
    return ''.join(chunks)


def run(original: Path, expected_sha256: str, output: Path) -> dict[str, Any]:
    data = original.read_bytes()
    if hashlib.sha256(data).hexdigest() != expected_sha256:
        raise ValueError('original packet hash mismatch')
    packet = json.loads(gzip.decompress(data))
    document = render(packet).encode('utf-8')
    with output.open('xb') as stream:
        stream.write(document)
    return {'questions': len(packet['questions']), 'html_sha256': hashlib.sha256(document).hexdigest(),
            'original_sha256': expected_sha256}


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--original', required=True, type=Path)
    parser.add_argument('--original-sha256', required=True)
    parser.add_argument('--out', required=True, type=Path)
    args = parser.parse_args()
    print(json.dumps(run(args.original, args.original_sha256, args.out)))

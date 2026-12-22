"""Synthetic offline probes for token-level BM25 attribution limitations."""
from __future__ import annotations

import argparse
import hashlib
import json
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(REPO_ROOT / "src"))

from prenatal_rag.retrieval.bm25 import Bm25Index, tokenize

CASES = (
    ('chinese_common_characters', '苹果是否成熟', '梨是否变质'),
    ('chinese_negation_removed', '不允许使用超声', '允许使用超声'),
    ('chinese_exact_text_control', '不允许使用超声', '不允许使用超声'),
    ('english_common_word', 'Is the apple ripe?', 'Is the pear rotten?'),
    ('no_shared_tokens_control', '苹果', '超声'),
)


def run(out: Path) -> dict:
    if out.exists():
        raise FileExistsError(out)
    rows = []
    for case_id, query, text in CASES:
        hits = Bm25Index.build([(1, 'synthetic', text)]).search(query, k=1)
        rows.append({'case_id': case_id, 'query': query, 'fragment': text,
                     'shared_tokens': sorted(set(tokenize(query)) & set(tokenize(text))),
                     'bm25_returned': bool(hits), 'bm25_score': hits[0].score if hits else None})
    sources = [Path(__file__), Path('src/prenatal_rag/retrieval/bm25.py')]
    result = {'artifact': 'pace-fragment-multilingual-bm25-probe',
              'status': 'completed_local_offline_probe', 'external_requests': 0,
              'input_sha256': {str(p): hashlib.sha256(p.read_bytes()).hexdigest() for p in sources},
              'design': 'One synthetic fragment per query; test whether fragment-level BM25 returns a token-overlap hit.',
              'rows': rows,
              'limitations': ['Hand-constructed examples are diagnostic, not a representative Chinese evaluation.',
                              'A lexical hit is neither evidence support nor contradiction; negation scope needs semantic evaluation.',
                              'These probes do not run vector retrieval, full RRF, generation, or publication gates.']}
    with out.open('x') as stream:
        json.dump(result, stream, ensure_ascii=False, indent=2)
        stream.write('\n')
    return result


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--out', required=True, type=Path)
    print(json.dumps(run(parser.parse_args().out), ensure_ascii=False))

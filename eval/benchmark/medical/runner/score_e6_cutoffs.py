"""Compare strict E6 sampling and evidence composition across logged cutoffs."""

from collections import Counter, defaultdict
from dataclasses import asdict
from hashlib import sha256
import json
from statistics import mean

from benchmark.medical.data_ops.corpus import build_base_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.evals.e6_reliability import _SEED, _completed_output
from benchmark.medical.runner.harness import RESULTS
from benchmark.medical.stats import mean_ci

_REPEATS = 3
_SAMPLE_GROUPS = 50


def _system_rows() -> tuple[dict[str, list[dict]], int]:
    questions = {(r.dataset, r.qid) for records in load_mirage().values() for r in records}
    questions.update(("medhopqa", r.qid) for r in load_medhopqa())
    systems = defaultdict(list)
    excluded = 0
    for eval_name in ("e1", "e3"):
        with (RESULTS / eval_name / f"{eval_name}_raw.jsonl").open(encoding="utf-8") as stream:
            for row in map(json.loads, stream):
                if (row["dataset"], row["qid"]) in questions and 0 <= row["repeat"] < _REPEATS:
                    systems[row["system"]].append(row)
                else:
                    excluded += 1
    return dict(systems), excluded


def score() -> dict:
    lengths = {chunk.chunk_id: len(chunk.text) for chunk in build_base_corpus()}
    by_system, excluded = _system_rows()
    systems = {}
    union_counts = Counter()
    for system, rows in sorted(by_system.items()):
        counts = defaultdict(Counter)
        eligible = defaultdict(list)
        answers = defaultdict(dict)
        for row in rows:
            if row["k"] not in (5, 10, 20):
                raise ValueError(f"Unexpected cutoff: {row['k']}")
            counts[row["k"]]["rows"] += 1
            counts[row["k"]]["failed"] += not _completed_output(row)
            counts[row["k"]]["abstained"] += _completed_output(row) and row["abstained"]
            if not _completed_output(row) or row["abstained"]:
                continue
            counts[row["k"]]["valid_answers"] += 1
            group = row["dataset"], row["qid"], row["k"]
            eligible[group].append(row)
            key = row["dataset"], row["qid"], row["repeat"]
            if row["k"] in answers[key]:
                raise ValueError(f"Duplicate answer row: {key}/k{row['k']}")
            answers[key][row["k"]] = row
        ranked = sorted(eligible, key=lambda key: sha256(json.dumps((_SEED, key)).encode()).digest())
        sample_groups = set(ranked[:_SAMPLE_GROUPS])
        union_counts.update(sample_groups)
        sample_cutoffs = Counter(key[2] for key in sample_groups)

        paired = {}
        for width in (10, 20):
            stats = []
            prefix_chars = []
            first_new_distinct = Counter()
            same_chunk_ids = []
            for by_k in (answers[key] for key in sorted(answers)):
                if 5 not in by_k or width not in by_k:
                    continue
                short, wide = by_k[5], by_k[width]
                wide5 = wide["context_ids"][:5]
                if len(wide5) != 5:
                    continue
                prefix = sum(lengths[x] for x in wide5)
                stats.append({
                    "exact_same_ordered_ids": float(wide5 == short["context_ids"]),
                    "prefix5_new_chunk_ids": len(set(wide5).difference(short["context_ids"])),
                    "wide_prefix_distinct_docs": len(set(wide["context_doc_ids"][:5])),
                })
                prefix_chars.append(prefix)
                first_new_distinct[wide["context_doc_ids"][0] not in short["context_doc_ids"]] += 1
                same_chunk_ids.append(len(set(wide["context_ids"]).intersection(short["context_ids"])))
            if stats:
                paired[str(width)] = {
                    "paired_valid_answer_rows": len(stats),
                    "same_ordered_first5_ids": sum(row["exact_same_ordered_ids"] for row in stats),
                    "mean_prefix5_new_chunk_ids": mean(row["prefix5_new_chunk_ids"] for row in stats),
                    "mean_first5_characters": asdict(mean_ci(prefix_chars)),
                    "mean_overlap_with_top5_chunk_ids": asdict(mean_ci(same_chunk_ids)),
                    "first_wide_document_not_in_top5_rows": first_new_distinct[True],
                    "mean_prefix5_distinct_documents": mean(row["wide_prefix_distinct_docs"] for row in stats),
                }
        systems[system] = {
            "total_scheduled_rows": len(rows),
            "rows_by_k": {str(k): dict(counts[k]) for k in sorted(counts)},
            "strict_seed_top50_cutoffs": {str(k): sample_cutoffs[k] for k in (5, 10, 20)},
            "repeat_lengths_in_eligible_groups": {str(k): n for k, n in sorted(Counter(len(items) for items in eligible.values()).items())},
            "valid_answer_cutoff_pairs": paired,
        }
    return {
        "scope": "scheduled MIRAGE/E1 and MedHopQA/E3 rows; valid non-abstained answers only for pairing",
        "strict_sampling_rule": f"independent sha256({repr(_SEED)}, dataset/qid/cutoff) ranking, first {_SAMPLE_GROUPS} per system",
        "selected_groups_are_not_system_matched": True,
        "pairing_rule": "same system, dataset, question and repeat; compare top-5 IDs with first five IDs in wider row",
        "composition_scope": "full logged chunks ordered by ID; original prompts are not reconstructed",
        "excluded_out_of_scope_rows": excluded,
        "systems": systems,
    }


if __name__ == "__main__":
    print(json.dumps(score(), indent=2))

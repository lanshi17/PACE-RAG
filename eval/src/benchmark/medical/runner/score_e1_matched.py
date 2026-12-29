"""Score historical E1 comparisons on identical question and repeat sets."""

from collections import defaultdict
from dataclasses import asdict
import json
from statistics import mean

from benchmark.medical.data_ops.datasets import load_mirage
from benchmark.medical.infra import TOP_KS
from benchmark.medical.runner.harness import RESULTS, _reusable
from benchmark.medical.stats import mean_ci, paired_bootstrap

_SOURCE = "e1/e1_raw.jsonl"
_SYSTEMS = ("bm25", "dense", "hybrid", "medrag", "lightrag", "ours")
_REPEATS = frozenset(range(3))


def _read_scores(scope: dict[str, set[str]]) -> dict:
    groups = defaultdict(lambda: defaultdict(dict))
    with (RESULTS / _SOURCE).open(encoding="utf-8") as stream:
        for row in map(json.loads, stream):
            system, dataset, k, qid, repeat = (row[key] for key in ("system", "dataset", "k", "qid", "repeat"))
            if (system not in _SYSTEMS or k not in TOP_KS or qid not in scope.get(dataset, ())
                    or repeat not in _REPEATS):
                continue
            attempts = groups[system, dataset, k][qid]
            if repeat in attempts:
                raise ValueError(f"Duplicate E1 attempt: {system}/{dataset}/{qid}/k{k}/r{repeat}")
            if not _reusable(row):
                attempts[repeat] = None
                continue
            acc = row["acc"]
            if not (acc == row["em"] == row["f1"] and acc in (0, 1)) or (row["abstained"] and acc != 0):
                raise ValueError(f"Unexpected E1 choice metric or abstention score on {system}/{qid}/k{k}")
            attempts[repeat] = float(acc)
    return {key: {qid: mean(attempts.values()) for qid, attempts in records.items()
                  if attempts.keys() == _REPEATS and None not in attempts.values()}
            for key, records in groups.items()}


def score() -> dict:
    scope = {name: {rec.qid for rec in records} for name, records in load_mirage().items()}
    scores = _read_scores(scope)
    top5 = {}
    within_system = {}
    for dataset, qids in sorted(scope.items()):
        top5_scores = {system: scores.get((system, dataset, 5), {}) for system in _SYSTEMS}
        matched = sorted(qids.intersection(*(values.keys() for values in top5_scores.values())))
        if not matched:
            raise ValueError(f"No complete matched top-5 questions in {dataset}")
        aligned = {system: [values[qid] for qid in matched] for system, values in top5_scores.items()}
        top5[dataset] = {
            "target_questions": len(qids), "matched_questions": len(matched),
            "excluded_qids": sorted(qids.difference(matched)),
            "systems": {system: asdict(mean_ci(values)) for system, values in aligned.items()},
            "paired_ours_minus_baseline": {system: paired_bootstrap(aligned["ours"], values)
                                           for system, values in aligned.items() if system != "ours"},
        }
        for system in _SYSTEMS:
            series = {k: scores.get((system, dataset, k), {}) for k in TOP_KS}
            # A partially logged wider cell is not a cutoff comparison. For a narrow-cell
            # failure, align the wider scores to the same set of complete questions.
            if any(series[k].keys() != qids for k in (10, 20)):
                continue
            common = sorted(series[5])
            if not common:
                continue
            by_k = {k: [values[qid] for qid in common] for k, values in series.items()}
            within_system[f"{system}|{dataset}"] = {
                "target_questions": len(qids), "matched_questions": len(common),
                "estimates": {str(k): asdict(mean_ci(values)) for k, values in by_k.items()},
                "paired_cutoff_differences": {f"{large}-{small}": paired_bootstrap(by_k[large], by_k[small])
                                              for large, small in ((10, 5), (20, 5), (20, 10))},
            }
    return {"source": _SOURCE, "protocol": "historical local-MedCPT generation", "repeats": len(_REPEATS),
            "metrics": "Accuracy, exact match and token F1 coincide on every valid choice row in this scope",
            "selection": "Require all three valid repeats; errors excluded, abstentions scored zero. Within-system comparisons require every wider attempt to be valid before matching to top-5.",
            "intervals": "Question bootstrap, paired on question ID; nominal 95% without multiple-comparison correction",
            "matched_top5": top5, "within_system_cutoff": within_system}


if __name__ == "__main__":
    print(json.dumps(score(), indent=2))

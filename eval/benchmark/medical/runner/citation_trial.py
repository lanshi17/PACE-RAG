"""Fixed-answer paired test of local citation methods. Never used for publication."""

from __future__ import annotations

import argparse
from collections import Counter, defaultdict
from hashlib import file_digest, sha256
import json
import math
from pathlib import Path
import random
import re

import numpy as np

from benchmark.medical.data_ops.corpus import qa_corpus
from benchmark.medical.data_ops.datasets import load_medhopqa, load_mirage
from benchmark.medical.infra import CACHE_ROOT
from benchmark.medical.retrievers.base import CorpusIndex
from benchmark.medical.runner.harness import RESULTS, _reusable
from benchmark.medical.runner.replay_native_qa import legacy_reason
from prenatal_rag.application.decision import (
    Abstained,
    CitedChoice,
    ExamChoice,
    Failed,
    Fallback,
    parse_choice,
    resolve_exam,
)

OUT = RESULTS / "citation_trial"
WORK = CACHE_ROOT / "citation_trial"
PLAN = json.loads((OUT / "plan.json").read_text())
MODEL = Path.home() / ".cache/huggingface/hub/models--Qwen--Qwen3-Reranker-0.6B"
RAW = RESULTS / "e7/e7_raw.jsonl"


def digest(data):
    return sha256(
        json.dumps(data, ensure_ascii=False, sort_keys=True).encode()
    ).hexdigest()


def checksum(path):
    with path.open("rb") as stream:
        return file_digest(stream, "sha256").hexdigest()


def save(path, obj):
    path.parent.mkdir(exist_ok=True, parents=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(
        json.dumps(obj, indent=2, ensure_ascii=False, allow_nan=False) + "\n"
    )
    tmp.replace(path)


def sample():
    datasets = {**load_mirage(), "medhopqa": load_medhopqa()}
    rng = random.Random(PLAN["seed"])
    records = {}
    for name in sorted(datasets):
        by_id = {q.qid: q for q in datasets[name]}
        if len(by_id) != len(datasets[name]):
            raise ValueError("Duplicate question")
        for qid in rng.sample(sorted(by_id), PLAN["per_dataset"]):
            records[name, qid] = by_id[qid]
    if len({qid for _, qid in records}) != len(records):
        raise ValueError("Ambiguous qid across datasets")
    return records


def bind(q, rows):
    base, a, b = (
        rows[key] for key in [("ours_full", 0), ("ours_no_m4", 0), ("ours_no_m4", 1)]
    )
    ids = base["context_ids"]
    for r in (base, a, b):
        if (
            not _reusable(r)
            or r["context_ids"] != ids
            or len(ids) != 5
            or len(set(ids)) != 5
            or r["gold"] != q.answer
            or r["meta"]["conflict_pairs"] != base["meta"]["conflict_pairs"]
        ):
            raise ValueError(f"Unpaired or failed attempt {q.qid}")
    keys = tuple(q.choices)
    primary = parse_choice(base["answer_text"], keys, ids, require_citations=True)
    if base["abstained"]:
        if not isinstance(primary, Abstained):
            raise ValueError("Unreproducible abstention")
        primary = Abstained(legacy_reason(base))
    elif not isinstance(primary, CitedChoice) or primary.choice != base["choice"]:
        raise ValueError("Cannot reconstruct Full")
    votes = iter([a["answer_text"], b["answer_text"]])
    answer = resolve_exam(
        primary,
        fallback=Fallback.AGREE_TWO,
        conflict=bool(base["meta"]["conflict_pairs"]),
        keys=keys,
        generate_choice=lambda: next(votes),
    )
    if isinstance(answer, Failed):
        raise ValueError(f"Invalid completion {q.qid}")
    choice = answer.choice if isinstance(answer, (CitedChoice, ExamChoice)) else ""
    return dict(
        dataset=q.dataset,
        qid=q.qid,
        question=q.question,
        choice=choice,
        proposed=q.choices.get(choice, ""),
        native=type(answer).__name__,
        ids=ids,
        cited=list(answer.citations) if isinstance(answer, CitedChoice) else [],
    )


def prepare():
    selected = sample()
    cases = bind_cases(selected)
    save(
        OUT / "sample.json",
        dict(
            plan=digest(PLAN),
            source=checksum(RAW),
            cases_sha256=digest(cases),
            ids=list(selected),
        ),
    )
    save(WORK / "cases.json", cases)


def bind_cases(selected):
    rows = defaultdict(dict)
    with RAW.open() as stream:
        for row in map(json.loads, stream):
            key, arm = (row["dataset"], row["qid"]), (row["ablation"], row["repeat"])
            if (
                key not in selected
                or row["k"] != 5
                or arm not in (("ours_full", 0), ("ours_no_m4", 0), ("ours_no_m4", 1))
            ):
                continue
            if arm in rows[key]:
                raise ValueError("Duplicate E7 attempt")
            rows[key][arm] = row
    return [bind(q, rows[key]) for key, q in selected.items()]


def books():
    retrieve_books(load_cases())


def retrieve_books(cases):
    chunks = [
        chunk for chunk in qa_corpus(textbooks=True) if chunk.source == "textbook"
    ]
    index = CorpusIndex(chunks, cache_tag="trial-books")
    provenance = digest([(chunk.chunk_id, digest(chunk.text)) for chunk in chunks])
    for i, case in enumerate(cases):
        if case["native"] != "ExamChoice":
            continue
        query = case["question"] + " " + case["proposed"]
        target = WORK / "books" / f"{digest(case)}.json"
        if target.exists() and json.loads(target.read_text())["corpus"] == provenance:
            continue
        hits = index.bm25_retrieve(query, 5)
        save(
            target,
            {"corpus": provenance, "hits": [[hit.chunk_id, hit.text] for hit in hits]},
        )
        if i % 10 == 0:
            print(i, flush=True)


def load_cases():
    manifest = json.loads((OUT / "sample.json").read_text())
    cases = json.loads((WORK / "cases.json").read_text())
    if manifest["cases_sha256"] != digest(cases) or manifest["plan"] != digest(PLAN):
        raise ValueError("Sample or plan drift")
    return cases


STOP = set(
    """the and for this that those these with from where who whom how which what when why into
            have had has can are was were will would should may does did its she his her their they most
            following patient presents year old case associated about during after before there best likely
            than one more commonly less only all except not yes maybe given appropriate correct true false
            between being seen used also such other some any""".split()
)


def terms(s):
    return {
        w
        for w in re.findall(r"[a-z]+[a-z0-9]*|\d+(?:\.\d+)?", s.lower())
        if (len(w) >= 3 or w[0].isdigit()) and w not in STOP
    }


def extract(question, proposed, cid, text):
    q, a = terms(question), terms(proposed)
    numbers = {t for t in a if t[0].isdigit()}
    negative = re.search(
        r"\b(?:not|except|least|incorrect|false|unlikely)\b", question, re.I
    )
    boundaries = (
        [0] + [m.end() for m in re.finditer(r"(?<=[.!?])\s+", text)] + [len(text)]
    )
    spans = []
    for i, start in enumerate(boundaries[:-1]):
        for end in boundaries[i + 1 : i + 3]:
            quote = text[start:end].rstrip()
            if not quote:
                continue
            words = terms(quote)
            nq, na = len(words & q), len(words & a)
            score = nq / max(1, len(q)) + na / max(1, len(a))
            passes = bool(
                a
                and q
                and not negative
                and nq >= min(len(q), 2)
                and 2 * na >= len(a)
                and numbers <= words
            )
            spans.append(
                dict(
                    cid=cid,
                    start=start,
                    end=start + len(quote),
                    quote=quote,
                    overlap=score,
                    eligible=passes,
                )
            )
    return max(spans, key=lambda s: (s["overlap"], -len(s["quote"])))


def candidates(cases):
    base = {c.chunk_id: c.text for c in qa_corpus(textbooks=False)}
    rows = {}
    for case in cases:
        if case["native"] != "ExamChoice":
            continue
        # E7 local packing uses 4 chars/token and 8 tokens per label.
        docs = [(cid, base[cid]) for cid in case["ids"]]
        if sum(max(1, len(t) // 4) + 8 for _, t in docs) > 8192:
            raise ValueError("Cannot reconstruct truncated passage")
        books = json.loads((WORK / "books" / f"{digest(case)}.json").read_text())[
            "hits"
        ]
        if len(books) != 5 or len({cid for cid, _ in docs + books}) != 10:
            raise ValueError("Missing or duplicate candidates")
        rows[case["qid"]] = [
            extract(case["question"], case["proposed"], cid, text)
            for cid, text in docs + books
        ]
    return rows


def prompt(case, span):
    return (
        "<|im_start|>system\nJudge whether the Document meets the requirements based on the Query and "
        'the Instruct provided. Note that the answer can only be "yes" or "no".<|im_end|>\n'
        "<|im_start|>user\n<Instruct>: Does the passage directly support the proposed answer to the "
        "medical question? Mere topic similarity, contradictions and insufficient evidence do not count.\n"
        f"<Query>: {case['question']}\nProposed answer: {case['proposed']}\n<Document>: {span['quote']}"
        "<|im_end|>\n<|im_start|>assistant\n<think>\n\n</think>\n\n"
    )


def infer():
    cases = load_cases()
    score_candidates(cases, candidates(cases), WORK, OUT)


def score_candidates(cases, rows, work, out):
    import torch
    from transformers import AutoModelForCausalLM, AutoTokenizer

    torch.set_num_threads(8)
    weights = checksum(MODEL / "model.safetensors")
    tokenizer = AutoTokenizer.from_pretrained(
        MODEL, padding_side="left", local_files_only=True
    )
    model = AutoModelForCausalLM.from_pretrained(
        MODEL, dtype=torch.float32, local_files_only=True
    ).eval()
    yes, no = tokenizer.convert_tokens_to_ids(["yes", "no"])
    if yes == no:
        raise ValueError("Label token error")
    tasks = []
    for case in cases:
        for span in rows.get(case["qid"], []):
            text = prompt(case, span)
            key = digest([weights, text])
            path = work / "logits" / f"{key}.json"
            tasks.append((text, path, span))
    tasks.sort(key=lambda task: len(task[0]))
    # Identical prompts can come from overlapping chunks. Always use the
    # last occurrence's batch for each cache entry, including on resume.
    # Changing padding between batches can perturb float32 tie breaking.
    last = {path: i for i, (_, path, _) in enumerate(tasks)}
    missing = {path for path in last if not path.exists()}
    print("uncached prompts", len(missing), flush=True)
    for start in range(0, len(tasks), 8):
        batch = tasks[start : start + 8]
        if not any(
            path in missing and last[path] == start + j
            for j, (_, path, _) in enumerate(batch)
        ):
            continue
        inputs = tokenizer(
            [s for s, _, _ in batch],
            padding=True,
            return_tensors="pt",
            add_special_tokens=False,
        )
        with torch.inference_mode():
            logits = model(**inputs, use_cache=False, logits_to_keep=1).logits[:, -1, :]
        gaps = (logits[:, yes] - logits[:, no]).tolist()
        for j, (_, path, _) in enumerate(batch):
            if path in missing and last[path] == start + j:
                save(path, gaps[j])
        if start % 80 == 0:
            print(start, len(tasks), flush=True)
    for _, path, span in tasks:
        span["gap"] = json.loads(path.read_text())
    save(work / "spans.json", rows)
    save(
        out / "inference.json",
        {
            "model": MODEL.name,
            "weights_sha256": weights,
            "prompt_template": prompt(
                {"question": "{q}", "proposed": "{answer}"}, {"quote": "{span}"}
            ),
            "cases_sha256": digest(cases),
            "rows_sha256": digest(rows),
            "pair_count": sum(map(len, rows.values())),
            "unique_prompts": len(last),
            "torch": torch.__version__,
            "device": "cpu",
            "dtype": "float32",
            "fine_tuned": False,
        },
    )


def select(spans, arm):
    if arm == "native":
        return None
    if arm not in {"model", "rules", "hybrid"}:
        raise ValueError("Unknown method")
    eligible = [
        s
        for s in spans
        if (arm == "model" or s["eligible"]) and (arm == "rules" or s["gap"] >= 0)
    ]
    return max(
        eligible, key=lambda s: s["overlap" if arm == "rules" else "gap"], default=None
    )


def load_predictions(cases):
    rows = json.loads((WORK / "spans.json").read_text())
    info = json.loads((OUT / "inference.json").read_text())
    if info["cases_sha256"] != digest(cases) or info["rows_sha256"] != digest(rows):
        raise ValueError("Changed predictions")
    return rows


def packet():
    cases = load_cases()
    rows = load_predictions(cases)
    source = {c.chunk_id: c.text for c in qa_corpus(textbooks=True)}
    blind, assignment = {}, []
    for case in cases:
        links = {}
        for pool, k in (("original", 5), ("plus_textbooks", 10)):
            for arm in PLAN["arms"]:
                if case["cited"]:
                    refs = [(cid, 0, len(source[cid])) for cid in case["cited"]]
                    evidence = [source[cid] for cid in case["cited"]]
                elif case["native"] == "ExamChoice":
                    s = select(rows[case["qid"]][:k], arm)
                    if s is None:
                        continue
                    refs = [(s["cid"], s["start"], s["end"])]
                    if source[s["cid"]][s["start"] : s["end"]] != s["quote"]:
                        raise ValueError("Unbound quote")
                    evidence = [s["quote"]]
                else:
                    continue
                item = [case["question"], case["proposed"], evidence]
                key = digest(item)
                blind[key] = item
                links[f"{pool}/{arm}"] = dict(key=key, refs=refs)
        assignment.append(dict(qid=case["qid"], choice=case["choice"], links=links))
    save(WORK / "blind.json", dict(sorted(blind.items())))
    save(OUT / "bindings.json", assignment)
    print(len(blind), "distinct bundles for review")


def show(start, end):
    rows = json.loads((WORK / "blind.json").read_text())
    for i, (q, a, docs) in enumerate(rows.values()):
        if start <= i < end:
            print(f"\n{i} {q} => {a}\n" + "\n--\n".join(docs))


def paired(delta, strata):
    gain = delta.count(1)
    loss = delta.count(-1)
    n = gain + loss
    exact = min(
        1.0, 2 * sum(math.comb(n, i) for i in range(min(gain, loss) + 1)) / 2**n
    )
    rng = np.random.default_rng(PLAN["seed"])
    boot = np.zeros(10000)
    for ds in sorted(set(strata)):
        values = [v for v, s in zip(delta, strata, strict=True) if s == ds]
        boot += rng.choice(values, (len(boot), len(values))).sum(axis=1)
    return {
        "gains": gain,
        "losses": loss,
        "difference": sum(delta) / len(delta),
        "ci95": np.percentile(boot / len(delta), [2.5, 97.5]).tolist(),
        "mcnemar": exact,
    }


def compare(rows):
    summary = {}
    for pool in PLAN["pools"]:
        arms, contrasts, scores = {}, {}, {}
        for arm in PLAN["arms"]:
            statuses = [r["labels"][f"{pool}/{arm}"] for r in rows]
            scores[arm] = [
                int(r["correct"] and label == "support")
                for r, label in zip(rows, statuses, strict=True)
            ]
            cited = sum(bool(label) for label in statuses)
            supported = statuses.count("support")
            arms[arm] = dict(
                cited=cited,
                supported=supported,
                unsupported=cited - supported,
                supported_correct=sum(scores[arm]),
                support_fraction=supported / cited if cited else None,
                per_dataset={
                    name: sum(
                        v
                        for v, r in zip(scores[arm], rows, strict=True)
                        if r["dataset"] == name
                    )
                    for name in sorted({r["dataset"] for r in rows})
                },
            )
        for arm in ["native", "rules", "model"]:
            delta = [a - b for a, b in zip(scores["hybrid"], scores[arm], strict=True)]
            contrasts[arm] = paired(delta, [r["dataset"] for r in rows])
        prior = 0
        for i, stats in enumerate(
            sorted(contrasts.values(), key=lambda s: s["mcnemar"])
        ):
            prior = max(prior, min(1, (len(contrasts) - i) * stats["mcnemar"]))
            stats["holm"] = prior
        summary[pool] = {"arms": arms, "hybrid_minus": contrasts}
    return dict(
        n=len(rows),
        answered=sum(r["answered"] for r in rows),
        correct=sum(r["correct"] for r in rows),
        **summary,
    )


def equal_budget(rows):
    """Post hoc sensitivity analysis at the smallest observed addition count."""
    ranked = {}
    for arm in ("rules", "model", "hybrid"):
        key = f"plus_textbooks/{arm}"
        ranked[arm] = sorted(
            (r for r in rows if key in r["rank"]),
            key=lambda r: (-r["rank"][key], r["qid"]),
        )
    limit = min(map(len, ranked.values()))
    return {
        "budget": limit,
        "supported_correct": {
            arm: sum(
                r["correct"] and r["labels"][f"plus_textbooks/{arm}"] == "support"
                for r in group[:limit]
            )
            for arm, group in ranked.items()
        },
    }


def summarize(rows):
    additions = [r for r in rows if r["native"] == "ExamChoice"]
    return {
        "review": "one assistant, option-level support, arm and gold masked, no expert adjudication",
        "all": compare(rows),
        "unique_stems": compare([r for r in rows if not r["duplicate"]]),
        "additions_only": compare(additions),
        "added_labels": {
            key: dict(Counter(r["labels"][key] for r in additions if r["labels"][key]))
            for key in rows[0]["labels"]
        },
        "post_hoc_equal_budget": equal_budget(additions),
    }


def score():
    cases = load_cases()
    selected = sample()
    manifest = json.loads((OUT / "sample.json").read_text())
    if manifest["source"] != checksum(RAW) or list(map(tuple, manifest["ids"])) != list(
        selected
    ):
        raise ValueError("E7 or sample changed")
    bindings = json.loads((OUT / "bindings.json").read_text())
    reviews = json.loads((OUT / "reviews.json").read_text())
    required = {v["key"] for b in bindings for v in b["links"].values()}
    if set(reviews) != required or not set(reviews.values()) <= {
        "support",
        "partial",
        "irrelevant",
        "contradict",
    }:
        raise ValueError("Incomplete or invalid review")
    predictions = load_predictions(cases)
    rows = []
    seen = set()
    for case, b in zip(cases, bindings, strict=True):
        if case["qid"] != b["qid"] or b["choice"] != case["choice"]:
            raise ValueError("Mismatched answers")
        q = selected[case["dataset"], case["qid"]]
        labels = {}
        rank = {}
        for pool, k in (("original", 5), ("plus_textbooks", 10)):
            for arm in PLAN["arms"]:
                key = f"{pool}/{arm}"
                link = b["links"].get(key)
                if case["native"] == "ExamChoice":
                    span = select(predictions[q.qid][:k], arm)
                    if span is not None:
                        expected = dict(
                            key=digest([q.question, case["proposed"], [span["quote"]]]),
                            refs=[[span["cid"], span["start"], span["end"]]],
                        )
                        if link != expected:
                            raise ValueError("Citation selection mismatch")
                        rank[key] = span["overlap" if arm == "rules" else "gap"]
                    elif link:
                        raise ValueError("Unexpected citation")
                elif case["cited"]:
                    if (
                        not link
                        or link != b["links"]["original/native"]
                        or [ref[0] for ref in link["refs"]] != case["cited"]
                    ):
                        raise ValueError("Changed native citation")
                elif link:
                    raise ValueError("Citation on an abstention")
                labels[key] = reviews[link["key"]] if link else ""
        rows.append(
            dict(
                dataset=q.dataset,
                qid=q.qid,
                answered=bool(case["choice"]),
                correct=case["choice"] == q.answer,
                native=case["native"],
                rank=rank,
                labels=labels,
                duplicate=q.question in seen,
            )
        )
        seen.add(q.question)
    save(OUT / "outcomes.json", rows)
    save(OUT / "summary.json", summarize(rows))


def verify():
    """Reproduce the statistics without model weights, original corpus or E7 cache."""
    rows = json.loads((OUT / "outcomes.json").read_text())
    manifest = json.loads((OUT / "sample.json").read_text())
    if manifest["plan"] != digest(PLAN) or manifest["ids"] != [
        [r["dataset"], r["qid"]] for r in rows
    ]:
        raise ValueError("Sample mismatch")
    bindings = json.loads((OUT / "bindings.json").read_text())
    reviews = json.loads((OUT / "reviews.json").read_text())
    for r, b in zip(rows, bindings, strict=True):
        if r["qid"] != b["qid"] or r["answered"] != bool(b["choice"]):
            raise ValueError("Answer mismatch")
        if {k: v for k, v in r["labels"].items() if v} != {
            k: reviews[v["key"]] for k, v in b["links"].items()
        }:
            raise ValueError("Review mismatch")
    if summarize(rows) != json.loads((OUT / "summary.json").read_text()):
        raise ValueError("Summary mismatch")
    print(f"Verified {len(rows)} cases and {len(reviews)} reviews")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    stages = {
        "prepare": prepare,
        "books": books,
        "infer": infer,
        "packet": packet,
        "score": score,
        "verify": verify,
    }
    parser.add_argument("stage", choices=stages)
    parser.add_argument("--show", nargs=2, type=int)
    args = parser.parse_args()
    if args.show:
        show(*args.show)
    else:
        stages[args.stage]()

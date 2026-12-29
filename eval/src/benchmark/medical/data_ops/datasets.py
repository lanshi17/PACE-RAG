"""Dataset loaders for the medical RAG benchmark.

Normalizes every dataset into a common QA record schema so systems and
evaluators are dataset-agnostic.

Common QA record:
    qid, question, choices (dict letter->text or list), answer (letter or text),
    answer_text, context (str, may be empty), dataset, meta (dict)
"""

from __future__ import annotations

import json
import random
import xml.etree.ElementTree as ET
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pandas as pd

from benchmark.medical.infra import REPO_ROOT

DATA_ROOT = REPO_ROOT / "eval" / "src" / "benchmark" / "data" / "medical"


@dataclass
class QARecord:
    qid: str
    question: str
    choices: dict[str, str]
    answer: str          # gold letter (A/B/...) or free-text gold
    answer_text: str
    context: str = ""
    dataset: str = ""
    meta: dict[str, Any] = field(default_factory=dict)


# Fixed paper-scale sample sizes (seed=0 for reproducibility).
SAMPLE_SIZES = {
    "medqa": 500,
    "medmcqa": 500,
    "pubmedqa": 500,   # labeled has exactly 1000; use 500 test split
    "mmlu_med": -1,    # all (~1088)
    "medhopqa": -1,    # all dev (342)
}
SEED = 0

# Active E1 external-QA scope. The four saturated/unused MIRAGE subsets remain
# readable for historical analysis and E2 BioASQ retrieval, but are excluded
# from default MIRAGE loading and new E1 runs.
ACTIVE_MIRAGE_DATASETS = ("medqa",)
OUT_OF_SCOPE_MIRAGE_DATASETS = {
    "medmcqa": "almost-saturated multiple-choice scope; removed from active E1",
    "mmlu_med": "historical baseline panel rounds to ~0.95; removed from active E1",
    "pubmedqa": "almost-saturated MIRAGE subset; corpus source retained, E1 scope removed",
    "bioasq": "BioASQ retrieval remains active in E2; BioASQ QA removed from active E1",
}


def _sample(df: pd.DataFrame, n: int, seed: int = SEED) -> pd.DataFrame:
    if n < 0 or len(df) <= n:
        return df.reset_index(drop=True)
    return df.sample(n=n, random_state=seed).reset_index(drop=True)


def load_medqa(n: int = SAMPLE_SIZES["medqa"]) -> list[QARecord]:
    df = pd.read_parquet(DATA_ROOT / "medqa" / "test.parquet")
    df = _sample(df, n)
    out = []
    for i, r in df.iterrows():
        opts = dict(r["options"])
        idx = str(r["answer_idx"])
        out.append(QARecord(
            qid=f"medqa-{i}", question=str(r["question"]), choices=opts,
            answer=idx, answer_text=opts.get(idx, ""), dataset="medqa",
        ))
    return out


def load_medmcqa(n: int = SAMPLE_SIZES["medmcqa"]) -> list[QARecord]:
    df = pd.read_parquet(DATA_ROOT / "medmcqa" / "validation.parquet")
    df = _sample(df, n)
    letters = ["A", "B", "C", "D"]
    out = []
    for i, r in df.iterrows():
        texts = [str(r["opa"]), str(r["opb"]), str(r["opc"]), str(r["opd"])]
        opts = dict(zip(letters, texts))
        cop = int(r["cop"])
        idx = letters[cop] if 0 <= cop < 4 else "A"
        out.append(QARecord(
            qid=f"medmcqa-{i}", question=str(r["question"]), choices=opts,
            answer=idx, answer_text=opts.get(idx, ""), dataset="medmcqa",
        ))
    return out


def load_pubmedqa(n: int = SAMPLE_SIZES["pubmedqa"]) -> list[QARecord]:
    df = pd.read_parquet(DATA_ROOT / "pubmedqa" / "pqa_labeled.parquet")
    df = _sample(df, n)
    out = []
    for i, r in df.iterrows():
        ctx = r["context"]
        ctx_text = " ".join(ctx["contexts"]) if isinstance(ctx, dict) else str(ctx)
        decision = str(r["final_decision"]).lower()
        out.append(QARecord(
            qid=f"pubmedqa-{i}", question=str(r["question"]),
            choices={"yes": "yes", "no": "no", "maybe": "maybe"},
            answer=decision, answer_text=decision, context=ctx_text,
            dataset="pubmedqa",
            meta={"long_answer": str(r["long_answer"])},
        ))
    return out


MMLU_SUBJECTS = [
    "anatomy", "clinical_knowledge", "college_biology",
    "college_medicine", "medical_genetics", "professional_medicine",
]


def load_mmlu_med(n: int = SAMPLE_SIZES["mmlu_med"]) -> list[QARecord]:
    letters = ["A", "B", "C", "D"]
    frames = []
    for sub in MMLU_SUBJECTS:
        p = DATA_ROOT / "mmlu" / sub / "test.parquet"
        if p.exists():
            d = pd.read_parquet(p)
            d["subject_name"] = sub
            frames.append(d)
    df = pd.concat(frames, ignore_index=True)
    df = _sample(df, n)
    out = []
    for i, r in df.iterrows():
        choices = list(r["choices"])
        opts = dict(zip(letters, [str(c) for c in choices]))
        ans = int(r["answer"])
        idx = letters[ans] if 0 <= ans < len(letters) else "A"
        out.append(QARecord(
            qid=f"mmlu-{r['subject_name']}-{i}", question=str(r["question"]),
            choices=opts, answer=idx, answer_text=opts.get(idx, ""),
            dataset="mmlu_med", meta={"subject": str(r["subject_name"])},
        ))
    return out


def load_bioasq(n: int = -1) -> list[QARecord]:
    """Load MIRAGE BioASQ-Y/N (618 yes/no questions) from the authoritative
    benchmark.json. Binary yes/no answers presented as A=yes, B=no."""
    import ast
    path = DATA_ROOT / "mirage_benchmark.json"
    data = json.loads(path.read_text(encoding="utf-8"))["bioasq"]
    out = []
    for i, (qkey, item) in enumerate(sorted(data.items())):
        # options stored as a python-dict string {'A': 'yes', 'B': 'no'}
        raw_opts = item.get("options", {})
        if isinstance(raw_opts, str):
            try:
                raw_opts = ast.literal_eval(raw_opts)
            except (ValueError, SyntaxError):
                raw_opts = {"A": "yes", "B": "no"}
        opts = {str(k): str(v) for k, v in raw_opts.items()}
        ans = str(item.get("answer", ""))
        out.append(QARecord(
            qid=f"bioasq-{qkey}", question=str(item["question"]),
            choices=opts, answer=ans, answer_text=opts.get(ans, ""),
            dataset="bioasq", meta={"pmid": str(item.get("PMID", ""))},
        ))
    if 0 < n < len(out):
        out = out[:n]
    return out

def load_medhopqa(split: str = "validation") -> list[QARecord]:
    df = pd.read_parquet(DATA_ROOT / "medhopqa" / f"{split}.parquet")
    out = []
    for i, r in df.iterrows():
        choices = [str(c) for c in r["choices"]]
        # Present options lettered A/B/... so the model answers a letter, but keep
        # the drug-id mapping so accuracy is measured against the correct drug id.
        letters = "ABCDEFGHIJKLMNOPQRSTUVWXYZ"
        opts = {letters[j]: c for j, c in enumerate(choices)}
        raw_answer = r["answer"]
        if isinstance(raw_answer, str):
            answers = [raw_answer]
        else:
            answers = [str(a) for a in raw_answer]
        gold_drug = answers[0]
        # map the gold drug id to its letter; fall back to the drug id itself
        gold_letter = next((ltr for ltr, drug in opts.items() if drug == gold_drug), gold_drug)
        out.append(QARecord(
            qid=str(r["question_id"]), question=str(r["question"]),
            choices=opts, answer=gold_letter, answer_text=gold_drug,
            context=str(r["context"]), dataset="medhopqa",
            meta={"all_answers": answers, "type": str(r["type"]),
                  "gold_drug_id": gold_drug},
        ))
    return out



def load_mirage(
    split_sizes: dict[str, int] | None = None, *, include_historical: bool = False,
) -> dict[str, list[QARecord]]:
    """Load the active external-QA panel, or the archival five-subset MIRAGE panel."""
    sizes = split_sizes or SAMPLE_SIZES
    active = {
        "medqa": load_medqa(sizes.get("medqa", SAMPLE_SIZES["medqa"])),
    }
    if not include_historical:
        return active
    return {
        **active,
        "medmcqa": load_medmcqa(sizes.get("medmcqa", SAMPLE_SIZES["medmcqa"])),
        "mmlu_med": load_mmlu_med(sizes.get("mmlu_med", SAMPLE_SIZES["mmlu_med"])),
        "pubmedqa": load_pubmedqa(sizes.get("pubmedqa", SAMPLE_SIZES["pubmedqa"])),
        "bioasq": load_bioasq(sizes.get("bioasq", SAMPLE_SIZES.get("bioasq", -1))),
    }


# --- TREC-COVID ------------------------------------------------------------

def load_trec_covid_topics() -> list[dict[str, str]]:
    path = DATA_ROOT / "trec_covid" / "topics-rnd5.xml"
    tree = ET.parse(path)
    topics = []
    for t in tree.getroot().findall("topic"):
        topics.append({
            "number": t.get("number", ""),
            "query": (t.findtext("query") or "").strip(),
            "question": (t.findtext("question") or "").strip(),
            "narrative": (t.findtext("narrative") or "").strip(),
        })
    return topics


def load_trec_covid_qrels() -> dict[str, dict[str, int]]:
    """TREC-COVID Complete cumulative judgments for the July 16 corpus."""
    path = DATA_ROOT / "trec_covid" / "qrels-covid_d5_j0.5-5.txt"
    qrels: dict[str, dict[str, int]] = {}
    with path.open(encoding="utf-8") as handle:
        for line in handle:
            topic, _, docid, rel = line.split()
            grade = int(rel)
            judgments = qrels.setdefault(topic, {})
            if grade not in (-1, 0, 1, 2) or docid in judgments:
                raise ValueError(f"Invalid TREC-COVID judgment for {topic}/{docid}: {rel}")
            # Unjudged documents (-1) have zero gain, like absent qrels.
            judgments[docid] = max(0, grade)
    return qrels


def load_trec_covid_docids() -> set[str]:
    """Official CORD-UID universe of TREC-COVID Complete."""
    path = DATA_ROOT / "trec_covid" / "docids-rnd5.txt"
    return set(path.read_text(encoding="utf-8").split())


if __name__ == "__main__":
    for name, recs in load_mirage().items():
        print(name, len(recs), "eg:", recs[0].question[:60], "| ans:", recs[0].answer)
    mh = load_medhopqa()
    print("medhopqa", len(mh), "eg:", mh[0].question[:60])
    print("trec topics", len(load_trec_covid_topics()))
    print("trec qrels topics", len(load_trec_covid_qrels()))

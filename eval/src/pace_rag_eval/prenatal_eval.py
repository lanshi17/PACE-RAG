"""PACE-RAG experiment integration for EvalKit.

Thin component adapters over the repository's own evaluation code:

- dataset: manifest-verified prenatal QA dataset (default ``prenatal-qa-unified62-seed42``);
- target: offline PACE evidence-selection arm over the frozen R0 retrieval snapshot;
- evaluator/metrics: retrieval-layer metrics from ``benchmark.evaluation.scoring`` plus
  the offline comparison's gold-source recall and budget compliance.

No model, embedding, or network calls are made by this module.
"""

from __future__ import annotations

import contextlib
import io
import json
import sys
from collections.abc import Mapping
from functools import lru_cache
from pathlib import Path
from typing import Any

REPO_ROOT = Path(__file__).resolve().parents[3]
EVAL_ROOT = REPO_ROOT / "eval"
SRC_ROOT = EVAL_ROOT / "src"
for _path in (SRC_ROOT, REPO_ROOT, EVAL_ROOT):
    if str(_path) not in sys.path:
        sys.path.insert(0, str(_path))

from evalkit.core import Sample, dataset, evaluator, metric, target

from benchmark.datasets import load_dataset
from benchmark.evaluation.config import load_scoring_options
from benchmark.evaluation.scoring import compute_retrieval_metrics
from benchmark.evaluation.text import supported_statements
from benchmark.pace_research.arm_contexts import SMMR_ARM, build_arm_contexts
from benchmark.pace_research.arm_selection import ARMS as CORE_ARMS, select_arm
from benchmark.pace_research.evidence_budget import EVIDENCE_TOKEN_BUDGET, row_cost_fn
from benchmark.pace_research.pool_inputs import eligible_pool, fuse_row, load_pool_inputs
from benchmark.pace_research.run_offline_compare import DEFAULT_SNAPSHOT
from prenatal_rag.conditions import classify_text, parse_query_conditions

DEFAULT_DATASET_ID = "prenatal-qa-unified62-seed42"
DEFAULT_ARM = "A11"
DEFAULT_K = 16
DEFAULT_MAX_PER_SOURCE = 2
DEFAULT_MMR_LAMBDA = 0.7
SUPPORTED_ARMS = (*CORE_ARMS, SMMR_ARM)


@lru_cache(maxsize=1)
def _load_pool_inputs():
    # load_pool_inputs prints a bridge diagnostic; keep EvalKit CLI JSON output clean.
    with contextlib.redirect_stdout(io.StringIO()):
        return load_pool_inputs()

_INPUT_FIELDS = (
    "question_id",
    "question",
    "question_type",
    "difficulty",
    "rag_arch_type",
    "kg_hops",
    "clinical_scenario",
)


def _resolve_path(value: Any, default: Path) -> Path:
    path = Path(value) if value is not None else default
    if not path.is_absolute():
        path = REPO_ROOT / path
    return path


@dataset("pace_rag_eval_prenatal_qa", version="1.0.0")
def load_samples(config=None):
    """Load a manifest-registered prenatal QA dataset as EvalKit samples."""
    cfg = dict(config or {})
    dataset_id = str(cfg.get("dataset_id") or DEFAULT_DATASET_ID)
    loaded = load_dataset(dataset_id, root=REPO_ROOT)
    spec = loaded.spec
    samples: list[Sample] = []
    for record in loaded.records:
        payload = dict(record)
        question_id = str(payload["question_id"])
        input_payload = {key: payload[key] for key in _INPUT_FIELDS if key in payload}
        reference = {key: value for key, value in payload.items() if key not in _INPUT_FIELDS}
        samples.append(
            Sample(
                sample_id=question_id,
                input=input_payload,
                reference=reference,
                metadata={
                    "dataset_id": spec.dataset_id,
                    "version": spec.version,
                    "split": spec.split,
                    "holdout_status": spec.holdout_status,
                    "reused_for_tuning": spec.reused_for_tuning,
                },
            )
        )
    return samples


class OfflinePaceSelector:
    """Select evidence contexts for one question using a frozen snapshot row."""

    def __init__(
        self,
        *,
        rows: dict[str, dict[str, Any]],
        pool_inputs: Any,
        arm: str,
        k: int,
        max_per_source: int,
        token_budget: int,
        mmr_lambda: float,
    ) -> None:
        self._rows = rows
        self._anchor_text = pool_inputs.anchor_text
        self._vectors = pool_inputs.vectors
        self._cost_of = row_cost_fn(pool_inputs.anchor_text)
        self.arm = arm
        self.k = k
        self.max_per_source = max_per_source
        self.token_budget = token_budget
        self.mmr_lambda = mmr_lambda

    def predict(self, sample: Any) -> dict[str, Any]:
        payload = sample.input if hasattr(sample, "input") else sample["input"]
        question_id = str(payload["question_id"])
        question = str(payload["question"])
        row = self._rows.get(question_id)
        if row is None:
            raise KeyError(f"snapshot has no retrieval row for question {question_id!r}")

        fused, sources = fuse_row(row)
        conditions = parse_query_conditions(question)
        verdict_of = lambda candidate: classify_text(  # noqa: E731 - small local closure
            self._anchor_text.get(candidate["anchor_id"], ""), conditions
        )
        pool = eligible_pool(fused, self._vectors, sources)
        if self.arm == SMMR_ARM:
            contexts_result = build_arm_contexts(
                pool,
                arm=self.arm,
                k=self.k,
                max_per_source=self.max_per_source,
                token_budget=self.token_budget,
                anchor_text=self._anchor_text,
                verdict_of=verdict_of,
                vectors=self._vectors,
                lambda_mult=self.mmr_lambda,
            )
            contexts = contexts_result["contexts"]
        else:
            detail = select_arm(
                pool,
                arm=self.arm,
                k=self.k,
                max_per_source=self.max_per_source,
                token_budget=self.token_budget,
                cost_of=self._cost_of,
                verdict_of=verdict_of,
            )
            contexts = [
                {
                    "anchor_id": entry["anchor_id"],
                    "source_id": entry["source_id"],
                    "text": self._anchor_text.get(entry["anchor_id"], ""),
                }
                for entry in detail["kept"]
            ]
        pool_by_id = {item["anchor_id"]: item for item in pool}
        tokens = sum(self._cost_of(pool_by_id[item["anchor_id"]]) for item in contexts)
        return {
            "question_id": question_id,
            "arm": self.arm,
            "anchor_ids": [item["anchor_id"] for item in contexts],
            "source_ids": [item.get("source_id") for item in contexts],
            "contexts": contexts,
            "n_selected": len(contexts),
            "tokens": tokens,
            "token_budget": self.token_budget,
            "k": self.k,
            "within_budget": tokens <= self.token_budget and len(contexts) <= self.k,
            "budget_slots_used": round(len(contexts) / self.k, 4),
        }


@target("pace_rag_eval_offline_selector", version="1.0.0")
def build_target(config=None):
    """Build the offline PACE selector from the project snapshot and pool inputs."""
    cfg = dict(config or {})
    arm = str(cfg.get("arm") or DEFAULT_ARM)
    if arm not in SUPPORTED_ARMS:
        raise ValueError(f"unsupported arm {arm!r}; expected one of {SUPPORTED_ARMS}")
    k = int(cfg.get("k") or DEFAULT_K)
    max_per_source = int(cfg.get("max_per_source", DEFAULT_MAX_PER_SOURCE))
    token_budget = int(cfg.get("token_budget") or EVIDENCE_TOKEN_BUDGET)
    mmr_lambda = float(cfg.get("mmr_lambda", DEFAULT_MMR_LAMBDA))
    snapshot_dir = _resolve_path(cfg.get("snapshot"), DEFAULT_SNAPSHOT)
    retrieval_path = snapshot_dir / "retrieval.jsonl"
    if not retrieval_path.is_file():
        raise FileNotFoundError(f"snapshot retrieval rows unavailable: {retrieval_path}")

    rows: dict[str, dict[str, Any]] = {}
    for line in retrieval_path.read_text(encoding="utf-8").splitlines():
        if line.strip():
            row = json.loads(line)
            rows[str(row["question_id"])] = row
    pool_inputs = _load_pool_inputs()
    return OfflinePaceSelector(
        rows=rows,
        pool_inputs=pool_inputs,
        arm=arm,
        k=k,
        max_per_source=max_per_source,
        token_budget=token_budget,
        mmr_lambda=mmr_lambda,
    )


def _gold_sources(reference: Mapping[str, Any]) -> list[str]:
    out: list[str] = []
    for item in reference.get("gold_sources") or ():
        if isinstance(item, Mapping):
            guide = item.get("guide")
        else:
            guide = getattr(item, "guide", None)
        if guide:
            out.append(str(guide))
    return out


def _retrieval_metrics(record: Any):
    reference = record.reference or {}
    prediction = record.prediction or {}
    contexts = prediction.get("contexts") or []
    must_have = [str(item) for item in (reference.get("must_have_statements") or ())]
    gold_sources = _gold_sources(reference)
    retrieved_sources = [str(item.get("source_id") or "") for item in contexts]
    retrieved_supports = [
        supported_statements(str(item.get("text") or ""), must_have) for item in contexts
    ]
    options = load_scoring_options()
    return compute_retrieval_metrics(
        retrieved_sources=retrieved_sources,
        gold_sources=gold_sources,
        must_have_statements=must_have,
        retrieved_supports=retrieved_supports,
        k=None,
        source_match_mode=str(options.get("source_match_mode") or "hybrid"),
        source_equivalence=dict(options.get("source_equivalence") or {}),
    )


@metric("pace_rag_eval_context_precision", version="1.0.0", direction="maximize")
def context_precision(record):
    metrics = _retrieval_metrics(record)
    return {"score": float(metrics.context_precision_at_k)}


@metric("pace_rag_eval_context_recall", version="1.0.0", direction="maximize")
def context_recall(record):
    metrics = _retrieval_metrics(record)
    return {"score": float(metrics.context_recall_at_k)}


@metric("pace_rag_eval_coverage_at_k", version="1.0.0", direction="maximize")
def coverage_at_k(record):
    metrics = _retrieval_metrics(record)
    return {"score": float(metrics.coverage_at_k)}


@metric("pace_rag_eval_miss_at_k", version="1.0.0", direction="minimize")
def miss_at_k(record):
    metrics = _retrieval_metrics(record)
    return {"score": float(metrics.miss_at_k)}


@metric("pace_rag_eval_gold_source_recall", version="1.0.0", direction="maximize")
def gold_source_recall(record):
    reference = record.reference or {}
    contexts = (record.prediction or {}).get("contexts") or []
    gold = set(_gold_sources(reference))
    if not gold:
        return {"status": "skipped", "score": None}
    selected = {str(item.get("source_id")) for item in contexts if item.get("source_id")}
    return {"score": len(selected & gold) / len(gold)}


@metric("pace_rag_eval_budget_compliance", version="1.0.0", direction="maximize")
def budget_compliance(record):
    prediction = record.prediction or {}
    contexts = prediction.get("contexts") or []
    tokens = prediction.get("tokens")
    token_budget = prediction.get("token_budget")
    k = prediction.get("k")
    within = bool(prediction.get("within_budget"))
    valid = (
        isinstance(tokens, (int, float))
        and isinstance(token_budget, (int, float))
        and isinstance(k, int)
        and tokens <= token_budget
        and len(contexts) <= k
        and within
    )
    return {
        "score": 1.0 if valid else 0.0,
        "details": {
            "tokens": tokens,
            "token_budget": token_budget,
            "n_selected": len(contexts),
            "k": k,
        },
    }


_METRICS = (
    context_precision,
    context_recall,
    coverage_at_k,
    miss_at_k,
    gold_source_recall,
    budget_compliance,
)


@evaluator("pace_rag_eval_retrieval_evaluator", version="1.0.0", metrics=_METRICS)
def evaluate(record):
    return [item(record) for item in _METRICS]

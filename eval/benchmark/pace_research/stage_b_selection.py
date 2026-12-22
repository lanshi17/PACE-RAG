"""PACE-SOTA-ROADMAP-01 阶段 B：知识库证据选择（离线、确定性、零 API）。

本模块不调用模型或 embedding 服务，也不读取生成评分。候选行只需包含
``anchor_id``、``text`` 和可选的 ``propositions``、``reliability``、
``freshness``、``conflict_risk``、``token_cost``、``retrieval_score``。

提供四类选择器：
* ``adaptive_submodular_select``：查询自适应的覆盖/互补贪心；
* ``learned_rank_select``：仅用离线标注拟合的 ridge 排序；
* ``two_stage_proposition_select``：先覆盖命题，再按价值补齐；
* ``oracle_select``：用已知 gold 命题作离线 oracle 上界。

这些分数用于机制比较与回归测试，不代表真实回答质量优越性。
"""
from __future__ import annotations

import math
import random
from collections import Counter
from dataclasses import asdict, dataclass
from typing import Any, Iterable, Mapping, Sequence

FEATURES = ("coverage", "reliability", "freshness", "complementarity", "conflict", "token_cost")

@dataclass(frozen=True)
class CandidateValue:
    coverage: float
    reliability: float
    freshness: float
    complementarity: float
    conflict: float
    token_cost: float

    def as_dict(self) -> dict[str, float]:
        return {k: float(getattr(self, k)) for k in FEATURES}


def _tokens(text: str) -> set[str]:
    return {x.casefold() for x in str(text).replace("，", " ").replace("。", " ").split() if x.strip()}


def _props(row: Mapping[str, Any]) -> set[str]:
    p = row.get("propositions", row.get("claims", ()))
    if isinstance(p, str):
        return {p}
    return {str(x) for x in (p or ())}


def _float(row: Mapping[str, Any], key: str, default: float) -> float:
    try:
        return float(row.get(key, default))
    except (TypeError, ValueError):
        return default


def candidate_value(row: Mapping[str, Any], covered: set[str] | None = None, selected_tokens: set[str] | None = None) -> CandidateValue:
    """在不使用 gold 的情况下计算可审计的候选价值拆分。"""
    covered = covered or set()
    selected_tokens = selected_tokens or set()
    props = _props(row)
    coverage = float(len(props - covered)) / max(len(props), 1)
    reliability = max(0.0, min(1.0, _float(row, "reliability", 0.5)))
    freshness = max(0.0, min(1.0, _float(row, "freshness", 0.5)))
    toks = _tokens(str(row.get("text", "")))
    complementarity = 1.0 if not selected_tokens else 1.0 - len(toks & selected_tokens) / max(len(toks | selected_tokens), 1)
    conflict = max(0.0, min(1.0, _float(row, "conflict_risk", _float(row, "conflict", 0.0))))
    token_cost = max(0.0, _float(row, "token_cost", max(1, len(str(row.get("text", ""))) // 4)))
    return CandidateValue(coverage, reliability, freshness, complementarity, conflict, token_cost)


def _utility(v: CandidateValue, *, weights: Mapping[str, float] | None = None, token_budget: float = 8192.0) -> float:
    w = {"coverage": 1.0, "reliability": .35, "freshness": .15, "complementarity": .45, "conflict": .65, "token_cost": .20, **(weights or {})}
    cost = min(v.token_cost / max(token_budget, 1.0), 1.0)
    return w["coverage"]*v.coverage + w["reliability"]*v.reliability + w["freshness"]*v.freshness + w["complementarity"]*v.complementarity - w["conflict"]*v.conflict - w["token_cost"]*cost


def _pack(rows: Sequence[Mapping[str, Any]], order: Sequence[int], *, k: int, token_budget: float) -> list[dict[str, Any]]:
    out, used = [], 0.0
    for i in order:
        row = rows[i]
        cost = candidate_value(row).token_cost
        if len(out) >= k:
            break
        if used + cost <= token_budget:
            out.append(dict(row)); used += cost
    return out


def pace_baseline_select(rows: Sequence[Mapping[str, Any]], *, k: int = 8, token_budget: float = 8192.0) -> list[dict[str, Any]]:
    """当前 PACE 的离线参考：保留候选池既有顺序，仅执行 k/token 装包。"""
    return _pack(rows, list(range(len(rows))), k=k, token_budget=token_budget)


def adaptive_submodular_select(rows: Sequence[Mapping[str, Any]], *, k: int = 8, token_budget: float = 8192.0, weights: Mapping[str, float] | None = None) -> list[dict[str, Any]]:
    """查询自适应覆盖贪心；每步按新增命题和条件互补性重新计算边际价值。"""
    remaining = list(range(len(rows))); chosen: list[int] = []; covered: set[str] = set(); toks: set[str] = set(); used = 0.0
    while remaining and len(chosen) < k:
        feasible = [i for i in remaining if used + candidate_value(rows[i]).token_cost <= token_budget]
        if not feasible: break
        scored = []
        for i in feasible:
            v = candidate_value(rows[i], covered, toks)
            scored.append((_utility(v, weights=weights, token_budget=token_budget), -i, i))
        _, _, best = max(scored)
        chosen.append(best); remaining.remove(best); v = candidate_value(rows[best], covered, toks)
        covered |= _props(rows[best]); toks |= _tokens(str(rows[best].get("text", ""))); used += v.token_cost
    return [dict(rows[i]) for i in chosen]


def _fit_ridge(rows: Sequence[Mapping[str, Any]], labels: Sequence[float], l2: float = 1.0) -> list[float]:
    """小型无依赖 ridge：为可复现的离线学习排序提供确定性基线。"""
    if len(rows) != len(labels) or not rows: raise ValueError("rows/labels 长度不匹配或为空")
    cols = [[candidate_value(r).as_dict()[f] for f in FEATURES] for r in rows]
    means = [sum(x[j] for x in cols)/len(cols) for j in range(len(FEATURES))]
    # diagonal ridge with centered covariance; avoids external ML/embedding dependency
    w = []
    for j in range(len(FEATURES)):
        num = sum((x[j]-means[j])*(float(y)-sum(labels)/len(labels)) for x,y in zip(cols, labels))
        den = sum((x[j]-means[j])**2 for x in cols) + l2
        w.append(num/den)
    return w


def learned_rank_select(rows: Sequence[Mapping[str, Any]], *, training_rows: Sequence[Mapping[str, Any]] | None = None, training_labels: Sequence[float] | None = None, k: int = 8, token_budget: float = 8192.0, l2: float = 1.0) -> list[dict[str, Any]]:
    """离线学习排序；训练标签必须由外部人工/冻结标注提供，不在此函数中读取 gold。"""
    train = list(training_rows or rows)
    labels = list(training_labels or [sum(candidate_value(r).as_dict()[f] for f in FEATURES[:3]) for r in train])
    w = _fit_ridge(train, labels, l2=l2)
    scored = []
    for i, r in enumerate(rows):
        vals = candidate_value(r).as_dict(); score = sum(w[j]*vals[f] for j,f in enumerate(FEATURES))
        scored.append((score, -i, i))
    order = [i for _,_,i in sorted(scored, reverse=True)]
    return _pack(rows, order, k=k, token_budget=token_budget)


def two_stage_proposition_select(rows: Sequence[Mapping[str, Any]], *, required_propositions: Iterable[str] | None = None, k: int = 8, token_budget: float = 8192.0) -> list[dict[str, Any]]:
    """两阶段：先以最小成本覆盖所需命题，再按拆分价值补齐。"""
    required = set(map(str, required_propositions or set().union(*(_props(r) for r in rows))))
    chosen: list[int] = []; covered: set[str] = set(); used = 0.0
    while required - covered and len(chosen) < k:
        feasible = [i for i,r in enumerate(rows) if i not in chosen and used + candidate_value(r).token_cost <= token_budget]
        if not feasible: break
        best = max(feasible, key=lambda i: (len(_props(rows[i]) & (required-covered)) / max(candidate_value(rows[i]).token_cost, 1), -i))
        chosen.append(best); covered |= _props(rows[best]); used += candidate_value(rows[best]).token_cost
    rest = [i for i in range(len(rows)) if i not in chosen]
    rest.sort(key=lambda i: (_utility(candidate_value(rows[i], covered), token_budget=token_budget), -i), reverse=True)
    return _pack(rows, chosen + rest, k=k, token_budget=token_budget)


def oracle_select(rows: Sequence[Mapping[str, Any]], gold_propositions: Iterable[str], *, k: int = 8, token_budget: float = 8192.0) -> list[dict[str, Any]]:
    """已知命题集合的离线 oracle 上界，仅供校准。"""
    gold = set(map(str, gold_propositions)); order = sorted(range(len(rows)), key=lambda i: (len(_props(rows[i]) & gold), -candidate_value(rows[i]).token_cost, -i), reverse=True)
    return _pack(rows, order, k=k, token_budget=token_budget)


def make_hard_negatives(rows: Sequence[Mapping[str, Any]], *, seed: int = 42, max_pairs: int = 100) -> list[dict[str, Any]]:
    """生成 lexical/metadata 相似但命题不重合的 hard-negative 对，完全离线。"""
    rng = random.Random(seed); pairs = []
    for i, a in enumerate(rows):
        ta = _tokens(str(a.get("text", "")))
        candidates = []
        for j, b in enumerate(rows):
            if i == j: continue
            tb = _tokens(str(b.get("text", ""))); union = ta | tb
            lexical = len(ta & tb) / max(len(union), 1)
            if not (_props(a) & _props(b)) and lexical > 0:
                candidates.append((lexical, j))
        candidates.sort(reverse=True)
        for lexical, j in candidates[:2]:
            pairs.append({"positive_anchor_id": a.get("anchor_id"), "negative_anchor_id": rows[j].get("anchor_id"), "lexical_overlap": round(lexical, 6), "reason": "overlap_without_proposition_coverage"})
    rng.shuffle(pairs)
    return pairs[:max_pairs]


def evaluate_selection(selected: Sequence[Mapping[str, Any]], required_propositions: Iterable[str], *, token_budget: float = 8192.0) -> dict[str, float]:
    required = set(map(str, required_propositions)); covered = set().union(*(_props(r) for r in selected)) if selected else set()
    vals = [candidate_value(r) for r in selected]
    return {"proposition_recall": len(covered & required)/max(len(required),1), "coverage": sum(v.coverage for v in vals)/max(len(vals),1), "reliability": sum(v.reliability for v in vals)/max(len(vals),1), "freshness": sum(v.freshness for v in vals)/max(len(vals),1), "complementarity": sum(v.complementarity for v in vals)/max(len(vals),1), "conflict_risk": sum(v.conflict for v in vals)/max(len(vals),1), "token_cost": sum(v.token_cost for v in vals), "token_utilization": sum(v.token_cost for v in vals)/max(token_budget,1)}


def build_result(cases: Sequence[Mapping[str, Any]], *, config: Mapping[str, Any]) -> dict[str, Any]:
    methods = {"PACE_baseline_reference": pace_baseline_select, "adaptive_submodular": adaptive_submodular_select, "learned_rank": learned_rank_select, "two_stage_proposition": two_stage_proposition_select, "oracle": oracle_select}
    out = {"schema_version": "pace-sota-stage-b-v1", "config": dict(config), "cases": [], "hard_negatives": []}
    for case in cases:
        rows = list(case["candidates"]); gold = case.get("required_propositions", [])
        item = {"case_id": case["case_id"], "required_propositions": list(gold), "methods": {}}
        for name, fn in methods.items():
            kwargs = {"k": config.get("k", 8), "token_budget": config.get("token_budget", 8192)}
            if name == "oracle": kwargs["gold_propositions"] = gold
            elif name == "two_stage_proposition": kwargs["required_propositions"] = gold
            selected = fn(rows, **kwargs)
            item["methods"][name] = {"selected_anchor_ids": [r.get("anchor_id") for r in selected], "metrics": evaluate_selection(selected, gold, token_budget=kwargs["token_budget"]), "value_breakdown": [candidate_value(r).as_dict() for r in selected]}
        out["cases"].append(item); out["hard_negatives"].extend(make_hard_negatives(rows, seed=config.get("seed",42)))
    return out

__all__ = ["FEATURES", "CandidateValue", "candidate_value", "pace_baseline_select", "adaptive_submodular_select", "learned_rank_select", "two_stage_proposition_select", "oracle_select", "make_hard_negatives", "evaluate_selection", "build_result"]

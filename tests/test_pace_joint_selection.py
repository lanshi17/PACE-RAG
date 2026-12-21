"""CORE-02 契约测试：F1 比较覆盖与 F2 目标一致性。

前两组用例直接复刻评审记录中的反例（`docs/archive/2026-10-29/
pace-live01-core01-review.md` §3/§4 与 review-evidence.json），用于证明修复。
"""

from __future__ import annotations

import pytest

from prenatal_rag.applicability import Applicability
from prenatal_rag.evidence.joint_selection import (
    ComparisonRequirement,
    EvidenceVersion,
    JointCandidate,
    JointSelectionConfig,
    brute_force_best,
    candidate_bucket,
    objective_value,
    render_candidate_line,
    select_joint,
)
from prenatal_rag.evidence.selection import EvidenceBucket, EvidenceRole

_VERIFIED = EvidenceVersion(relation_known=True)


def _c(
    id_: str,
    *,
    source: str,
    relevance: float,
    roles: frozenset[EvidenceRole],
    verdict: Applicability = Applicability.APPLICABLE,
    text: str = "证据正文",
    rank: int = 1,
    version: EvidenceVersion | None = None,
    group: str | None = None,
    side: str | None = None,
) -> JointCandidate:
    return JointCandidate(
        id=id_,
        text=text,
        source_id=source,
        retrieval_rank=rank,
        relevance=relevance,
        roles=roles,
        verdict=verdict,
        version=version or _VERIFIED,
        comparison_group=group,
        comparison_side=side,
    )


# ── F1：比较覆盖按 (group, side) ────────────────────────────────────────────


def test_review_counterexample_group_collision_is_not_complete() -> None:
    """评审反例：g1/g2 复用 A/B，只选中 g1 时必须报告 g2 缺失。"""
    candidates = [
        _c("g1-a", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.GUIDELINE}), group="g1", side="A"),
        _c("g1-b", source="S2", relevance=0.9, roles=frozenset({EvidenceRole.GUIDELINE}), group="g1", side="B"),
        _c("g2-a", source="S3", relevance=0.8, roles=frozenset({EvidenceRole.GUIDELINE}), group="g2", side="A"),
        _c("g2-b", source="S4", relevance=0.7, roles=frozenset({EvidenceRole.GUIDELINE}), group="g2", side="B"),
    ]
    requirement = ComparisonRequirement(
        groups={"g1": ("A", "B"), "g2": ("A", "B")},
        relations_verified=True,
    )
    result = select_joint(
        candidates,
        k=2,
        token_budget=10_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        comparison=requirement,
    )
    coverage = result.comparison.as_dict()
    assert coverage["selected_group_sides"] == [["g1", "A"], ["g1", "B"]]
    assert coverage["required_group_sides"] == [
        ["g1", "A"],
        ["g1", "B"],
        ["g2", "A"],
        ["g2", "B"],
    ]
    assert coverage["missing_group_sides"] == [["g2", "A"], ["g2", "B"]]
    assert coverage["missing_not_retrieved"] == []
    assert coverage["status"] == "incomplete"
    assert coverage["complete"] is False
    assert "comparison_missing:g2:A|g2:B" in result.incomplete_reasons


def test_review_counterexample_missing_comparison_metadata_is_unknown() -> None:
    """评审反例：比较意图为真但没有任何比较元数据时不得返回 complete。"""
    candidates = [
        _c("a", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.GUIDELINE})),
        _c("b", source="S2", relevance=0.9, roles=frozenset({EvidenceRole.GUIDELINE})),
    ]
    result = select_joint(
        candidates,
        k=2,
        token_budget=10_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        comparison_intent=True,
    )
    coverage = result.comparison.as_dict()
    assert coverage["status"] == "unknown_metadata"
    assert coverage["complete"] is False
    assert coverage["required_group_sides"] == []
    assert "comparison_unknown_metadata" in result.incomplete_reasons


def test_comparison_both_sides_present_is_complete_only_when_verified() -> None:
    candidates = [
        _c("a", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.GUIDELINE}), group="g1", side="A"),
        _c("b", source="S2", relevance=0.9, roles=frozenset({EvidenceRole.GUIDELINE}), group="g1", side="B"),
    ]
    verified = select_joint(
        candidates,
        k=2,
        token_budget=10_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        comparison=ComparisonRequirement(groups={"g1": ("A", "B")}, relations_verified=True),
    )
    assert verified.comparison.status == "complete_verified"
    assert verified.comparison.complete is True
    assert verified.incomplete_reasons == ()

    unverified = select_joint(
        candidates,
        k=2,
        token_budget=10_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        comparison=ComparisonRequirement(groups={"g1": ("A", "B")}, relations_verified=False),
    )
    assert unverified.comparison.status == "complete_unverified"
    assert unverified.comparison.complete is False
    assert "comparison_relations_unverified" in unverified.incomplete_reasons


def test_comparison_side_not_retrieved_is_distinguished_from_not_selected() -> None:
    """只召回一方：缺失方必须标 not_retrieved，不能与“召回但放不下”混同。"""
    candidates = [
        _c("a", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.GUIDELINE}), group="g1", side="A"),
    ]
    result = select_joint(
        candidates,
        k=2,
        token_budget=10_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        comparison=ComparisonRequirement(groups={"g1": ("A", "B")}, relations_verified=True),
    )
    coverage = result.comparison
    assert coverage.missing == (("g1", "B"),)
    assert coverage.missing_not_retrieved == (("g1", "B"),)
    assert coverage.missing_retrieved_not_selected == ()


def test_comparison_retrieved_but_budget_excluded_is_reported() -> None:
    candidates = [
        _c("a", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.GUIDELINE}), text="短", group="g1", side="A"),
        _c("b", source="S2", relevance=0.9, roles=frozenset({EvidenceRole.GUIDELINE}), text="长" * 300, group="g1", side="B"),
    ]
    result = select_joint(
        candidates,
        k=2,
        token_budget=120,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        comparison=ComparisonRequirement(groups={"g1": ("A", "B")}, relations_verified=True),
        count_tokens=lambda text: len(text),
    )
    coverage = result.comparison
    assert coverage.missing == (("g1", "B"),)
    assert coverage.missing_not_retrieved == ()
    assert coverage.missing_retrieved_not_selected == (("g1", "B"),)
    assert coverage.status == "incomplete"


def test_comparison_renders_group_side_in_evidence_line() -> None:
    candidate = _c("a", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.GUIDELINE}), group="g1", side="A")
    line = render_candidate_line(candidate, 1)
    assert "比较:g1/A" in line


def test_comparison_not_requested_reports_none_complete() -> None:
    result = select_joint(
        [_c("a", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.GUIDELINE}))],
        k=1,
        token_budget=10_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
    )
    assert result.comparison.status == "not_requested"
    assert result.comparison.complete is None
    assert "comparison_unknown_metadata" not in result.incomplete_reasons


# ── F2：目标与贪心一致 ──────────────────────────────────────────────────────


def test_review_counterexample_objective_mismatch_prefers_diverse_source() -> None:
    """评审反例：diversity_weight=10 时，a+c（29.1）必须胜过 a+b（19.4）。"""
    candidates = [
        _c("a", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.GUIDELINE}), rank=1),
        _c("b", source="S1", relevance=0.9, roles=frozenset({EvidenceRole.GUIDELINE}), rank=2),
        _c("c", source="S2", relevance=0.1, roles=frozenset({EvidenceRole.GUIDELINE}), rank=3),
    ]
    config = JointSelectionConfig(
        k=2,
        token_budget=10_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        source_diversity_weight=10.0,
    )
    result = select_joint(
        candidates,
        k=2,
        token_budget=10_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        config=config,
    )
    by_id = {c.id: c for c in candidates}

    assert [item.candidate.id for item in result.selected] == ["a", "c"]

    def f(ids):
        return objective_value(ids, candidates=by_id, config=config)

    assert f([]) == pytest.approx(-100.0 + 0.4 * 0)
    assert f(["a"]) == pytest.approx(18.5)
    assert f(["a", "b"]) == pytest.approx(20.4)
    assert f(["a", "c"]) == pytest.approx(30.1)
    assert result.objective == pytest.approx(30.1)

    # 轨迹中的边际值必须等于同一目标的实际差值。
    first, second = result.trace
    assert first["marginal"] == pytest.approx(f(["a"]) - f([]))
    assert second["marginal"] == pytest.approx(f(["a", "c"]) - f(["a"]))
    assert second["objective_after"] == pytest.approx(30.1)


def test_candidate_adding_two_roles_counts_twice() -> None:
    candidates = [
        _c("both", source="S1", relevance=0.5, roles=frozenset({EvidenceRole.GUIDELINE, EvidenceRole.CASE_DATA}), rank=1),
        _c("only-guideline", source="S2", relevance=0.6, roles=frozenset({EvidenceRole.GUIDELINE}), rank=2),
    ]
    required = frozenset({EvidenceRole.GUIDELINE, EvidenceRole.CASE_DATA})
    config = JointSelectionConfig(k=2, token_budget=10_000, required_roles=required)
    by_id = {c.id: c for c in candidates}
    single = objective_value(["both"], candidates=by_id, config=config)
    only = objective_value(["only-guideline"], candidates=by_id, config=config)
    # both 覆盖 2 个角色（+12）；only-guideline 只覆盖 1 个（+6）且缺角色罚 100。
    # 两条候选均含 guideline，一级证据奖励各 +0.5。
    assert single == pytest.approx(0.5 + 1.0 + 12.0 + 0.4 + 0.5)
    assert only == pytest.approx(0.6 + 1.0 + 6.0 + 0.4 - 100.0 + 0.5)
    assert single > only
    result = select_joint(candidates, k=2, token_budget=10_000, required_roles=required)
    assert result.selected_ids[0] == "both"
    assert result.role_coverage == required
    assert result.missing_roles == frozenset()


def test_missing_role_penalty_is_inside_registered_objective() -> None:
    """缺角色惩罚必须是 F 的一部分：覆盖与不覆盖角色相差恰好一个惩罚项。"""
    candidates = [
        _c("guide", source="S1", relevance=0.0, roles=frozenset({EvidenceRole.GUIDELINE}), rank=1),
        _c("bg", source="S1", relevance=0.0, roles=frozenset({EvidenceRole.BACKGROUND}), rank=2),
    ]
    required = frozenset({EvidenceRole.GUIDELINE})
    config = JointSelectionConfig(
        k=1, token_budget=10_000, required_roles=required, source_diversity_weight=0.0
    )
    by_id = {c.id: c for c in candidates}
    covered = objective_value(["guide"], candidates=by_id, config=config)
    uncovered = objective_value(["bg"], candidates=by_id, config=config)
    # 差值 = 缺角色惩罚 100 + 角色权重 6 + 直接支持奖励 1 + 一级证据奖励 0.5。
    assert covered - uncovered == pytest.approx(107.5)
    result = select_joint(
        candidates, k=1, token_budget=10_000, required_roles=required, config=config
    )
    assert result.selected_ids == ("guide",)
    assert result.trace[0]["marginal"] == pytest.approx(covered - objective_value([], candidates=by_id, config=config))


def test_greedy_stops_when_no_positive_marginal_and_empty_set_wins() -> None:
    """空集可行：非正边际时贪心停手，穷举同样选空集。"""
    candidates = [
        _c("bg", source="S1", relevance=0.0, roles=frozenset({EvidenceRole.BACKGROUND})),
    ]
    required = frozenset({EvidenceRole.GUIDELINE})
    config = JointSelectionConfig(
        k=1, token_budget=10_000, required_roles=required, source_diversity_weight=0.0
    )
    greedy = select_joint(
        candidates, k=1, token_budget=10_000, required_roles=required, config=config
    )
    exact = brute_force_best(
        candidates, k=1, token_budget=10_000, required_roles=required, config=config
    )
    assert greedy.selected == ()
    assert greedy.trace == ()
    assert exact["ids"] == []
    assert exact["n_feasible"] == 2
    assert exact["empty_objective"] == pytest.approx(exact["objective"])
    assert exact["objective"] >= greedy.objective - 1e-9
    assert "no_selected_evidence" in greedy.incomplete_reasons


def test_greedy_can_fill_feasible_budget_when_nonpositive_stop_is_disabled() -> None:
    candidates = [
        _c("bg", source="S1", relevance=0.0, roles=frozenset({EvidenceRole.BACKGROUND})),
    ]
    required = frozenset({EvidenceRole.GUIDELINE})
    config = JointSelectionConfig(
        k=1,
        token_budget=10_000,
        required_roles=required,
        source_diversity_weight=0.0,
        stop_on_nonpositive=False,
    )

    result = select_joint(candidates, k=1, token_budget=10_000, required_roles=required, config=config)

    assert result.selected_ids == ("bg",)
    assert result.budget["within_budget"] is True


def test_custom_weights_flow_into_selection_and_bruteforce() -> None:
    candidates = [
        _c("a", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.GUIDELINE}), rank=1),
        _c("b", source="S1", relevance=0.9, roles=frozenset({EvidenceRole.GUIDELINE}), rank=2),
        _c("c", source="S2", relevance=0.2, roles=frozenset({EvidenceRole.GUIDELINE}), rank=3),
    ]
    required = frozenset({EvidenceRole.GUIDELINE})
    low = JointSelectionConfig(
        k=2, token_budget=10_000, required_roles=required,
        source_diversity_weight=0.1, source_penalty=0.0,
    )
    high = JointSelectionConfig(
        k=2, token_budget=10_000, required_roles=required,
        source_diversity_weight=5.0, source_penalty=0.0,
    )
    low_greedy = select_joint(candidates, k=2, token_budget=10_000, required_roles=required, config=low)
    high_greedy = select_joint(candidates, k=2, token_budget=10_000, required_roles=required, config=high)
    low_exact = brute_force_best(candidates, k=2, token_budget=10_000, required_roles=required, config=low)
    high_exact = brute_force_best(candidates, k=2, token_budget=10_000, required_roles=required, config=high)
    assert set(low_greedy.selected_ids) == {"a", "b"}
    assert set(high_greedy.selected_ids) == {"a", "c"}
    assert low_exact["objective"] >= low_greedy.objective - 1e-9
    assert high_exact["objective"] >= high_greedy.objective - 1e-9
    assert low_exact["config"]["source_diversity_weight"] == 0.1
    assert high_exact["config"]["source_diversity_weight"] == 5.0


def test_brute_force_includes_empty_set_and_reports_gap() -> None:
    candidates = [
        _c("bg", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.BACKGROUND})),
    ]
    required = frozenset({EvidenceRole.GUIDELINE})
    greedy = select_joint(candidates, k=1, token_budget=10_000, required_roles=required)
    exact = brute_force_best(candidates, k=1, token_budget=10_000, required_roles=required)
    # 空集可枚举（n_feasible 含空集），但正收益的背景件仍入选。
    assert exact["n_feasible"] == 2
    assert exact["empty_objective"] < exact["objective"]
    assert exact["objective"] >= greedy.objective - 1e-9
    assert exact["config"]["version"] == "pace-joint-selection-20261029-v2"


def test_two_small_pool_instances_report_gap() -> None:
    """至少两组小池实例：目标、可行性、gap 可报告（允许非零 gap）。"""
    required = frozenset({EvidenceRole.GUIDELINE, EvidenceRole.CASE_DATA})
    instances = {
        "gap_zero": [
            _c("a", source="S1", relevance=0.9, roles=frozenset({EvidenceRole.GUIDELINE}), rank=1),
            _c("b", source="S1", relevance=0.8, roles=frozenset({EvidenceRole.GUIDELINE}), rank=2),
            _c("c", source="S2", relevance=0.7, roles=frozenset({EvidenceRole.CASE_DATA}), rank=3),
        ],
        "gap_forced": [
            _c("x", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.GUIDELINE}), rank=1),
            _c("y", source="S2", relevance=0.95, roles=frozenset({EvidenceRole.CASE_DATA}), rank=2),
            _c("z", source="S3", relevance=0.9, roles=frozenset({EvidenceRole.CASE_DATA}), rank=3),
        ],
    }
    reports = {}
    for name, candidates in instances.items():
        kwargs = dict(k=2, token_budget=10_000, required_roles=required)
        greedy = select_joint(candidates, **kwargs)
        exact = brute_force_best(candidates, **kwargs)
        reports[name] = {
            "greedy_ids": list(greedy.selected_ids),
            "greedy_objective": greedy.objective,
            "exact_ids": exact["ids"],
            "exact_objective": exact["objective"],
            "gap": round(exact["objective"] - greedy.objective, 9),
            "n_feasible": exact["n_feasible"],
        }
        assert greedy.budget["within_k"] is True
        assert greedy.budget["within_budget"] is True
        assert reports[name]["gap"] >= -1e-9
    assert reports["gap_zero"]["gap"] == pytest.approx(0.0)
    assert set(reports) == {"gap_zero", "gap_forced"}


# ── 原有语义回归 ────────────────────────────────────────────────────────────


def test_nontrivial_redundancy_skips_earlier_duplicate_and_takes_later_complement() -> None:
    candidates = [
        _c("a", source="S1", relevance=0.95, roles=frozenset({EvidenceRole.GUIDELINE}), rank=1),
        _c("b", source="S1", relevance=0.90, roles=frozenset({EvidenceRole.GUIDELINE}), rank=2),
        _c("c", source="S2", relevance=0.85, roles=frozenset({EvidenceRole.CASE_DATA}), rank=3),
    ]
    similarity = lambda x, y: 0.95 if {x.id, y.id} == {"a", "b"} else 0.0  # noqa: E731
    result = select_joint(
        candidates,
        k=2,
        token_budget=10_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE, EvidenceRole.CASE_DATA}),
        similarity=similarity,
    )
    assert [item.candidate.id for item in result.selected] == ["a", "c"]
    assert result.role_coverage == frozenset({EvidenceRole.GUIDELINE, EvidenceRole.CASE_DATA})
    assert {d.candidate.id for d in result.dropped} == {"b"}


def test_budget_skips_long_candidate_and_selects_later_short() -> None:
    candidates = [
        _c("long", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.GUIDELINE}), text="长" * 200),
        _c("short", source="S2", relevance=0.1, roles=frozenset({EvidenceRole.GUIDELINE}), text="短"),
    ]
    result = select_joint(
        candidates,
        k=2,
        token_budget=80,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
        count_tokens=lambda text: len(text),
    )
    assert [item.candidate.id for item in result.selected] == ["short"]
    assert any(d.candidate.id == "long" and d.reason == "token_budget" for d in result.dropped)


def test_three_value_buckets_are_all_auditable() -> None:
    candidates = [
        _c("app", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.GUIDELINE})),
        _c("unknown", source="S2", relevance=0.8, roles=frozenset({EvidenceRole.GUIDELINE}), verdict=Applicability.UNKNOWN),
        _c("inapp", source="S3", relevance=0.7, roles=frozenset({EvidenceRole.GUIDELINE}), verdict=Applicability.INAPPLICABLE),
        _c("background", source="S4", relevance=0.6, roles=frozenset({EvidenceRole.BACKGROUND})),
    ]
    result = select_joint(candidates, k=4, token_budget=10_000, required_roles=frozenset({EvidenceRole.GUIDELINE}))
    assert [i.candidate.id for i in result.by_bucket[EvidenceBucket.PRIMARY_SUPPORT]] == ["app"]
    assert [i.candidate.id for i in result.by_bucket[EvidenceBucket.APPLICABILITY_UNKNOWN]] == ["unknown"]
    assert [i.candidate.id for i in result.by_bucket[EvidenceBucket.COMPARATIVE]] == ["inapp"]
    assert [i.candidate.id for i in result.by_bucket[EvidenceBucket.BACKGROUND]] == ["background"]
    assert {i.candidate.id for i in result.selected} == {"app", "unknown", "inapp", "background"}


def test_clause_supersession_does_not_invalidate_other_clauses_of_same_source() -> None:
    candidates = [
        _c("old-a", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.GUIDELINE}),
           version=EvidenceVersion(clause_id="A", clause_superseded_by="S1-2024", relation_known=True)),
        _c("old-b", source="S1", relevance=0.9, roles=frozenset({EvidenceRole.GUIDELINE}),
           version=EvidenceVersion(clause_id="B", relation_known=True)),
        _c("new-a", source="S1-2024", relevance=0.8, roles=frozenset({EvidenceRole.GUIDELINE}),
           version=EvidenceVersion(clause_id="A", relation_known=True)),
    ]
    result = select_joint(candidates, k=3, token_budget=10_000, required_roles=frozenset({EvidenceRole.GUIDELINE}))
    assert candidate_bucket(candidates[0], required_roles=frozenset({EvidenceRole.GUIDELINE})) is EvidenceBucket.COMPARATIVE
    assert candidate_bucket(candidates[1], required_roles=frozenset({EvidenceRole.GUIDELINE})) is EvidenceBucket.PRIMARY_SUPPORT
    assert candidate_bucket(candidates[2], required_roles=frozenset({EvidenceRole.GUIDELINE})) is EvidenceBucket.PRIMARY_SUPPORT
    assert "old-a" in {i.candidate.id for i in result.by_bucket[EvidenceBucket.COMPARATIVE]}
    assert "old-b" in {i.candidate.id for i in result.by_bucket[EvidenceBucket.PRIMARY_SUPPORT]}


def test_whole_source_supersession_blocks_all_direct_support() -> None:
    old = _c("old", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.GUIDELINE}),
             version=EvidenceVersion(source_superseded_by="S1-2024", relation_known=True))
    new = _c("new", source="S1-2024", relevance=0.5, roles=frozenset({EvidenceRole.GUIDELINE}))
    result = select_joint([old, new], k=2, token_budget=10_000, required_roles=frozenset({EvidenceRole.GUIDELINE}))
    assert candidate_bucket(old, required_roles=frozenset({EvidenceRole.GUIDELINE})) is EvidenceBucket.COMPARATIVE
    assert result.role_coverage == frozenset({EvidenceRole.GUIDELINE})
    assert "old" in {i.candidate.id for i in result.by_bucket[EvidenceBucket.COMPARATIVE]}


def test_deterministic_tie_break_and_stable_repeat() -> None:
    candidates = [
        _c("b", source="S2", relevance=0.5, roles=frozenset({EvidenceRole.GUIDELINE}), rank=2),
        _c("a", source="S1", relevance=0.5, roles=frozenset({EvidenceRole.GUIDELINE}), rank=1),
    ]
    kwargs = dict(k=1, token_budget=10_000, required_roles=frozenset({EvidenceRole.GUIDELINE}))
    first = select_joint(candidates, **kwargs)
    second = select_joint(list(reversed(candidates)), **kwargs)
    assert [i.candidate.id for i in first.selected] == ["a"]
    assert [i.candidate.id for i in second.selected] == ["a"]
    assert first.objective == second.objective == first.trace[0]["objective_after"]


def test_empty_pool_and_missing_roles_are_explicit() -> None:
    empty = select_joint([], k=2, token_budget=100, required_roles=frozenset({EvidenceRole.GUIDELINE}))
    assert empty.empty_pool is True
    assert empty.selected == ()
    assert "empty_pool" in empty.incomplete_reasons
    assert "missing_roles:guideline" in empty.incomplete_reasons

    only_background = select_joint(
        [_c("bg", source="S1", relevance=1.0, roles=frozenset({EvidenceRole.BACKGROUND}))],
        k=2,
        token_budget=10_000,
        required_roles=frozenset({EvidenceRole.GUIDELINE}),
    )
    assert only_background.missing_roles == frozenset({EvidenceRole.GUIDELINE})
    assert "missing_roles:guideline" in only_background.incomplete_reasons


def test_render_line_contains_labels_and_respects_budget() -> None:
    candidate = _c(
        "a",
        source="S1",
        relevance=1.0,
        roles=frozenset({EvidenceRole.GUIDELINE}),
        version=EvidenceVersion(clause_id="A", clause_superseded_by="S1-2024", relation_known=True),
    )
    line = render_candidate_line(candidate, 1)
    assert "适用性:适用" in line
    assert "角色:guideline" in line
    assert "版本:条款已被 S1-2024 替代" in line
    result = select_joint([candidate], k=1, token_budget=10_000, required_roles=frozenset({EvidenceRole.GUIDELINE}))
    assert result.budget["within_budget"] is True
    assert result.budget["within_k"] is True
    assert result.budget["packing_covers_rendered"] is True


def test_config_mismatch_is_rejected() -> None:
    config = JointSelectionConfig(k=2, token_budget=100, required_roles=frozenset({EvidenceRole.GUIDELINE}))
    with pytest.raises(ValueError, match="不一致"):
        select_joint([], k=3, token_budget=100, required_roles=frozenset({EvidenceRole.GUIDELINE}), config=config)
    with pytest.raises(ValueError, match="comparison_intent"):
        select_joint(
            [],
            k=2,
            token_budget=100,
            required_roles=frozenset({EvidenceRole.GUIDELINE}),
            comparison_intent=True,
            config=config,
        )

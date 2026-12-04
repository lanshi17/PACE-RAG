"""Tests for controlled cross-framework benchmark comparisons."""

from __future__ import annotations

import pytest

from benchmark.common.benchmark_protocol import assert_comparable_conditions


def test_matching_conditions_are_comparable() -> None:
    conditions = {"dataset_sha256": "dataset", "top_k": 16}

    assert_comparable_conditions(conditions, dict(conditions))


def test_mismatched_conditions_are_rejected() -> None:
    with pytest.raises(ValueError, match="top_k"):
        assert_comparable_conditions(
            {"dataset_sha256": "dataset", "top_k": 16},
            {"dataset_sha256": "dataset", "top_k": 8},
        )


def test_missing_condition_is_not_equal_to_explicit_null() -> None:
    with pytest.raises(ValueError, match="dataset_sha256"):
        assert_comparable_conditions({"dataset_sha256": None}, {})


def test_json_distinct_scalar_types_are_not_comparable() -> None:
    with pytest.raises(ValueError, match="top_k"):
        assert_comparable_conditions({"top_k": True}, {"top_k": 1})


def test_nested_mapping_order_does_not_change_conditions() -> None:
    assert_comparable_conditions(
        {"options": {"alpha": 1, "beta": 2}},
        {"options": {"beta": 2, "alpha": 1}},
    )


def test_non_finite_condition_value_is_rejected() -> None:
    with pytest.raises(ValueError, match="finite JSON"):
        assert_comparable_conditions({"score": float("nan")}, {"score": float("nan")})

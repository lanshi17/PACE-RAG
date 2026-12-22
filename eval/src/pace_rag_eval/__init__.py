"""EvalKit component plugin package for pace_rag_eval."""

from __future__ import annotations

from evalkit.core import (
    ComponentRecord,
    ComponentRegistry,
    default_registry,
    register_builtin_target_test,
    register_components as _register_components,
)

from . import prenatal_eval


def register_components(
    registry: ComponentRegistry | None = None,
) -> list[ComponentRecord]:
    active = registry if registry is not None else default_registry
    register_builtin_target_test(active)
    return _register_components(active, prenatal_eval)


__all__ = ["register_components"]

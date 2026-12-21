from __future__ import annotations

import ast
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
PACE_ROOT = REPO / "prenatal_rag"

STRUCTURAL_FORBIDDEN = (
    "pace_runtime",
    "reme_pace_adapter",
    "benchmark",
)
NETWORK_FORBIDDEN = (
    "urllib",
    "http.client",
    "httpx",
    "requests",
    "openai",
    "aiohttp",
)
# The optional HTTP transport is the only module allowed to import transport
# helpers; it must still never import the adapter or benchmark.
TRANSPORT_MODULE = PACE_ROOT / "service" / "http.py"


def _imported_modules(path: Path) -> set[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"), filename=str(path))
    modules: set[str] = set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            modules.add(node.module)
    return modules


def test_pace_core_has_no_adapter_benchmark_or_network_imports() -> None:
    violations: list[str] = []
    for path in PACE_ROOT.rglob("*.py"):
        forbidden = list(STRUCTURAL_FORBIDDEN)
        if path != TRANSPORT_MODULE:
            forbidden.extend(NETWORK_FORBIDDEN)
        for module in _imported_modules(path):
            if any(module == prefix or module.startswith(prefix + ".") for prefix in forbidden):
                violations.append(f"{path.relative_to(REPO)}: {module}")
    assert violations == []

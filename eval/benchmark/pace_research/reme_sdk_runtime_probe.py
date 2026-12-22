"""Probe local ReMe SDK availability without importing a provider or network client."""

from __future__ import annotations

import argparse
import importlib.metadata
import importlib.util
import json
import tomllib
from pathlib import Path
from typing import Any

REPO = Path(__file__).resolve().parents[3]
PYPROJECT = REPO / "pyproject.toml"
UV_CACHE = Path.home() / ".cache" / "uv"


def _declared_requirement() -> str | None:
    project = tomllib.loads(PYPROJECT.read_text(encoding="utf-8"))
    return next(
        (item for item in project["project"]["optional-dependencies"]["reme"] if item.startswith("reme-ai")),
        None,
    )


def _installed_distribution() -> str | None:
    try:
        return importlib.metadata.version("reme-ai")
    except importlib.metadata.PackageNotFoundError:
        return None


def _module_available() -> bool:
    try:
        return importlib.util.find_spec("reme") is not None
    except ModuleNotFoundError:
        return False


def _cached_dependency_candidate(name: str, version: str) -> bool:
    pattern = f"{version}-py3-none-any.msgpack"
    return any(UV_CACHE.glob(f"wheels-v6/pypi/{name}/{pattern}"))


def probe() -> dict[str, Any]:
    installed = _installed_distribution()
    module_available = _module_available()
    anthropic_cached = _cached_dependency_candidate("anthropic", "2.16.0")
    ready = bool(installed and module_available)
    return {
        "artifact": "pace-reme-sdk-runtime-probe-v1",
        "status": "passed_local_offline" if ready else "blocked_local_offline",
        "external_requests": 0,
        "declared_requirement": _declared_requirement(),
        "installed_distribution_version": installed,
        "module_importable": module_available,
        "real_reme_integration_executable": ready,
        "reason": None if ready else "reme_sdk_missing_from_local_environment",
        "offline_cache": {
            "anthropic_2_16_0_candidate_present": anthropic_cached,
            "dependency_resolution_complete": False,
            "blocker": "cached_dependency_not_installable_offline" if anthropic_cached else "dependency_not_cached",
        },
        "policy": "Read-only metadata/import probe; no installation, provider, model, or network call.",
        "limitations": [
            "A passed import probe would establish availability only, not semantic quality or production readiness.",
            "The current blocked result must not be replaced by a local stub result.",
        ],
    }


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out", type=Path, required=True)
    args = parser.parse_args()
    output = args.out.resolve()
    if output.exists():
        raise FileExistsError(output)
    result = probe()
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(json.dumps(result, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(json.dumps(result, ensure_ascii=False))
    return 0 if result["status"] == "passed_local_offline" else 1


if __name__ == "__main__":
    raise SystemExit(main())

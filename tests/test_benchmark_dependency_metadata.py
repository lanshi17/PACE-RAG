from __future__ import annotations

import tomllib
from importlib.metadata import version
from pathlib import Path


def test_benchmark_dependencies_are_explicitly_declared() -> None:
    project = tomllib.loads(Path("pyproject.toml").read_text(encoding="utf-8"))
    deps = project["project"]["optional-dependencies"]["benchmark"]
    assert any(item.startswith("httpx") for item in deps)
    assert any(item.startswith("litellm") for item in deps)
    assert any(item.startswith("openai") for item in deps)
    assert any(item.startswith("python-dotenv") for item in deps)
    assert any(item.startswith("tiktoken") for item in deps)

    lock = tomllib.loads(Path("uv.lock").read_text(encoding="utf-8"))
    root = next(package for package in lock["package"] if package["name"] == "16-prenatal-graphrag")
    locked_names = {item["name"] for item in root["optional-dependencies"]["benchmark"]}
    assert locked_names == {"httpx", "litellm", "openai", "python-dotenv", "tiktoken"}


def test_local_benchmark_environment_has_declared_runtime_packages() -> None:
    assert version("python-dotenv")
    assert version("tiktoken")


def test_setuptools_core_metadata_exposes_benchmark_extra(tmp_path: Path) -> None:
    from setuptools.build_meta import prepare_metadata_for_build_wheel

    dist_info = tmp_path / "metadata"
    dist_info.mkdir()
    name = prepare_metadata_for_build_wheel(str(dist_info))
    metadata = (dist_info / name / "METADATA").read_text(encoding="utf-8")
    assert "Provides-Extra: benchmark" in metadata
    for requirement in (
        "httpx>=0.28.1",
        "litellm>=1.92.0",
        "openai>=2.54.0",
        "python-dotenv>=1.2.2",
        "tiktoken>=0.13.0",
    ):
        assert f"Requires-Dist: {requirement}; extra == \"benchmark\"" in metadata


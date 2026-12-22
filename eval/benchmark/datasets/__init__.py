"""Dataset identity and manifest registry (data layer).

Depends only on the standard library.  Evaluation, experiment design, and PACE
runtime layers must consume datasets through ``dataset_id`` instead of
hardcoding repository paths.  Exports are lazy so ``python -m
benchmark.datasets.registry`` does not import the package module twice.
"""

from __future__ import annotations

from importlib import import_module

__all__ = [
    "DEFAULT_MANIFEST",
    "SCHEMA_VERSION",
    "DatasetRegistry",
    "DatasetRegistryError",
    "DatasetSpec",
    "LoadedDataset",
    "build_manifest_entry",
    "dataset_path",
    "default_registry",
    "load_dataset",
    "normalize_question_text",
    "question_id_digest",
    "question_text_digest",
    "read_manifest",
    "sha256_file",
]


def __getattr__(name: str):
    if name in __all__:
        module = import_module("benchmark.datasets.registry")
        value = getattr(module, name)
        globals()[name] = value
        return value
    raise AttributeError(name)

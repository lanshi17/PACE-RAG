"""Compile the Microsoft GraphRAG medical corpus workflow; retrieval must not fake chunk rankings."""

from __future__ import annotations

from contextlib import contextmanager
from hashlib import sha256
import json
import os
from pathlib import Path
import shutil
import tempfile

import pandas as pd
import yaml

from benchmark.baseline.microsoft_graphrag_client import GraphRAGClient
from benchmark.baseline.microsoft_graphrag_client.config.llm_config import LLMConfigOverrides, ModelConfigOverride
from benchmark.medical.infra import API_BASE, API_KEY, COMPLETION_MODEL
from benchmark.medical.retrievers.shared_api import MODEL, SharedAPIIndex
from benchmark.medical.systems.base import RAGSystem


class NativeMicrosoftGraphRAG(RAGSystem):
    NAME = "microsoft_graphrag"

    def __init__(self, index: SharedAPIIndex, client: GraphRAGClient):
        super().__init__(index)
        self.client = client

    def retrieve(self, query: str, k: int):
        del k
        raise RuntimeError(
            "Microsoft GraphRAG search produces generator-mediated text-unit context, "
            "not a chunk ranking; this is not a valid PACE retrieval hit list"
        )


def _write_settings(root: Path) -> None:
    settings = yaml.safe_load((Path("benchmark/data/microsoft_graphrag_unified62") / "settings.yaml").read_text(encoding="utf-8"))
    settings["input_storage"]["base_dir"] = str(root / "empty-input")
    settings["output_storage"]["base_dir"] = "output"
    settings["chunking"]["size"] = 8192
    settings["chunking"]["overlap"] = 0
    settings["extract_graph"]["entity_types"] = [
        "drug", "disease", "gene_or_protein", "anatomy", "clinical_finding",
        "diagnostic_method", "treatment", "guideline", "study",
    ]
    for completion in settings.get("completion_models", {}).values():
        completion.update(model=COMPLETION_MODEL)
        completion.pop("azure_deployment_name", None)
    for embedding in settings.get("embedding_models", {}).values():
        embedding.update(model=MODEL)
    (root / "empty-input").mkdir()
    (root / "settings.yaml").write_text(yaml.safe_dump(settings, sort_keys=False, allow_unicode=True), encoding="utf-8")


@contextmanager
def native_graphrag(index: SharedAPIIndex, root: Path):
    """Yield a Microsoft GraphRAG adapter after validating its corpus/index identity."""
    directory = root / "graphrag_index"
    fingerprint = sha256(json.dumps([(chunk.chunk_id, chunk.text) for chunk in index.chunks],
                                    ensure_ascii=False).encode()).hexdigest()
    provenance = directory / "medical_provenance.json"
    if not directory.exists():
        # Keep input generation config visible in the settings artifact.
        with tempfile.TemporaryDirectory(dir=root, prefix="graphrag-build-") as temporary:
            build = Path(temporary) / "index"
            build.mkdir()
            (build / "medical_provenance.json").write_text(json.dumps({
                "corpus_fingerprint": fingerprint,
                "n_chunks": len(index.chunks),
                "completion_model": COMPLETION_MODEL,
                "embedding_model": MODEL,
            }, indent=2) + "\n", encoding="utf-8")
            documents = pd.DataFrame({
                "id": [chunk.chunk_id for chunk in index.chunks],
                "title": [chunk.chunk_id for chunk in index.chunks],
                "text": [chunk.text for chunk in index.chunks],
            })
            settings_root = build / "settings"
            settings_root.mkdir()
            shutil.copytree(Path("benchmark/data/microsoft_graphrag_unified62/prompts"), settings_root / "prompts")
            _write_settings(settings_root)
            overrides = LLMConfigOverrides(
                completion=ModelConfigOverride(model=COMPLETION_MODEL, api_base=API_BASE, api_key_env="OPENAI_API_KEY"),
                embedding=ModelConfigOverride(model=MODEL, api_base=API_BASE, api_key_env="OPENAI_API_KEY"),
            )
            client = GraphRAGClient(settings_root, data_dir=build / "output", llm_overrides=overrides)
            result = client.index(input_documents=documents)
            if result.has_errors:
                raise RuntimeError(f"Microsoft GraphRAG indexing failed: {result.errors}")
            if result.outputs is None:
                raise RuntimeError("Microsoft GraphRAG returned no workflow outputs")
            shutil.copy2(settings_root / "settings.yaml", build / "output" / "settings.yaml")
            shutil.copytree(settings_root / "prompts", build / "output" / "prompts")
            shutil.copy2(build / "medical_provenance.json", build / "output" / "medical_provenance.json")
            os.replace(build / "output", directory)
    if not provenance.exists() or json.loads(provenance.read_text(encoding="utf-8"))["corpus_fingerprint"] != fingerprint:
        raise RuntimeError("The existing Microsoft GraphRAG index does not match the pinned medical corpus")
    settings_root = directory.parent / "graphrag_settings"
    settings_root.mkdir(exist_ok=True)
    shutil.copytree(directory / "prompts", settings_root / "prompts", dirs_exist_ok=True)
    shutil.copy2(directory / "settings.yaml", settings_root / "settings.yaml")
    overrides = LLMConfigOverrides(
        completion=ModelConfigOverride(model=COMPLETION_MODEL, api_base=API_BASE, api_key_env="OPENAI_API_KEY"),
        embedding=ModelConfigOverride(model=MODEL, api_base=API_BASE, api_key_env="OPENAI_API_KEY"),
    )
    yield NativeMicrosoftGraphRAG(index, GraphRAGClient(settings_root, data_dir=directory, llm_overrides=overrides))

"""Microsoft GraphRAG local source retrieval under the medical QA protocol."""

from __future__ import annotations

import fcntl
import json
from importlib.metadata import version
from pathlib import Path
import shutil

import pandas as pd
import yaml
from graphrag.config.embeddings import entity_description_embedding
from graphrag.config.models.graph_rag_config import GraphRagConfig
from graphrag.data_model.text_unit import TextUnit
from graphrag.query.indexer_adapters import read_indexer_entities, read_indexer_relationships, read_indexer_text_units
from graphrag.query.structured_search.local_search.mixed_context import LocalSearchMixedContext
from graphrag.tokenizer.get_tokenizer import get_tokenizer
from graphrag.utils.api import get_embedding_store
from graphrag_llm.embedding import create_embedding

from benchmark.baseline.microsoft_graphrag_client import GraphRAGClient
from benchmark.baseline.microsoft_graphrag_client.data.data_loader import DataLoader
from benchmark.baseline.microsoft_graphrag_client.enums import DEFAULT_COMMUNITY_LEVEL
from benchmark.medical.infra import API_BASE, API_KEY, COMPLETION_MODEL, CONTEXT_BUDGET_TOKENS, REPO_ROOT, TEMPERATURE
from benchmark.medical.retrievers.base import CorpusIndex, RetrievalHit
from benchmark.medical.retrievers.shared_api import MODEL, SharedAPIIndex
from benchmark.medical.systems.base import RAGSystem
from benchmark.medical.systems.context import EVIDENCE_ENCODING

_TEMPLATE = REPO_ROOT / "eval/src/benchmark/data/microsoft_graphrag_unified62"


class NativeMicrosoftGraphRAG(RAGSystem):
    """Map the native local source order back to the original medical chunks."""

    NAME = "microsoft_graphrag"

    def __init__(self, index: SharedAPIIndex, context: LocalSearchMixedContext, top_k_entities: int):
        super().__init__(index)
        self._context = context
        self._top_k_entities = top_k_entities
        self._units: dict[str, TextUnit] = {}
        for unit in context.text_units.values():
            chunk = index.get(unit.document_id or "")
            if unit.short_id is None or chunk is None or unit.text.strip() != chunk.text.strip():
                raise ValueError(f"GraphRAG text unit does not match a pinned medical chunk: {unit.id}")
            if unit.short_id in self._units:
                raise ValueError(f"Duplicate GraphRAG source ID: {unit.short_id}")
            self._units[unit.short_id] = unit
        if len(self._units) != len(index.chunks) or len({unit.document_id for unit in self._units.values()}) != len(index.chunks):
            raise ValueError("GraphRAG needs one native text unit per pinned medical chunk")

    def with_index(self, index: CorpusIndex) -> NativeMicrosoftGraphRAG:
        if index is not self.index:
            raise ValueError("Build a new GraphRAG index before changing corpora")
        return self

    def retrieve(self, query: str, k: int) -> list[RetrievalHit]:
        if k <= 0:
            return []
        result = self._context.build_context(
            query=query, max_context_tokens=CONTEXT_BUDGET_TOKENS,
            top_k_mapped_entities=self._top_k_entities, text_unit_prop=1.0, community_prop=0.0,
        )
        sources = result.context_records.get("sources")
        if sources is None or sources.empty:
            return []
        hits = []
        for rank, source_id in enumerate(sources["id"].iloc[:k]):
            unit = self._units[str(source_id)]
            chunk = self.index.get(unit.document_id or "")
            assert chunk is not None  # Constructor checked this exact index.
            # The native context table supplies order, not a similarity score.
            hits.append(RetrievalHit(chunk.chunk_id, chunk.doc_id, chunk.text, 0.0, rank,
                                     chunk.source, chunk.version, chunk.timestamp, chunk.retracted))
        return hits


def _local_context(config: GraphRagConfig) -> LocalSearchMixedContext:
    data = DataLoader(config).load(["entities", "communities", "text_units", "relationships"])
    entities, communities, units, relationships = (data[key] for key in ("entities", "communities", "text_units", "relationships"))
    assert entities is not None and communities is not None and units is not None and relationships is not None
    return LocalSearchMixedContext(
        entities=read_indexer_entities(entities, communities, DEFAULT_COMMUNITY_LEVEL),
        text_units=read_indexer_text_units(units), relationships=read_indexer_relationships(relationships),
        entity_text_embeddings=get_embedding_store(config=config.vector_store, embedding_name=entity_description_embedding),
        text_embedder=create_embedding(config.get_embedding_model_config(config.local_search.embedding_model_id)),
        tokenizer=get_tokenizer(encoding_model=EVIDENCE_ENCODING),
    )


def _client(directory: Path) -> GraphRAGClient:
    return GraphRAGClient(directory, data_dir=directory / "output", llm_overrides={
        "input_storage": {"base_dir": str(directory / "input")},
        "vector_store": {"db_uri": str(directory / "output" / "lancedb")},
        "completion_models": {"default_completion_model": {"api_key": API_KEY, "api_base": API_BASE}},
        "embedding_models": {"default_embedding_model": {"api_key": API_KEY, "api_base": API_BASE}},
    })


def _write_settings(directory: Path) -> None:
    settings = yaml.safe_load((_TEMPLATE / "settings.yaml").read_text(encoding="utf-8"))
    settings["input_storage"]["base_dir"] = "input"
    settings["chunking"].update(size=CONTEXT_BUDGET_TOKENS, overlap=0, encoding_model=EVIDENCE_ENCODING)
    settings["extract_graph"]["entity_types"] = [
        "drug", "disease", "gene_or_protein", "anatomy", "clinical_finding",
        "diagnostic_method", "treatment", "guideline", "study",
    ]
    for model in settings["completion_models"].values():
        model.pop("api_key", None)
        model.update(model=COMPLETION_MODEL, call_args={"temperature": TEMPERATURE, "max_tokens": 8192})
    for model in settings["embedding_models"].values():
        model.pop("api_key", None)
        model.update(model=MODEL)
    (directory / "input").mkdir(exist_ok=True)
    shutil.copytree(_TEMPLATE / "prompts", directory / "prompts", dirs_exist_ok=True)
    (directory / "settings.yaml").write_text(yaml.safe_dump(settings, sort_keys=False), encoding="utf-8")


def native_graphrag(index: SharedAPIIndex, root: Path) -> NativeMicrosoftGraphRAG:
    """Build or open a corpus-pinned native index. Building requires live API calls."""
    directory = root / "graphrag_index"
    expected = {
        "corpus_fingerprint": index.corpus_fingerprint, "n_chunks": len(index.chunks),
        "completion_model": COMPLETION_MODEL, "embedding_model": MODEL, "graphrag_version": version("graphrag"),
    }
    if not directory.exists():
        build = root / "graphrag_build"
        with (root / ".graphrag-build.lock").open("a") as lock:
            fcntl.flock(lock, fcntl.LOCK_EX)
            if build.exists():
                # Keep GraphRAG's deterministic cache across an interrupted build,
                # but never reuse a partial output directory.
                for stale in ("output", "logs"):
                    shutil.rmtree(build / stale, ignore_errors=True)
            else:
                build.mkdir(parents=True)
            _write_settings(build)
            docs = pd.DataFrame({"id": [c.chunk_id for c in index.chunks],
                                 "title": [c.chunk_id for c in index.chunks], "text": [c.text for c in index.chunks]})
            client = _client(build)
            result = client.index(input_documents=docs)
            if result.has_errors or not result.outputs:
                raise RuntimeError(f"Microsoft GraphRAG indexing failed: {result.errors}")
            # Reject an incomplete or misaligned index before promoting it.
            NativeMicrosoftGraphRAG(index, _local_context(client.config), client.config.local_search.top_k_entities)
            (build / "medical_provenance.json").write_text(json.dumps(expected, indent=2) + "\n", encoding="utf-8")
            if directory.exists():
                raise RuntimeError("Refusing to overwrite an existing GraphRAG index")
            build.replace(directory)
    if json.loads((directory / "medical_provenance.json").read_text(encoding="utf-8")) != expected:
        raise ValueError("Microsoft GraphRAG index provenance does not match the current benchmark")
    config = _client(directory).config
    return NativeMicrosoftGraphRAG(index, _local_context(config), config.local_search.top_k_entities)

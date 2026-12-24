"""ReMe-side PACE adapter: clients, orchestration, prompt and publish gate.

This package is intentionally outside ``prenatal_rag``.  It may import the
PACE service contracts and core selection helpers; the PACE package must not
import this package.
"""

from __future__ import annotations

from reme_pace_adapter.client import (
    HttpPaceKbClient,
    InProcessPaceKbClient,
    PaceKbClient,
)
from reme_pace_adapter.context import (
    ContextWindowOptimizer,
    ContextWindowRequest,
    ReMeContextOptimizer,
)
from reme_pace_adapter.facets import (
    RemePlusConfig,
    RemePlusContext,
    RemePlusFragment,
    RemePlusResult,
    build_answer_contract,
    decompose_question,
    fragments_from_reme_hits,
    plan_search_facets,
    rerank_reme_context,
    select_reme_plus,
)
from reme_pace_adapter.gate import PaceGateError, PublicationDecision, verify_and_decide
from reme_pace_adapter.history_archive import HistoryArchiveError, SQLiteHistoryArchive
from reme_pace_adapter.history_compaction import (
    ReMeCompactionError,
    compact_history,
    create_reme_compaction_step,
    protected_user_message,
)
from reme_pace_adapter.pipeline import (
    AnswerGateError,
    EvidenceStoreBackend,
    HttpReMeBackend,
    ReMeGraphResponse,
    ReMePlusPipeline,
    ReMePlusPipelineConfig,
    ReMePlusPipelineResult,
    ReMeSearchBackend,
    ReMeSearchResponse,
    ReMeSdkBackend,
    audit_reme_plus_answer,
    finalize_answer,
    finalize_with_fallback,
    normalize_reme_search_response,
    normalize_reme_traverse_response,
)
from reme_pace_adapter.prompt import DEFAULT_SYSTEM_PROMPT, generation_messages
from reme_pace_adapter.qa import (
    HistoryQaResult,
    QaResult,
    create_answer_workflow,
    create_local_experiment_workflow,
    run_qa,
    run_qa_local_experiment,
    run_qa_with_reme,
)
from reme_pace_adapter.retrieval import PaceKbSearchBackend

__all__ = [
    "PaceKbClient",
    "InProcessPaceKbClient",
    "HttpPaceKbClient",
    "ContextWindowOptimizer",
    "ContextWindowRequest",
    "ReMeContextOptimizer",
    "PaceKbSearchBackend",
    "PaceGateError",
    "PublicationDecision",
    "verify_and_decide",
    "DEFAULT_SYSTEM_PROMPT",
    "generation_messages",
    "QaResult",
    "HistoryQaResult",
    "create_answer_workflow",
    "create_local_experiment_workflow",
    "run_qa",
    "run_qa_local_experiment",
    "run_qa_with_reme",
    "ReMeCompactionError",
    "HistoryArchiveError",
    "SQLiteHistoryArchive",
    "compact_history",
    "create_reme_compaction_step",
    "protected_user_message",
    "RemePlusConfig",
    "RemePlusContext",
    "RemePlusFragment",
    "RemePlusResult",
    "build_answer_contract",
    "decompose_question",
    "fragments_from_reme_hits",
    "plan_search_facets",
    "rerank_reme_context",
    "select_reme_plus",
    "AnswerGateError",
    "EvidenceStoreBackend",
    "HttpReMeBackend",
    "ReMeGraphResponse",
    "ReMePlusPipeline",
    "ReMePlusPipelineConfig",
    "ReMePlusPipelineResult",
    "ReMeSearchBackend",
    "ReMeSearchResponse",
    "ReMeSdkBackend",
    "audit_reme_plus_answer",
    "finalize_answer",
    "finalize_with_fallback",
    "normalize_reme_search_response",
    "normalize_reme_traverse_response",
]

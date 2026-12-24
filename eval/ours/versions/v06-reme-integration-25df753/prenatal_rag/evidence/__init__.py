"""证据证据集合选择（§5.2）。"""

from __future__ import annotations

from prenatal_rag.evidence.joint_selection import (
    ComparisonRequirement,
    EvidenceVersion,
    JointCandidate,
    JointSelection,
    JointSelectionConfig,
    brute_force_best,
    objective_value,
    select_joint,
)
from prenatal_rag.evidence.selection import (
    EvidenceBucket,
    EvidenceCandidate,
    EvidenceRole,
    SelectedEvidence,
    select_evidence,
)
from prenatal_rag.evidence.supersession import SupersessionGraph
from prenatal_rag.evidence.version_citations import (
    VersionCitationReport,
    VersionCitationStatus,
    verify_version_citations,
)
from prenatal_rag.evidence.reme_plus_pipeline import (
    HttpReMeBackend,
    EvidenceStoreBackend,
    ReMeSdkBackend,
    ReMeGraphResponse,
    ReMePlusPipeline,
    ReMePlusPipelineConfig,
    ReMePlusPipelineResult,
    ReMeSearchResponse,
    AnswerGateError,
    finalize_answer,
    finalize_with_fallback,
    normalize_reme_search_response,
    normalize_reme_traverse_response,
)
from prenatal_rag.evidence.reme_plus import plan_search_facets

__all__ = [
    "EvidenceBucket",
    "EvidenceCandidate",
    "EvidenceRole",
    "ComparisonRequirement",
    "EvidenceVersion",
    "JointCandidate",
    "JointSelection",
    "JointSelectionConfig",
    "SelectedEvidence",
    "SupersessionGraph",
    "VersionCitationReport",
    "VersionCitationStatus",
    "brute_force_best",
    "objective_value",
    "select_evidence",
    "select_joint",
    "verify_version_citations",
    "HttpReMeBackend",
    "EvidenceStoreBackend",
    "ReMeSdkBackend",
    "ReMeGraphResponse",
    "ReMePlusPipeline",
    "ReMePlusPipelineConfig",
    "ReMePlusPipelineResult",
    "ReMeSearchResponse",
    "AnswerGateError",
    "finalize_answer",
    "finalize_with_fallback",
    "normalize_reme_search_response",
    "normalize_reme_traverse_response",
    "plan_search_facets",
]

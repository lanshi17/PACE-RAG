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
from prenatal_rag.evidence.coverage_balance import (
    annotate_coverage_metadata,
    apply_optimization_profile,
    profile_from_env,
    term_jaccard_similarity,
)
from prenatal_rag.evidence.obligation_ledger import build_obligation_ledger
from prenatal_rag.evidence.selection import (
    EvidenceBucket,
    EvidenceCandidate,
    EvidenceLevel,
    EvidenceRole,
    SelectedEvidence,
    evidence_level_for_roles,
    select_evidence,
)
from prenatal_rag.evidence.supersession import SupersessionGraph
from prenatal_rag.evidence.version_citations import (
    VersionCitationReport,
    VersionCitationStatus,
    verify_version_citations,
)

__all__ = [
    "EvidenceBucket",
    "EvidenceCandidate",
    "EvidenceLevel",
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
    "annotate_coverage_metadata",
    "apply_optimization_profile",
    "profile_from_env",
    "term_jaccard_similarity",
    "evidence_level_for_roles",
    "select_evidence",
    "select_joint",
    "verify_version_citations",
    "build_obligation_ledger",
]

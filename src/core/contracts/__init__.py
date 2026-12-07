"""
src/core/contracts/__init__.py — Re-export có kiểm soát cho 4 miền hợp đồng.
"""
from src.core.contracts.agent import (
    EpistemicState,
    InfoDomain,
    PlanStep,
    PlanTrace,
    RequestOrigin,
    SideEffectRecord,
    SourceHealth,
    ToolOperator,
    WorkingState,
)
from src.core.contracts.evidence import (
    EvidenceSpan,
    ExtractionMethod,
    GroundingMethod,
    ParseQualityReport,
    SectionRole,
    make_evidence_id,
)
from src.core.contracts.memory import (
    CognitiveTrait,
    MemorySyncResult,
    TraitBlock,
    TraitSource,
    TraitStatus,
)
from src.core.contracts.scientific import (
    CanonicalConcept,
    ClaimBatchOutput,
    ClaimExtractionInput,
    ClaimOrigin,
    ConceptRole,
    ScientificClaim,
)

__all__ = [
    "SectionRole",
    "GroundingMethod",
    "ExtractionMethod",
    "EvidenceSpan",
    "ParseQualityReport",
    "make_evidence_id",
    "EpistemicState",
    "SourceHealth",
    "RequestOrigin",
    "InfoDomain",
    "WorkingState",
    "ToolOperator",
    "PlanStep",
    "PlanTrace",
    "SideEffectRecord",
    "TraitBlock",
    "TraitSource",
    "TraitStatus",
    "CognitiveTrait",
    "MemorySyncResult",
    "ConceptRole",
    "ClaimOrigin",
    "ClaimExtractionInput",
    "ClaimBatchOutput",
    "ScientificClaim",
    "CanonicalConcept",
]

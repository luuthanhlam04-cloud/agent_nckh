# ADR-015: EvidenceSpan Backbone, Parse Quality Gate & M5–M7 Claim Graph

## Status
Accepted

## Context
Digital Scholar previously stored coarse unverified entities in Neo4j and chunk text without `paper_id`, `document_version`, or normalized section roles in Qdrant. In addition, `Neo4jManager` interpolated `node_type` and `rel_type` directly via Python f-strings without a strict allowlist, creating a Cypher label-injection surface if LLM extraction returned unexpected labels, while `entity_extractor.py` directly imported `src.infrastructure` inside `src/core/` (violating `A006`).

## Decision
1. Introduce domain-segmented immutable contracts in `src/core/contracts/evidence.py` and `scientific.py` (`EvidenceSpan`, `ParseQualityReport`, `ClaimExtractionInput`, `ScientificClaim`, `CanonicalConcept`).
2. Compute `EvidenceSpan` character offsets against `parent_text` (handling child chunks ~40 words cleanly) and enforce deterministic 3-tier verification (`exact -> normalized -> fuzzy`) before any `ScientificClaim` enters Neo4j (`grounding_verified == True`).
3. Keep 7 fixed upper concept roles (`Problem`, `Method`, `Dataset`, `Metric`, `Baseline`, `Assumption`, `Limitation`) and map multilingual EN/VI mentions into unified `CanonicalConcept` hubs with `merge/split` support.
4. Enforce `ALLOWED_NODE_LABELS` and `ALLOWED_REL_TYPES` whitelists in `Neo4jManager` and enforce strict Dependency Inversion on `GeminiEntityExtractor` via `ILLMClient`.

## Consequences
- Every Co-Analyst observation and cross-paper comparison traces directly back to verified source text (`paper_id`, `page`, `doc_path`).
- Existing `qdrant_storage` collections require a one-time `tools/reindex.py --confirm` to populate `paper_id`, `document_version`, `doc_path`, and `section_role`.

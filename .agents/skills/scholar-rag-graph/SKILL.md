---
name: scholar-rag-graph
description: >-
  Knowledge Representation & Reasoning (KR&R) document & graph engineering for
  Digital Scholar (agent_nckh): Qdrant + Neo4j Dual-Write ingestion, C5
  Heading-Aware & hybrid_parser_graphrag (M1/M5/M6/M7) patterns, ScientificClaim
  graph, HybridRAG retrieval & Voyage reranking, FailoverLLM, Obsidian Research
  Journal, DocxExporter, and tools/ RAG diagnostics. Use when modifying src/db/,
  src/utils/parser.py, entity_extractor.py, watchdog_listener.py,
  research_journal.py, docx_exporter.py, or config/rag.yaml. For personal user
  memory CRUD or logic tool selection, use scholar-cognitive-memory.
  Trigger phrases: "RAG", "Qdrant", "Neo4j", "Dual-Write", "chunking",
  "hybrid parser", "ScientificClaim", "reranker", "Obsidian", "PDF parser",
  "docx export", "knowledge health", "reindex".
---

# Digital Scholar KR&R, HybridParser & GraphRAG Engineer

> **Scope Boundary**: Owns **scientific document ingestion, Qdrant + Neo4j `ScientificClaim` storage, and retrieval**. Pair with `scholar-cognitive-memory` when touching `User_Profile.md`, `SQLiteMemoryStore` CRUD, or logic tool routing.

## Iron Laws

1. **DUAL-WRITE INVARIANT (NO RE-INDEXING TRAP)**: Every document ingested into Qdrant MUST simultaneously write its physical structure tree (`:Paper -> :Section -> :Chunk`) into Neo4j at **$0 API**, storing `qdrant_id` on every `:Chunk` node.
2. **DANGER — `tools/reindex.py`**: `tools/reindex.py` wipes `qdrant_storage/` and re-ingests `Obsidian_Vault/02_Knowledge/*.pdf` into Qdrant **ONLY** (breaks Neo4j sync!). Migrate it to `HybridRAG.ingest_document()` before running on live data.
3. **INHERIT `hybrid_parser_graphrag` DISCIPLINE (ZERO FREE-FORM GRAPH GARBAGE)**:
   - Note: Current `src/core/entity_extractor.py` extracts unconstrained free-form labels (legacy debt). When upgrading GraphRAG (Phase B), apply the proven **M1 -> M5 -> M6 -> M7** pipeline from `NCKH/hybrid_parser_graphrag`:
     - **M1 Signal Preservation**: Keep structural cues (heading depth, numbering `1.1`, figure/table captions, citations) before chunking.
     - **M5 Selective Candidate Router ($0)**: Score chunks via regex patterns + anchor embeddings so ONLY high-value scientific chunks (Contribution, Method, Assumption, Result, Limitation) call the LLM — skip boilerplate/references (saves 70–80% tokens).
     - **M6 Grounded Extraction**: Fixed upper categories + **mandatory verbatim `evidence` span** (0% hallucination) + `B007` `response_schema`.
     - **M7 Deterministic Canonical Mapper ($0 Python)**: Normalize synonyms (`"Graph-based RAG"` -> `GraphRAG`) via Python taxonomy dictionary, never free-form LLM naming.
4. **GRACEFUL DEGRADATION**: Neo4j offline -> Qdrant vector fallback; Voyage offline -> `NoOpReranker`; OpenRouter 402/403/429 -> `FailoverLLMClient` switches to Gemini Direct.
5. **STREAMING GENERATOR (`A005`) & CENTRALIZED PROMPTS**: Generators must `yield` (never `return <val>`); all prompts live in `src/core/prompt_builder.py`; RAG knobs live in `config/rag.yaml`.

## Schema, `ScientificClaim` Hypergraph & Ops Tools

Read [references/krr-schema.md](./references/krr-schema.md) for Qdrant payloads, Neo4j physical + `ScientificClaim` hypergraph schema (adapted from `GLOBAL_NORM`), Whole-Paper panoramic retrieval, and Obsidian Vault layout.

Built-in ops tools: `tools/knowledge_health.py`, `tools/benchmark_rag.py`, `tools/view_qdrant.py`, `tools/test_keys.py`.

## Verification

```powershell
.\venv\Scripts\python.exe -m unittest tests.test_research_journal tests.test_tier_a tests.test_tier_b -v
.\venv\Scripts\python.exe .agents\skills\scholar-architect\scripts\check_arch.py
```

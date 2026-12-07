# Digital Scholar KR&R Schema & HybridParser Blueprint

## 1. Qdrant Vector Store (`src/db/hybrid_rag.py`)
- **Collection Name**: `scholar_knowledge` (`QDRANT_COLLECTION_NAME`)
- **Storage**: Local persistent folder `qdrant_storage/`
- **Point Payload Contract**:
  - `text`: Micro-chunk (Child) or page/section (Parent) text with C5 prefix `[Paper | Section | Trang]`.
  - `source`: Document filename/identifier.
  - `section`: Detected heading title (Abstract, Introduction, Methodology, Experiments, Limitations...).
  - `page`: Integer page number.
  - `parent_id`: UUID linking Child chunk -> Parent chunk.
- **Config (`config/rag.yaml` -> `src/shared/rag_config.py`)**:
  - `dev_mode`: `true` | `false`
  - `embedding.provider`: `"gemini"` | `"e5"` *(never mix dimensions!)*
  - `reranker.enabled`: `true` | `false`; `reranker.provider`: `"voyage"` | `"gemini"` | `"none"`
  - `retrieval.wide_factor`: `4`; `retrieval.top_k`: `5`
  - `context.max_chunk_tokens`: `20000`; `context.prompt_version`: `"v1"`

## 2. Neo4j Graph Schema: Physical Tree + `ScientificClaim` Hypergraph
- **Layer 1 — Physical Structure Tree ($0 API Dual-Write, Active Now)**:
  ```cypher
  (:Paper {name: $source, total_chunks: $n})
    -[:HAS_SECTION]->(:Section {name: $paper_section, role: $section_role})
    -[:HAS_CHUNK]->(:Chunk {name: $chunk_id, qdrant_id: $chunk_id, preview: $preview_120})
  ```
  *Enables Whole-Paper Panoramic Sweep*: Retrieve 1 representative summary/anchor per `:Section` alongside top-k Child chunks so the Co-Analyst sees `Abstract <-> Method <-> Experiments/Limitations` simultaneously.

- **Layer 2 — `ScientificClaim` Hypergraph (Phase B/C, inherited from `hybrid_parser_graphrag` `GLOBAL_NORM`)**:
  ```cypher
  (:Chunk)-[:MENTIONS]->(c:ScientificClaim {id: $cid, polarity: "SUPPORTS|OUTPERFORMS|CONTRADICTS", evidence: $verbatim_quote})
  (c)-[:USES_METHOD]->(:Method {canonical_id: $m_id})
  (c)-[:ON_DATASET]->(:Dataset {canonical_id: $d_id})
  (c)-[:UNDER_ASSUMPTION]->(:Assumption {text: $cond})     // Mirrors HAS_CONDITION in Legal UKG
  (c)-[:HAS_LIMITATION]->(:Limitation {text: $lim})        // Mirrors HAS_EXCEPTION in Legal UKG
  ```

## 3. SQLite Memory Store (`src/db/memory_store.py`)
- Implements `IMemoryStore` (`src/core/interfaces.py`):
  - Current tables: `daily_summaries`, `quick_notes`, `memories`, `retrieval_log`.
  - Planned Phase A upgrade (see `scholar-cognitive-memory`): Full CRUD + `source ('manual'|'distilled')` + bidirectional sync with `Obsidian_Vault/00_Cognitive_Profile/User_Profile.md`.

## 4. Obsidian Vault Layout (`OBSIDIAN_VAULT_PATH`)
- `Obsidian_Vault/00_Cognitive_Profile/`: *(Phase A)* Human-editable `User_Profile.md` (thinking style, attitude, research taste, active traits).
- `Obsidian_Vault/01_Inbox/`: Watched by `watchdog_listener.py` for automatic Dual-Write ingestion.
- `Obsidian_Vault/02_Knowledge/`: Processed knowledge documents archive.
- `Obsidian_Vault/05_Research_Journal/`: Daily Markdown files (`YYYY-MM-DD.md`) for Methodological Gems, Hidden Caveats, and Research Gaps.

# Cognitive Profile, Memory CRUD & Pragmatic Logic Blueprint

## 1. Bidirectional Personal Cognitive Profile (`MemFS` + `SQLite`)

### A. Human-Editable Frontstage: `Obsidian_Vault/00_Cognitive_Profile/User_Profile.md`
Structured into 4 concise Core Memory Blocks (< 1,200 tokens total so it can be injected cleanly into `PromptContext`):
1. **`## 1. Thinking Style (Cách tư duy)`**: Likes first-principles logic & knowledge representation over mechanical engineering hacks; values whole-picture synthesis; dislikes bloated academic over-engineering.
2. **`## 2. Collaboration Attitude (Thái độ đồng hành)`**: Co-analyze *with* the user, never think *instead* of the user; point out reusable methodological gems and hidden caveats; be candid and direct.
3. **`## 3. Research & Engineering Taste (Gu kỹ thuật)`**: Hybrid deterministic ($0 Rule/Regex/Ontology) + grounded AI (`evidence` mandatory); clean modular code.
4. **`## 4. Active Focus & Learned Traits (Đúc kết động)`**: Bullet items with metadata tags `[id:t01 | src:manual|distilled | conf:0.9 | updated:YYYY-MM-DD]`.

### B. Backstage CRUD Contract (`IMemoryStore` -> `SQLiteMemoryStore`)
Upgrade `memories` table from append-only to full lifecycle CRUD:
- Columns: `slug TEXT UNIQUE`, `block TEXT`, `content TEXT`, `source TEXT ('manual'|'distilled')`, `confidence REAL`, `status TEXT ('active'|'archived')`, `updated_at TEXT`.
- Operations exposed to both User (voice/chat commands: *"Nhớ giúp tôi..."*, *"Sửa ghi nhớ..."*, *"Xóa mục..."*, *"Cho tôi xem hồ sơ tư duy"*) and `MemoryConsolidator`:
  - `upsert_trait(slug, block, content, source, confidence)` — rejects overwriting `source='manual'` when caller is `'distilled'`.
  - `delete_trait(slug_or_keyword)` / `archive_trait(slug)`
  - `sync_with_markdown(md_path)` — hash/mtime check so manual edits in Obsidian win automatically.

---

## 2. Pragmatic KR&R Logic Tool Selection (Hướng A — Fast & Playable)

Instead of dumping 15 raw JSON tool schemas into an LLM or hardcoding a binary `daily_task | research_query` split:

### A. Epistemic World Boundary (Brachman & Levesque Ch. 11)
| Domain | Assumption | Meaning of "Not Found" | Next Action |
| :--- | :--- | :--- | :--- |
| **Personal State** (Calendar, OS, Notes, Profile) | **Closed-World (CWA)** | Fact is `False` / slot is free | Answer directly ($0 / low latency) |
| **Scientific Vault** (Qdrant, Neo4j Papers) | **Open-World (OWA / `~K(phi)`)** | Epistemic gap ("Agent knows it doesn't know `phi` yet") | Trigger Web Search / ask user / log Research Gap |

### B. Lightweight Knowledge Operators (Ch. 15 STRIPS-Lite, ~150 lines pure Python)
Each tool registers a declarative descriptor:
```python
@dataclass(frozen=True)
class ToolOperator:
    name: str
    requires: frozenset[str]   # Preconditions in WorkingMemory, e.g. {"grounded_context"}
    provides: frozenset[str]   # Effects added to WorkingMemory, e.g. {"docx_artifact"}
    world: str                 # "CWA" | "OWA"
    cost_tier: int             # 0 ($0 local) | 1 (fast flash) | 2 (deep pro)
```
- **Step 1**: Lightweight Goal Parser maps user input -> target `goal_predicates` (e.g., `{"free_slot_checked", "docx_artifact"}`).
- **Step 2**: Deterministic Python backward-chainer resolves preconditions (`docx_artifact` requires `grounded_context` -> schedules `HybridRAG` before `DocxExporter`), Preferring lowest `cost_tier` and highest epistemic trust, and logs a human-readable **Explainable Reasoning Trace**.

---

## 3. Panoramic Whole-Paper Co-Analyst Lenses

Replace the static string in `ResearchJournalService.generate_socratic_prompt()` with context-aware co-analysis driven by whole-paper structure + `User_Profile.md`:
1. **Panoramic Sweep**: Compare `Abstract/Intro Claims` <-> `Methodology Core` <-> `Experiments/Setup/Limitations` across the whole document (via Neo4j `:Paper -> :Section -> :Chunk` tree) so the agent sees cross-section links a human reading one page misses.
2. **Lens A — Methodological Gem**: Highlight 1 transferable design trick/methodology in the paper and why it fits (or contrasts with) the user's current project.
3. **Lens B — Hidden Detail / Implicit Assumption**: Pinpoint 1 quiet assumption, dataset filter, hyperparameter sensitivity, or unstated edge case buried in middle/late sections, citing `[Section | Page | Quote]`.
4. **Co-Analyst Framing**: End with a focused analytical question inviting the user's judgment — never a pre-chewed conclusion.

---

## 4. Phased Implementation Roadmap (`A -> B -> C`)
- **Phase A (Fastest & High-Fun)**: Build `User_Profile.md` <-> `SQLite` CRUD + Logic `ToolOperator` planner + upgrade Co-Analyst prompt lenses.
- **Phase B (Balanced Core Upgrade)**: Port `hybrid_parser_graphrag` patterns (M1 signal preservation, M5 selective candidate router, M6 `evidence`-grounded `ScientificClaim`, M7 Python canonical mapper) into `agent_nckh` ingestion.
- **Phase C (Deep Research Track)**: Cross-paper contradiction & assumption-propagation rules over Neo4j (`ScientificClaim` graph).

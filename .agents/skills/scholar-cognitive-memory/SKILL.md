---
name: scholar-cognitive-memory
description: >-
  Personal Cognitive Twin memory (CRUD + bidirectional Obsidian Markdown <->
  SQLite sync + nightly distillation), pragmatic KR&R logic tool selection
  (Operator Preconditions/Effects, Closed-World vs Open-World), and Panoramic
  Co-Analyst behavior for Digital Scholar (agent_nckh). Use when modifying
  memory_store.py, memory_consolidator.py, conversation_memory.py,
  coordinator.py, orchestrator.py routing, or prompt_builder.py user-alignment
  and co-analysis lenses. Do NOT use for Qdrant/Neo4j PDF ingestion (use
  scholar-rag-graph).
  Trigger phrases: "lưu trữ tri thức cá nhân", "phong cách tư duy",
  "cognitive profile", "memory CRUD", "sửa xóa memory", "auto chọn tool logic",
  "cùng phân tích bài báo", "chi tiết ẩn", "phương pháp luận hay".
---

# Digital Scholar Cognitive Memory & Pragmatic Logic Mind

> **Scope Boundary**: Owns **who the user is (Cognitive Profile CRUD)**, **how the agent selects tools logically (Hướng A)**, and **how it co-analyzes alongside the user**. For PDF/Qdrant/Neo4j document pipelines (Hướng B), pair with `scholar-rag-graph`.

## Iron Laws

1. **DUAL-SURFACE EDITABLE MEMORY (NO BLACK-BOX LOCK-IN)**:
   - User profile & thinking traits MUST never be trapped solely inside opaque SQLite rows (`memories` table is currently append-only without update/delete!).
   - Pair **Human-Editable Markdown** (`Obsidian_Vault/00_Cognitive_Profile/User_Profile.md`) with **Structured SQLite CRUD** (`IMemoryStore`: `add`, `update`, `delete`, `deprecate`, `list_by_block`).
2. **MANUAL AUTHORITY > AUTO-DISTILLATION (BELIEF REVISION)**:
   - Every trait carries `source: "manual" | "distilled"` and `confidence: 0.0..1.0`.
   - Direct user edits (in Obsidian or via chat/voice CRUD commands) have **immutable priority (`1.0`)**. Nightly/session distillation (`MemoryConsolidator`) must reconcile via `ADD | UPDATE | SUPERSEDE | DELETE` — never overwrite `manual` entries and never blindly append duplicates.
3. **SCHEDULER THREAD SAFETY**: `memory_consolidator.py` MUST use APScheduler `BackgroundScheduler` (thread-based), NEVER `AsyncIOScheduler` (collides with PyQt6 Main Thread event loop). Move hardcoded `_REDUCE_SYSTEM_PROMPT` into `src/core/prompt_builder.py` when editing.
4. **PRAGMATIC KR&R — NEVER OVER-ENGINEER**:
   - Apply KR&R at a **tractable, lightweight level** (Brachman & Levesque Ch. 8, 11, 15, 16 *Vivid Knowledge*): lightweight Python `Operator(preconditions, effects, trust, cost)` + Closed-World (personal data) vs Open-World (`~K(phi)` on scientific vault). Never build slow full First-Order theorem provers.
5. **CO-ANALYST, NEVER THINK-FOR-USER**:
   - Ban generic static Socratic boilerplate (`research_journal.py:generate_socratic_prompt` is currently a static string!).
   - Act as a **Panoramic Co-Analyst** scanning the whole paper simultaneously to surface two concrete signals with exact section/page `evidence`:
     1. **Methodological Gem**: *"Bài này có 1 thiết kế/phương pháp luận rất đáng học ở mục X..."* (matched against user's `Research_Taste`).
     2. **Hidden Caveat / Cross-Section Tension**: *"Có 1 chi tiết ẩn ở mục thực nghiệm/phụ lục (mục Y) làm giới hạn tuyên bố ở Abstract..."*

## Implementation Blueprints

Read [references/cognitive-profile-and-logic.md](./references/cognitive-profile-and-logic.md) for the exact `User_Profile.md` 4-block structure, `IMemoryStore` CRUD schema, Pragmatic Logic Tool Planner (Hướng A), and Phased Roadmap (`A -> B -> C`).

## Verification

```powershell
.\venv\Scripts\python.exe .agents\skills\scholar-debug-verify\scripts\verify_gate.py
.\venv\Scripts\python.exe .agents\skills\scholar-skill-maintainer\scripts\audit_skills.py
```

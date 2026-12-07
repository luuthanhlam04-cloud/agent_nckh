---
name: scholar-safe-refactor
description: >-
  Surgical, zero-regression refactoring for large/God files (>500-1000 lines),
  God classes, long functions, and folder/module reorganization in Digital
  Scholar (agent_nckh) using Mikado Method, Strangler Fig facades,
  characterization tests, and state-coupling analysis. Use when splitting
  monolithic files (spotlight.py, voice_engine.py, hybrid_rag.py,
  orchestrator.py, parser.py, main.py), cleaning folder structure, or breaking
  down Tier B GodFile/LongClass/LongFunction warnings without breaking
  existing flows, imports, or tests. Do NOT use for greenfield feature design
  or writing ADRs (use scholar-architect) or visual restyling (use
  scholar-anime-ui).
  Trigger phrases: "file khổng lồ", "tách file", "refactor lớn", "GodFile",
  "God class", "gọn folder", "tổ chức lại code", "tách spotlight.py",
  "tách hybrid_rag.py", "split large file", "safe refactor", "strangler fig".
---

# Digital Scholar Safe Refactoring & Module Hygiene

> **Scope Boundary**: This skill governs **surgical decomposition of large files (>500–1,000+ lines) and folder organization without behavioral regression**. Pair with `scholar-pyqt-threading` when splitting `src/ui/` files, and with `scholar-architect` when introducing new `ABC` interfaces or ADRs.

## The 6 Iron Laws of Zero-Regression Surgery

1. **NO BIG-BANG REWRITES**: Never rewrite or split a >500-line file in one sweeping edit. Extract **ONE cohesive seam per atomic step**, keeping each diff focused and reviewable.
2. **NEVER MIX REFACTORING AND BEHAVIOR CHANGES**: Zero new features, zero bugfixes, zero prompt/UI restyling during a structural split. Runtime behavior before and after MUST be 100% identical.
3. **X-RAY BEFORE CUTTING (MIKADO METHOD)**: Never move a function/class before running `scripts/analyze_refactor.py <target_file>` to map:
   - **Blast Radius**: Every caller across `src/`, `main.py`, `tests/`, and `tools/`.
   - **Shared State Seams**: Which `self._*` fields each method reads/writes.
   - **Leaf Nodes First**: Extract zero-dependency pure helpers first, stateful controllers second, orchestrators last.
4. **FACADE RE-EXPORT COMPATIBILITY (STRANGLER FIG)**: When splitting `foo.py` into new modules or a package, **re-export all original public symbols** from the original import path (`foo.py` or `foo/__init__.py`) so zero external callers (`main.py`, `tests/`, `tools/`) break. Migrate callers only after tests are green.
5. **ANTI-OVER-FRAGMENTATION (FOLDER HYGIENE LAW)**:
   - Target module size: **150–400 lines** with one cohesive domain responsibility.
   - Never shatter 1 large file into 15 microscopic 20-line files (`helpers_1.py`, `utils_2.py`) or split arbitrarily by line count.
   - Max folder depth under `src/<layer>/`: **2 levels** (e.g., `src/ui/spotlight/` or sibling modules in `src/db/`).
   - Verify `rules/dependency_map.py` (`get_layer()`) still maps every new file to its intended layer (`A006`), and remember AST rules keyed by filename (e.g., `C004 GCDiscipline` checks `voice_engine.py`, `A008` checks `semantic_interceptor.py`).
6. **GREEN-TO-GREEN ATOMIC LOOP**:
   - Before cutting a seam lacking tests, add a characterization test pinning its current public inputs/outputs.
   - After EVERY micro-extraction, run `verify_gate.py`. If RED, fix or revert immediately — never stack a second extraction on broken tests.

## 5-Step Surgical Workflow

1. **X-Ray Scan**:
   ```powershell
   .\venv\Scripts\python.exe .agents\skills\scholar-safe-refactor\scripts\analyze_refactor.py src\ui\spotlight.py
   ```
2. **Consult Blueprint**: Check [references/refactor-blueprints.md](./references/refactor-blueprints.md) for pre-mapped seams and hidden traps in `agent_nckh`'s largest files (`spotlight.py`, `voice_engine.py`, `hybrid_rag.py`, `orchestrator.py`, `parser.py`, `main.py`).
3. **Lock Safety Net**: Verify existing tests pass (or add characterization tests for the seam's entry points).
4. **Extract 1 Cohesive Seam**:
   - Move leaf helpers or 1 cohesive controller class into its target module.
   - Wire delegation + keep backward-compatible re-exports in the original file.
5. **Verify Green & Sync Skills**:
   ```powershell
   .\venv\Scripts\python.exe .agents\skills\scholar-debug-verify\scripts\verify_gate.py
   .\venv\Scripts\python.exe .agents\skills\scholar-skill-maintainer\scripts\audit_skills.py
   ```
   Update `signal-catalog.md` or `architecture-map.md` if any file paths or symbols moved.

---
name: scholar-architect
description: >-
  Clean Architecture design, Dependency Injection, ADR authoring, and layer
  governance for Digital Scholar (agent_nckh). Use when planning new features,
  adding ABC interfaces or modules, creating ADRs (docs/adr/), fixing Tier A
  dependency violations, or migrating toward V7+ roadmap milestones (Local
  LLM, Vision, Cross-Graph). For surgical splitting of monolithic files
  (>500-1000 lines) or reorganizing folders without regressions, pair with or
  delegate to scholar-safe-refactor.
  Trigger phrases: "design feature", "add interface", "write ADR",
  "clean architecture", "fix dependency direction", "V7 roadmap".
---

# Digital Scholar Architect

## Iron Laws

1. **NO CODE BEFORE BOUNDARY CHECK**: Before creating a file or adding an import, verify its layer in [references/architecture-map.md](./references/architecture-map.md). Higher layer -> lower layer only.
2. **RULE OF TWO FOR INTERFACES**: Only add a new `ABC` interface to `src/core/interfaces.py` when a second implementation already exists OR is explicitly planned (e.g., `ITTSProvider` for `EdgeTTS` + `VieNeuTTS`; `ILLMClient` for `OpenRouter` + `Gemini` + future `Ollama`).
3. **SINGLE WIRING ROOT**: All concrete class instantiation (`new`) belongs in `main.py`. Application classes receive interfaces via `__init__` constructor injection.
4. **NO HARDCODED PROMPTS OR ENV**: Prompts belong in `src/core/prompt_builder.py`; `os.getenv()` belongs in `src/shared/config.py`.

## Workflow: Designing a New Feature

### Phase 1: Classify Scope
- **Spike / POC** (e.g., benchmarking VieNeu-TTS or an Ollama model): Isolate completely outside `src/` (e.g., `tools/` or scratch folder). Do NOT touch `src/` until benchmark passes.
- **Bounded Change** (1–2 files inside one layer): Confirm layer direction, check signal contracts if touching `src/ui/`, implement, run AST check.
- **Architectural Feature** (new provider, new DB schema, new layer interaction): Write a short plan + draft an ADR in `docs/adr/ADR-XXX-<slug>.md` (next available ID after `ADR-014`) before editing production code.

### Phase 2: Check Known Architectural Boundaries
Read [references/architecture-map.md](./references/architecture-map.md) when adding modules or interfaces. Pay special attention to:
- `src/infrastructure/` is currently outside `rules/dependency_map.py`'s `LAYER_ORDER` — treat it as Layer 3 (Infrastructure) and do not import `src/ui/` from it.
- `src/core/interfaces.py` has a known historical duplicate `IRetriever` definition (lines 51 & 89) — clean up carefully without changing method signatures if touching that file.

### Phase 3: Safe Refactoring Playbook (Tier B Debt)
When refactoring Tier B warnings (`GodFile > 1000`, `LongClass > 500`, `LongFunction > 80`):
1. **Never refactor behavior and add features in the same commit.** Split cleanly.
2. **Priority targets** (from `.code_issues.md`):
   - `src/ui/spotlight.py` (1,233 lines / `SpotlightWindow` 1,113 lines): Extract cohesive controllers/mixins (e.g., `tts_player_controller.py`, `voice_flow_controller.py`) while keeping `pyqtSignal` signatures intact.
   - `main.py:main()` (179 lines): Extract `_build_rag_stack()`, `_build_orchestrator()`, `_build_ui_app()`.
   - `src/core/intent_sniffer.py:sniff()` (166 lines) & `src/core/orchestrator.py:run()` (128 lines): Extract pure helper methods keeping `yield` semantics intact (remember `A005`: no `return <value>` in generators).
3. **Preserve Public API**: Add type hints to every public function (`Tier C3`).

### Phase 4: Writing an ADR
Create `docs/adr/ADR-NNN-kebab-title.md` with sections:
1. **Status** (Proposed / Accepted / Superseded)
2. **Context** (Hardware, cost, latency, or coupling problem)
3. **Decision** (Exact pattern, interface, or library chosen)
4. **Consequences** (Trade-offs, rollback path, `.env` toggle)

## Deterministic Verification Gate

Run the fast AST Architecture Police check after any structural edit:

```powershell
.\venv\Scripts\python.exe .agents\skills\scholar-architect\scripts\check_arch.py
```

Exit criteria:
- **0 Tier A FAIL** (mandatory).
- **Zero new Tier B WARN** introduced by your change (ideally net reduction).

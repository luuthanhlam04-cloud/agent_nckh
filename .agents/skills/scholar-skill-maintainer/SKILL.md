---
name: scholar-skill-maintainer
description: >-
  Meta-skill to evolve, audit, prune, and detect codebase drift across the
  .agents/skills/ suite and root AGENTS.md as Digital Scholar (agent_nckh)
  grows into V7/V8+. Use when adding a new project skill, updating skill
  references after an ADR or major sprint, auditing frontmatter/token budgets,
  checking live codebase drift (signals/interfaces/AST rules), or updating
  routing eval scenarios.
  Trigger phrases: "update skills", "add new skill", "audit skills",
  "evolve AGENTS.md", "skill maintenance", "sync skill references",
  "skill drift".
---

# Digital Scholar Skill Suite Maintainer

## Iron Laws (Progressive Disclosure & Context Hygiene)

1. **THREE-TIER BUDGET DISCIPLINE**:
   - **Root `AGENTS.md`**: Always loaded -> keep **<= 5 KB** (hard Antigravity cap: 24 KB).
   - **Skill `SKILL.md`**: Loaded on-demand -> keep **<= 200 lines** (hard ceiling: 350 lines). Offload tables, schemas, and catalogs into `references/`.
   - **References & Scripts**: Unlimited depth, **1 hop only** from `SKILL.md`.
2. **SHARP BOUNDARIES & NEGATIVE TRIGGERS**: When two skills share files (e.g., `scholar-pyqt-threading` vs `scholar-anime-ui` on `src/ui/`), explicitly state **"Do NOT use for..."** in each `description` to prevent trigger collisions.
3. **ZERO CODEBASE DRIFT**: Skill references MUST mirror live code (`pyqtSignal`, `ABC` interfaces, AST `rule_id`). Never let `references/` go stale after refactoring.
4. **NO `README.md` INSIDE SKILL FOLDERS**: All docs belong in `SKILL.md` or `references/`.

## When to Update vs. Create a New Skill

- **Update an existing skill/reference** when:
  - A `pyqtSignal` or widget changes -> update `scholar-pyqt-threading/references/signal-catalog.md`.
  - An `ABC` interface or AST rule is added -> update `scholar-architect/references/architecture-map.md`.
  - A TTS provider / `voice_pack.json` changes -> update `scholar-voice-stack/`.
  - Qdrant/Neo4j schema or `config/rag.yaml` changes -> update `scholar-rag-graph/references/krr-schema.md`.
- **Create a new skill** ONLY when a distinct operational workflow emerges (e.g., `scholar-local-llm` for Ollama/OpenVINO quantization). Register it in `AGENTS.md` and add a scenario to [evals/routing_cases.json](./evals/routing_cases.json).

## Deterministic Audit & Drift Gate

```powershell
.\venv\Scripts\python.exe .agents\skills\scholar-skill-maintainer\scripts\audit_skills.py
```

Exit criteria: `0 Errors`, `0 Warnings` (zero live drift on signals, interfaces, AST rules, and routing evals).

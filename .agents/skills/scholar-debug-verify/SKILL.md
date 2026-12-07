---
name: scholar-debug-verify
description: >-
  Systematic root-cause debugging and mandatory verification-before-completion
  gate for Digital Scholar (agent_nckh). Use whenever diagnosing any bug,
  traceback, regression, test failure, or BEFORE claiming any task, bugfix,
  or commit is complete. Enforces root-cause isolation, 3-strike escalation,
  and fresh AST + unittest verification output.
  Trigger phrases: "debug", "fix bug", "traceback", "failing test", "verify",
  "ready to commit", "check code", "production check", "agent.log".
---

# Digital Scholar Systematic Debugging & Verification Gate

## The Two Iron Laws

1. **NO FIXES WITHOUT ROOT CAUSE INVESTIGATION FIRST**: Guessing or shotgun-patching symptoms is strictly forbidden. Trace the failure to its exact line and mechanism before editing any file.
2. **NO COMPLETION CLAIMS WITHOUT FRESH VERIFICATION EVIDENCE**: You are barred from saying "fixed", "passing", or "ready to commit" unless you ran the verification command in the **current turn** and read its full passing output.

## Part 1: 4-Phase Systematic Debugging

### Phase 1 — Capture Ground Truth
1. Read the latest traceback in `agent.log` (never rely on memory).
2. Check recent uncommitted edits via `git status --short` and `git diff`.
3. Identify whether the failure is:
   - **Architecture / Threading**: Main thread freeze, `RuntimeError: wrapped C/C++ object deleted`, `A001`–`A008`.
   - **External / Offline**: Network/DNS failure (`[Errno 11001] getaddrinfo failed`) to Neo4j, Voyage, Gemini, or Edge-TTS.
   - **Logic / Regression**: Signal payload mismatch, generator `return` swallowing message, stopword stripping over-eagerly.

### Phase 2 — Isolate Minimal Reproduction
- Write or run a single targeted test (`.\venv\Scripts\python.exe -m unittest tests.<module> -v`) that fails BEFORE your fix.
- For PyQt6 bugs, always trace both sides of the `pyqtSignal` connection.

### Phase 3 — Single Surgical Fix + Regression Test
- Fix the root cause cleanly without breaking layer boundaries (`A006`).
- Add/update a unit test in `tests/` using mocks (`MockKnowledgeStore`, etc.) so the bug can never silently return.

### Phase 4 — The 3-Strike Escalation Rule
- If **3 consecutive fix attempts fail**, **STOP immediately**.
- Do NOT try a 4th patch. Report what you tested, why each hypothesis failed, and propose an architectural discussion with the user.

## Part 2: Mandatory Verification Gate (Before Any Completion Claim)

Run the deterministic offline-safe Verification Gate script:

```powershell
.\venv\Scripts\python.exe .agents\skills\scholar-debug-verify\scripts\verify_gate.py
```

When online and preparing a release/merge, also run the full suite:

```powershell
.\venv\Scripts\python.exe production_check.py
```

### Gate Checklist (ALL must pass before claiming done)
- [ ] `verify_gate.py` returns exit code `0` (`0 Tier A FAIL`, all `unittest` cases in `tests/` PASS).
- [ ] No unintended files or secrets (`.env`, temp `.mp3`, scratch logs) staged in `git status`.
- [ ] Windows PowerShell note: Remember Windows PowerShell 5.1 does not support `&&`; chain commands with `;` and check `$LASTEXITCODE`.

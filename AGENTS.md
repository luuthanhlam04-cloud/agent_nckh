# Digital Scholar (`agent_nckh`) — Agent Engineering Constitution

> **Project**: Digital Scholar — Personal Research Cockpit & Desktop Voice Assistant (V6.0+)
> **Runtime**: Windows 11 (PowerShell), Python 3.11 (`.\venv\Scripts\python.exe`), PyQt6, Qdrant Local, Neo4j Aura, Obsidian Vault
> **Target Hardware**: Intel Core Ultra 7 155H (16C/22T, Intel DL Boost), 16 GB RAM, Intel Arc iGPU (**NO NVIDIA CUDA** — local AI must use ONNX Runtime CPU or OpenVINO, never PyTorch CUDA).

---

## 1. Non-Negotiable Iron Laws (Tier A — Violation = CI FAIL)

1. **Layered Dependency Direction (`A006`)**: Dependencies flow strictly downward toward Foundation:
   - `src/ui/` (Layer 4: Presentation) → `src/db/` (Layer 3: Infrastructure) → `src/core/`, `src/services/` (Layer 2: Application) → `src/core/interfaces.py` (Domain) → `src/shared/`, `src/utils/` (Layer 0: Foundation, imports zero internal layers).
   - Wire concrete objects ONLY in `main.py` via Dependency Injection.
2. **Main Thread Purity (`A001`, `A002`)**: Never call `time.sleep()`, blocking I/O, or network APIs in `src/ui/` or `main.py`. Never import `QtWidgets` (`QWidget`, `QMainWindow`, `QApplication`, `QDialog`) in `src/ui/workers.py`. Communicate across threads exclusively via `pyqtSignal`.
3. **Generator Law (`A005`)**: Any streaming generator function (with `yield`) must NEVER `return <value>`; always `yield` error or completion text so it reaches the UI caller.
4. **Pure Router (`A008`)**: `src/core/semantic_interceptor.py` only routes; never import `subprocess`, `yt_dlp`, `googleapiclient`, `webbrowser`, or call `os.startfile`. Delegate execution to `src/services/`.
5. **Single Dotenv & Safe Exceptions (`A003`, `A004`)**: Call `load_dotenv()` ONLY in `main.py` (or inside `if __name__ == "__main__":`). Never write bare `except:` or silent `except Exception: pass` without `logger`.
6. **Centralized Config & Prompts (`B005`, `B006`)**:
   - All `os.getenv()` calls live ONLY in `src/shared/config.py` (validated in `src/shared/settings.py`).
   - All LLM prompt templates live ONLY in `src/core/prompt_builder.py`.
   - Use `logger = logging.getLogger(__name__)`; never call `logging.basicConfig()` outside entry points.
7. **Fresh Verification Gate**: Never claim a change works, is fixed, or is ready to commit without running `.agents/skills/scholar-debug-verify/scripts/verify_gate.py` (or `.\venv\Scripts\python.exe production_check.py`) in the current turn and observing `0 FAIL`.

---

## 2. Project Skill Routing (Progressive Disclosure)

Load the matching skill from `.agents/skills/<name>/SKILL.md` before executing specialized work:

| Domain / Task | Activate Skill |
| :--- | :--- |
| Architecture design, new module/interface, ADR, layer direction (`A006`) | `scholar-architect` |
| Splitting large/God files (>500-1k lines), safe zero-regression refactoring, folder hygiene | `scholar-safe-refactor` |
| PyQt6 Spotlight HUD, `QThread` workers, widgets/styles, hotkeys, `pyqtSignal` changes | `scholar-pyqt-threading` |
| Radiant Anime / Visual Novel UI craft, filigree/particles, purging generic AI UI tropes | `scholar-anime-ui` |
| Silero VAD, Gemini STT, Edge-TTS / VieNeu-TTS ONNX, Intent Sniffer, character audio | `scholar-voice-stack` |
| Personal Cognitive Profile CRUD (`User_Profile.md` ↔ SQLite), logic tool routing, Co-Analyst lenses | `scholar-cognitive-memory` |
| Qdrant + Neo4j Dual-Write, HybridParser (M1/M5/M6/M7), `ScientificClaim` GraphRAG, Obsidian | `scholar-rag-graph` |
| Bug hunting, regression trace, test execution, pre-commit quality gate | `scholar-debug-verify` |
| Atomic Vietnamese commits, slicing working tree by layer, safe git hygiene | `atomic-commit-vn` |
| Adding, auditing, pruning, or evolving `.agents/skills/` as `agent_nckh` grows | `scholar-skill-maintainer` |

---

## 3. Core Commands

- **Fast AST + Unit Gate (offline-safe)**: `.\venv\Scripts\python.exe .agents\skills\scholar-debug-verify\scripts\verify_gate.py`
- **AST Architecture Police only**: `.\venv\Scripts\python.exe .agents\skills\scholar-architect\scripts\check_arch.py`
- **Full Production Check (requires network for live API tests)**: `.\venv\Scripts\python.exe production_check.py`
- **Audit Skills Health**: `.\venv\Scripts\python.exe .agents\skills\scholar-skill-maintainer\scripts\audit_skills.py`
- **Run App**: `.\venv\Scripts\python.exe main.py` (Run terminal as Administrator for Windows global hotkeys).

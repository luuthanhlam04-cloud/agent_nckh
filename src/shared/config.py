import os

GEMINI_API_KEY = os.getenv("GEMINI_API_KEY", "")
OPENROUTER_API_KEY = os.getenv("OPENROUTER_API_KEY", "")
VOYAGE_API_KEY = os.getenv("VOYAGE_API_KEY", "")
NEO4J_URI = os.getenv("NEO4J_URI", "")
NEO4J_USERNAME = os.getenv("NEO4J_USERNAME", "neo4j")
NEO4J_PASSWORD = os.getenv("NEO4J_PASSWORD", "")
WORKER_MODEL = os.getenv("WORKER_MODEL", "google/gemini-2.5-pro")
FAST_LLM_MODEL = os.getenv("FAST_LLM_MODEL", "gemini-2.5-flash")
VOICE_MODE = os.getenv("VOICE_MODE", "ptt")
OBSIDIAN_VAULT_PATH = os.getenv("OBSIDIAN_VAULT_PATH", "")
LOCALAPPDATA_DIR = os.getenv("LOCALAPPDATA", "")

# ─── UI, Persona & Voice Stack Settings ──────────────────────────────────────
THEME_MODE = os.getenv("THEME_MODE", "wibu").strip().lower()  # "wibu" | "jarvis"
TTS_PROVIDER = os.getenv("TTS_PROVIDER", "edge").strip().lower()  # "edge" | "vieneu"
TTS_VOICE = os.getenv(
    "TTS_VOICE",
    "vi-VN-HoaiMyNeural" if THEME_MODE == "wibu" else "vi-VN-NamMinhNeural",
)
TTS_RATE = os.getenv("TTS_RATE", "+0%")
TTS_PITCH = os.getenv("TTS_PITCH", "+0Hz")
AGENT_PERSONA = os.getenv(
    "AGENT_PERSONA", "wibu" if THEME_MODE == "wibu" else "jarvis"
).strip().lower()
VOICE_PACK_ID = os.getenv("VOICE_PACK_ID", "moonlit").strip() or "moonlit"
PARTICLES_ENABLED = os.getenv("PARTICLES_ENABLED", "true").strip().lower() in (
    "1",
    "true",
    "yes",
)
ARXIV_FETCH_ENABLED = os.getenv("ARXIV_FETCH_ENABLED", "false").strip().lower() in (
    "1",
    "true",
    "yes",
)

"""
rules/dependency_map.py — Layer topology cho Dependency Direction check (Ports & Adapters).

Thay đổi map này khi thêm module mới vào dự án.
Foundation (layer 0) không được import bất kỳ layer nào.
Dependency phải hướng xuống (layer cao → layer thấp).
"""

LAYER_ORDER: dict[str, int] = {
    "src/ui": 4,              # Presentation — layer cao nhất
    "src/db": 3,              # Infrastructure — Storage Adapters
    "src/infrastructure": 3,  # Infrastructure — External AI/TTS/LLM Adapters
    "src/core": 2,            # Application & Domain Core
    "src/services": 2,        # Application Services (cùng cấp với core)
    "src/utils": 0,           # Foundation — cross-cutting
    "src/shared": 0,          # Foundation — cross-cutting
}

ALWAYS_ALLOWED_PREFIXES: tuple[str, ...] = (
    # Standard library
    "os", "sys", "re", "gc", "io", "abc", "ast", "time", "uuid",
    "json", "math", "enum", "typing", "pathlib", "logging", "datetime",
    "threading", "asyncio", "collections", "contextlib", "dataclasses",
    "functools", "itertools", "subprocess", "concurrent",
    "hashlib", "difflib", "unicodedata", "sqlite3", "shutil", "tempfile",
    "wave", "audioop",
    # Third-party
    "PyQt6", "openai", "google", "qdrant_client", "neo4j",
    "sentence_transformers", "numpy", "fitz", "pptx", "docx",
    "watchdog", "apscheduler", "pyaudio", "edge_tts",
    "pyperclip", "keyboard", "win11toast", "ddgs",
    "pydantic", "dotenv", "lxml", "onnxruntime",
)


def get_layer(filepath: str) -> int:
    """Xác định layer của một file dựa trên đường dẫn."""
    norm = filepath.replace("\\", "/")
    for prefix, layer in LAYER_ORDER.items():
        if f"/{prefix}/" in norm or norm.endswith(f"/{prefix}"):
            return layer
    return -1


def is_internal_import(module_name: str) -> bool:
    """Kiểm tra xem import có phải internal module của dự án không."""
    if not module_name:
        return False
    return module_name.startswith("src.")


def get_import_layer(module_name: str) -> int:
    """Xác định layer của module được import."""
    if not module_name:
        return -1
    for prefix, layer in LAYER_ORDER.items():
        dot_prefix = prefix.replace("/", ".")
        if module_name.startswith(dot_prefix):
            return layer
    return -1

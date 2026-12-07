"""
tools/voice_studio.py — Công cụ dựng Voice Pack $0 trên CPU 155H (CLI + PyQt6 Moonlit UI).
Chức năng:
  - trim   : Cắt & lọc khoảng lặng file WAV 16kHz mono về 3–8 giây bằng Silero VAD ONNX sẵn có.
  - pack   : Tạo file assets/voices/<char_id>/voice_pack.json cắm thẳng vào agent_nckh.
  - preview: Nghe thử qua ITTSProvider (Edge-TTS / VieNeu ONNX).
  - --gui  : Mở cửa sổ PyQt6 Moonlit Studio.
"""
import argparse
import json
import sys
import wave
from pathlib import Path
from typing import Any, Dict, List, Optional

ROOT_DIR = Path(__file__).resolve().parent.parent
if str(ROOT_DIR) not in sys.path:
    sys.path.insert(0, str(ROOT_DIR))

from src.ui.silero_vad import SileroVAD  # noqa: E402


def trim_wav_with_vad(
    input_wav: Path,
    output_wav: Path,
    min_sec: float = 3.0,
    max_sec: float = 8.0,
) -> Dict[str, Any]:
    """Lọc khoảng lặng file WAV PCM16 16kHz mono bằng Silero VAD và cắt về tối đa 8 giây."""
    with wave.open(str(input_wav), "rb") as wf:
        rate = wf.getframerate()
        channels = wf.getnchannels()
        width = wf.getsampwidth()
        frames_bytes = wf.readframes(wf.getnframes())

    if width != 2 or channels != 1:
        raise ValueError("Chỉ hỗ trợ WAV PCM16 mono để cắt mẫu giọng chuẩn.")

    vad = SileroVAD(sample_rate=rate, threshold=0.45)
    chunk_samples = 480 if rate == 16000 else 240
    chunk_bytes = chunk_samples * width
    kept: List[bytes] = []
    max_bytes = int(max_sec * rate * width)

    for off in range(0, len(frames_bytes) - chunk_bytes + 1, chunk_bytes):
        chunk = frames_bytes[off : off + chunk_bytes]
        if vad.is_speech(chunk):
            kept.append(chunk)
        if len(kept) * chunk_bytes >= max_bytes:
            break

    pcm_out = b"".join(kept) if kept else frames_bytes[:max_bytes]
    output_wav.parent.mkdir(parents=True, exist_ok=True)
    with wave.open(str(output_wav), "wb") as out_wf:
        out_wf.setnchannels(1)
        out_wf.setsampwidth(2)
        out_wf.setframerate(rate)
        out_wf.writeframes(pcm_out)

    dur = round(len(pcm_out) / (rate * width), 2)
    return {"output_wav": str(output_wav), "duration_sec": dur, "meets_min_3s": dur >= min_sec}


def build_voice_pack(
    char_id: str,
    display_name: str,
    provider: str = "edge",
    tts_voice: str = "vi-VN-HoaiMyNeural",
    rate: str = "+0%",
    pitch: str = "+0Hz",
    ref_wav: str = "",
    events: Optional[Dict[str, str]] = None,
    base_dir: Optional[Path] = None,
) -> Path:
    """Xuất file assets/voices/<char_id>/voice_pack.json cho agent_nckh."""
    voices_root = base_dir or (ROOT_DIR / "assets" / "voices")
    pack_dir = voices_root / char_id
    pack_dir.mkdir(parents=True, exist_ok=True)
    payload = {
        "char_id": char_id,
        "display_name": display_name,
        "provider": provider,
        "tts_voice": tts_voice,
        "rate": rate,
        "pitch": pitch,
        "reference_wav": ref_wav,
        "events": events or {"greeting": "assets/greeting_wibu.mp3", "done": "", "error": ""},
    }
    out_path = pack_dir / "voice_pack.json"
    out_path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return out_path


def load_voice_pack(pack_path: Path) -> Dict[str, Any]:
    """Đọc và kiểm tra cấu trúc voice_pack.json."""
    data = json.loads(pack_path.read_text(encoding="utf-8"))
    for key in ("char_id", "provider", "tts_voice", "events"):
        if key not in data:
            raise ValueError(f"Thiếu khóa bắt buộc '{key}' trong {pack_path}")
    return data


def launch_studio_gui() -> int:
    """Mở giao diện PyQt6 Moonlit Voice Studio mỏng bọc lấy CLI lõi."""
    from PyQt6.QtWidgets import (
        QApplication,
        QComboBox,
        QFormLayout,
        QLabel,
        QLineEdit,
        QPushButton,
        QVBoxLayout,
        QWidget,
    )
    from src.ui.styles import INPUT_BOX_QSS, SEND_BTN_QSS

    app = QApplication.instance() or QApplication(sys.argv)
    win = QWidget()
    win.setWindowTitle("Digital Scholar — Moonlit Voice Studio ($0 CPU)")
    win.resize(480, 320)
    win.setStyleSheet("background-color: #120F21; color: #FFF8F0;")

    root = QVBoxLayout(win)
    title = QLabel("✦ Moonlit Voice Pack Builder ($0 ONNX / Edge)")
    title.setStyleSheet("color: #E8C589; font-weight: bold; font-size: 14px;")
    root.addWidget(title)

    form = QFormLayout()
    char_in = QLineEdit("moonlit")
    char_in.setStyleSheet(INPUT_BOX_QSS)
    name_in = QLineEdit("Moonlit Scholar")
    name_in.setStyleSheet(INPUT_BOX_QSS)
    prov_cb = QComboBox()
    prov_cb.addItems(["edge", "vieneu"])
    voice_in = QLineEdit("vi-VN-HoaiMyNeural")
    voice_in.setStyleSheet(INPUT_BOX_QSS)
    form.addRow("Character ID:", char_in)
    form.addRow("Display Name:", name_in)
    form.addRow("Provider:", prov_cb)
    form.addRow("TTS Voice:", voice_in)
    root.addLayout(form)

    status = QLabel("Sẵn sàng xuất voice_pack.json.")
    btn = QPushButton("✦ Xuất Voice Pack")
    btn.setStyleSheet(SEND_BTN_QSS)

    def _on_export() -> None:
        out = build_voice_pack(
            char_id=char_in.text().strip() or "moonlit",
            display_name=name_in.text().strip() or "Moonlit",
            provider=prov_cb.currentText(),
            tts_voice=voice_in.text().strip() or "vi-VN-HoaiMyNeural",
        )
        status.setText(f"Đã lưu: {out}")

    btn.clicked.connect(_on_export)
    root.addWidget(btn)
    root.addWidget(status)
    win.show()
    return app.exec()


def main() -> int:
    parser = argparse.ArgumentParser(description="Digital Scholar Voice Pack Builder ($0)")
    sub = parser.add_subparsers(dest="cmd")

    p_trim = sub.add_parser("trim", help="Cắt & lọc khoảng lặng WAV 3–8s bằng Silero VAD")
    p_trim.add_argument("--in", dest="inp", required=True)
    p_trim.add_argument("--out", required=True)

    p_pack = sub.add_parser("pack", help="Tạo voice_pack.json")
    p_pack.add_argument("--char", default="moonlit")
    p_pack.add_argument("--name", default="Moonlit Scholar")
    p_pack.add_argument("--provider", default="edge", choices=["edge", "vieneu"])
    p_pack.add_argument("--voice", default="vi-VN-HoaiMyNeural")

    parser.add_argument("--gui", action="store_true", help="Mở giao diện Studio PyQt6")
    args = parser.parse_args()

    if args.gui:
        return launch_studio_gui()
    if args.cmd == "trim":
        res = trim_wav_with_vad(Path(args.inp), Path(args.out))
        print(json.dumps(res, indent=2))
        return 0
    if args.cmd == "pack":
        out = build_voice_pack(args.char, args.name, provider=args.provider, tts_voice=args.voice)
        print(f"[OK] Created voice pack: {out}")
        return 0

    out = build_voice_pack("moonlit", "Moonlit Scholar")
    print(f"[OK] Initialized default pack: {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())

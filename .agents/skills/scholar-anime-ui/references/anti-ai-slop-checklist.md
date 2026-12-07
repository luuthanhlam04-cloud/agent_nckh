# Anti-AI-Slop UI Audit Checklist

Every screen, dialog, header, badge, and tooltip in `agent_nckh` MUST pass this audit before merging.

## 1. Visual Clichés to Eliminate Immediately

| ❌ Banned "AI Slop" Element | ✅ Anime / Visual Novel Replacement |
| :--- | :--- |
| Unicode emojis `🤖`, `🧠`, `✨`, `⚡`, `💬`, `🔍` in chrome | Custom `QPainterPath` vector crests (4-point star, sakura petal, quill, moon, compass) |
| Generic purple/indigo-to-cyan SaaS glow buttons | Translucent velvet glass with warm champagne-gold hairline border & subtle top specular sheen |
| Flat dark-gray chat boxes stacked vertically | Visual Novel dialogue stage with character nameplate ribbon, subtle corner filigree, and generous margins |
| Admin-dashboard pill badges (`HYBRID RAG`, `SILERO VAD`) | Diegetic ornamental crest / ribbon tag (e.g., *Thư Viện*, *Suy Tư*, *Hải Trình*, *Tức Thời*) |
| Blocky neon equalizer bars | Flowing silk harmonic ribbon or glowing aura ring around the character portrait |
| Harsh `#FFFFFF` on `#000000` OR bright daytime wallpaper behind text | Warm ivory `#FFF8F0` on nocturnal velvet `#120F21`–`#1D1631` (comfortable for 4+ hour study sessions) |

## 2. Copywriting & Immersion Purge (Eliminate Robot Speak)

| ❌ Current / Generic AI Copy | ✅ Immersive Anime Companion Copy |
| :--- | :--- |
| `⚡ JARVIS SCHOLAR` / `🌸 WAIFU SCHOLAR HUD` | `Shiina Mahiru` *(or configured character name with ornamental gold divider)* |
| `🧠 ĐANG SUY LUẬN, ĐỢI EM TÝ NHA...` | `Đang tra cứu thư viện...` *(accompanied by contemplative portrait glow)* |
| `🔴 ĐANG NGHE (SILERO VAD)` | `Đang lắng nghe...` *(accompanied by flowing harmonic ribbon)* |
| `⚡ GIẢI MÃ STT (GEMINI LIVE)` | `Đang ghi nhận lời anh...` |
| `🌸 HYBRID RAG TRI THỨC TO BỰ ✨` | `✦ Kho Tri Thức` *(rendered with drawn vector starlight crest, not noisy emoji)* |
| `💡 SOCRATIC PHẢN BIỆN CÙNG SENPAI 🌸` | `✦ Góc Phản Biện` |
| `🌐 DUCKDUCKGO WEB SEARCH` | `✦ Hải Trình Mạng` |
| `🤖 AI RESPONSE` | `✦ Lời Hồi Đáp` |
| `Hỏi AI bất cứ điều gì...` | `Anh muốn cùng em tìm hiểu điều gì hôm nay?` |

## 3. Motion & Polish Quality Bar
- Window show/hide uses smooth `QPropertyAnimation` (`QEasingCurve.Type.OutCubic`, `180–240ms`) — never abrupt popping.
- Hover states transition border/sheen softly rather than flashing neon solid fills.
- Every visual animation pauses completely when the window is hidden (`hideEvent`), verified at ~0% idle CPU.

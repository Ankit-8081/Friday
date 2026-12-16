<div align="center">

# F.R.I.D.A.Y
### Friendly Rapid Intelligence Digital Autonomous Yielder

**A voice-first AI desktop assistant powered by Gemini Live API** (audio, screenshots and memory extraction are sent to Google; actions run locally)

[![Python](https://img.shields.io/badge/Python-3.11--3.12-blue?logo=python)](https://python.org)
[![PyQt6](https://img.shields.io/badge/UI-PyQt6-41CD52?logo=qt)](https://pypi.org/project/PyQt6/)
[![Gemini](https://img.shields.io/badge/AI-Gemini%20Live-4285F4?logo=google)](https://ai.google.dev/)
[![Platform](https://img.shields.io/badge/Platform-Windows-0078D4?logo=windows)](https://microsoft.com/windows)
[![License](https://img.shields.io/badge/License-MIT-green)](LICENSE)

</div>

---

## What is FRIDAY?

FRIDAY is a personal AI assistant that runs on your Windows desktop. It listens to your voice, understands your commands, and acts on them — opening apps, searching the web, writing code, generating images, creating PDFs, controlling your computer, and more. It is built on Google's Gemini Live API for real-time audio streaming, giving it a natural, conversational voice interface with no push-to-talk required.

---

## Features

### Voice & Conversation
- **Real-time voice** via Gemini Live API — full duplex audio, no push-to-talk
- **Wake word detection** — say "Hey FRIDAY" from anywhere to launch or bring the app to front
- **Session memory** — remembers everything said in the current conversation; resets after 24 hours
- **Long-term memory** — stores facts about you across sessions (name, preferences, projects, relationships)
- **Pinned memory** — say "remember this" to permanently store something that is never auto-cleared
- **Emotion detection** — detects your emotional state from voice tone and text; adapts FRIDAY's responses accordingly (toggle via button or say "talk with emotion")

### Action Modules (20+)

| Module | What it does |
|---|---|
| `web_search` | DuckDuckGo search + URL fetching |
| `file_controller` | Read, write, move, delete, list files |
| `computer_control` | Mouse, keyboard, screenshots |
| `browser_control` | Playwright-powered web automation |
| `open_app` | Launch any installed application |
| `screen_processor` | Analyze and describe screen content |
| `code_helper` | Write, edit, run, and explain code |
| `dev_agent` | Multi-step software development tasks |
| `image_gen` | Generate images via Gemini / Pollinations.ai fallback |
| `pdf_generator` | Create styled PDFs with headings, tables, math, images |
| `pdf_reader` | Extract text, tables, and images from PDFs |
| `send_message` | Send messages via WhatsApp, Telegram |
| `reminder` | Set time-based reminders |
| `weather_report` | Current weather for any location |
| `flight_finder` | Search flight information |
| `game_updater` | Steam game install and update |
| `youtube_video` | Search and summarize YouTube videos |
| `voice_engine` | TTS voice control |
| `desktop` | Desktop management operations |
| `file_processor` | Batch file processing |

### Agentic Pipeline
- **Planner** — breaks complex goals into step-by-step tool call sequences using Gemini
- **Executor** — runs each step, handles `generated_code` fallback
- **Error handler** — AI-driven retry / skip / replan / abort decisions
- **Task queue** — priority-based threading for background tasks

### UI
- Animated orb with state-based colors (LISTENING / SPEAKING / THINKING / WAKE / OFFLINE)
- Live transcript overlay
- System metrics panel (CPU, RAM, GPU, network, uptime)
- File upload queue with drag-and-drop
- Image preview dialog with download button
- Emotion mode toggle button
- Settings dialog (API keys, voice profiles, preferences)
- F4 mute shortcut

---

## Getting Started

### Requirements
- Windows 10 / 11
- Python 3.11 or 3.12 (`asyncio.TaskGroup` needs 3.11+; PyQt6 is not compatible with 3.13+)
- A [Gemini API key](https://aistudio.google.com/app/apikey) (free tier works)
- A microphone

### Installation

```bash
# 1. Clone the repository
git clone https://github.com/Ankit-8081/FRIDAY.git
cd FRIDAY

# 2. Run setup — installs dependencies and Playwright's Chromium, then launches FRIDAY
python setup.py
```

`setup.py` handles everything:
- Installs all pip dependencies from `requirements.txt`
- Installs Playwright browser (Chromium)
- Launches FRIDAY

### First Launch

You bring your own keys; none ship with the repo. Pick one:

- **In the app (easiest):** on first run a setup overlay asks for your Gemini API key. Paste it and click **Activate**. Settings (gear icon) also takes the optional Clipdrop key for image editing.
- **Env var:** set `GEMINI_API_KEY` before launching.
- **By hand:** copy `config/api_keys.example.json` to `config/api_keys.json` and fill it in.

Keys stay on your machine in `config/api_keys.json` (git-ignored) and are sent only to the service they belong to.

---

## Project Structure

```
FRIDAY/
│
├── main.py                  # Entry point
├── setup.py                 # Installer + launcher
├── ui.py                    # PyQt6 UI (1700+ lines)
│
├── agent/
│   ├── live_agent.py        # Gemini Live API — audio streaming, tool routing
│   ├── planner.py           # LLM-based task planner
│   ├── executor.py          # Plan executor
│   ├── error_handler.py     # AI-driven error recovery
│   └── task_queue.py        # Priority task queue
│
├── actions/                 # 20+ action modules
│   ├── image_gen.py         # Image generation (Gemini + Pollinations fallback)
│   ├── pdf_generator.py     # Styled PDF creation with math rendering
│   ├── pdf_reader.py        # PDF text/table/image extraction
│   ├── web_search.py
│   ├── browser_control.py
│   ├── computer_control.py
│   └── ...
│
├── memory/
│   ├── memory_manager.py    # Long-term + pinned memory
│   ├── session_memory.py    # Per-session transcript + fact extraction
│   ├── emotion_detector.py  # Voice tone + text sentiment analysis
│   ├── long_term.json       # Persistent memory store
│   └── pinned.json          # Permanent pinned memory (never auto-cleared)
│
├── core/
│   └── prompt.txt           # FRIDAY's system prompt / personality
│
└── config/
    ├── api_keys.json         # Your API keys (git-ignored)
    └── api_keys.example.json # Template
```

---

## Memory System

FRIDAY has three layers of memory:

**Long-term memory** (`memory/long_term.json`) — facts extracted across sessions. Organized into categories: identity, preferences, projects, relationships, wishes, notes. Auto-trimmed by LRU when it exceeds 3KB.

**Session memory** (`memory/session.json`) — full transcript of the current conversation plus key facts extracted by Gemini every 4 turns. Resets after 24 hours. Say "clear session memory" or "start fresh" to reset manually.

**Pinned memory** (`memory/pinned.json`) — permanent facts that are never auto-cleared or overwritten. Trigger with phrases like "remember this", "always remember", or "never forget". Remove with "forget that permanently".

---

## Wake Word

**Not included in this repo yet** (`friday_listener.py` is planned). Until then, start FRIDAY with `python setup.py`.

- **FRIDAY is closed** → "Hey FRIDAY" launches the app
- **FRIDAY is open** → "Hey FRIDAY" brings the window to the front
- Right-click the tray icon for "Open FRIDAY" and "Quit Listener"

---

## Emotion Detection

When emotion mode is enabled (button on left panel or say "talk with emotion"), FRIDAY analyzes:

- **Voice tone** — energy level, pitch variance, speech rate from mic audio
- **Text sentiment** — Gemini classifies your words into one of 6 emotions

Detected emotions and how FRIDAY adapts:

| Emotion | FRIDAY's response style |
|---|---|
| 😐 Neutral | Normal behavior |
| 😊 Happy | Warm, playful, light humor |
| 🤩 Excited | Energetic, enthusiastic, matches your energy |
| 😰 Stressed | Calm, short, focused — no fluff |
| 😠 Angry | Minimal, direct, zero waffle |
| 😔 Sad | Gentle, warm, supportive |

Say "stop emotion" or click the button to turn it off.

---

## Image Generation

FRIDAY generates images using:
1. **Gemini** (`gemini-2.5-flash-image`) — primary, best quality
2. **Pollinations.ai** (`flux-realism`) — automatic fallback if Gemini quota is exceeded, no API key required

Generated images show a preview dialog. Click **Download** to save to `~/Downloads/FRIDAY/images/`.

---

## PDF Generation

FRIDAY creates fully styled PDFs supporting:
- Headings (H1 / H2 / H3) with accent colors
- Bullet points and numbered lists
- Tables with styled headers and alternating rows
- Embedded images via `[image:path]` syntax
- **LaTeX math rendering** — `$\frac{a}{b}$`, `$\sigma^2$`, `$\sum_{i=1}^{n}$` etc. converted to unicode
- Page numbers, author footer, font choice (Helvetica / Times / Courier)

PDFs saved to `~/Downloads/FRIDAY/pdfs/`.

---

## Configuration

| File | Purpose |
|---|---|
| `config/api_keys.json` | Gemini API key (and optionally others) |
| `core/prompt.txt` | FRIDAY's personality and system instructions |
| `memory/long_term.json` | Long-term memory (edit manually if needed) |
| `memory/pinned.json` | Permanent pinned facts (edit manually to remove) |

---

## Security

- API keys stored locally in `config/api_keys.json` — git-ignored (see `.gitignore`)
- Keys also stored in Windows Credential Manager via `keyring` as a backup layer
- `memory/long_term.json` and `memory/pinned.json` are git-ignored
- Risky actions (shell commands, file delete/move/overwrite, sending messages, running generated code, system power actions) ask for your approval in a dialog; the model cannot approve them itself
- Web/PDF/screen content is labelled untrusted; `fetch_url` refuses private/loopback addresses
- Run `git log --all -- config/api_keys.json` to verify keys were never committed

---

## Built With

- [Google Gemini Live API](https://ai.google.dev/) — real-time audio + tool calling
- [PyQt6](https://pypi.org/project/PyQt6/) — desktop UI
- [Playwright](https://playwright.dev/python/) — browser automation
- [ReportLab](https://www.reportlab.com/) — PDF generation
- [pypdf](https://pypdf.readthedocs.io/) — PDF reading
- [Pollinations.ai](https://pollinations.ai/) — free image generation fallback
- [pystray](https://pystray.readthedocs.io/) — system tray
- [SpeechRecognition](https://pypi.org/project/SpeechRecognition/) — wake word detection
- [sounddevice](https://python-sounddevice.readthedocs.io/) — audio streaming

---

## Contributing

Pull requests are welcome. For major changes, open an issue first to discuss what you'd like to change.

---

## License

MIT — see [LICENSE](LICENSE) for details.

---

<div align="center">
Built by <a href="https://github.com/Ankit-8081">Ankit</a> · Galgotias University
</div>
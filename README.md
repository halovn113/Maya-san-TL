# Maya-san TL

> **AI-native desktop translation studio** for light novels, web novels, PDFs, subtitles, game scripts, and screenshots.  
> **Fast · Affordable · Context-aware · Runs on Tauri v2 (Rust) + React + FastAPI.**

🌐 **Documentation / Tài liệu:** **English** · [Tiếng Việt (README.vi.md)](./README.vi.md) · [User Guide (EN)](./Docs/USER_GUIDE.md) · [Hướng dẫn sử dụng (VI)](./Docs/USER_GUIDE.vi.md)

[![Tauri v2](https://img.shields.io/badge/Tauri-v2%20(Rust)-24C8DB)](https://v2.tauri.app)
[![React](https://img.shields.io/badge/React-18-61DAFB)](https://react.dev)
[![FastAPI](https://img.shields.io/badge/FastAPI-Python%203.11%2B-009688)](https://fastapi.tiangolo.com)
[![UI Languages](https://img.shields.io/badge/UI%20i18n-EN%20%7C%20VI%20%7C%20JA%20%7C%20KO%20%7C%20ZH-orange)](./frontend/src/locales)
[![License](https://img.shields.io/badge/License-Apache--2.0-yellow)](./LICENSE)

---

## ✨ Why Maya-san TL?

Most AI translators act like a stateless chatbot — forgetting character names, flipping pronouns every chapter, and burning tokens. **Maya-san TL** is built like an editor's studio:

- **Knows your story:** Automatically extracts **characters, glossary, locations, factions, relationships, pronoun matrix, and scene state** (`DirectorDelta`) as you translate.
- **Fast & low-cost:** Real-world benchmark on a **551-page / 7,312-paragraph novel** (`Old Dragon's Tale`, `deepseek-flash`):
  - **PDF import:** `1.75 seconds` (skips OCR on native text PDFs; zero-copy file paths on desktop).
  - **Full book translation:** `379/379` chunks clean (`0` empty, `0` dropped, `0` mask leaks), `264` terms & `61` characters learned, **`~$0.44` actual cost** (with prompt cache + disabled thinking on extraction/humanizer).
- **3 clean translation modes:**
  - **Instant (0đ / Free):** Offline MT & VietPhrase dictionary lookup.
  - **Quick AI:** Fast single-pass LLM translation for drafts, UI strings, and quick snippets.
  - **Story AI:** Full memory pipeline (Glossary masking `⟦n⟧`, Pronoun Matrix, Scene State Card, Consistency Pass, selective Humanizer).
- **Translate anything with text:** **20+ import/export formats** — books (`EPUB`, `PDF`, `DOCX`), subtitles (`SRT`, `ASS`, `SSA`, `VTT`), game/code localization (`JSON`, `YAML`, `CSV`, `PO`, `XML`, `INI`, `Ren'Py .rpy`, `XLSX`, `ODS`), docs (`TXT`, `MD`, `HTML`, `RTF`, `PPTX`), plus **Image OCR (`Ctrl+V`)**, **Live Screen OCR Overlay**, and **Video/Audio → SRT (Whisper)**.
- **Layout-Preserving PDF export:** Rewrites text directly inside original PDF pages while keeping illustrations and page layout intact (551-page illustrated book compresses cleanly to `~11 MB`).
- **Built-in QA & safety locks:**
  - Free 0-token QA scanner (untranslated lines, missing placeholders, abnormal length, empty lines).
  - Word-boundary consistency checks (no false-positive substring re-translations).
  - Multi-Key Pool round-robin & automatic `429` failover + **HTTP 402** stop & **5-failure circuit breaker**.
- **Desktop-first polish:**
  - **Tauri v2 + Rust** native shell (tiny footprint, WebView2, automatic Python backend lifecycle).
  - Searchable **42-genre tag picker** with custom tags & smart priority (e.g. `["fantasy", "isekai"]` picks `isekai`).
  - Auto **cover & synopsis extraction** from the first imported file (EPUB / PDF / image / text).
  - **1-click export** to a default folder & filename (no repetitive Save As dialogs).
  - **OS Desktop Notifications + Web Audio chimes** (with top-bar mute toggle).
  - **Per-project & per-file token/cost tracking** (`UsageCostPanel`).
  - **5 full UI languages** (`en`, `vi`, `ja`, `ko`, `zh` — 933/933 keys each).

---

## 🏗️ Architecture

```text
React 18 + Vite 6 + Tailwind v4 (5 UI locales, Zustand, 0 direct shell imports)
        │
        ▼
frontend/src/adapters/desktop.ts
  ├── TauriAdapter      (official desktop build — 10 IPC commands + live overlay)
  ├── ElectronAdapter   (legacy prototype compatibility)
  └── WebAdapter        (browser fallback)
        │
        ▼
Tauri v2 (Rust shell + WebView2)
  └── Spawns & cleanly stops Python FastAPI backend (port 8000)
        ├── KnowledgeCompiler (code-only, token-capped)
        ├── TranslationLoop   (cache → batch LLM → DirectorDelta → checkpoint)
        ├── Parsers / Exporters (20+ formats + layout-preserving PDF + OCR + Whisper)
        └── SQLite (projects/sessions) + per-project JSON knowledge on disk
```

---

## 🚀 Quick Start

### Prerequisites
- **Python 3.11+**
- **Node.js 20+** and `npm`
- **Rust / Cargo** (stable, for Tauri v2 desktop builds)
- **WebView2 Runtime** (pre-installed on Windows 10/11)

### 1. Install backend dependencies
```bash
cd backend
pip install -r requirements.txt
```

### 2. Install frontend dependencies
```bash
cd frontend
npm install
```

### 3. Run in desktop dev mode (Tauri v2)
```bash
cd frontend
npm run tauri:dev
```
> Tauri automatically starts the FastAPI backend (`backend/main.py`) in the background if port `8000` is not already running, and stops it cleanly when you close the window.

### 4. Build Windows installer (`.msi` / `.exe`)
```bash
cd frontend
npm run tauri:build
```

### 5. Run tests & checks
```bash
# Backend unit tests & offline translation eval
cd backend
pytest tests/ -q
python eval/run_eval.py --offline

# Frontend typecheck, build & UI class check
cd frontend
npm run build
npm run check:ui
```

---

## 📂 Project Data Layout

Each translation project stores its own files cleanly on disk:

```text
<your-project>/
├── config.json          # Project metadata, genres, optional per-project AI override
├── cover.jpg            # Auto-extracted cover (EPUB/PDF/image) or uploaded
├── source/              # Imported source files & chunk JSONs
├── translated/          # Per-file translated outputs
├── knowledge/           # dictionary, wiki, style, summaries, scene_state, cache
├── memory/              # Human-readable Markdown memory files
├── sessions/            # Resumable translation checkpoints
└── exports/             # Default 1-click export destination
```

Global AI settings live in `backend/data/ai_config.json` and token usage history in `backend/data/usage.jsonl`.

---

## 📖 Documentation
- [User Guide (English)](./Docs/USER_GUIDE.md)
- [Hướng dẫn sử dụng (Tiếng Việt)](./Docs/USER_GUIDE.vi.md)
- [Tauri Migration Plan](./Docs/TAURI_MIGRATION_PLAN.md)
- [Competitive Roadmap](./Docs/COMPETITIVE_ROADMAP.md)

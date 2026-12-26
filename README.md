# Maya-san TL

> AI-native translation workspace for light novels, web novels, PDFs, subtitles, and game scripts.  
> **Reads, understands, remembers, and translates — continuously, together with you.**

[![Python](https://img.shields.io/badge/Python-3.11%2B-blue)](https://python.org)
[![FastAPI](https://img.shields.io/badge/FastAPI-0.136-green)](https://fastapi.tiangolo.com)
[![React](https://img.shields.io/badge/React-18-61DAFB)](https://react.dev)
[![TypeScript](https://img.shields.io/badge/TypeScript-5.6-3178C6)](https://typescriptlang.org)
[![Electron](https://img.shields.io/badge/Electron-33-47848F)](https://electronjs.org)
[![License](https://img.shields.io/badge/License-MIT-yellow)](LICENSE)

---

## Philosophy

> AI should not only translate.  
> AI should **read, understand, organize, remember, and continue** together with the user.

**Maya-san TL** is **not a chatbot**. It is an **AI-native translation workspace** — closer to Obsidian, Cursor, or VSCode than a prompt playground.

---

## Architecture

```
┌─────────────────────────────────────────────────┐
│                  Desktop Shell                   │
│         Electron (prototype) → Tauri (prod)      │
├─────────────────────────────────────────────────┤
│                  Frontend (React)                │
│   Service Layer → Desktop Adapter → IPC Bridge   │
├─────────────────────────────────────────────────┤
│                Backend (FastAPI)                 │
│   ┌──────────┐ ┌──────────┐ ┌───────────────┐  │
│   │ Director │ │Translator│ │  Orchestration │  │
│   │    AI    │ │    AI    │ │  (Pipeline)    │  │
│   └──────────┘ └──────────┘ └───────────────┘  │
│   ┌──────────┐ ┌──────────┐ ┌───────────────┐  │
│   │  Parser  │ │  Export  │ │    Memory     │  │
│   │ Pipeline │ │  System  │ │   Manager     │  │
│   └──────────┘ └──────────┘ └───────────────┘  │
├─────────────────────────────────────────────────┤
│              SQLite + File System                │
│     (projects, sessions, memory, translations)   │
└─────────────────────────────────────────────────┘
```

### Two AI Roles

| Role | Responsibility | Examples |
|------|---------------|----------|
| **Director AI** | Story context, glossary, characters, summaries, memory, session orchestration | Qwen 2.5 3B/7B, Gemini, GPT |
| **Translator AI** | Translation only — stateless, context-aware | Hunyuan-MT, Claude, Gemini |

---

## Features

### Import (8 formats)
| Format | Type | Description |
|--------|------|-------------|
| EPUB | Novel | Chapters, metadata, HTML-to-text |
| DOCX | Novel | Paragraphs, headings, tables |
| TXT / MD | Novel | Auto-detect encoding (UTF-8, Shift-JIS, GBK) |
| SRT | Subtitle | Timestamps, multi-line text |
| ASS / SSA | Subtitle | Styles, speaker names, override tags |
| VTT | Subtitle | WebVTT cues, metadata |

### AI Analysis (Director AI)
- **Glossary extraction** — terms, proper nouns, specialized vocabulary
- **Character profiling** — names, roles, speech styles, relationships
- **Story summaries** — chapter → arc → global (3-level hierarchy)
- **Translation memory** — previously translated sentence pairs
- **Memory files** auto-generated: `glossary.md`, `characters.md`, `relationship.md`, `summaries.md`, `translation-memory.json`

### Translation Pipeline
- **Hidden session system** — auto-created, never manually managed
- **Context rebuilding** — fresh context injected every chunk (no chat history)
- **Checkpoint/resume** — survive crashes, resume from last saved chunk
- **Relevant memory injection** — never injects entire project memory; only relevant layers

### Export (7 formats)
| Format | Modes |
|--------|-------|
| EPUB | Bilingual (source + translation) / Translation-only |
| DOCX | Bilingual (2-column table) / Translation-only |
| TXT | `[SRC]`/`[TRN]` markers or translation-only |
| Markdown | Blockquote source + paragraph translation |
| SRT | Timestamps preserved, text replaced |
| ASS | Original styles/speakers preserved |
| VTT | WebVTT cues, dot timestamps |

### AI Providers
- **Local**: Ollama (any GGUF model)
- **Cloud**: OpenAI, Claude, Gemini (OpenAI-compatible API)

---

## Getting Started

### Prerequisites

- **Python 3.11+**
- **Node.js 18+**
- **Ollama** (for local AI) — [ollama.com](https://ollama.com)

### Install

```bash
# Clone
git clone <repo-url>
cd Maya-chan-translator

# Backend
cd backend
pip install -r requirements.txt

# Frontend
cd ../frontend
npm install
```

### Run (Development)

```bash
# Terminal 1 — Backend (port 8000)
cd backend
python main.py

# Terminal 2 — Frontend (port 5173)
cd frontend
npm run dev
```

Open **http://localhost:5173** in your browser.

### Run with Electron

```bash
cd frontend
npm run electron:dev
```

### Pull an AI Model

```bash
# Director AI (small, fast)
ollama pull qwen2.5:3b

# Translator AI (larger, better translation)
ollama pull qwen2.5:7b
```

---

## Usage

1. **Create a project** — click `+ New Project`, choose name + folder + languages
2. **Import source files** — EPUB, DOCX, TXT, SRT, ASS, VTT
3. **Analyze with AI** — click `🧠 Analyze` to extract glossary + characters + summaries
4. **Translate** — click `🌐 Translate All` to run the full translation pipeline
5. **Export** — click `📦 Export` and choose format (EPUB, DOCX, SRT, etc.)

### Project Structure

```
MyProject/
├── source/          ← imported source files + chunk JSON
├── translated/      ← translated output JSON
├── memory/          ← AI-generated memory files
│   ├── glossary.md
│   ├── characters.md
│   ├── relationship.md
│   ├── summaries.md
│   └── translation-memory.json
├── sessions/        ← hidden session checkpoints
├── exports/         ← exported final files
└── config.json      ← project + AI configuration
```

---

## Tech Stack

| Layer | Technology |
|-------|-----------|
| Backend | Python 3.11+, FastAPI, asyncio, SQLite, Pydantic |
| Frontend | React 18, TypeScript, Zustand, TailwindCSS v4 |
| Desktop | Electron (prototype) → Tauri (production) |
| AI | Ollama, llama.cpp, OpenAI-compatible APIs |
| Parsers | ebooklib, python-docx, beautifulsoup4 |
| Exporters | ebooklib, python-docx |

---

## Development

### Philosophy
- **Vibe coding** — rapid workflow experimentation prioritized over code perfection
- **Agentic development** — AI agents for scaffolding, human for architecture
- **Phase-driven** — 7 phases from infrastructure to polished workspace

### Phase Progress

| # | Phase | Status |
|---|-------|--------|
| 1 | Infrastructure | ✅ |
| 2 | Project System | ✅ |
| 3 | Import Pipeline | ✅ |
| 4 | Director AI | ✅ |
| 5 | Translation Pipeline | ✅ |
| 6 | Export System | ✅ |
| 7 | Workspace UI | ✅ |

### Key Design Decisions
- **Electron is temporary** — frontend is runtime-agnostic; Tauri migration requires only adapter replacement
- **React UI → Service Layer → Desktop Adapter** — no direct Electron IPC in components
- **AI models are stateless** — memory lives in Markdown + JSON + SQLite, never in chat history
- **Context is always rebuilt** — never rely on long-running conversations

---

## License

MIT — see [LICENSE](LICENSE)

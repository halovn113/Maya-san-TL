# ============================================================
# FILE 2 — CODING_DEVELOPER.md
# ============================================================

# NovelFlow AI — Coding Developer Guide v0.1

# IMPORTANT DEVELOPMENT STRATEGY

## Stage 1

Prototype shell:

- Electron
- React
- TypeScript

Purpose:
- rapid workflow validation
- fast iteration
- vibe coding
- agentic development

---

## Stage 2

Production shell:

- Tauri

Purpose:
- lower RAM usage
- production packaging
- lightweight desktop runtime
- long-term maintainability

---

# CRITICAL RULE

Electron is TEMPORARY.

Frontend architecture MUST remain:

> runtime-agnostic.

---

# Runtime Abstraction Layer (MANDATORY)

Frontend must NEVER directly depend on:

- Electron APIs
- Node globals
- ipcRenderer inside UI components

---

# Correct Architecture

```text
React UI
    ↓
Service Layer
    ↓
Desktop Adapter
    ↓
Electron/Tauri
```

---

# Forbidden Architecture

```text
React Component
    ↓
Direct Electron IPC
```

---

# Migration Requirement

Future Tauri migration should only require:

- adapter replacement
- IPC replacement
- runtime bridge replacement

NOT:
- frontend rewrite
- orchestration rewrite
- backend rewrite

---

# Recommended Stack

## Frontend

- React
- TypeScript
- Zustand
- TailwindCSS
- shadcn/ui

---

## Desktop Runtime

### Prototype

- Electron

### Production

- Tauri

---

## Backend

- Python 3.11+
- FastAPI
- asyncio
- SQLite
- Pydantic

---

## AI Runtime

- Ollama
- llama.cpp

---

# Repository Structure

```text
NovelFlowAI/
│
├── frontend/
│   ├── src/
│   │   ├── components/
│   │   ├── pages/
│   │   ├── services/
│   │   ├── stores/
│   │   ├── hooks/
│   │   ├── adapters/
│   │   └── utils/
│
├── backend/
│   ├── api/
│   ├── orchestration/
│   ├── workers/
│   ├── memory/
│   ├── parser/
│   ├── translator/
│   ├── director/
│   ├── export/
│   └── database/
│
├── models/
├── runtime/
├── projects/
└── scripts/
```

---

# Backend Philosophy

The backend is the TRUE AI system.

Desktop runtime is ONLY:
- shell
- UI container
- native bridge

---

# IMPORTANT AI RULES

## Rule 1

AI models are stateless.

Persistent memory belongs to:
- markdown
- JSON
- SQLite
- project files

---

## Rule 2

Never rely on infinite chat history.

Always:
- rebuild context
- inject summaries
- inject glossary
- inject translation state

---

## Rule 3

Director AI handles:
- orchestration
- memory
- summaries
- continuity
- glossary
- session generation

Translator AI ONLY translates.

---

# Project Folder Structure

```text
Project/
 ├── source/
 ├── translated/
 ├── memory/
 │    ├── glossary.md
 │    ├── characters.md
 │    ├── relationship.md
 │    ├── summaries.md
 │    └── translation-memory.json
 ├── sessions/
 ├── exports/
 └── config.json
```

---

# Hidden Session System

The application MUST:

- auto-create sessions
- summarize previous context
- inject memory automatically
- continue translation silently
- survive interruptions
- support resume/checkpoint

Users should NEVER manually manage:
- tokens
- context windows
- chat continuation

---

# Recommended Development Order

## Phase 1

Infrastructure:

- Electron + React
- Python backend
- FastAPI
- WebSocket bridge
- Ollama connection

---

## Phase 2

Project system:

- create/open project
- save/load project
- filesystem structure
- markdown generation

---

## Phase 3

Import pipeline:

- EPUB parser
- DOCX parser
- SRT parser
- ASS parser
- TXT parser
- chunk builder

---

## Phase 4

Director AI:

- summaries
- glossary extraction
- character extraction
- markdown memory

---

## Phase 5

Translation pipeline:

- translation queue
- hidden sessions
- context rebuilding
- translation state
- checkpoint system

---

## Phase 6

Export system:

- EPUB export
- DOCX export
- SRT export
- ASS export
- TXT export
- Markdown export

---

## Phase 7

Workspace UI:

- activity feed
- AI worker visualization
- translation progress
- markdown workspace

---

# Important UI Philosophy

Do NOT build:
- chatbot UI
- prompt playground

Build:
- AI workspace
- translation studio
- persistent project system

---

# Vibe Coding Philosophy

The project embraces:

> rapid workflow experimentation.

Priority:

1. workflow feeling
2. continuity
3. orchestration
4. user experience
5. code refinement

---

# Agentic Coding Philosophy

AI coding agents should be used for:

- scaffolding
- boilerplate
- migration
- refactoring
- repetitive systems
- API generation
- UI generation

Human developer remains responsible for:

- architecture
- workflow design
- orchestration philosophy
- project direction

---

# IMPORTANT SUCCESS METRIC

The first successful milestone is NOT:

> perfect translation quality.

The first successful milestone IS:

> the AI continuously reads, remembers, translates, updates memory, and continues automatically without breaking workflow continuity.
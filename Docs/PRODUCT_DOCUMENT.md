# FILE 1 — PRODUCT_DOCUMENT.md

# NovelFlow AI — Product Document v0.1

## Overview

NovelFlow AI is an AI-assisted translation workspace focused on:
- Light Novel
- Web Novel
- Subtitle translation
- Long-form narrative understanding

The application philosophy is:

> AI should not only translate.
> AI should read, understand, organize, remember, and continue together with the user.

---

# Core Philosophy

## Reading Together

The AI should feel like:
- a translation partner
- a reading companion
- an editor assistant
- an autonomous translation organization

Instead of:
- a chatbot
- a one-shot translator
- a copy-paste AI wrapper

---

# AI Architecture

## Director AI

Responsible for:
- understanding story context
- glossary extraction
- character tracking
- session orchestration
- translation continuity
- memory generation
- markdown exports
- project understanding

### Director AI examples

- Qwen 3B
- Qwen 7B
- Gemini
- GPT

---

## Translator AI

Responsible ONLY for:
- translation generation
- subtitle translation
- language conversion
- obeying translation rules

### Translator AI examples

- Hunyuan-MT
- Claude
- Gemini

---

# Supported Formats

## Import

### Novel

- EPUB
- TXT
- DOCX
- PDF (experimental)

### Subtitle

- SRT
- ASS
- VTT

---

## Export

### Novel

- EPUB
- TXT
- DOCX
- Markdown

### Subtitle

- SRT
- ASS
- VTT

---

# Project Philosophy

Each project continuously generates:

- character.md
- glossary.md
- relationship.md
- summaries.md
- translation-memory.json

The user can:
- inspect
- modify
- review
- understand

what the AI currently knows.

---

# Hidden Session System

The application automatically:
- creates sessions
- compresses context
- injects summaries
- rebuilds prompts
- continues translation silently

The user should feel:

> the AI continuously remembers and keeps reading.

---

# Subtitle Translation Philosophy

Subtitle translation is treated as:

> continuous narrative understanding.

The AI should:
- preserve speaking patterns
- maintain continuity
- track recurring terminology
- remember franchise context
- preserve subtitle formatting

---

# Runtime Philosophy

The application supports:

## Local AI

- Ollama
- llama.cpp
- local GGUF models

---

## API AI

- Claude
- Gemini
- GPT

---

# Setup Philosophy

The application should feel:
- simple
- one-click
- beginner friendly

Even though internally it may:
- install runtimes
- configure Python
- setup AI models
- manage caches
- configure environments

---

# UI Philosophy

The UI should feel closer to:
- Obsidian
- Cursor
- VSCode
- Notion

Instead of:
- chatbot interfaces

---

# Workspace Philosophy

The application is:

> an AI-native translation workspace.

The user should visually see:
- AI progress
- worker activity
- memory updates
- glossary updates
- summaries
- translation continuity

---

# Version 0.1 Goals

Version 0.1 validates:

- hidden session orchestration
- project memory persistence
- automated translation pipeline
- subtitle workflow
- reading-together experience
- AI continuity illusion

---

# Long-Term Vision

NovelFlow AI should eventually feel like:

> a living AI translation studio.

---

# Narrative Metadata System

The application should maintain high-level narrative understanding.

This metadata is critical for:
- translation consistency
- tone preservation
- narrative direction
- subtitle continuity
- long-term project memory

---

## Story Profile

Each project should generate:

```json
{
  "title": "",
  "genre": [],
  "themes": [],
  "tone": "",
  "target_demographic": "",
  "writing_style": "",
  "dialogue_style": "",
  "localization_level": "",
  "violence_level": "",
  "humor_style": "",
  "atmosphere": ""
}
```

---

## Suggested Metadata

### Genre

Examples:
- dark fantasy
- slice of life
- wuxia
- psychological
- military

---

### Target Demographic

Examples:
- shounen
- seinen
- josei
- light novel
- mature audience

---

### Writing Style

Examples:
- literary
- casual
- anime subtitle style
- formal
- grounded

---

### Atmosphere

Examples:
- melancholic
- comedic
- tense
- emotional
- mysterious

---

# Hierarchical Memory System

The application should organize memory into multiple layers.

---

## Global Memory

Stable long-term project understanding.

Examples:

- glossary.md
- characters.md
- world.md
- relationships.md
- writing-style.md
- translation-rules.md
- whole-story-summary.md

---

## Volume/Arc Memory

Examples:

- vol1-summary.md
- vol2-summary.md
- vol3-summary.md

---

## Chapter/Episode Memory

Examples:

- ch1-summary.md
- ch2-summary.md
- ep1-3-summary.md
- ep4-6-summary.md

---

## Session Memory

Temporary runtime state.

Examples:

```json
{
  "recent_events": [],
  "active_characters": [],
  "current_scene": "",
  "emotional_state": ""
}
```

---

# Memory Evolution System

Project memory should continuously evolve.

The AI should:
- update summaries
- update relationships
- update speaking styles
- update emotional understanding
- update terminology

The system should preserve narrative continuity over time.

---

# Character Speech Profile System

Each important character should maintain:

```json
{
  "name": "",
  "speech_style": {
    "politeness": "",
    "sentence_length": "",
    "uses_honorifics": true,
    "emotional_expression": ""
  }
}
```

---

# Relationship Timeline System

Relationships should evolve over time.

Example:

```md
Episode 1:
Hostile

Episode 6:
Mutual respect

Episode 12:
Romantic tension
```

---

# Translation Rules System

Projects should support explicit translation constraints.

Example:

```md
- Keep Japanese honorifics
- Avoid Gen Z slang
- Preserve attack names
- Do not localize food names
```

---

# Global Summary System

The application should maintain:

## Whole Story Summary

A compressed bird-eye understanding of:
- themes
- tone
- narrative direction
- emotional atmosphere
- story purpose

This summary helps AI maintain:
- narrative consistency
- emotional continuity
- long-term translation stability

---

# AI Provider System

The application supports:

## Local AI

Examples:
- Ollama
- llama.cpp
- local GGUF models

### Director AI

- Qwen 3B
- Qwen 7B

### Translator AI

- Hunyuan-MT
- Qwen-MT

---

## Cloud API

Examples:
- Claude API
- Gemini API
- GPT API

---

## Hybrid Mode

Recommended default architecture:

```text
Director AI:
Local-first

Translator AI:
Flexible
(Local or API)
```

---

# Retrieval Philosophy

The system should NEVER inject the entire project memory.

Instead:

```text
Current Task
    ↓
Determine Relevant Memory
    ↓
Inject Required Layers Only
```

This prevents:
- hallucination
- token explosion
- context confusion
- continuity drift
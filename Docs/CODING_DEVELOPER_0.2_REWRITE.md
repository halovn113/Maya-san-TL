# NovelFlow v0.1.2

## Developer Architecture

---

# Architecture

User

↓

Project Assistant

↓

Director

↓

Knowledge System

↓

Knowledge Compiler

↓

Translator

↓

Translation Cache

↓

Export

---

# Project Assistant

Default Model

Qwen 3.5 0.8B

Optional

Qwen 3.5 2B

Responsibilities

* settings
* project management
* dictionary editing
* wiki editing
* style editing

Not responsible for translation.

---

# Director

Default

Qwen 3.5 2B

Responsibilities

* delta extraction
* summary generation
* dictionary generation
* wiki generation
* relationship tracking

Director never performs retrieval.

Director never builds prompts.

Director never performs translation.

---

# Knowledge Storage

project/

knowledge/

dictionary/

wiki/

summary/

style/

cache/

---

# Dictionary

dictionary/

example:

goblin.json

guild.json

mana.json

---

Structure

{
"source": "",
"target": "",
"locked": false
}

---

# Wiki

wiki/

character/

location/

event/

faction/

---

Example

wiki/character/aria.json

{
"name": "Aria",
"gender": "female",
"description": "",
"relationships": []
}

---

# Summary Pyramid

summary/

scene/

chapter/

volume/

global/

---

Scene summaries feed chapter summaries.

Chapter summaries feed volume summaries.

Volume summaries feed global summary.

Never summarize raw project directly into global summary.

---

# Translation Knowledge Base

kb/

language/

history/

culture/

genre/

---

Examples

kb/language/

han-viet.json

pronouns.json

japanese_names.json

---

Used before Web Search.

---

# Knowledge Compiler

Code Only

No AI

Input

Chunk

Output

Relevant Context

Responsibilities

* glossary lookup
* wiki lookup
* summary lookup
* style lookup

---

# Context Builder

Code Only

No AI

Build translator prompt from:

* chunk
* dictionary
* wiki
* style
* summary

Only inject relevant data.

Never inject entire project.

---

# Translation Cache

cache/translation/

Hash:

source_text

style_version

dictionary_version

wiki_version

---

Cache Hit

↓

Reuse translation

---

# Director Cache

cache/director/

character/

dictionary/

wiki/

summary/

---

Director never analyzes same knowledge twice.

---

# Translation Loop

for each chunk:

translate

↓

director delta update

↓

save memory

↓

next chunk

---

# Memory Delta Update

Allowed:

* add term
* update term
* add character
* update relationship
* add location
* update summary

Not Allowed:

* rebuild wiki
* rebuild dictionary
* rebuild project

---

# Consistency Pass

After translation completed.

Checks:

* glossary consistency
* naming consistency
* pronoun consistency
* relationship consistency

Only affected chunks are modified.

---

# Humanizer Pass

Optional.

Modes

Fast

Balanced

Studio

Responsibilities

* improve readability
* improve dialogue
* improve prose

Must not modify locked terminology.

---

# Performance Targets

Target:

50-65% token reduction

Compared to Analyze-First Architecture.

---

# Golden Rule

If code can do it,

do not use AI.

AI should only perform:

* translation
* summarization
* extraction
* reasoning

Everything else should be deterministic code.

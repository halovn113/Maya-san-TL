# [21-PLAN] LinguaGacha-Inspired Utility Hub + Model Manager + Director Tasks

**Status**: Revised after current-state check — ready for DeepSeek implementation.
**Scope**: Borrow useful product ideas from LinguaGacha without copying its stack: file-first UX, utility-first workflows, clearer model manager, visible Director tasks, and game/subtitle-friendly import presets.
**Target executor**: DeepSeek / CommandCodeBot.
**Phasing**: 4 batches. A: Utility Hub shell. B: Model Manager cleanup. C: Director Task Panel. D: Import presets for game/sub workflows.
**Test gate**: `cd frontend && npx tsc --noEmit` after every frontend batch. Only run `cd backend && python -m pytest tests/ -q` when backend endpoint changes.
**Dependencies**: Builds on [15] local engine, [16] Instant, [18] Fast, [19] Standalone, [20] Subtitle Align.

---

## 0. Current-state audit — must preserve

Project has changed since first draft. DeepSeek must implement this plan against current mode model, not older assumptions.

### 0.1 Translation mode matrix

Current frontend project translation state:

```ts
translationMode: 'ai' | 'fast' | 'instant'
aiTier: 'fast' | 'balanced' | 'quality'
```

Meaning:

| UI concept | Value | Pipeline | Context / memory | Notes |
|---|---|---|---|---|
| Instant Translate | `instant` | MT / local dictionary-style utility | No | “Google Translate at home”, understand-only. Pure MT. [23] implemented: project sends `mode='instant'`. |
| Fast Translate | `fast` | Bare AI | No Director, no memory, no humanizer | Draft AI translation. Backend `/translate/start` supports `mode='fast'`. |
| AI Translate | `ai` | Full Director + Translator pipeline | Yes | Default long-novel mode. Only this mode uses `aiTier`. |
| AI Fast tier | `aiTier='fast'` | Full AI pipeline preset | Yes, lighter | Not same as main Fast Translate. Do not merge names. |
| AI Balanced tier | `aiTier='balanced'` | Full AI pipeline preset | Yes | Default. |
| AI Quality tier | `aiTier='quality'` | Full AI pipeline preset | Yes, slower | Thinking on / stricter settings where supported. |
| Batch Translate | `enableBatch=true` | Provider batch API | AI project workflow | Current UI disables mode pill when batch enabled. Do not mix with Instant/Fast. |

### 0.2 Backend reality

Backend request models currently accept:

```py
mode: str = "ai"      # "ai" | "fast"
tier: str = "balanced"  # "fast" | "balanced" | "quality", only for AI pipeline
```

Hard rules:

- Implement [23] first: project Instant must send `mode='instant'` to `/projects/{project_id}/translate/start`, and backend must handle it as pure MT with tests.
- Do not make AI tier visible when main mode is `fast` or `instant`.
- Do not label AI tier `fast` as “Fast Translate”. Use “AI Fast tier” or similar.
- Do not claim multi-file Fast/Instant support. Current `handleStartMultiTranslate` passes `mode='ai'` and backend multi-file path uses full AI pipeline. Leave that alone unless doing a separate backend+frontend task.
- Do not claim Batch supports Instant/Fast. Batch is separate provider-batch workflow.

### 0.3 Current UI problem to solve

Current translation toolbar already has the right state, but it is visually confusing:

```text
[Mode: AI/Fast/Instant] [Tier: Fast/Balanced/Quality only when AI]
```

Problem: user can mistake “Fast Translate” for “AI Fast tier”. Utility Hub and Model Manager must teach the difference.

---

## 1. Why

LinguaGacha wins trust because it feels like a practical translator toolbox, not only a project-based pipeline. User can drop real files, select a model, extract glossary, batch translate, and handle game/subtitle workflows with fewer decisions.

Maya-chan already has stronger architecture: Director + Translator + memory. Missing part: expose it as simple, obvious tools, without hiding the current three main modes and three AI tiers.

---

## 2. Product direction

### 2.1 New mental model

Current:

```text
Create Project → Import → Analyze → Translate → Export
```

Target:

```text
Open app → choose tool / drop file → get result
If worth keeping → Save as project
```

Project mode remains for long novels. Utility mode covers quick tasks.

### 2.2 Top-level groups

```text
Home
├─ Quick Translate
│  ├─ Instant MT             ← no context, understand-only
│  ├─ Fast AI                ← bare AI, no Director/memory
│  └─ Full AI Translate      ← Director + memory
│     ├─ AI Fast tier
│     ├─ AI Balanced tier
│     └─ AI Quality tier
├─ Utilities
│  ├─ Subtitle Align
│  ├─ Glossary Extract
│  ├─ Consistency Check
│  └─ Format Repair / Tag Check
├─ Projects
│  ├─ Recent Projects
│  └─ Project Workspace
└─ Settings
   ├─ Model Manager
   ├─ Local Engine
   └─ Dictionaries
```

Rule: utilities must work without a project unless they explicitly need project memory.

---

## 3. Batch A — Utility Hub shell

### 3.1 New component

```text
frontend/src/components/UtilityHub.tsx
```

Purpose: one simple page showing tool cards. Must clarify mode matrix.

Cards:

| Tool | Opens | Project required | Copy rule |
|---|---|---|---|
| Instant Translate | `InstantTranslatePanel` | No | “Offline/MT-style quick translation. No context.” |
| Fast Translate | `FastTranslatePanel` | No | “Bare AI. No Director memory.” |
| Full AI Translate | Navigate project translation view or prompt project open | Yes for project pipeline | “Director + memory + AI tier.” |
| Subtitle Align | `SubtitleAlignDialog` | No | “Source dialogue + reference timing.” |
| Glossary Extract | Director Task Panel | Optional | “Can use pasted text or project file.” |
| Consistency Check | Existing consistency endpoint | Yes | “Checks latest project session.” |
| Import / Export | `ImportExportDialog` | Yes | “Project file tools.” |
| Model Manager | `AiSettingsDialog` / future `ModelManagerDialog` | No/optional | “Configure cloud/local models.” |

### 3.2 Card design

Each card must include text. No icon-only discovery for core tools.

```tsx
interface UtilityCardProps {
  icon: React.ReactNode
  title: string
  description: string
  badge?: string
  disabled?: boolean
  disabledReason?: string
  onClick: () => void
}
```

### 3.3 Mode explainer block

Add one short explainer near Quick Translate section:

```text
Instant = MT/understand-only.
Fast = bare AI draft, no memory.
AI = full project pipeline with context. AI has Fast / Balanced / Quality tiers.
```

DeepSeek must not hide this behind tooltip only.

### 3.4 App integration

Modify `frontend/src/stores/app.ts`:

```ts
type ViewId = ... | 'utilities'
```

Modify sidebar nav:

```ts
{ id: 'utilities', icon: <Icons.Wrench size={16} />, label: t('sidebar.utilities', 'Utilities') }
```

Modify content switch:

```tsx
if (activeView === 'utilities') {
  return <UtilityHub project={currentProject} />
}
```

Integration rule:

- Keep panel open state in `App.tsx` if that is shortest.
- Pass handlers to `UtilityHub` instead of adding a new global modal store.
- Avoid modal stacks: when opening one utility panel, close other utility panels.

### 3.5 Acceptance

```bash
cd frontend && npx tsc --noEmit
```

Manual:

1. App opens with no project.
2. Sidebar has `Utilities`.
3. Click Utilities → cards visible.
4. Subtitle Align opens without project.
5. Instant/Fast panels open without project.
6. Project-only utility cards show disabled state with reason.
7. Mode explainer clearly distinguishes `Fast Translate` from `AI Fast tier`.

---

## 4. Batch B — Model Manager cleanup

### 4.1 Current problem

`AiSettingsDialog.tsx` is overloaded:

- provider config
- key input
- model fetch
- llama.cpp install
- GPU upgrade
- VietPhrase download
- sampling sliders
- role split/shared

Too much in one scroll area. User cannot tell what to do first.

### 4.2 Target UX

New model manager layout:

```text
Model Manager
├─ Quick presets
│  ├─ Cheap Cloud: DeepSeek / Gemini
│  ├─ Quality Cloud: Claude / GPT
│  └─ Local: Ollama / Built-in GGUF
├─ Roles
│  ├─ Director model
│  ├─ Translator model
│  └─ Assistant model
├─ Translation mode guide
│  ├─ Instant uses MT/local dictionary path
│  ├─ Fast uses Translator role only
│  └─ AI uses Director + Translator + tier preset
├─ Connection Test
│  ├─ Test provider
│  └─ Test translate one sentence
└─ Advanced
   ├─ Sampling
   ├─ Local engine
   ├─ GPU install
   └─ VietPhrase dictionary
```

### 4.3 Minimum refactor

Do **not** rewrite the whole settings system. Split current `AiSettingsDialog.tsx` into small child components only.

New files:

```text
frontend/src/components/model/ModelManagerDialog.tsx       ← wrapper, replaces AiSettingsDialog export later
frontend/src/components/model/ProviderPresetCards.tsx
frontend/src/components/model/RoleConfigPanel.tsx          ← move existing RoleConfigPanel here
frontend/src/components/model/ConnectionTestPanel.tsx
frontend/src/components/model/LocalEnginePanel.tsx
frontend/src/components/model/SamplingAdvancedPanel.tsx
frontend/src/components/model/TranslationModeGuide.tsx
```

Keep `AiSettingsDialog.tsx` as compatibility wrapper:

```tsx
export default function AiSettingsDialog(props: Props) {
  return <ModelManagerDialog {...props} />
}
```

This avoids touching `App.tsx` imports in same batch.

### 4.4 Preset cards

Presets fill provider/model/base URL fields but must not save until user clicks Save.

Preset examples:

```ts
const MODEL_PRESETS = [
  {
    id: 'deepseek-cheap',
    label: 'DeepSeek cheap',
    provider: 'deepseek',
    model: 'deepseek-chat',
    base_url: 'https://api.deepseek.com/v1',
    roles: ['translator', 'assistant'],
    note: 'Cheap cloud default for Fast Translate or AI Balanced tier',
  },
  {
    id: 'quality-cloud',
    label: 'Quality cloud',
    provider: 'anthropic',
    model: 'claude-sonnet-5',
    roles: ['director', 'translator', 'assistant'],
    note: 'Better for full AI Quality tier; costs more',
  },
  {
    id: 'ollama-local',
    label: 'Ollama local',
    provider: 'ollama',
    model: 'qwen2.5:3b',
    base_url: 'http://localhost:11434/v1',
    roles: ['director', 'translator', 'assistant'],
    note: 'Private, free, slower on CPU',
  },
  {
    id: 'builtin-gguf',
    label: 'Built-in GGUF',
    provider: 'llamacpp',
    model: 'local-gguf',
    base_url: '',
    roles: ['director', 'translator'],
    note: 'No Ollama required; pick a GGUF file',
  },
]
```

### 4.5 AI tier guide in Model Manager

Show tier guide as UI text, not hidden docs:

| Tier | Good for | Effect |
|---|---|---|
| AI Fast | cheaper/faster project AI | less delta/context, more concurrency |
| AI Balanced | default | balanced cost/quality |
| AI Quality | final prose | slower, stricter, thinking where supported |

Hard wording:

- Say “AI Fast tier”, not “Fast Translate”.
- Say “Fast Translate” only for bare AI mode with no Director memory.

### 4.6 Connection test panel

Add two buttons:

- `Test connection` — reuse existing `testAiConfig`
- `Test translate` — send fixed short sentence to selected provider and show output

Backend can reuse existing AI test endpoint if available. If no endpoint exists, add:

```text
POST /api/ai/test-translate
body: { config, text, source_lang, target_lang }
response: { ok, output, latency_ms, error? }
```

Hard rules:

- Never log API key.
- Never return API key in response.
- Do not commit `backend/data/ai_config.json`.

### 4.7 Acceptance

```bash
cd frontend && npx tsc --noEmit
```

If backend endpoint added:

```bash
cd backend && python -m pytest tests/ -q
```

Manual:

1. Open AI settings.
2. Preset cards visible at top.
3. Pick preset → fields update, no save yet.
4. Translation mode guide distinguishes Instant / Fast / AI.
5. AI tier guide distinguishes AI Fast / Balanced / Quality.
6. Click Test connection → status shown.
7. Click Test translate → translated result shown.
8. Advanced panels collapsed by default.

---

## 5. Batch C — Director Task Panel

### 5.1 Purpose

Expose Director as visible task tools, inspired by LinguaGacha AGENT mode, but not as a vague chatbot.

### 5.2 New component

```text
frontend/src/components/DirectorTaskPanel.tsx
```

Cards:

| Task | Backend endpoint | Project required |
|---|---|---|
| Extract Glossary | existing bootstrap/analyze | Optional if source text provided |
| Detect Characters | existing Director analyze | Yes for project memory save |
| Check Term Consistency | existing consistency endpoint | Yes |
| Fix Untranslated Lines | future endpoint; disabled/TODO | Yes |
| Subtitle Align | [20] endpoint | No |
| Prepare Game Localization | [23] future; disabled/TODO | No |

### 5.3 Task card shape

```tsx
interface DirectorTaskCard {
  id: string
  title: string
  description: string
  requiredInput: string
  output: string
  projectRequired: boolean
  disabledReason?: string
}
```

### 5.4 DeepSeek rule

Do not implement new AI workflows here beyond connecting existing endpoints. Disabled/TODO cards are allowed and preferred over half-built features.

### 5.5 Acceptance

Manual:

1. Utility Hub → Director Tasks.
2. Existing tasks call existing endpoints.
3. Missing future tasks show disabled state, not dead buttons.
4. No generic freeform chatbot added.

---

## 6. Batch D — Import presets for game/sub workflows

### 6.1 New component

```text
frontend/src/components/ImportPresetDialog.tsx
```

Import presets are guidance + parser options, not separate parsers yet.

Initial presets:

| Preset | Extensions | Rule |
|---|---|---|
| Subtitle | `.srt`, `.ass`, `.ssa`, `.vtt` | Preserve cue order and timing |
| Novel / ebook | `.epub`, `.docx`, `.txt`, `.md` | Preserve chapters/paragraphs |
| Game JSON | `.json` | Translate string values only, never keys |
| Spreadsheet | `.xlsx`, `.ods`, `.csv` | User chooses text column later |
| Ren'Py | `.rpy` | Preserve variables/tags, translate dialogue only (future) |
| Translator++ | `.json`, `.xlsx` | Preserve context IDs (future) |

### 6.2 Rule text for game strings

Show before import:

```text
Game localization safe mode:
- Do not modify keys, IDs, placeholders, variables, escape codes, or tags.
- Translate only human-visible text.
- Keep line breaks unless user changes export setting.
```

### 6.3 Hard rule

Do not claim full Ren'Py / Translator++ support until parser/exporter tests exist. Mark as `Preview` or `TODO`.

---

## 7. DeepSeek coding rules

### 7.1 General

- Keep diffs small per batch.
- No new dependencies unless impossible with browser/React/FastAPI stdlib.
- Do not rewrite `App.tsx` wholesale.
- Do not change backend API shapes already used by frontend unless updating all callers and tests.
- Do not delete existing features to make UI simpler.
- Use TODO-disabled cards for future work rather than fake-working buttons.
- Preserve current runtime-agnostic rule: React UI → service layer → desktop adapter → Electron/Tauri.

### 7.2 Mode rules — critical

- Preserve three main modes: Instant / Fast / AI.
- Preserve AI three tiers: Fast / Balanced / Quality.
- Never collapse `translationMode='fast'` and `aiTier='fast'` into one concept.
- Only show AI tier selector when main mode is AI.
- Keep warning copy for Instant and Fast.
- Do not add multi-file Fast/Instant unless backend path and tests are updated.
- Add Instant to project backend start endpoint only via [23], with tests proving it never calls AI.
- Batch mode remains separate and should hide/disable main mode selector like current UI.

### 7.3 Security

- Never commit `backend/data/ai_config.json`.
- Never log API keys or full request headers.
- Never send local file paths to cloud APIs unless necessary for user-visible action.
- Test endpoints must redact keys in responses and logs.
- Existing leaked DeepSeek key in git history must be rotated by user; do not reuse it in docs/tests.

### 7.4 UX

- Every primary tool must have a labeled entry point, not icon-only.
- Disabled buttons must explain why.
- Project-required tools must clearly say `Open a project first`.
- Utility tools that do not need project must work on app launch.
- Avoid modal stacks: one dialog open at a time.

### 7.5 Validation

- Every new component must compile under `npx tsc --noEmit`.
- Every backend endpoint must have at least one test for success and one for invalid input.
- Manual smoke steps must be included in PR summary.

---

## 8. Out of scope

- Replacing Electron/Tauri architecture.
- Rebuilding all import/export logic.
- Full visual timeline subtitle editor.
- Generic freeform agent chatbot.
- Cloud sync or account system.
- Multi-file Fast/Instant support.

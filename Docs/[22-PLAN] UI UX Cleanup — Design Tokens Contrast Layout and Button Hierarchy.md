# [22-PLAN] UI UX Cleanup — Design Tokens, Contrast, Layout, and Button Hierarchy

**Status**: Revised after current-state check — ready for DeepSeek implementation.
**Scope**: Make the app readable, calmer, and easier to navigate. Fix low-contrast text/background pairs, too many same-looking buttons, crowded header/sidebar/toolbars, inconsistent colors, and scattered ad-hoc Tailwind classes.
**Target executor**: DeepSeek / CommandCodeBot.
**Phasing**: 5 batches. A: Design-token rules + primitives. B: Contrast cleanup. C: Header/sidebar simplification. D: Translation workspace layout cleanup. E: Dialog/panel cleanup.
**Test gate**: `cd frontend && npx tsc --noEmit` after every batch. Final manual visual smoke in light + dark.
**Do not touch backend.** This is frontend-only unless a tiny API type import is already broken.

---

## 0. Current-state audit — must preserve

Project has changed since first draft. DeepSeek must not simplify away translation behavior.

### 0.1 Current translation mode matrix

Current project translation UI state:

```ts
translationMode: 'ai' | 'fast' | 'instant'
aiTier: 'fast' | 'balanced' | 'quality'
```

Current backend project-translate request accepts:

```py
mode: "ai" | "fast"
tier: "fast" | "balanced" | "quality"
```

Current frontend incorrectly sends project toolbar Instant as backend `mode='fast'`:

```ts
translationMode === 'instant' ? 'fast' : translationMode
```

This violated product definition. [23] is now implemented: project toolbar Instant sends `mode='instant'` directly, and backend handles it as pure MT.

### 0.2 Naming guard

Do not confuse:

| Label | Meaning |
|---|---|
| Instant Translate | MT / understand-only. No context. |
| Fast Translate | bare AI mode. No Director memory. |
| AI Translate | full Director + memory pipeline. |
| AI Fast tier | full AI pipeline preset optimized for speed. Not same as Fast Translate. |
| AI Balanced tier | default full AI preset. |
| AI Quality tier | slower full AI preset. |
| Batch | provider batch API. Separate workflow. Not Instant/Fast. |

Hard rules:

- Keep three main modes visible: Instant / Fast / AI.
- Keep AI tier selector visible only when main mode is AI.
- Use wording “AI Fast tier” when referring to `aiTier='fast'`.
- Do not rename “Fast Translate” to “AI Fast”.
- Do not show AI tier selector in Fast or Instant modes.
- Do not add multi-file Fast/Instant support in this UI cleanup.
- Send `mode='instant'` to backend. [23] implemented pure-MT backend support and tests.
- Batch mode remains separate; current UI hides mode pill when batch enabled. Preserve that unless separately designed.

### 0.3 Actual toolbar risk

Current toolbar has many controls in one wrapped row:

- file select/import/paste/web import/import-export
- multi-file select
- target language
- AI status
- chapter selector
- Delta/Humanize/Batch
- estimate
- mode pill
- AI tier selector
- translate / multi translate / pause / stop / export / chunk nav

Main cleanup goal: split layout and improve readability while preserving state and behavior.

---

## 1. Problem statement

Current UI issues:

- Too many buttons in header and translation toolbar.
- Many icon-only actions with unclear purpose.
- Multiple accent colors compete: amber, emerald, blue, indigo, red, gray.
- Some text/background pairs are from same tone group, causing poor readability.
- App has good CSS tokens (`paper`, `surface`, `ink`, `muted`, `line`, `accent`) but many components still use raw `bg-gray-*`, `text-gray-*`, `bg-amber-*`, etc.
- Dialogs and floating panels use different visual systems.
- Important actions and secondary utilities look equally loud.
- Mode/tier UI makes “Fast Translate” and “AI Fast tier” easy to confuse.

Goal: calm literary desktop app, practical for long work sessions.

---

## 2. Non-negotiable UI rules

### 2.1 Use tokens first

Preferred classes:

```text
bg-paper
bg-surface
bg-surface-alt
text-ink
text-muted
border-line
text-accent
bg-accent
hover:bg-accent-hover
text-accent-text
```

Avoid raw palette classes except semantic status colors:

```text
Allowed raw semantic colors:
- text-emerald-400 / bg-emerald-600      success / ready
- text-amber-400 / bg-amber-600          warning / pause
- text-red-400 / bg-red-600              error / destructive
- text-blue-400 / bg-blue-600            info / Fast mode
- text-indigo-400 / bg-indigo-600        AI / special utility
- text-purple-400 / bg-purple-600        Batch API only
```

Forbidden for general surfaces:

```text
bg-gray-800
bg-gray-900
text-gray-400
border-gray-700
bg-slate-*
text-slate-*
```

Replace them with tokens.

### 2.2 Contrast rule

Minimum visible contrast:

| Use | Text | Background |
|---|---|---|
| Normal text | `text-ink` | `bg-paper` / `bg-surface` / `bg-surface-alt` |
| Secondary text | `text-muted` | only on `bg-paper` / `bg-surface`, not on low-alpha overlays |
| Disabled text | `text-muted/50` | must include `disabled:opacity-50` or border distinction |
| Accent button | `text-accent-text` | `bg-accent` |
| Warning text | `text-amber-300/400` | token surface or `bg-amber-950/30`, never amber-on-amber with same luminance |
| Success text | `text-emerald-300/400` | token surface or `bg-emerald-950/30` |

DeepSeek must visually inspect every changed component in light and dark by running app or checking class pairs.

### 2.3 Button hierarchy

Only one primary action per area.

Button levels:

```tsx
Primary:   bg-accent text-accent-text hover:bg-accent-hover
Secondary: bg-surface-alt border border-line text-ink hover:border-accent/50
Ghost:     text-muted hover:text-ink hover:bg-surface-alt
Danger:    bg-red-600 text-white hover:bg-red-500
Icon-only: only for repeated compact actions; must have title + aria-label
```

Rule: if action is not obvious from icon, add text label.

### 2.4 Layout rule

- Header: global app controls only.
- Sidebar: navigation only.
- Toolbars: current workspace actions only.
- Utility tools: move to Utility Hub, not header.
- Settings/tools dialogs: one clear title, one primary CTA, advanced collapsed.
- Translation toolbar: split into sections; do not keep one huge wrap row.

---

## 3. Batch A — Design primitives

### 3.1 New file

```text
frontend/src/components/ui.tsx
```

Purpose: tiny shared primitives, no dependency, no big design system.

Implement:

```tsx
export function Button({ variant = 'secondary', size = 'sm', className = '', ...props })
export function IconButton({ label, className = '', ...props })
export function Card({ className = '', ...props })
export function Panel({ className = '', ...props })
export function FieldLabel({ className = '', ...props })
export function Notice({ tone = 'info', className = '', ...props })
export function SectionHeader({ title, description, action })
export function SegmentedControl({ value, options, onChange, className = '' })
```

Keep simple. No external classnames library unless already installed. Use string join:

```ts
const cx = (...parts: Array<string | false | null | undefined>) => parts.filter(Boolean).join(' ')
```

### 3.2 Button primitive spec

```tsx
type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'warning'
type ButtonSize = 'xs' | 'sm' | 'md'
```

Classes:

```ts
const variants = {
  primary: 'bg-accent text-accent-text hover:bg-accent-hover border border-accent',
  secondary: 'bg-surface-alt border border-line text-ink hover:border-accent/50 hover:bg-surface',
  ghost: 'text-muted hover:text-ink hover:bg-surface-alt border border-transparent',
  danger: 'bg-red-600 text-white hover:bg-red-500 border border-red-500',
  warning: 'bg-amber-600 text-white hover:bg-amber-500 border border-amber-500',
}
```

Disabled:

```text
disabled:opacity-50 disabled:cursor-not-allowed
```

Do not use fake `disabled:hover:bg-current-ish` class.

### 3.3 Notice primitive spec

Simpler preferred: token surface for all notices, colored icon/left border.

```ts
neutral: bg-surface-alt border-line text-ink
info:    bg-surface-alt border-line text-ink + icon/left border text-blue-400
warning: bg-surface-alt border-line text-ink + icon/left border text-amber-400
error:   bg-surface-alt border-line text-ink + icon/left border text-red-400
success: bg-surface-alt border-line text-ink + icon/left border text-emerald-400
```

This avoids dark-only `bg-blue-950` looking bad in light mode.

### 3.4 SegmentedControl spec

Use for main translation mode, not select dropdown.

```tsx
type SegmentOption<T extends string> = {
  value: T
  label: string
  description?: string
  icon?: React.ReactNode
  disabled?: boolean
}
```

Style:

- outer: `inline-flex rounded-xl border border-line bg-surface-alt p-1`
- selected: `bg-surface text-ink border border-line shadow-sm`
- unselected: `text-muted hover:text-ink hover:bg-surface/60`

Do not color entire segments amber/blue/indigo. Use small icon/chip color only.

### 3.5 Acceptance

- `ui.tsx` compiles.
- No product component migrated yet except one small smoke component such as `SessionBanner`.

---

## 4. Batch B — Contrast cleanup

### 4.1 Search targets

Run these searches and replace high-risk classes:

```bash
# Use Grep tool if possible, not raw grep.
bg-gray-
text-gray-
border-gray-
bg-slate-
text-slate-
border-slate-
bg-amber-900/20
text-amber-400
bg-emerald-900/30
text-emerald-300
```

Focus files first:

```text
frontend/src/components/StandaloneHomeScreen.tsx
frontend/src/components/InstantTranslatePanel.tsx
frontend/src/components/FastTranslatePanel.tsx
frontend/src/components/SubtitleAlignDialog.tsx
frontend/src/components/SaveSessionDialog.tsx
frontend/src/components/SessionBanner.tsx
frontend/src/components/AiSettingsDialog.tsx
frontend/src/App.tsx
```

### 4.2 Replacement map

| Old | New |
|---|---|
| `bg-gray-900` | `bg-surface` |
| `bg-gray-800` | `bg-surface-alt` |
| `border-gray-700` | `border-line` |
| `border-gray-600` | `border-line` |
| `text-gray-200` | `text-ink` |
| `text-gray-400` | `text-muted` |
| `text-gray-500` | `text-muted/70` |
| `placeholder-gray-500` | `placeholder:text-muted/50` |
| `bg-slate-800/80 text-slate-200 border-slate-700/50` | `bg-surface-alt text-ink border-line` |
| `bg-amber-900/20 border-amber-800/40 text-amber-400` | `bg-surface-alt border-line text-ink` + warning icon `text-amber-400` |
| `bg-emerald-900/30 text-emerald-300` | `bg-surface-alt border-line text-ink` + success icon/label |

### 4.3 Hard rule

Do not leave a component half-tokenized. If a file is touched for contrast, convert all general gray/slate classes in that file.

### 4.4 Acceptance

```bash
cd frontend && npx tsc --noEmit
```

Manual:

1. Toggle light mode.
2. Toggle dark mode.
3. Check text in:
   - Standalone home card
   - Instant/Fast panels
   - Subtitle Align dialog
   - AI settings dialog
   - project Translation toolbar mode/tier controls
4. No text visually disappears into background.

---

## 5. Batch C — Header/sidebar simplification

### 5.1 Current issue

Header has many global tool buttons:

- Instant Translate
- Fast Translate
- Subtitle Align
- AI Settings
- Dark mode
- Language selector
- backend status
- WS status
- New Project

This makes app look crowded and random.

### 5.2 Target header

Header should show only:

```text
[Maya-chan / NovelFlow]        [Backend status] [Language] [Settings] [New Project]
```

Move these to Utility Hub:

- Instant Translate
- Fast Translate
- Subtitle Align

Optional: keep one `Tools` button in header that navigates to Utility Hub.

### 5.3 Implementation

Modify `Header` props:

Remove:

```ts
onInstantTranslate
instantTranslateActive
onFastTranslate
fastTranslateActive
onSubtitleAlign
subtitleAlignActive
```

Add:

```ts
onUtilities: () => void
```

Button:

```tsx
<Button variant="ghost" size="sm" onClick={onUtilities}>
  <Icons.Wrench size={14} />
  {t('sidebar.utilities', 'Utilities')}
</Button>
```

Top-level panels can still exist in `App.tsx`, but Utility Hub owns opening them. If quicker: keep state in App and pass open handlers to UtilityHub.

### 5.4 Sidebar cleanup

Sidebar rule:

- Primary nav max 8 visible items.
- Move rarely used items under collapsible `More` if needed.

Recommended grouping:

```text
Main
- Home
- Project
- Translation
- Chapters
- Memory

Tools
- Utilities
- Console
- Usage

More
- Prompt Maker
- Learn
- Reader
- Global Knowledge
```

Minimum acceptable for batch: add visual group labels and reduce noise.

### 5.5 Acceptance

Manual:

1. Header no longer has 3 separate tool icon buttons.
2. User can still open Instant/Fast/Subtitle Align via Utilities.
3. Sidebar clearer, not long flat list of equal-weight items.
4. Project translation screen still has main mode selector and AI tier selector.

---

## 6. Batch D — Translation workspace cleanup

### 6.1 Current issue

Translation toolbar mixes:

- file import
- file select
- multi-select
- language target
- AI ready status
- chapter select
- mode/tier
- estimate
- translate/pause/stop/export
- batch
- chunk navigation

All in one wrapped toolbar. Looks busy.

### 6.2 Target layout

Split into 3 rows/sections:

```text
Row 1 — File + target
[File dropdown] [Import] [Paste] [Web] [Target: VI] [Chapter]

Row 2 — Translation setup
[Mode: Instant / Fast / AI]
[AI tier: Fast / Balanced / Quality]  ← visible only when Mode = AI
[Delta] [Humanize] [Batch] [Estimate]
[Mode warning / tier note]

Row 3 — Action + progress
[Translate] [Translate selected] [Pause/Resume/Stop] [Progress] [Export] [Chunk nav]
```

If screen narrow, sections stack vertically.

### 6.3 Minimum refactor

Do not rewrite all `TranslationView` logic. Extract render-only chunks only after contrast pass:

```text
frontend/src/components/translation/FileToolbar.tsx
frontend/src/components/translation/TranslateOptionsBar.tsx
frontend/src/components/translation/TranslateActionBar.tsx
```

Props can be explicit and ugly at first; no global context rewrite.

Allowed alternative if diff grows too large:

- Keep render inside `App.tsx`.
- Re-arrange JSX into three `<div>` sections with comments.
- Extract later.

### 6.4 Mode selector spec

Replace click-cycle pill with visible segmented control. Current click-cycle hides other modes and makes discovery worse.

Segments:

```text
Instant
Fast
AI
```

Descriptions nearby or in helper text:

```text
Instant: MT/understand-only, no context.
Fast: bare AI draft, no Director memory.
AI: full Director + memory pipeline.
```

Do not use full colored backgrounds for selected mode. Use tokens + small colored icon.

### 6.5 AI tier selector spec

Visible only when `translationMode === 'ai'`.

Options:

```text
AI Fast tier
AI Balanced tier
AI Quality tier
```

Short labels can be `Fast`, `Balanced`, `Quality`, but surrounding label must say `AI tier`.

Helper text:

```text
AI tier changes context/retry/thinking presets for full AI mode only.
```

### 6.6 Batch interaction

Current behavior: when Batch enabled, mode pill is hidden and `handleBatchTranslate` runs provider batch API.

Preserve this behavior, but make it explicit:

```text
Batch uses provider batch API and full project context. Instant/Fast modes are disabled while Batch is on.
```

UI rule:

- If `enableBatch` is true, disable/hide main mode selector and AI tier selector.
- Show `Notice tone="info"` explaining batch.
- Do not let user select Instant/Fast while Batch is on.

### 6.7 Button hierarchy in workspace

Primary:

- Translate All / Resume

Secondary:

- Import
- Paste
- Estimate
- Export
- Translate selected

Ghost/icon:

- Web import
- Import/export dialog
- Chunk previous/next

Danger:

- Stop / discard only

Warning:

- Pause / resume paused state

### 6.8 Mode warnings

Fast/Instant warnings must be visible but not screaming:

```tsx
<Notice tone="warning">
  Fast Translate: bare AI draft. No Director memory, glossary injection, or humanizer.
</Notice>
```

```tsx
<Notice tone="warning">
  Instant Translate: MT/understand-only. No context or style control.
</Notice>
```

For AI tier, use neutral/info notice:

```tsx
<Notice tone="info">
  AI Quality tier is slower and may cost more.
</Notice>
```

No `bg-amber-900/20 text-amber-400` full-width visual noise.

### 6.9 Acceptance

Manual:

1. Open project with file.
2. Toolbar sections are readable.
3. Main mode selector shows Instant / Fast / AI at once.
4. AI tier selector appears only in AI mode.
5. AI tier labels cannot be mistaken for Fast Translate.
6. Batch disables/hides mode controls and explains why.
7. Primary translate action is obvious.
8. Pause/stop only appear during active run.
9. Fast/Instant warning visible and readable.
10. Translation still starts with same backend behavior as before.

---

## 7. Batch E — Dialog and floating panel cleanup

### 7.1 Target files

```text
InstantTranslatePanel.tsx
FastTranslatePanel.tsx
SubtitleAlignDialog.tsx
SaveSessionDialog.tsx
ImportExportDialog.tsx
AiSettingsDialog.tsx / model manager from [21]
```

### 7.2 Dialog rules

Every dialog/panel uses:

```text
Panel shell: bg-surface border border-line shadow-xl rounded-xl
Title: text-ink font-semibold
Description: text-muted
Input: bg-surface-alt border-line text-ink placeholder:text-muted/50
Primary CTA: Button primary
Secondary CTA: Button secondary/ghost
Warning: Notice warning
```

### 7.3 Floating panels

Instant/Fast panels should be sibling design:

```text
Instant: accent chip = amber icon only, not full amber panel
Fast: accent chip = blue icon only, not full blue panel
Both: same layout, same button hierarchy
```

Required copy:

```text
Instant Translate — MT/understand-only, no context.
Fast Translate — bare AI draft, no Director memory.
```

### 7.4 Subtitle Align dialog

Must use two clear upload cards:

```text
Source sub: dialogue correct
Reference sub: timing/order correct
```

Use short helper text. Current confusion risk is high.

### 7.5 Acceptance

Manual:

1. Open every panel.
2. Compare light/dark readability.
3. All inputs readable.
4. Disabled buttons explain why.
5. No modal has multiple primary actions.
6. Instant/Fast panels clearly differ from AI tier controls.

---

## 8. Automated cleanup guard

### 8.1 Add lightweight contrast/class check script

New file:

```text
frontend/scripts/check-ui-classes.mjs
```

Purpose: fail when new raw gray/slate classes are added to product components.

Simple script:

```js
import fs from 'node:fs'
import path from 'node:path'

const ROOT = new URL('../src/', import.meta.url)
const banned = [/bg-gray-/, /text-gray-/, /border-gray-/, /bg-slate-/, /text-slate-/, /border-slate-/]
const allowedFiles = new Set(['Icons.tsx'])

function walk(dir) {
  const out = []
  for (const name of fs.readdirSync(dir)) {
    const p = path.join(dir, name)
    const st = fs.statSync(p)
    if (st.isDirectory()) out.push(...walk(p))
    else if (/\.tsx?$/.test(name)) out.push(p)
  }
  return out
}

let failed = false
for (const file of walk(ROOT)) {
  if (allowedFiles.has(path.basename(file))) continue
  const text = fs.readFileSync(file, 'utf8')
  for (const re of banned) {
    if (re.test(text)) {
      console.error(`Banned raw Tailwind color ${re} in ${file}`)
      failed = true
    }
  }
}
process.exit(failed ? 1 : 0)
```

Add package script:

```json
"check:ui": "node scripts/check-ui-classes.mjs"
```

Do not add to CI yet if many current files fail. First make it advisory and mention remaining count.

### 8.2 Acceptance

```bash
cd frontend && npm run check:ui
```

If current app still has banned classes outside touched scope, script may fail. In that case, do not wire into test gate yet. Include TODO count.

---

## 9. DeepSeek coding rules

### 9.1 Must do

- Use shortest diff per batch.
- Keep UI functional before making it pretty.
- Keep current dark/light theme tokens.
- Make text readable first, spacing second, animations last.
- Add `title` and `aria-label` to icon-only buttons.
- Convert whole touched files from raw gray/slate to tokens.
- Run `npx tsc --noEmit` after each batch.
- Preserve `translationMode` and `aiTier` state exactly.

### 9.2 Must not do

- Do not redesign brand into neon/cyberpunk.
- Do not introduce a UI library.
- Do not add CSS-in-JS.
- Do not rewrite `App.tsx` from scratch.
- Do not delete features to reduce clutter.
- Do not hide warnings required by [16]/[18]/[19]/[20].
- Do not use low-contrast `text-muted/60` for body text.
- Do not use raw `bg-gray-*` / `text-gray-*` in touched components.
- Do not make every button accent-colored.
- Do not merge Fast Translate with AI Fast tier.
- Do not change backend mode/tier API in UI cleanup.
- Do not claim multi-file Fast/Instant support.

### 9.3 Visual checklist before saying done

For every changed screen:

- [ ] Light mode readable.
- [ ] Dark mode readable.
- [ ] Primary action obvious.
- [ ] Secondary actions not louder than primary.
- [ ] Icon-only buttons have tooltip + aria-label.
- [ ] Inputs have visible border and readable value text.
- [ ] Disabled state still readable.
- [ ] Warning text not same luminance as warning background.
- [ ] No horizontal overflow at 1366px width.
- [ ] No tiny text below 10px except badges/metadata.
- [ ] Instant / Fast / AI all still reachable.
- [ ] AI tier visible only when AI mode selected.
- [ ] Batch interaction still works.

---

## 10. Suggested implementation order for DeepSeek

Do this order exactly:

1. Add `ui.tsx` primitives including `SegmentedControl`.
2. Migrate `SessionBanner`, `SaveSessionDialog`, `StandaloneHomeScreen` to tokens/primitives.
3. Add `UtilityHub` from [21] and move tool entry points there.
4. Simplify `Header`.
5. Migrate `InstantTranslatePanel`, `FastTranslatePanel`, `SubtitleAlignDialog`.
6. Clean project Translation toolbar in place first: split sections, replace click-cycle mode pill with segmented control, preserve mode/tier logic.
7. Extract `FileToolbar` / `TranslateOptionsBar` / `TranslateActionBar` only if diff remains safe.
8. Refactor `AiSettingsDialog` into Model Manager from [21].
9. Add advisory `check-ui-classes.mjs` last.

This sequence gives visible improvement early and avoids breaking translation logic.

---

## 11. Out of scope

- Full accessibility audit.
- Full responsive mobile layout.
- Animation system.
- New brand illustration assets.
- Replacing Tailwind.
- Backend behavior changes.
- Multi-file Fast/Instant support.

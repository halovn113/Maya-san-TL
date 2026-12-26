# Maya-san TL — User Guide (English)

> Complete walkthrough for translating light novels, PDFs, subtitles, game scripts, and screenshots with **Maya-san TL**.  
> Looking for Vietnamese? See [Hướng dẫn sử dụng (Tiếng Việt)](./USER_GUIDE.vi.md).

---

## 1. First Launch & AI Provider Setup

1. Start the app (`npm run tauri:dev` or the installed **Maya-san TL** app). The Python backend starts automatically.
2. Open **AI Providers** from the left sidebar.
3. Choose **Global defaults** (used automatically by every project unless overridden) or **Project override** (custom config for a single project; click **↺ Reset to Global default** anytime to revert).
4. Pick a provider:
   - **Cloud API** (DeepSeek, OpenAI, Gemini, Anthropic, OpenRouter, custom OpenAI/Anthropic-compatible endpoints):
     - Enter your API key. *Tip:* you can enter **multiple API keys separated by commas** for automatic round-robin & failover on `429` rate limits.
     - Click **Fetch** next to **Model** (works **even without opening a project!**). Click any returned model chip to select it instantly.
   - **Local AI (0đ / Offline):** Click **Scan Local AI** to auto-detect running **Ollama (`:11434`)** or **LM Studio (`:1234`)** models.
5. **Recommended cost/quality settings (DeepSeek V4 Flash example):**
   - `Shared` mode for simplicity, or `Separate per role` (stronger model for *Director*, fast/cheap model for *Translator*).
   - `Thinking`: leave **Auto** for Translator (reduces skipped lines in batches). Director, Humanizer, and ConsistencyPass automatically disable thinking to save tokens.
   - `Temperature`: `0.3–0.6` (lower = stricter terms, higher = more literary variety).
6. Click **Save provider settings**.

---

## 2. Quick Translate (No Project Needed)

On the **Home** screen you can translate snippets immediately:
- Choose **Instant (0đ)** (offline MT/VietPhrase), **Quick AI** (1-pass LLM), or **Story AI**.
- **Screenshot OCR:** press **`Ctrl+V`** anywhere on the Home screen (or click **OCR Image**) to extract and translate text from images.
- **Live Overlay:** click **Live Overlay** for a translucent always-on-top screen OCR window while playing visual novels or games.

---

## 3. Creating a Project & Tagging Genres

1. Click **+ New Project** in the top bar.
2. Enter the **Project name**. Once you pick a parent directory, Maya-san TL **remembers it** and automatically creates a matching subfolder name (you can edit it manually anytime).
3. Select **Source** (`AUTO` recommended) and **Target** language (22 languages supported).
4. **Pick at least 1 Genre tag** in the searchable scrollable **GenreTagPicker** (42 tags across 6 categories, or type your own and press **Enter**):
   - *Why it matters:* Untagged projects fall back to neutral mode. Specific tags (`Isekai`, `Light Novel`, `Wuxia`, `Xianxia`, `Palace Drama`, `Game UI`, `Subtitle`, `Technical`) unlock tailored honorific rules and KB conventions.
   - When multiple tags are selected (e.g. `Fantasy` + `Isekai`), Maya-san TL automatically prioritizes the more specific tag (`Isekai`).
5. **Cover & Synopsis:** Leave blank if you want — Maya-san TL **auto-extracts** them from the first imported file (EPUB cover/description, PDF page 1 thumbnail, image, or opening lines).

---

## 4. Importing Sources

Inside a project's **Translation** view, click **Import source ▾** (or drag & drop files onto the workspace):
- **Pick file:** `EPUB`, `PDF`, `DOCX`, `TXT`, `MD`, `SRT`, `ASS/SSA`, `VTT`, `JSON`, `YAML`, `CSV`, `PO`, `XML`, `INI/Properties`, `RPY`, `XLSX`, `ODS`, `HTML`, `RTF`, `PPTX`, and images.
  - On desktop (Tauri), files are loaded directly by path (zero Base64 overhead). Native text PDFs skip per-page OCR (~`1.75s` for 551 pages).
- **Pick folder:** recursively import entire game/subtitle/ebook directories while preserving folder structure.
- **Paste text:** paste raw chapters directly.
- **Web import (URL):** fetch web novel chapters directly from links.
- **Video / Audio → Subtitles:** auto-generate `.srt` files using Whisper.

A floating **Maya-san Busy Card** shows real-time status for imports, Whisper transcription, and exports.

---

## 5. Translating a File

1. Select a file and optionally filter by **Chapter**.
2. Click **Estimate** to preview token count, cost range, and estimated time across modes.
3. Click **Preview 1 chunk** to test translation quality and tone before running the whole book.
4. Click **Translate All** (or **Batch Translate (-50%)** for supported cloud APIs).
   - While running, you can switch tabs freely — translation continues in the background.
   - **Desktop notifications & chimes** alert you when translation finishes or encounters an error (toggle via the **Bell** icon in the top bar).
   - **Circuit breaker:** automatically pauses if a fatal `HTTP 402` balance error occurs or if **5 consecutive chunks fail**, protecting your API budget.

---

## 6. Reviewing, Editing & "Word-mini" Shortcuts

- **Inline edit:** click any paragraph in the target pane to edit; changes auto-save cleanly.
  - **`Ctrl+I`** wraps selection in `*italic*`; **`Ctrl+B`** wraps selection in `**bold**`.
- **Selection Popover:** highlight any phrase (`2–80` chars) in Source or Target to quickly **Lock Term**, **Find & Replace**, or **Copy**.
- **Copy chunk:** click **Copy** in the Target pane header to copy the whole translated chunk.
- **QA (0đ):** free automatic scanner catching untranslated lines, empty lines, missing game/sub placeholders, and abnormal length ratios — with diff preview before applying single-line re-translation.
- **Keyboard shortcuts:** `Alt + ← / →` navigate chunks · `Ctrl + F` open Find & Replace.
- **Reader View:** open **Reader** in the sidebar for distraction-free reading with optional **Smart Polish**.
- **Memory & Glossary:** manage characters, relationships, lore, and **CSV/JSON glossary import & export** in **Memory**.

---

## 7. Exporting (1-Click Default Folder)

1. Click **Export original** for instant 1-click export matching the source file format, OR open **Import & Export** to pick any of 20+ formats and mode (`translation_only` or `bilingual`).
2. **Default export folder & filename:** by default, exports go straight into `<project>/exports/` (or any custom default folder you set once) as `<Project> - <File>.<ext>` — **no repetitive Save As dialog**.
   - Check **"Ask where to save each time"** if you prefer choosing the destination per export.
3. When finished, Maya-san's floating card offers a 1-click **Open file / Open folder** button.
4. For **PDF**, choose *Preserve source layout* to keep color illustrations and original formatting.

---

## 8. Tracking Tokens, Cost & UI Language

- Open **Usage & Cost** (via the compact header metric or More tools) to see:
  - **History:** timestamp, **Project / File**, model, role, input/output/cache tokens, and cost.
  - **By project / file:** total spend, calls, and **cache hit %** per book and per file.
  - **By model:** aggregate breakdown and custom pricing overrides.
- **UI Language:** switch between **English**, **Tiếng Việt**, **日本語**, **한국어**, and **简体中文** from the top bar (all 5 locales have 933/933 matching keys).

---

## 9. Troubleshooting

| Issue | Solution |
|---|---|
| `AI Provider not connected` | Check API key & base URL in **AI Providers**, then click **Fetch** to verify models. |
| `HTTP 402` / Circuit breaker paused | Top up your provider balance or switch to another key/provider, then click **Resume**. |
| Wrong honorifics or terms | Ensure the right **Genre tag** is set (e.g. `Isekai`, `Xianxia`, `Game UI`) and lock key terms via **Lock Term**. |
| Backend port `8000` busy | Run `stop-backend.bat` (Windows) or close any leftover Python process before relaunching. |
| Notification/chime too loud | Click the **Bell** icon in the top-right header to mute both OS notifications and sound. |

# Maya-chan / NovelFlow AI — Translation Pipeline & Quality Report

> Document này mô tả **toàn bộ pipeline dịch v0.2** đang chạy trong app, từng bước xử lý, kỹ thuật dịch, và các điểm mạnh/yếu để đánh giá chất lượng bản dịch.
>
> Dùng để thảo luận với Claude/GPT về cải thiện chất lượng dịch.

---

## 1. Tổng quan Pipeline (v0.2)

```
INPUT: EPUB/DOCX/TXT/SRT/ASS/VTT
   |
   v
Phase 0: Bootstrap (AI — 1 lần đầu)
   |  Trích: glossary, characters, locations, style, summary
   v
Phase 1: Translation Loop (per-chunk)
   |  1a. KnowledgeCompiler.build()  -> context (CODE, không AI)
   |  1b. TranslationCache.get()     -> check cache (stale OK)
   |  1c. TranslatorAI.translate()     -> gọi LLM (stateless)
   |  1d. TranslationCache.set()       -> lưu cache
   |  1e. DirectorDelta.update()       -> async học từ chunk (AI)
   |  1f. SessionManager.save()        -> checkpoint
   v
Phase 2: Humanizer (AI — post-processing, tùy chọn)
   |  Polish: văn tự nhiên, giữ locked terms, giữ timing
   v
Phase 3: Consistency Pass (Code + AI)
   |  Tier 1: Term check (string matching — code)
   |  Tier 2: Pronoun/relationship check (mini AI call)
   v
OUTPUT: EPUB/DOCX/TXT/MD/SRT/ASS/VTT
```

---

## 2. Chi tiết từng Phase

### Phase 0: Bootstrap (Initial Analysis)

**Mục đích:** Khởi tạo knowledge base từ 1-2 chương đầu.

**Input:** Text gốc (1-2 chương hoặc 5-10 phút subtitle)
**Output:**
- `memory/glossary.md` — thuật ngữ gốc -> dịch
- `memory/characters.md` — nhân vật + voice_profile + self_term + address_default
- `memory/style.md` — genre, tone, honorifics
- `memory/summaries.md` — tóm tắt chương

**Kỹ thuật:**
- Director AI (1 lần đầu) đọc text -> trích JSON -> ghi vào memory files
- Chỉ trích **cái gì THỰC SỰ xuất hiện** trong text — không dự đoán
- Không hoàn chỉnh được chấp nhận — knowledge sẽ tăng qua delta

**Điểm mạnh:**
- Khởi động nhanh, user không cần đợi phân tích toàn bộ tác phẩm
- Không cần pre-built knowledge DB

**Điểm yếu:**
- Nếu chương đầu ít nhân vật/thuật ngữ -> bootstrap thiếu -> dịch chương sau không nhất quán
- Không phát hiện được nhân vật chỉ xuất hiện từ chương 10 trở đi

---

### Phase 1: Translation Loop (Core)

#### 1a. KnowledgeCompiler.build() — CODE ONLY

**Mục đích:** Xây dựng context cho Translator AI từ memory files.

**Cấu trúc context (priority, khi vượt 1500 tokens):**
1. `style_guide` — luôn include (nhỏ nhất)
2. `relevant_dictionary` — thuật ngữ xuất hiện trong chunk hiện tại (max 15 terms)
3. `relevant_summary` — tóm tắt chương gần nhất
4. `relevant_wiki` — nhân vật/địa điểm xuất hiện trong chunk (max 5 entities)
5. `kb_snippets` — built-in knowledge (lowest priority)

**Kỹ thuật:**
- String matching: `chunk_text.lower()` contains `term.lower()`
- Entity detection: `wiki.find_entity(chunk_text)` — scan tên nhân vật/địa điểm
- Không dùng AI để build context — tránh recursion

**Điểm mạnh:**
- Nhanh, deterministic, không phụ thuộc AI quality
- Chỉ inject đúng cái cần — không tràn token

**Điểm yếu:**
- String matching đơn giản -> miss thuật ngữ biến thể (vd: "Lý Thanh" -> "Thanh nhi" không match)
- Không hiểu ngữ cảnh sâu — chỉ dựa trên xuất hiện literal

---

#### 1b. TranslationCache.get()

**Cache key:** hash của `chunk_text + dictionary_version + wiki_version + style_version`

**Điểm mạnh:**
- Tiết kiệm token + thời gian khi re-translate với minor edits
- Version tracking đảm bảo consistency khi knowledge update

**Điểm yếu:**
- Nếu dịch lỗi trong cache -> cần invalidate thủ công
- Không track semantic changes (sửa 1 từ trong glossary -> toàn bộ cache liên quan phải re-translate)

---

#### 1c. TranslatorAI.translate()

**System Prompt:**

```
You are a professional literary translator. Translate into {target_lang}.

## Critical Instructions
1. Detect source language automatically.
2. Output in {target_lang} only.
3. No pass-through of original text.
4. No chain-of-thought or reasoning.

## Naturalness (most important)
- Translate MEANING and EFFECT, not words.
- Never mirror source sentence structure.
- Write like a native novelist.
- MAY split, merge, reorder sentences.

## Style
- Preserve tone, style, emotional nuance.
- Maintain character speech patterns.
- Honorifics: {honorific_rule}
- Names: {name_rule}

## Context & Glossary
{context}
{glossary}
{characters}
{style_guide}
{custom_rule}

## Locked Terms
{locked_terms} — MUST appear EXACTLY. NEVER translate or modify.

Output only the translation. No explanations.
```

**Kỹ thuật:**
- Temperature: 0.6 (không quá thấp -> tránh sượng; không quá cao -> tránh hallucination)
- Stateless: mỗi request rebuild prompt từ đầu
- Batch: ~20 items/chunk trong 1 request
- Max tokens: max(len(text) * 3, 256) cho mỗi item

**Điểm mạnh:**
- System prompt mạnh, định nghĩa rõ "naturalness" và "locked terms"
- Stateless = không bị drift
- Context injection đúng mức

**Điểm yếu:**
- Context window hạn chế — chunk ~20 items -> không đủ context toàn cảnh
- LLM không có "memory" giữa chunks -> xưng hô có thể đổi giữa chunk 1 và 2
- Chỉ dịch item lẻ -> không thấy "flow" đoạn văn toàn cục
- Không có "re-translation" (dịch lại toàn chương sau khi đã có context đầy đủ)

---

#### 1d. TranslationCache.set()

Lưu kết quả dịch vào cache với version tag.

---

#### 1e. DirectorDelta.update() — Async Learning

**Mục đích:** Học từ bản dịch vừa hoàn thành.

**Kỹ thuật:**
- Chạy async (không block translation)
- Gửi translated + original -> Director AI -> trích JSON
- Chỉ ADD/UPDATE — không rebuild

**Điểm mạnh:**
- Không cần user chỉnh sửa thủ công
- Async = không chậm translation

**Điểm yếu:**
- Phụ thuộc chất lượng Director AI
- Nếu Director model yếu -> miss thuật ngữ hoặc extract sai
- Không có "review" step — tự động thêm vào glossary
- Không phát hiện nhân vật đổi xưng hô qua thời gian

---

#### 1f. SessionManager.save_checkpoint()

Lưu progress để resume sau khi đóng app.

---

### Phase 2: Humanizer (Post-Translation Polish)

**Mục đích:** Làm văn tự nhiên hơn sau khi dịch.

**System Prompt:**
```
You are a post-translation editor. Polish translations for naturalness.

Rules:
- Keep MEANING identical.
- Improve fluency: fix stiff phrasing, awkward word order.
- Apply locked glossary CONSISTENTLY.
- LOCKED terms appear EXACTLY as given.
- Return EXACTLY one revised line per input line.
- Do NOT merge/split lines.
```

**Kỹ thuật:**
- Chạy sau Phase 1 hoàn tất
- Mỗi chunk gửi 1 lần
- Giữ locked terms

**Điểm mạnh:**
- Fix translationese
- Nhìn toàn chunk -> cải thiện flow

**Điểm yếu:**
- Làm 2 lần AI call -> tốn token gấp đôi
- Không fix structural issues (xưng hô sai giữa chunk 1 và 2)
- Không nhìn toàn chương

---

### Phase 3: Consistency Pass

**Tier 1 — Code:**
- Term consistency: string matching
- Nhanh, không tốn token

**Tier 2 — AI:**
- Pronoun/relationship: mini AI call
- Chỉ chạy khi có thay đổi knowledge

**Điểm yếu:**
- Không fix tự động — chỉ báo lỗi
- Không phát hiện được "sượng" — chỉ phát hiện "sai xưng hô" hoặc "sai thuật ngữ"

---

## 3. Kỹ thuật Context Injection

### Context Hierarchy

```
1. Active glossary terms (max 15, chỉ xuất hiện trong chunk)
2. Active character profiles (max 5, voice + self_term + address)
3. Recent chapter summary (last 1-2 chapters)
4. Translation rules (custom rule từ Prompt Maker)
5. Translation memory
6. Global tone/style
```

### Voice Profile Injection

Mỗi nhân vật có:
- `voice_profile`: "lạnh lùng, nói trống không"
- `self_term`: "ta" / "bổn cung"
- `address_default`: "ngươi"

Inject vào prompt:
```
- Tên Nhân Vật (vai trò): giọng: lạnh lùng; tự xưng "ta", gọi người khác "ngươi"
```

**Điểm yếu:**
- Chỉ inject 5 nhân vật đầu -> nhân vật thứ 6+ không có giọng
- Không có "dynamic voice" — giọng không đổi theo tâm trạng

### Chain of Continuity

Mỗi chunk giữ lại `prev_context_lines` (3 dòng dịch cuối từ chunk trước).

**Điểm yếu:**
- Chỉ 3 dòng -> không đủ cho nhân vật xuất hiện cách 10 dòng
- Không phải "true memory" — chỉ là text snippet

---

## 4. Điểm mạnh & Yếu tổng thể

### Điểm mạnh
1. Stateless design — không bị drift
2. KnowledgeCompiler bằng code — nhanh, deterministic
3. Version-tagged cache — tiết kiệm token
4. Async delta learning — knowledge tự phát triển
5. Voice profile — giữ giọng nhân vật
6. Locked terms — glossary không bị dịch sai
7. Humanizer — post-process làm văn tự nhiên
8. Consistency pass — check lỗi
9. Pluggable AI — 20+ provider
10. Batch API — dịch nền giá rẻ (-50%)

### Điểm yếu

| Vấn đề | Mức độ | Lý do |
|---|---|---|
| **Translationese** (sượng) | Cao | Chunk nhỏ, không re-translate, local model yếu |
| **Xưng hô đổi giữa chunks** | Cao | Không có global pronoun state, chỉ 3 dòng prev context |
| **Không hiểu toàn cảnh** | Cao | Chỉ 20 items/chunk, không dịch lại toàn chương |
| **Tốn token gấp 2-3 lần** | Cao | Translate + Humanizer + Consistency |
| **Miss thuật ngữ biến thể** | Trung bình | Chỉ exact string matching |
| **Delta extraction không đáng tin** | Trung bình | Phụ thuộc Director AI quality |
| **Voice profile static** | Trung bình | Không đổi theo tâm trạng |
| **Không có scene context** | Trung bình | Không biết tâm trạng scene (tension, romance) |

---

## 5. So sánh với công cụ khác

| Feature | Maya-chan | DeepL | Google Translate | Trados |
|---|---|---|---|---|
| Literary context | Có | Không | Không | Có (TM) |
| Locked terms | Có | Không | Không | Có |
| Voice profile | Có | Không | Không | Không |
| Humanizer | Có | Không | Không | Không |
| Consistency check | Có | Không | Không | Có (QA) |
| Auto-learning | Có | Không | Không | Có (TM) |
| Local AI | Có | Không | Không | Không |
| Batch API | Có | Không | Không | Không |
| Subtitle timing | Có | Không | Không | Có |
| World building | Partial | Không | Không | Không |

---

## 6. Đề xuất cải thiện

### Ngắn hạn (dễ implement, high impact)
1. **Improved Humanizer Prompt** — Thêm rule "reorder sentence for natural flow"
2. **Fuzzy Glossary Matching** — Biến thể (vd: "Lý Thanh" -> "Thanh nhi")
3. **Global Pronoun State** — Track xưng hô toàn chương
4. **Bigger Chunk** — 20 -> 50 items (nếu context window cho phép)

### Trung hạn (cần design, medium impact)
1. **Re-translation Pass** — Dịch lại toàn chương với full context
2. **Dynamic Voice** — Voice thay đổi theo tâm trạng
3. **Scene Context** — Inject "tâm trạng scene" vào prompt
4. **Relationship Map** — Biết quan hệ bạn/địch/cha/con

### Dài hạn (cần research, high impact)
1. **Two-pass Translation** — Pass 1: draft; Pass 2: review
2. **Quality Scoring** — AI đánh giá 1-10, chỉ re-translate < 7
3. **RAG** — Vector DB retrieve context toàn tác phẩm
4. **Bảng Hán-Việt** — Auto-phiên âm tên nhất quán

---

## 7. Câu hỏi để thảo luận

1. **Chunk size tối ưu?** 20? 50? 100? Trade-off context vs cost.
2. **Bỏ Humanizer cho model mạnh?** -> Save 50% token.
3. **Re-translation toàn chương đáng giá?** -> Double cost, nhưng cải thiện flow.
4. **Fuzzy matching kỹ thuật gì?** Regex? Levenshtein? Semantic similarity?
5. **Dynamic voice có nên dùng AI detect tâm trạng?** -> Cost tăng, quality tăng.
6. **Translation memory cross-project?** -> Học từ các tác phẩm khác.

---

*Generated: 2026-06-12 | Pipeline: v0.2 | Branch: main*

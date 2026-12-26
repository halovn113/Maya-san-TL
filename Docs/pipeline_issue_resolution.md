# NovelFlow v0.2 — Pipeline Issue Resolution
> Tổng hợp quyết định cho tất cả vấn đề tiềm ẩn

---

## 1. Bootstrap đọc 1-2 chương không đủ context

**Kết luận: Intentional — không phải bug.**

NovelFlow học dần. Bootstrap chỉ cần đủ để bắt đầu, không cần đủ để biết hết. Nhân vật chưa xuất hiện ở chương 1-2 sẽ được Director pick up ở Delta Update khi chunk đó được dịch. Đây chính xác là triết lý "Learn → Build Knowledge → Translate Better → Repeat".

**Rule bổ sung vào Bootstrap prompt:**
```
Bootstrap chỉ extract những gì THỰC SỰ xuất hiện trong text.
Không predict, không assume.
Incomplete knowledge is acceptable at bootstrap stage.
```

**UI requirement:** Hiển thị rõ *"Initial analysis — knowledge will grow as you translate."* Không tạo impression rằng bootstrap = complete analysis.

---

## 2. Consistency Pass timing + failed chunks

**Kết luận: Consistency Pass chạy trên dirty chunks only — không phải toàn bộ project.**

Mỗi chunk có `status` field:

```
pending | translating | done | failed | dirty
```

`dirty` = chunk đã dịch xong nhưng sau đó có dictionary/wiki entry liên quan bị update.

**Logic đánh dirty:**
```
Khi Director Delta Update thêm/sửa entry X:
  → tìm tất cả chunks đã dịch có chứa term X trong source text
  → đánh flag status = "dirty"
  → Consistency Pass chỉ chạy trên dirty chunks
```

**Với failed chunks:** Consistency Pass bỏ qua hoàn toàn. Thứ tự xử lý đúng:
```
failed → re-translate → done → (nếu dirty) → consistency check
```

Toàn bộ dirty tracking làm bằng code, không cần AI.

---

## 3. Cache invalidation + race condition

### Invalidation strategy: Stale cache OK + version tagging

Strict invalidation trong môi trường concurrent gần như không thể làm đúng mà không phức tạp hóa codebase. Dùng **optimistic versioning** thay thế.

**Cache entry structure:**
```json
{
  "source_hash": "abc123",
  "dictionary_version": 7,
  "wiki_version": 3,
  "translation": "..."
}
```

**Lookup logic:**
```
current_dict_version = 9, cached = 7
→ cache STALE → re-translate → chunk tự động đánh dirty
```

### Race condition: Chunk-level lock

Rule: Delta Update không được write vào dictionary/wiki trong khi Translator đang process chunk đó. Lock ở chunk level, không phải project level.

```
chunk_lock = Set<chunk_id>

Translator bắt đầu chunk X  → chunk_lock.add(X)
Director muốn update        → check chunk_lock
                            → nếu X locked → queue update, không write ngay
Translator xong chunk X     → chunk_lock.delete(X) → flush queued updates
```

Không cần mutex phức tạp, không blocking toàn project.

---

## 4. Knowledge Compiler interface

**Typed input/output, hoàn toàn bằng code, không AI.**

```typescript
interface KnowledgeCompilerInput {
  chunk: string           // source text của chunk cần dịch
  chunkId: string
  projectId: string
}

interface KnowledgeCompilerOutput {
  relevantDictionary: DictionaryEntry[]   // chỉ terms xuất hiện trong chunk
  relevantWiki: WikiEntry[]               // chỉ entities xuất hiện trong chunk
  relevantSummary: string                 // summary gần nhất (chapter hoặc scene)
  styleGuide: string                      // style/voice của project
  kbSnippets: string[]                    // từ Translation KB built-in nếu relevant
}
```

**Compiler làm gì:** String matching + JSON lookup. Tìm terms trong `dictionary/` xuất hiện trong chunk text → inject. Tìm entity names trong `wiki/` → inject. Không inject những gì không liên quan.

**Hard cap output:** Tổng `relevantDictionary + relevantWiki` không vượt **1500 tokens**. Nếu vượt: ưu tiên theo frequency, cắt bớt phần còn lại.

---

## 5. Consistency Pass: code hay AI?

**Kết luận: Hai tầng.**

### Tầng 1 — Code (80% cases)
String matching thuần. Tìm source term X trong chunk source → tìm translation tương ứng trong chunk output → so sánh với `dictionary[X].target`. Nếu khác → flag. Làm được với string search, không tốn token.

### Tầng 2 — AI (20% cases)
Chỉ với pronoun consistency và relationship consistency — những thứ cần hiểu ngữ nghĩa. Ví dụ: nhân vật A xưng "ta" với B nhưng "tôi" với C — code không detect được. Dùng mini AI call chỉ cho dirty chunks có character interaction.

---

## 6. Humanizer Pass

**Kết luận: Cut khỏi v0.2 scope. Đưa vào v0.3.**

Humanizer là quality-of-life feature, không phải core value. Core value của NovelFlow là consistency và memory. Nếu Translation + Consistency Pipeline chưa stable, Humanizer chỉ thêm complexity và thêm điểm fail.

---

## 7. Chunk size — định nghĩa rõ

Theo thứ tự ưu tiên:

```
1. Scene boundary   →  dòng trống + ***, ---, ~~~      (chunk tự nhiên nhất)
2. Paragraph boundary gần nhất trước 800 tokens        (fallback)
3. Hard cut tại 800 tokens                             (last resort)
```

800 tokens là ngưỡng hợp lý: đủ để Translator giữ coherence, đủ nhỏ để Director delta update không quá nặng.

---

## Tóm tắt quyết định

| Vấn đề | Quyết định |
|---|---|
| Bootstrap thiếu context | Intentional — UI communicate rõ |
| Consistency Pass timing | Dirty chunks only |
| Cache invalidation | Stale OK + version tagging |
| Race condition | Chunk-level lock + update queue |
| Knowledge Compiler interface | Typed I/O, hard cap 1500 tokens, code only |
| Consistency Pass: code hay AI | Code cho term matching · AI chỉ cho pronoun/relationship |
| Humanizer | Cut — đưa vào v0.3 |
| Chunk size | Scene > paragraph > 800 token hard cut |

---

*NovelFlow v0.2 · Pipeline Issue Resolution*

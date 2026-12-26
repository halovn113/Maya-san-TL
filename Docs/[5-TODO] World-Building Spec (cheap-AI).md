# Implementation Spec — World-Building (nâng "Bộ nhớ" thành "Xây dựng TG") (cheap-AI)

> ⛔ **TRƯỚC KHI BÁO XONG — LUẬT TÍCH HỢP:** component UI phải được **import + MOUNT trong JSX + có nút/nav mở** và chạy **end-to-end** (KHÔNG chỉ tạo file). `useState`/store mới phải có chỗ **set**; props callback (`onX`) phải được **truyền ở chỗ mount**. Chi tiết: mục "LUẬT TÍCH HỢP" trong `[0-INDEX] Build Order.md`.

> Nhánh `feat/world-building` (từ `main`). Self-test, review, rồi merge. Không commit `*.pyc`/`data/*.db*`.
> Biến tab "Bộ nhớ" (KnowledgePanel) read-only, nhạt → **workspace world-bible** đầy đủ: 4 mục + card/table + filter + **CRUD**.
> Học từ MCAI "Xây dựng TG". **Tích hợp Voice Profile (D1)** ở mục Nhân vật.

## 0. Hiện trạng (đã verify)
- `frontend/src/components/KnowledgePanel.tsx` ('memory' view): tabs `general/dictionary/character/location/faction` + style. **READ-ONLY** (chỉ `getDictionary/getWiki/getStyle/getKnowledgeVersions`). Không Quan hệ, không Sổ thế giới, không card/table, **không sửa được**.
- Backend `api/knowledge.py`: chỉ `GET` (dictionary/wiki/style/versions). **Chưa có POST/PUT/DELETE cho wiki.**
- Data sẵn có: `memory/wiki.py` WikiManager (character/location/faction, có `relationships`, `add_relationship`, `add/update/delete_entry`); `memory/dictionary.py`; `memory/style.py` (lessons + style).

## 1. Backend — wiki CRUD endpoints (`api/knowledge.py`)
Thêm (gọi thẳng WikiManager đã có):
- `POST /projects/{id}/knowledge/wiki` {category, name, gender?, role?, description?, speech_pattern?, voice_profile?, self_term?, address_default?, name_variants?} → `wiki.add_entry(...)`.
- `PUT /projects/{id}/knowledge/wiki/{category}/{entity_id}` → `wiki.update_entry(...)`.
- `DELETE /projects/{id}/knowledge/wiki/{category}/{entity_id}` → `wiki.delete_entry`.
- `POST /projects/{id}/knowledge/wiki/{category}/{entity_id}/relationship` {with_entity, rel_type, note} → `wiki.add_relationship`.
- Dictionary CRUD: tái dùng Console actions / thêm `PUT/DELETE /knowledge/dictionary/{id}` nếu chưa có (cho phép sửa/xóa term từ UI).
- **Sổ thế giới (world notes):** lưu free-text notes vào `style` hoặc 1 file `knowledge/world_notes.md`; thêm `GET/PUT /projects/{id}/knowledge/world-notes`.
- (D1) Đảm bảo `voice_profile/self_term/address_default` lưu trên character (nếu chưa có từ spec D1 thì thêm — xem `[2-TODO] Voice Profiles`).

## 2. Frontend — `KnowledgePanel.tsx` nâng cấp (hoặc tách `WorldBuilding.tsx`)
- **4 mục (sub-tab):** **Nhân vật** (character) · **Thuật ngữ** (dictionary + location/faction) · **Quan hệ** (relationships graph/list) · **Sổ thế giới** (world notes free-text).
- **Card/Table toggle** + **filter** (Nhân vật: theo gender/role; Thuật ngữ: theo category) + **search**.
- **CRUD UI:** nút "+ Thêm", sửa inline/dialog, xóa. Gọi endpoints §1.
- **Nhân vật card** hiển thị: tên + vai trò + **voice_profile** (giọng) + self_term/address (xưng hô) + quan hệ. → đây là nơi user chỉnh giọng (D1) + xưng hô.
- **Quan hệ:** tối thiểu danh sách "A —(type)→ B"; (nâng cao: mini-graph — optional).
- **Sổ thế giới:** editor markdown đơn giản (free notes về thế giới/bối cảnh) → cũng inject được vào context dịch (optional).
- Token **Warm Literary**; card có ảnh/avatar placeholder (gradient theo tên) cho đỡ "nhạt".
- Empty state thân thiện ("Thêm nhân vật để quản lý xưng hô…").

## 3. (tùy chọn) Inject world-notes vào dịch
- `KnowledgeCompiler`: nếu có world_notes ngắn → thêm 1 mục vào context (cap token). Không bắt buộc bản đầu.

## 4. Self-test
- `import api.router` OK; wiki POST/PUT/DELETE + relationship hoạt động (tạo→sửa→xóa→list).
- `tsc --noEmit` = 0; panel render 4 mục, card/table toggle, filter, CRUD gọi đúng endpoint (mock).
- Voice_profile lưu/hiện trên character.

## 5. Acceptance
- [ ] 4 mục Nhân vật/Thuật ngữ/Quan hệ/Sổ thế giới; card/table + filter + search.
- [ ] CRUD nhân vật/term/quan hệ qua UI (endpoints mới).
- [ ] Voice profile + xưng hô hiển thị & sửa được trên nhân vật.
- [ ] Token Warm Literary; empty state; `tsc` sạch; không vỡ read cũ.

## 6. CẠM BẪY
- ⚠️ Wiki entry shape: giữ đúng field WikiManager (id/name/name_variants/gender/role/description/relationships/speech_pattern + voice). Đừng đổi schema cũ.
- ⚠️ `get_wiki` trả `list(entries.values())` — UI map theo đó.
- ⚠️ Đừng phá KnowledgeCompiler (nó đọc wiki để inject) — chỉ thêm field, giữ tương thích.
- ⚠️ CRUD phải bump version (VersionTracker) nếu cần để cache dịch nhận thay đổi (như dictionary).

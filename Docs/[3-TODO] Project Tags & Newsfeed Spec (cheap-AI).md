# Implementation Spec — Project Genre Tags + Newsfeed Dashboard (cheap-AI)

> ⛔ **TRƯỚC KHI BÁO XONG — LUẬT TÍCH HỢP:** component UI phải được **import + MOUNT trong JSX + có nút/nav mở** và chạy **end-to-end** (KHÔNG chỉ tạo file). `useState`/store mới phải có chỗ **set**; props callback (`onX`) phải được **truyền ở chỗ mount**. Chi tiết: mục "LUẬT TÍCH HỢP" trong `[0-INDEX] Build Order.md`.

> Nhánh `feat/project-tags-feed` (từ `main`). Self-test, rồi review. Bám tên file/field.
> Mục tiêu: (1) project có **thể loại/tags + mô tả + ảnh bìa** đàng hoàng; (2) tab Tổng Quan thành
> **newsfeed các project đã làm** (card có cover/genre/tiến độ), kiểu MCAI **nhưng LOCAL/riêng tư** (không public).

## 0. Hiện trạng (đã verify)
- `ProjectCreate` (api/models.py): chỉ `name, root_path, source_lang, target_lang, metadata`. **Không có genre/tags/cover/description.**
- `project_manager.create_project`: ghi config.json `{name, source_lang, target_lang, metadata, created_at}`; DB cột `metadata` (JSON).
- `ProjectDialog.tsx`: **không có** ô thể loại/mô tả/cover.
- `ProjectDashboard.tsx`: hiện là **overview 1 project** (cover gradient theo tên qua `getGradient`, files, sessions, stat badges). CHƯA phải gallery nhiều project.
- Có sẵn: `listProjects()`, per-project `listSourceFiles`, `getKnowledgeVersions`, dictionary/wiki counts.
- KB theo genre: `backend/knowledge/kb/*.json` có `genre_match` (chinese_palace/wuxia/...); `StyleManager` có `genre` field.

## PART 1 — Metadata: genre tags + mô tả + cover

### 1a. Taxonomy thể loại (dùng chung)
Tạo danh sách chuẩn (khớp gu Việt + MCAI). Backend: `backend/orchestration/genres.py`:
```python
GENRES = ["Tiên Hiệp","Võ Hiệp","Huyền Huyễn","Đô Thị","Lịch Sử","Xuyên Không",
          "Ngôn Tình","Đam Mỹ","Bách Hợp","Fantasy","LitRPG","Isekai","Viễn Tưởng",
          "Hệ Thống","Tận Thế","Kinh Dị","Hành Động","Hài Hước","Đời Thường","Harem",
          "Trinh Thám","18+","Khác"]
# Map nhãn VN -> kb genre key (để auto chọn KB). Nhãn không map được -> "" (bỏ qua).
GENRE_TO_KB = {"Lịch Sử":"chinese_palace","Tiên Hiệp":"xianxia","Huyền Huyễn":"xianxia",
               "Võ Hiệp":"wuxia","Isekai":"isekai","Fantasy":"western_fantasy",
               "Đô Thị":"modern","Đời Thường":"modern"}  # mở rộng dần
```
- Endpoint `GET /genres` trả `{genres: GENRES}` (cho UI). Frontend mirror danh sách (hoặc fetch).

### 1b. Lưu metadata project
- `ProjectCreate` + `ProjectUpdate` thêm: `genre: list[str] = []`, `description: str = ""`, `cover: str | None = None`.
- `project_manager.create_project` + `update_project`: ghi `genre/description/cover` vào **config.json** (top-level) và phản chiếu trong response. (Có thể nhét vào `metadata` để khỏi đổi schema DB; nhưng đọc/ghi nhất quán — chọn 1 nơi, gợi ý: config.json top-level + đồng bộ vào metadata.)
- `GET /projects` + `GET /projects/{id}`: trả kèm `genre/description/cover`.

### 1c. Cover
- Endpoint `POST /projects/{id}/cover` (multipart hoặc base64) → lưu `project/cover.<ext>`, set `config.json.cover` = đường dẫn tương đối. `GET` cover qua static/đọc file.
- **Fallback (quan trọng):** không có cover → UI tự sinh **gradient theo tên** (đã có `getGradient` trong ProjectDashboard) → project mới vẫn đẹp, không trống.

### 1d. ⭐ Tie-in thông minh: genre → tự chọn KB
- Khi tạo/sửa project có `genre`, map genre[0] (hoặc bất kỳ) qua `GENRE_TO_KB` → set `StyleManager.update_style({"genre": <kb_key>})`. → Bootstrap/Translate **tự inject đúng KB** (chinese_palace/wuxia…) thay vì đoán. **Genre tag không chỉ trang trí — nó cải thiện chất lượng dịch.**

## PART 2 — Newsfeed Dashboard (gallery các project)

### 2a. Stats nhẹ cho card
- Thêm `GET /projects/{id}/summary` (hoặc nhét vào listProjects): `{chapters_total, chapters_done, terms, characters, updated_at}`. Tính từ: files/chunks (total), translated json (done), DictionaryManager count, WikiManager character count. Giữ NHẸ (đừng load nặng).

### 2b. Component `ProjectFeed.tsx` (mới)
- Lưới card: mỗi card = **cover (hoặc gradient) + ruy-băng genre góc + tên (serif) + chips thể loại + thanh tiến độ (done/total) + lang pair + ngày cập nhật + stats (terms/chars)**.
- Click card → `setCurrentProject` + mở project (view translation/overview).
- **Search + filter theo genre** (chips lọc trên đầu).
- Dùng **token Warm Literary** (`bg-surface/text-ink/border-line/accent`, `font-display` cho tên) — KHÔNG bê tông tím MCAI. Cover-art forward giống Theme Phase 2/4.
- Empty state thân thiện (mascot/placeholder) khi chưa có project.

### 2c. Gắn vào điều hướng
- Tab "Tổng Quan" (hoặc thêm "Trang chủ/Bảng tin") render `ProjectFeed` khi muốn xem tất cả; vẫn giữ overview-1-project khi đã mở 1 project (hoặc gộp: feed ở trên cùng). Đề xuất: **"Trang chủ" = ProjectFeed; "Tổng Quan" giữ chi tiết project đang mở.**
- ProjectDialog: thêm **chips chọn genre (multi)** + ô **mô tả** + nút **tải cover**.

## ĐỀ XUẤT THÊM (mời cân nhắc)
- ✅ **Genre → KB (1d)** — đáng làm nhất, biến tag thành chất lượng.
- ✅ **Auto-gradient cover** — đỡ trống, rẻ.
- ✅ **Filter/search feed** theo genre + tên.
- ✅ Badge **Novel/Subtitle** tự suy từ `content_type` (đã có) — phân biệt 2 loại project.
- ⛔ **KHÔNG nên** thêm workspace "Viết truyện / Manga OCR" như MCAI lúc này — **scope creep**, lệch lane (Maya-chan = dịch + local-first). Ghi nhận làm sau nếu muốn.
- ⛔ **Giữ LOCAL/riêng tư** — đừng làm public community feed (cần server/user-base; không phải lane của bạn). "Newsfeed" ở đây = bộ sưu tập project CỦA BẠN.

## Tự kiểm tra
- `import api.router` OK; `GET /genres` trả danh sách; tạo project với genre/description → đọc lại thấy; genre map → style.genre đổi.
- `GET /projects/{id}/summary` trả số đúng.
- `tsc --noEmit` sạch; ProjectFeed render card từ listProjects; filter genre hoạt động; fallback gradient khi thiếu cover.

## Acceptance
- [ ] Project tạo/sửa được với genre[]/description/cover; trả trong API.
- [ ] genre → tự set style.genre (auto KB).
- [ ] ProjectFeed: gallery card (cover/gradient + genre + tiến độ + stats), click mở project, filter/search.
- [ ] Dùng token Warm Literary; có empty state.
- [ ] Không vỡ luồng cũ.

## CẠM BẪY
- ⚠️ Lưu genre/description/cover **nhất quán 1 nơi** (config.json) + đồng bộ DB metadata; đọc/ghi cùng chỗ kẻo mất khi reload.
- ⚠️ `summary` phải nhẹ (đừng đọc toàn bộ chunk/translated mỗi card → chậm). Cache hoặc đọc field tóm tắt.
- ⚠️ Cover upload: giới hạn kích thước, đặt trong thư mục project (đừng commit vào git — đã gitignore data; cover nằm trong project root của người dùng nên OK).
- ⚠️ Genre map thiếu nhãn → bỏ qua (đừng set style.genre rỗng làm mất KB đang đúng).
- ⚠️ Không commit `*.pyc`/`data/*.db*`.

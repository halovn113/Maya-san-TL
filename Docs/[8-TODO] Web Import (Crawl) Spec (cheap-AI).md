# Implementation Spec — Web Import / Crawl (cheap-AI)

> Nhánh `feat/web-import` (từ `main`). Self-test, rồi người review. Bám tên file/field. Không commit `*.pyc`/`data/*.db*`.
> Cho user **nhập chương từ URL web tiểu thuyết** → fetch → trích nội dung bằng CSS selector → loop N chương → import vào pipeline source có sẵn.

## 0. Nguyên tắc (BẮT BUỘC)
- **Crawl chạy phía BACKEND (httpx), trên máy user** — đây là **download cá nhân** (giống wget/đọc offline), KHÔNG phải web app host/redistribute. App **không kèm danh sách site lậu**, không né-bot.
- **Tái dùng tối đa** pipeline import có sẵn: kết quả crawl = text → đi qua **đúng luồng `/paste`** (write source → `TxtParser` → `ChunkBuilder` → chunks JSON). KHÔNG tự viết parser/chunk mới.
- **Code thuần, KHÔNG AI** trong toàn bộ luồng crawl (fetch + selector + ghép chương = deterministic). AI chỉ vào sau, lúc dịch như cũ.
- **Runtime-agnostic**: MVP fetch ngầm = backend httpx (chạy cả Electron lẫn web-dev, không CORS). Mode "Mở Tab" (webview né Cloudflare) = **phase sau**, và khi làm **PHẢI** qua `adapters/desktop.ts` — React không gọi thẳng Electron.
- **Tôn trọng site**: rate-limit mặc định (nghỉ ≥1.5s/chương), User-Agent rõ ràng, dừng ngay khi gặp challenge/403 (báo lỗi gợi ý "Mở Tab" — KHÔNG cố bypass). Hiển thị disclaimer "chỉ dùng cho nội dung bạn có quyền đọc/dịch cá nhân".

## 1. Hiện trạng (đã verify)
- Deps có sẵn: `httpx==0.28.1`, `beautifulsoup4==4.12.3` (bs4 dùng `html.parser`, **không cần lxml**). **Không thêm dependency mới.**
- `api/router.py` `paste_text` (POST `/projects/{id}/paste`): write `source/{file_id}_{title}.txt` → `TxtParser().parse()` → `ChunkBuilder(max_items=20).from_txt()` → save `{file_id}_chunks.json` → trả về. `file_id = "p"+uuid6`.
- `parser/epub_parser.py` đã dùng `BeautifulSoup(content, "html.parser")` + `_find_title` (h1..h3) — **tái dùng pattern selector/title** này.
- Task chạy nền: `_create_task_id()` + `_task_status[task_id] = {status, progress, total, phase, step, ...}`; frontend **poll** task status (giống translate). Crawl dùng **đúng cơ chế này**.
- Frontend import/paste UI có sẵn trong TranslationView (nút Import + dialog Paste) → thêm nút "Nhập từ Web" cạnh đó.

## 2. Backend

### 2A. `backend/crawl/web_crawler.py` (mới) — `WebCrawler`
- `__init__(self, user_agent: str = "Mozilla/5.0 (NovelFlow personal reader)", timeout: float = 20.0)`.
- `async fetch(self, url: str) -> str` — httpx GET (follow_redirects=True). Nếu status 403 / body có dấu hiệu Cloudflare (`"cf-browser-verification"`, `"Just a moment"`, `"Attention Required"`) → raise `CrawlBlocked(url)` (class riêng) với message gợi ý dùng "Mở Tab" (phase sau).
- `extract(self, html: str, content_selector: str = "", title_selector: str = "") -> {title, text, next_url}`:
  - `soup = BeautifulSoup(html, "html.parser")`.
  - **content**: nếu `content_selector` có → `soup.select_one(content_selector)`; nếu rỗng → **auto-guess** = phần tử có tổng độ dài text trong các `<p>` lớn nhất (duyệt `div/article/section`, ưu tiên id/class chứa `content|chapter|article|entry|read`). Lấy `get_text("\n", strip=True)`, gom các `<p>` thành dòng.
  - **title**: `title_selector` → đó; rỗng → `h1`/`h2`/`<title>` (giống `epub_parser._find_title`).
  - **next_url**: tìm `<a>` có text/aria chứa `next|tiếp|next chapter|chương sau|>>|›` hoặc `rel="next"` → `urljoin(base, href)`. Không thấy → `None`.
- `guess_selectors(self, html: str) -> {content_selector, title_selector, next_selector}` — trả selector đoán được (cho preview UI gợi ý, user sửa được). Đoán bằng heuristic trên, build selector dạng `tag#id` / `tag.class` của phần tử trúng.
- `async crawl_sequential(self, start_url, content_selector, next_selector, count, delay, on_progress) -> list[{index, title, text, url}]`:
  - Loop tối đa `count` chương: `fetch` → `extract` → append → `on_progress(i, count, title)` → nếu có `next_selector` dùng nó (`select_one(next_selector)["href"]`) còn không dùng `next_url` auto → `urljoin` → `await asyncio.sleep(delay)`. Dừng khi hết next / trùng URL đã thăm (chống vòng lặp) / đủ count / `CrawlBlocked`.
  - **Giới hạn cứng**: `count` clamp `1..200`; `delay` clamp `0.5..30`; visited-set chống loop; tổng text clamp (vd 5MB) để khỏi nổ bộ nhớ.

### 2B. `backend/api/crawl.py` (router mới, mount trong `router.py`)
- `POST /projects/{id}/crawl/preview` body `{url, content_selector?, title_selector?, next_selector?}` → `fetch` 1 trang → `extract` + `guess_selectors`. Trả `{title, text_preview (≤2000 ký tự), char_count, next_url, guessed: {...}}`. Lỗi `CrawlBlocked` → 422 message rõ. (User dùng để **kiểm tra selector trước khi crawl loạt**.)
- `POST /projects/{id}/crawl/run` body `{url, content_selector?, next_selector?, start?: int=1, count: int, delay: float=1.5, mode?: "sequential", import_as?: "source"}` → tạo `task_id`, chạy **nền** (`asyncio.create_task`), cập nhật `_task_status[task_id]` (reuse cơ chế hiện có: `{status, progress, total, phase:"crawling", step:"Chương k/N: <title>"}`). Khi xong: **ghép** chương thành 1 text (mỗi chương mở đầu bằng dòng tiêu đề, vd `\n\n# {title}\n\n`, để `ChunkBuilder`/chapter-detect nhận ranh giới) → gọi **đúng helper của `paste_text`** (tách helper dùng chung `_save_paste(project, text, title)` nếu cần) → set `_task_status[...]["file_id"]`. Trả `{task_id}`.
- `GET /projects/{id}/crawl/status/{task_id}` → trả `_task_status[task_id]` (hoặc dùng endpoint task-status chung nếu đã có). Frontend poll cái này.
- (Phase sau, ghi nhận — KHÔNG làm) `mode: "toc"` (Quét mục lục: fetch trang mục lục → `select` list link chương → cho chọn), `import_as: "translated"` (đổ vào cột dịch sẵn), `via: "webview"` (Mở Tab né Cloudflare).

### 2C. `router.py`
- `from api.crawl import router as crawl_router` → `app.include_router(crawl_router)` (cùng chỗ mount các router khác). Tách `_save_paste` helper từ `paste_text` nếu `crawl/run` cần tái dùng (giữ `paste_text` gọi helper — không đổi hành vi cũ).

## 3. Frontend — `WebImportDialog.tsx` (mới) + nút mở
- **Wizard 4 bước** (như app đối thủ, gọn): **1 URL → 2 Selector → 3 Cấu hình → 4 Nhập**.
  - **B1 URL**: ô URL + mode dropdown (`Tải Ngầm (Nhanh)` = MVP; `Mở Tab (Mạnh)` = **disabled + badge "sắp có"**). Toggle `Crawl Liên Tiếp` (MVP) / `Quét Mục Lục` (disabled). Disclaimer 1 dòng.
  - **B2 Selector**: nút "Dò thử" → gọi `/crawl/preview` → hiện title + preview text + selector **đoán được** (ô sửa được: content / next). User chỉnh tới khi preview đúng.
  - **B3 Cấu hình**: Chương bắt đầu (hiện chỉ ghi nhận, MVP crawl từ URL đã nhập), **Số lượng** (count), **Nghỉ giữa chương (giây)** (delay, mặc định 1.5), Nhập vào: `Nội Dung Gốc` (source, mặc định) / `Nội Dung Dịch` (**disabled**, phase sau).
  - **B4 Nhập**: nút "Tải" → `/crawl/run` → poll status → progress bar `Chương k/N: <title>` → xong → đóng dialog + chọn `file_id` mới (refresh source files, set `activeFileId`).
- `services/api.ts`: thêm `crawlPreview(projectId, body)`, `startCrawl(projectId, body) -> {task_id}`, `getCrawlStatus(projectId, taskId)`.
- Mở dialog: nút **"Nhập từ Web"** (icon `Icons.Globe`) cạnh nút Import/Paste trong TranslationView. State `show` local (giống Paste dialog hiện có).
- Token **Warm Literary** (dùng class màu hiện có: `bg-surface-alt`, `border-line`, `text-accent`…). KHÔNG hardcode màu tím như screenshot.

## 4. Self-test
- `import api.router` OK (crawl_router mount).
- `WebCrawler.extract(html_mẫu)` với HTML có `<div class="chapter-content"><p>…</p></div>` + link "Chương sau" → trả `text` đúng, `next_url` đúng (urljoin). HTML không có content → auto-guess không crash (trả text rỗng/None an toàn).
- `guess_selectors` trên HTML mẫu → trả selector trỏ đúng khối nội dung.
- `crawl_sequential` mock `fetch` (monkeypatch trả 3 trang nối next) → trả 3 chương, dừng đúng khi hết next; clamp count/delay; visited-set chặn loop (2 trang trỏ vòng nhau → dừng, không treo).
- `CrawlBlocked`: fetch trả body "Just a moment" → raise → `/crawl/preview` trả 422 message rõ (không 500).
- `paste`/`_save_paste` vẫn tạo `source/*.txt` + `*_chunks.json` đúng shape (không vỡ luồng paste cũ).
- `tsc --noEmit` = 0; wizard render 4 bước; preview hiện text; run → progress poll → file_id xuất hiện trong source list.

## 5. Acceptance
- [ ] Crawl 1 URL chương → loop N chương theo nút "next" → import thành 1 source file qua **đúng pipeline paste** (chunks JSON hợp lệ).
- [ ] Preview selector trước khi crawl loạt; selector content/next **sửa được** + auto-guess gợi ý.
- [ ] Rate-limit (delay), clamp count/delay, visited-set chống loop; `CrawlBlocked` → lỗi rõ (không cố bypass).
- [ ] Code thuần, **không AI** trong crawl; **không thêm dependency**; không kèm site preset lậu; có disclaimer.
- [ ] Mode "Mở Tab"/"Quét Mục Lục"/"Nội Dung Dịch" = disabled + badge "sắp có" (phase sau).
- [ ] `import api.router` OK; `tsc` sạch; không vỡ luồng import/paste/dịch.

## 6. CẠM BẪY
- ⚠️ **Tái dùng `paste` pipeline** — đừng viết parser/chunk riêng. Ghép chương kèm dòng tiêu đề để chapter-detect (`[6]`) nhận ranh giới; giữ `ensure_ascii=False`.
- ⚠️ **Background task**: dùng đúng `_task_status`/`_create_task_id` đang có; đừng block request HTTP suốt thời gian crawl (N chương × delay = lâu). Frontend **poll** status.
- ⚠️ **Vòng lặp vô hạn**: visited-set theo URL chuẩn hóa + clamp count cứng. 2 trang "next" trỏ qua lại nhau là rất phổ biến.
- ⚠️ **Cloudflare/anti-bot**: KHÔNG cố vượt ở MVP. Phát hiện challenge → `CrawlBlocked` + gợi ý "Mở Tab" (phase sau, qua desktop adapter). Tuyệt đối **không** giả mạo header tinh vi / chạy headless-bypass.
- ⚠️ **Pháp lý/ToS**: không bundle danh sách site, không quảng bá site lậu; disclaimer "nội dung bạn có quyền dịch cá nhân"; rate-limit lịch sự.
- ⚠️ **Runtime-agnostic**: phần "Mở Tab" (webview) khi làm phải thêm vào `adapters/desktop.ts` (`fetchViaWebview(url)`); React **không** import `ipcRenderer`/Electron trực tiếp.
- ⚠️ Selector auto-guess chỉ là **gợi ý** — luôn cho user sửa + preview lại; đừng giả định site nào cũng dò trúng.
- ⚠️ Encoding: nhiều site CJK không UTF-8 chuẩn → httpx tự đoán; nếu lỗi dấu, ép `resp.encoding` theo `<meta charset>` trước khi `.text`.

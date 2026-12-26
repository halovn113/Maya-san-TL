# Theme Update — Plan

> Kế hoạch làm lại UI/theme cho Maya-chan / NovelFlow AI. Viết để bất kỳ session nào
> (kể cả khi agent hiện tại hết usage) cũng tiếp tục được. **Chưa code gì — đây là plan.**

## 1. Vấn đề & mục tiêu

Hiện tại UI mang "vibe-code generated look". Dấu hiệu:
- Bảng màu **mặc định Tailwind `zinc` + `purple`** (không có bản sắc).
- **Emoji làm icon** trong sidebar (🏠 🔄 🧠 💬) — tell-tale của app generate.
- **Không có cá tính typography** (chỉ font hệ thống).
- **Không có ảnh bìa / cover** → nhìn như dashboard dev, không như app đọc truyện.

Mục tiêu: **sạch, gần gũi, chuyên nghiệp** — dân phổ thông nhìn là thích; đồng thời ra "chất sách" (app dịch tiểu thuyết).

App có **2 chế độ** cần phối hợp (đừng trộn loạn 4 phong cách tham khảo):
- **Workspace** (quản lý dịch / knowledge / Console): sạch, bình tĩnh, dễ — tinh thần Notion/Obsidian + portal thân thiện.
- **Reader** (đọc bản dịch như sách — tính năng tương lai): đắm chìm, văn chương.

## 2. Quyết định

- **Option A — Warm Literary = PRIMARY** (đã chọn).
- **Option B — Reading Platform (Alandal-style) = FALLBACK** — nếu thấy A "không hợp ý" thì đổi sang B. Hệ thống token được dựng qua **CSS variables**, nên đổi A↔B chủ yếu là đổi giá trị biến + 1-2 font, **không phải viết lại component**.

## 3. Nguyên tắc chung (áp dụng bất kể A hay B)

1. Bỏ palette `zinc`+`purple` → 1 bảng màu thật + **đúng 1 màu nhấn**, dùng nhất quán.
2. **Typography có hồn** (đòn bẩy #1): 1 serif display cho tiêu đề + 1 sans sạch cho UI; văn dịch để đọc dùng serif, dòng rộng.
3. **Cover-art forward**: project hiển thị dạng thẻ có ảnh bìa.
4. **Bộ icon nhất quán** (Lucide/Phosphor, hoặc mở rộng `frontend/src/components/Icons`) thay emoji.
5. **Dashboard thân thiện**: vài tile lớn (Nhập / Dịch / Đọc) + minh hoạ nhẹ + empty-state có copy thân thiện.
6. Bo góc mềm (rounded-xl), viền/bóng nhẹ (không gắt), hover dịu.

## 4. Option A — Warm Literary (PRIMARY)

Ấm, bookish, gần gũi mà pro — "Notion gặp tiểu thuyết". Mặc định nền giấy sáng; có dark "đọc đêm" ấm.

```
LIGHT "paper" (mặc định workspace)     DARK "ink" (đọc đêm)
bg      #FAF8F4  giấy ngà               #1A1714  charcoal ấm
surface #FFFFFF / #F3EFE8               #231F1B
ink     #211D1A  chữ chính              #ECE5DA
muted   #6B6359  chữ phụ                #9C9388
line    #E5DED2  viền                   #332E28
accent  #C2683D  terracotta/amber       #C2683D (giữ nguyên)
accent-hover #A85531                    #D17A4E
```
Fonts:
- Display/tiêu đề/logo/tên truyện: **Fraunces** (serif có hồn). Thay thế ổn: Newsreader, Lora.
- UI/body: **Plus Jakarta Sans** (hoặc Inter).
- Văn bản dịch (Reader): **Newsreader** serif, line-height rộng, khổ ~65ch.

Vibe: ấm, tĩnh, sang, dễ gần.

## 5. Option B — Reading Platform / Alandal (FALLBACK)

Tối ấm, sang, sleek — như nền tảng đọc truyện hiện đại; bìa nổi bật; năng lượng "premium/giải trí".

```
DARK (mặc định)
bg      #161311  charcoal ấm
surface #1F1B18 / #262019
text    #ECE7E1
muted   #9A938B
line    #2C2620
accent  #E23E57  crimson
accent-hover #C8324A
```
Fonts:
- Display/tiêu đề: **Plus Jakarta Sans** (bold) — hoặc giữ Fraunces nếu vẫn muốn chút serif.
- UI/body: **Inter**.
- Văn bản dịch (Reader): serif (Newsreader) hoặc sans tùy ý.

Vibe: sleek, premium, cuốn. **KHÔNG dùng xanh-zinc lạnh.** Nhấn mạnh **cover-art lớn, lưới thẻ**.

## 6. Phase triển khai

**Phase 1 — Nền + Khung (làm trước, thấy liền, phạm vi gọn):**
- Nạp font (xem §7).
- Thêm **CSS variables** (light/dark) + **token Tailwind ngữ nghĩa**: `bg-paper`, `bg-surface`, `text-ink`, `text-muted`, `bg-accent`, `text-accent`, `border-line`, `font-display`.
- Restyle **App shell** trong `frontend/src/App.tsx`: header (logo serif), sidebar nav, welcome screen — bỏ `zinc`/`purple`.
- Thay **emoji nav → icon set**. Nav items hiện ở `App.tsx` (`navItems`, mỗi item `{id, icon, label}`); `icon` đang là emoji string → đổi sang component icon.
→ Ấn tượng đầu đổi hẳn.

**Phase 2 — Các view nội dung (tăng dần):**
- Dashboard: tile lớn thân thiện (Nhập / Dịch / Đọc) + minh hoạ.
- Project dạng **thẻ có ảnh bìa** (cần thêm field cover cho project + nơi upload/sinh cover).
- Migrate các view/panel sang token mới: `TranslationView`, `KnowledgePanel`, `ConsolePanel`, `LearnPanel`, `ProjectDashboard`, `ProjectDialog`, `AiSettingsDialog`, dialogs, `ActivityFeed`, `Toast`, `Icons`.

**Phase 3 — Reader view (mới, sau):** đắm chìm, serif, khổ ~65ch, nền giấy/sepia/đêm; chia chương/tập (hoặc tập cho phụ đề); typography như sách thật.

## 7. Ghi chú kỹ thuật (cho người triển khai)

- **Stack:** React + TypeScript + Vite + Tailwind. Style hiện hardcode class Tailwind (`bg-zinc-900`, `text-zinc-200`, `bg-purple-600`…) rải khắp components.
- **Chiến lược màu:** định nghĩa CSS variables trong `frontend/src/index.css` (`:root` cho light, `.dark` hoặc `[data-theme="dark"]` cho dark), rồi map vào Tailwind theme (extend `colors`) qua `rgb(var(--...))` hoặc giá trị trực tiếp. Mục tiêu: component dùng **class ngữ nghĩa** (`bg-paper`, `text-ink`) thay vì `zinc`. Đổi A↔B = đổi giá trị biến.
- **Tailwind config:** kiểm tra có `tailwind.config.{js,ts,cjs}` trong `frontend/`. Thêm `theme.extend.colors` (paper/surface/ink/muted/line/accent) + `fontFamily` (`display`, `sans`, `serif`). Nếu Tailwind v4 (config trong CSS) thì khai báo trong `index.css` bằng `@theme`.
- **Fonts:** ưu tiên **@fontsource** (offline-friendly, hợp app desktop) thay vì Google Fonts CDN (app sẽ đóng gói desktop, không nên phụ thuộc mạng). Cài: `npm i @fontsource-variable/fraunces @fontsource-variable/plus-jakarta-sans @fontsource/newsreader`, import trong `main.tsx`/`index.css`.
- **Dark mode:** Tailwind `darkMode: 'class'`; toggle bằng class trên `<html>`. Workspace mặc định **light (paper)** với Option A; Option B mặc định **dark**.
- **Migrate dần:** Phase 1 chỉ chuyển shell; các view sâu sẽ còn tông cũ tới Phase 2 — trạng thái trung gian bình thường. Có thể tạm map `zinc` cũ về gần tông mới để đỡ chỏi trong lúc chưa migrate hết (tùy chọn).
- **Icon:** `frontend/src/components/Icons.tsx` đã export `Icons, Badge, StatusDot, ProgressBar`. Kiểm tra có đủ icon cho nav không; nếu thiếu, thêm `lucide-react` (`npm i lucide-react`).
- **Không đụng logic** — chỉ style/font/markup khung.

## 8. Trạng thái & việc tiếp theo

- [x] **Phase 1** — completed (2026-06-04). See notes below.
- [x] Phase 2 — completed (2026-06-04). All views migrated to semantic tokens.
- [x] Phase 3 (Reader) — completed (2026-06-04). ReaderView with 3 themes (light/sepia/dark).
- [ ] **Phase 4 — Identity & Delight** — chưa bắt đầu. Xem §10. ← *việc tiếp theo cho UI*

Khi tiếp tục: bắt đầu Phase 1 với Option A (Warm Literary). Nếu chủ dự án thấy không hợp, đổi giá trị CSS variables sang Option B (§5) — không cần sửa component.

## 9. Liên quan / nền cần biết

- App đang ở Stage 1 (Electron prototype) → Stage 2 (Tauri). Đóng gói desktop chưa dựng (xem chú thích trong CLAUDE.md về runtime-agnostic + adapter).
- Reader view (Phase 3) khớp với mong muốn đã nêu: "đọc lại bản dịch như sách, chia chap/vol (hoặc tập cho phụ đề)".
- Frontend phải giữ runtime-agnostic: UI → service layer → desktop adapter. Không gọi Electron API trực tiếp trong component.

---

## 10. Phase 4 — Identity & Delight (ý tưởng)

Sau Phase 1–3, UI đã **sạch nhưng còn "generic" (giống Claude chat)**. Phase 4 = thêm **bản sắc**
+ **ẩn dụ đúng chất truyện**. (Lưu ý: *thêm thẻ* sẽ không tạo độc đáo — bản sắc + nhân vật mới tạo.)

### Tier 1 — Tạo "linh hồn" (đòn bẩy lớn nhất)
1. **Mascot "Maya-chan" + nhân cách hoá 2 AI.** App tên là một nhân vật mà chưa có nhân vật.
   - Mascot nhỏ (cô dịch giả / linh hồn sách / mèo thủ thư) ở empty-state, lúc dịch ("Maya đang dịch chương 3…"), và chào trong Trợ lý.
   - Khu **AI Workers** (Director/Translator) → 2 nhân vật nhỏ có **trạng thái/biểu cảm**: rảnh / đang đọc 📖 / đang dịch ✍️ / đang nghĩ 💭.
2. **Trang chủ = "kệ sách".** Project dạng **gáy/bìa sách**; tiến độ dịch = dải bookmark dọc gáy. (Khớp cover-art-forward ở §3.)
3. **"Rạp dịch" trực tiếp (live translation theater).** Lúc chạy dịch: nguồn ↔ bản dịch cuộn song song +
   popup tri thức vừa học ("📌 公公 → công công") + 2 avatar AI hoạt động. Nâng cấp từ Activity Log.
4. **"Codex" nhân vật** thay bảng: thư viện thẻ nhân vật có avatar + mini-graph quan hệ (kiểu bestiary game). Cho mục **Bộ nhớ**.

### Tier 2 — Polish (rẻ, cơ học)
- **3 tile → "3 bước có số"** (① Nhập → ② Phân tích → ③ Dịch) nối bằng đường mảnh; tile sáng/mờ theo trạng thái (Dịch sáng sau khi có file).
- **Empty-state có mascot + copy thân thiện** (thay "No activity yet").
- **Micro-animation:** tile hover nhấc nhẹ; chuyển view kiểu **lật trang**; progress easing.
- 🐛 **Fix:** header đang hiện **"NovelFlow AI AI"** (lặp "AI").

### Reader (Phase 3 đã có) — đẩy "chất sách" tới cùng
- Drop-cap đầu chương, lề rộng, **vân giấy nhẹ**, ruy-băng đánh dấu trang, TOC chương/tập.

### Phân vai khi triển khai
- **Cheap AI / tay chân:** toàn bộ **Tier 2** + Reader delight (đều là style/markup/animation thuần, reuse token có sẵn). Spec rõ file + token để khỏi lạc.
- **Cần ART (đầu tư bản sắc):** mascot Maya-chan + avatar Director/Translator (vẽ tay / đặt artist / SVG nhân vật đơn giản). Đây là khoản đáng giá nhất cho "độc đáo".
- **Cần model mạnh thiết kế:** "rạp dịch" (#3) và "codex graph" (#4) — có logic dữ liệu/realtime, nên để model mạnh dựng khung rồi cheap AI hoàn thiện style.

### Ưu tiên đề xuất
**#1 (mascot + AI có hồn)** và **#2 (kệ sách)** trước → biến app từ "clean generic" thành "có cá tính, nhớ được". **#3 (rạp dịch)** là điểm nhấn "wow". Tier 2 làm song song bất cứ lúc nào.

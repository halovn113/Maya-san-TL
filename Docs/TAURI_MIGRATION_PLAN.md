# Kế hoạch chuyển vỏ Desktop: Electron → Tauri v2 (Giữ nguyên Backend Python)

> **Chiến lược nhánh / repo:** Giữ nhánh/repo hiện tại làm bản test Electron; khi sẵn sàng ("đến lúc rồi"), tạo repo/branch riêng cho bản chính thức **Tauri v2** (WebView2, ~40–70 MB RAM, vỏ ~5–10 MB).

---

## Kiến trúc mục tiêu

```
React 18 + Vite 6 (giữ nguyên 100% UI)
        │
        ▼
frontend/src/adapters/desktop.ts
  ├── ElectronAdapter   (nhánh test cũ)
  ├── TauriAdapter      (nhánh chính thức — 9 hàm IPC)
  └── WebAdapter        (fallback trình duyệt)
        │
        ▼
Tauri v2 (Rust shell + WebView2)
  └── Quản lý lifecycle Python FastAPI backend (port 8000)
        ├── Dev: spawn `python backend/main.py`
        └── Release: sidecar PyInstaller / embedded Python
```

---

## Lộ trình thực hiện (5 bước — ước tính 1–2 giờ, rủi ro thấp)

### Bước 1 — Chuẩn bị môi trường & khởi tạo `frontend/src-tauri/`
- Kiểm tra công cụ: `rustc`, `cargo` (đã có sẵn), WebView2 Runtime (có sẵn trên Windows 10/11).
- Cài `@tauri-apps/cli` + plugin cần thiết:
  - `@tauri-apps/plugin-dialog` (chọn file/folder, hộp thoại lưu file)
  - `@tauri-apps/plugin-fs` (đọc/ghi/copy file)
  - `@tauri-apps/plugin-opener` (mở folder/URL bằng app mặc định OS)
  - Rust crate `trash` (1 command Rust `trash_project_folder` thay `shell.trashItem` của Electron)

### Bước 2 — Nối 9 hàm IPC vào `TauriAdapter` (`frontend/src/adapters/desktop.ts`)
Ánh xạ 1:1 từ `preload.cjs` (không phải sửa bất kỳ component React nào):
1. `selectFolder` → `dialog.open({ directory: true })`
2. `selectFile` → `dialog.open({ filters })`
3. `saveFile` → `dialog.save({ defaultPath })`
4. `readFile` → `fs.readFile` / `fs.readTextFile`
5. `writeFile` → `fs.writeTextFile`
6. `copyFile` → `fs.copyFile`
7. `trashProjectFolder` → `invoke('trash_project_folder', { path })`
8. `openPath` → `opener.openPath(path)`
9. `openExternal` → `opener.openUrl(url)`
10. `openLiveOverlay` → `invoke('open_live_overlay')` (tạo secondary `WebviewWindow` tải `overlay.html`, always-on-top, frameless, transparent)

Tự động phát hiện runtime trong `getDesktopAdapter()`:
`if ('__TAURI_INTERNALS__' in window) return new TauriAdapter()`

### Bước 3 — Sidecar Python Backend
- Trong `src-tauri/src/lib.rs`:
  - Khởi động backend FastAPI khi mở app (`python main.py` ở dev, hoặc binary đóng gói ở release).
  - Chờ `/api/health` trả `200 OK` rồi hiển thị cửa sổ chính (hoặc giữ màn hình splash nhẹ).
  - Tự động tắt tiến trình backend sạch sẽ khi đóng cửa sổ (`RunEvent::Exit`).

### Bước 4 — Quyền & Bảo mật (Capabilities)
- Cấu hình `src-tauri/capabilities/default.json` giới hạn quyền dialog/fs/opener đúng phạm vi cần thiết.
- Cập nhật CORS trong `backend/main.py` cho phép `http://tauri.localhost` và `tauri://localhost`.

### Bước 5 — Kiểm chứng & Đóng gói
- Chạy `npm run tauri dev` → test toàn bộ 9 thao tác desktop (chọn folder project, import file, kéo-thả, xuất file, mở thư mục, xóa vào Thùng rác).
- Chạy `npm run test:e2e` và đo RAM thực tế so với Electron.
- Đóng gói installer Windows (`.msi` / `.exe` NSIS) bằng `npm run tauri build`.

---

## Checklist sẵn sàng trước khi tách sang repo Tauri
- [x] Lớp `DesktopAdapter` tách sạch khỏi React components (0 import Electron trực tiếp)
- [x] Bộ định dạng Import/Export đa năng (20+ định dạng + OCR ảnh/PDF scan)
- [x] Pipeline dịch thuật V5 tối ưu (PyMuPDF, Unified Bootstrap, compact `[i]`, Pronoun Matrix, Scene State Card)
- [x] Bộ E2E smoke test (`npm run test:e2e`) & 480+ unit tests
- [ ] Người dùng chốt thời điểm *"đến lúc rồi"* để tách sang repo/nhánh Tauri v2

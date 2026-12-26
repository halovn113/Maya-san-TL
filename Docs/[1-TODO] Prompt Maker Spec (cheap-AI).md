# Implementation Spec — Prompt Maker / Custom Rules (cheap-AI)

> Nhánh `feat/prompt-maker` (từ `main`). Self-test, rồi người review. Bám tên file/field. Không commit `*.pyc`/`data/*.db*`.
> Cho user thêm **"Rule" (luật dịch riêng)** dạng **addon** chèn vào 1 slot AN TOÀN — **KHÔNG đụng prompt cốt lõi**.

## 0. Nguyên tắc (BẮT BUỘC)
- **Prompt cuối = CODE lắp** (template + slot), deterministic. **KHÔNG để AI gen prompt lúc dịch.**
- AI chỉ **tùy chọn** giúp **soạn rule từ ngôn ngữ tự nhiên**; output là 1 Rule **xem/sửa/preview được** rồi mới lưu.
- Rule = **dữ liệu lưu lại**, user **chọn khi dịch**. Mặc định không rule = hành vi cũ y nguyên.
- Rule chỉ chèn vào **slot riêng**; **cốt lõi (định dạng output, ưu tiên glossary/locked, chống-passthrough) code giữ, user không sửa được**. Rule là *sở thích*, **nhường** glossary/locked.

## 1. Hiện trạng (đã verify)
- `backend/translator/translator_ai.py`: `TRANSLATOR_SYSTEM_PROMPT` build bằng `.format(target_lang, context, glossary, characters, honorific_rule, name_rule)`. `TranslatorAI.translate(...)` và `translate_batch(...)` nhận các tham số đó. `BATCH_TRANSLATOR_SYSTEM_PROMPT = TRANSLATOR_SYSTEM_PROMPT + "..."`.
- `backend/humanizer/humanizer.py`: tự build system prompt riêng cho pass humanize.
- `backend/translation/translation_loop.py`: gọi `translator.translate_batch(... glossary=, characters=, honorific_rule=, name_rule=)`.
- `backend/api/translation.py`: `TranslationStartRequest` (project_id, file_id, target_lang, enable_delta, enable_humanize). `_load_ai_config`.
- Console pattern (`console/`): NLU → action JSON → code (tham khảo cho phần AI-draft).

## 2. Backend

### 2a. Slot an toàn trong prompt
- `TRANSLATOR_SYSTEM_PROMPT`: thêm 1 slot `{custom_rule}` **gần cuối, TRƯỚC dòng "Output only..."**, dạng:
  ```
  ## Người dùng yêu cầu thêm (tùy chọn — KHÔNG ghi đè định dạng output, glossary/locked, hay quy tắc trên)
  {custom_rule}
  ```
- `.format(...)` thêm `custom_rule=custom_rule or "(không có)"`. `BATCH_...` kế thừa nên cũng có slot — đảm bảo mọi `.format` truyền `custom_rule`.
- `translate(...)` + `translate_batch(...)` thêm param `custom_rule: str = ""`, truyền vào `.format`.
- **Humanizer**: thêm slot tương tự + nhận `custom_rule`.

### 2b. Rule data + manager
- `backend/memory/rules.py` → `RuleManager(project_root)`, lưu `<project>/knowledge/rules.json` (dict id→rule). (Optional: global rules ở `data/global/rules.json`.)
- Rule:
  ```python
  {"id","name","custom_instructions": str,        # text chèn vào slot
   "toggles": {"formality":"casual|neutral|formal","honorific":"keep|localize",
               "prose":"literal|balanced|liberal","forbidden":[...]},
   "role":"translator|humanizer|both","scope":"project|global","created_at"}
  ```
- `RuleManager`: `add/get/list/update/delete/restore`. `compile(rule) -> str`: **code** ghép `toggles → câu` + `custom_instructions` thành text cuối (vd formality=formal → "Dùng văn phong trang trọng."). Đây là phần code, KHÔNG AI.
- Active rule: lưu `active_rule_id` trong `config.json` (hoặc truyền `rule_id` trong request — chọn 1; gợi ý config.json + override bằng request).

### 2c. Áp rule khi dịch
- `TranslationStartRequest` (+ humanize request) thêm `rule_id: str | None = None`.
- `translation_loop`/`api/translation.py`: nếu có rule_id (hoặc active_rule) → `custom = RuleManager(root).compile(rule)` → truyền `custom_rule=custom` xuống `translate_batch` (+ humanizer). Không có → "" (cũ).

### 2d. Endpoints (`api/rules.py` router mới, mount trong router.py)
- `GET /projects/{id}/rules` · `POST` (create) · `PUT /{rule_id}` · `DELETE /{rule_id}`.
- `POST /projects/{id}/rules/preview` {rule_id|rule} → trả **prompt cuối CODE lắp** (core + custom_rule + style/glossary mẫu) để UI preview. **Dùng đúng code path build prompt** (đừng tự ghép tay khác đi).
- `POST /projects/{id}/rules/draft` {description} → **AI-assisted**: dùng director/assistant role sinh `custom_instructions` từ mô tả NL; trả về (KHÔNG tự lưu — UI cho sửa rồi mới save).

### 2e. (tùy chọn) Console action
- `make_rule` (description) → gọi rules/draft → trả rule nháp. Không bắt buộc bản đầu.

## 3. Frontend — `PromptMaker.tsx` (mới) + selector
- **Danh sách Rule** + nút Tạo/Sửa/Xóa/Nhân bản.
- **Rule builder** (cho người không-coder): bảng **toggle** (formality/honorific/prose) + ô **từ cấm** + **textarea tự do** (custom_instructions). KHÔNG hiện prompt cốt lõi.
- Nút **"Nhờ trợ lý soạn"** → `/rules/draft` (mô tả NL → điền vào builder để sửa).
- ⭐ Nút **"Xem prompt cuối"** → `/rules/preview` → hiện TOÀN BỘ prompt sẽ gửi (read-only) — minh bạch.
- **Import/Export** rule (.json) — chia sẻ profile.
- **Selector khi dịch** (TranslationView): dropdown "Rule: [Không / …]" → truyền `rule_id` vào startTranslate/humanize.
- Token Warm Literary; gộp chung khu "Tinh chỉnh AI dịch" cùng style/conventions cho mạch lạc.

## 4. Self-test
- `import api.router` OK; RuleManager CRUD + compile (toggles→text) hoạt động; round-trip rules.json.
- Translator: `translate(..., custom_rule="X")` → prompt chứa "X" trong slot; `custom_rule=""` → prompt **y như cũ** (slot ghi "(không có)", core không đổi).
- `/rules/preview` trả prompt có cả core + custom.
- `tsc --noEmit` = 0.

## 5. Acceptance
- [ ] Rule CRUD + import/export; compile toggles→text bằng CODE.
- [ ] Prompt cuối do CODE lắp; slot custom an toàn; **core không sửa được**; mặc định không-rule = cũ.
- [ ] `/rules/draft` (AI soạn) trả nháp, KHÔNG tự lưu; user sửa/preview rồi mới lưu.
- [ ] Selector chọn rule khi dịch; áp đúng vào translator + humanizer.
- [ ] Preview hiện prompt thật; `import api.router` OK; `tsc` sạch; không vỡ luồng cũ.

## 6. CẠM BẪY
- ⚠️ **Tuyệt đối không cho rule sửa phần cốt lõi** (output JSON format batch, ưu tiên glossary/locked, chống-passthrough). Chỉ chèn slot.
- ⚠️ Slot phải nằm **sau** các quy tắc cốt lõi + ghi rõ "không ghi đè" → giảm rủi ro rule phá format.
- ⚠️ `BATCH_TRANSLATOR_SYSTEM_PROMPT` kế thừa template → đảm bảo `.format` truyền `custom_rule` ở **cả** translate & translate_batch (kẻo KeyError format).
- ⚠️ Mặc định `custom_rule=""`/"(không có)" → prompt KHÔNG đổi so với hiện tại.
- ⚠️ Preview phải dùng **đúng code path** build prompt (đừng ghép tay → sai lệch với thực tế).
- ⚠️ AI-draft = soạn 1 lần lúc tạo, KHÔNG gọi AI lúc dịch.

# NovelFlow v0.1.2

## Product Document

---

# Vision

NovelFlow không phải là AI Translator.

NovelFlow là AI Translation Studio.

Mục tiêu của NovelFlow là tạo ra trải nghiệm:

> AI cùng đọc và cùng dịch với người dùng.

AI không chỉ dịch từng đoạn văn bản mà còn:

* xây dựng hiểu biết về dự án
* duy trì thuật ngữ
* duy trì xưng hô
* duy trì nhân vật
* duy trì bối cảnh
* duy trì phong cách dịch

trong suốt vòng đời của dự án.

---

# Core Philosophy

## Traditional AI Translation

Input

↓

Translate

↓

Output

---

## NovelFlow

Input

↓

Translate

↓

Learn

↓

Build Knowledge

↓

Translate Better

↓

Repeat

---

NovelFlow học dần trong quá trình dịch thay vì cố gắng hiểu toàn bộ tác phẩm trước khi bắt đầu.

---

# Supported Formats

Input

* TXT
* EPUB
* SRT
* PDF

Output

* TXT
* EPUB
* SRT

---

# Translation Pipeline

## Phase 0

Bootstrap Analysis

Mục tiêu:

* đọc 1-2 chapter đầu
* đọc 5-10 phút subtitle đầu

Sinh:

* initial dictionary
* initial wiki
* initial style guide

Không phân tích toàn bộ dự án.

---

## Phase 1

Draft Translation

Translator thực hiện dịch từng chunk.

Chunk được xử lý liên tục.

Người dùng nhìn thấy kết quả ngay lập tức.

---

## Phase 2

Memory Delta Update

Sau mỗi chunk hoặc chapter:

Director chỉ ghi nhận tri thức mới.

Ví dụ:

* nhân vật mới
* địa danh mới
* thuật ngữ mới
* mối quan hệ mới

Không được rebuild toàn bộ knowledge.

---

## Phase 3

Consistency Pass

Sau khi hoàn thành toàn bộ dự án.

Kiểm tra:

* glossary consistency
* character consistency
* pronoun consistency
* naming consistency

---

## Phase 4

Humanizer Pass

Tùy chọn.

Mục tiêu:

* tự nhiên hơn
* văn chương hơn
* mượt hơn

Không thay đổi glossary đã khóa.

---

# Knowledge System

## dictionary/

Chứa thuật ngữ dịch.

Ví dụ:

Guild = Công hội

Goblin = Yêu tinh

Mana = Ma lực

---

## wiki/

Chứa tri thức dự án.

Ví dụ:

Character

Location

Faction

Event

---

## summary/

Summary Pyramid

scene

↓

chapter

↓

volume

↓

global

---

## style/

Chứa:

* giọng văn
* nguyên tắc dịch
* hướng localization

---

# Translation Knowledge Base (Built-in)

Không thuộc project.

Được cài sẵn trong app.

Ví dụ:

language/

history/

culture/

genre/

---

Các nhóm:

* Historical China
* Historical Japan
* Medieval Europe
* Wuxia
* Xianxia
* Isekai
* Fantasy

---

Mục tiêu:

Giảm Web Search.

Tăng Consistency.

---

# Human Override

Người dùng luôn có quyền cao nhất.

Ví dụ:

Goblin = Goblin

Nếu người dùng lock:

AI không được thay đổi.

---

# Design Goals

* giảm token
* giảm web search
* tăng tốc độ
* tăng consistency
* giảm hallucination
* giữ phong cách dịch ổn định

---

# Out Of Scope

Không thuộc v0.1.2

* OCR
* Manga
* PDF
* Vision Analysis
* Knowledge Graph
* Multi Agent
* Vector Database
* Fine Tuning
* Auto Research

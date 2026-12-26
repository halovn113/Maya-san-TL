"""
Pydantic models for NovelFlow AI API.
"""

from datetime import datetime
from typing import Optional, Literal
from pydantic import BaseModel, Field


class ProjectCreate(BaseModel):
    """Request to create a new project."""
    name: str = Field(..., min_length=1, max_length=255)
    root_path: str = Field(..., description="Absolute path to project directory")
    source_lang: str = Field(default="")   # empty = auto-detect
    target_lang: str = Field(default="vi") # default output language
    genre: list[str] = Field(default_factory=list, description="Genre tags (wuxia, fantasy, etc.)")
    description: str = Field(default="", description="Short project description")
    cover: str | None = Field(default=None, description="Cover image path or URL")
    metadata: dict = Field(default_factory=dict)


class ProjectOpen(BaseModel):
    """Request to open an existing project (name is optional — read from config.json)."""
    root_path: str = Field(..., description="Absolute path to existing project directory")


class ProjectResponse(BaseModel):
    """Project data returned to client."""
    id: str
    name: str
    root_path: str
    source_lang: str
    target_lang: str
    genre: list[str] = []
    description: str = ""
    cover: str | None = None
    metadata: dict
    created_at: str
    updated_at: str


class ProjectList(BaseModel):
    """List of projects."""
    projects: list[ProjectResponse]


class ProjectUpdate(BaseModel):
    """Request to update project settings (language, etc)."""
    target_lang: str | None = Field(default=None, description="New target language code")
    source_lang: str | None = Field(default=None, description="New source language code")
    genre: list[str] | None = Field(default=None, description="Genre tags")
    description: str | None = Field(default=None, description="Project description")
    cover: str | None = Field(default=None, description="Cover image path")
    metadata: dict | None = Field(default=None)


class SessionCreate(BaseModel):
    """Request to create a translation session."""
    project_id: str
    source_path: Optional[str] = None


class SessionResponse(BaseModel):
    """Session data returned to client."""
    id: str
    project_id: str
    status: str
    source_path: Optional[str] = None
    translated_path: Optional[str] = None
    context_json: dict
    created_at: str
    completed_at: Optional[str] = None


class TranslationChunk(BaseModel):
    """A single chunk of text to translate."""
    session_id: str
    source_text: str
    chunk_index: int


class TranslationResult(BaseModel):
    """Translation result from AI."""
    id: int
    translated_text: str
    chunk_index: int
    status: str


class MemoryFileUpdate(BaseModel):
    """Update a memory file."""
    content: str
    expected_content: str | None = None


class MemoryFileResponse(BaseModel):
    """Memory file data."""
    id: str
    project_id: str
    memory_type: str
    file_path: str
    content: str
    updated_at: str


class ImportRequest(BaseModel):
    """Request to import a source file."""
    project_id: str
    # For Electron: absolute path to source file
    file_path: str | None = Field(default=None, description="Absolute path to source file")
    # For browser: base64-encoded file content + original filename
    file_name: str | None = Field(default=None)
    file_content: str | None = Field(default=None, description="Base64-encoded file content")



class PasteRequest(BaseModel):
    """Request to paste raw text as a new source file."""
    text: str = Field(..., min_length=1, description="Raw text content to save as source")
    title: str | None = Field(default=None, description="Optional display title for the pasted content")

class ImportResponse(BaseModel):
    """Result of importing a file."""
    file_id: str
    original_name: str
    copied_path: str
    format: str
    content_type: str
    parsed: dict
    chunks: dict
    chunks_file: str


class SourceFileInfo(BaseModel):
    """Info about an imported source file."""
    name: str
    path: str
    size: int
    format: str


class DirectorAnalyzeRequest(BaseModel):
    """Request to run Director AI analysis on chunks."""
    project_id: str
    file_id: str


class DirectorStatusResponse(BaseModel):
    """Director AI status."""
    connected: bool
    provider: str
    model: str
    status: str  # idle | analyzing | ready


class AiConfigUpdate(BaseModel):
    """Update AI configuration."""
    mode: str = "shared"  # shared | separate
    provider: str = "ollama"
    model: str = "qwen2.5:3b"
    base_url: str = "http://localhost:11434/v1"
    api_key: str = ""
    temperature: float = 0.3
    max_tokens: int = 2048
    gguf_path: str = ""
    api_version: str = ""
    api_format: str = "openai"  # openai | anthropic (for MiniMax, etc.)
    load_strategy: str = "auto"  # auto | sequential | parallel
    director: dict = {}
    translator: dict = {}


class TranslationStartRequest(BaseModel):
    """Request to start translation pipeline."""
    action: Literal["translate", "improve", "retranslate"] = "translate"
    memory_policy: Literal["keep", "fresh"] = "keep"
    review_scope: Literal["detected", "full", "retry", "retrospective", "style"] = "detected"
    evidence_ids: list[str] = Field(default_factory=list, max_length=200)
    knowledge_snapshot: str | None = None
    prior_review_run_id: str | None = None
    retry_failed_review: bool = False
    expected_output_hash: str | None = None
    project_id: str
    file_id: str
    target_lang: str = ""  # override project default; empty = use project's target_lang
    enable_delta: bool = True  # learn new knowledge after each chunk (v0.2 delta loop)
    enable_humanize: bool = False  # run humanizing pass after translation (v0.3)
    rule_id: str | None = None  # Prompt Maker custom rule applied during translation
    chapter_indices: list[int] = []  # empty = all chapters; 1-indexed
    mode: str = "ai"  # "ai" full pipeline | "fast" bare AI | "instant" pure MT
    tier: str = "balanced"  # "fast" | "balanced" | "quality" — only for AI pipeline
    pipeline_polish: bool = True  # NEW: when enable_humanize=True, run polish concurrently
                                    # (trailing HUMANIZE_LAG chunks behind draft) instead of
                                    # after the full file finishes. No effect otherwise.



class MultiFileTranslationStartRequest(BaseModel):
    """Request to start multi-file translation queue."""
    project_id: str
    file_ids: list[str]
    target_lang: str = ""
    enable_delta: bool = True
    enable_humanize: bool = False
    chapter_indices: list[int] | None = None
    mode: str = "ai"  # "ai" (full pipeline) | "fast" (bare AI, no Director)
    tier: str = "balanced"  # "fast" | "balanced" | "quality"


class MultiFileTranslationStartResponse(BaseModel):
    """Response to multi-file translation start."""
    task_id: str
    files_total: int
    file_ids: list[str]


class MultiFileResumeRequest(BaseModel):
    """Resume a paused multi-file queue."""
    task_id: str


class MultiFileDiscardRequest(BaseModel):
    """Discard a multi-file queue."""
    task_id: str

class TranslationProgressResponse(BaseModel):
    """Translation progress update."""
    session_id: str
    progress: float
    status: str
    completed_chunks: int
    total_chunks: int
    failed_chunks: int


class BatchTranslationRequest(BaseModel):
    """Request to start batch translation."""
    project_id: str
    file_id: str
    target_lang: str = ""
    rule_id: str | None = None
class BatchStatusResponse(BaseModel):
    """Batch translation status."""
    batch_id: str
    status: str
    total_items: int
    completed_items: int
    failed_items: int
    provider: str
    created_at: str
    updated_at: str
    error: str = ""
    result: dict = Field(default_factory=dict)
class ExportRequest(BaseModel):
    """Request to export translated content."""
    project_id: str
    file_id: str
    format: str = "epub"  # epub | docx | txt | md | srt | ass | vtt | pdf | csv | json | po | html | rtf | xlsx | ods
    mode: str = "translation_only"  # bilingual | translation_only
    preserve_source: bool = True
    book_structure: dict | None = None


class ExportResponse(BaseModel):
    """Export result."""
    format: str
    output_path: str
    output_name: str


class LlamaCppInstallRequest(BaseModel):
    """Request to install llama-cpp-python."""
    variant: str = "cpu"  # cpu | cu121 | cu124 | cu126 | rocm


class InstantTranslateRequest(BaseModel):
    """Request for instant pure-MT translation."""
    text: str = Field(..., min_length=1, max_length=5000)
    source_lang: str = "auto"
    target_lang: str = "vi"
    quality: bool | None = None  # deprecated, ignored; Instant is always pure MT


class InstantTranslateResponse(BaseModel):
    """Instant translate result."""
    translation: str
    backend: str   # "vietphrase" | "nllb" | "google"
    latency_ms: int


class FastTranslateRequest(BaseModel):
    """Request for fast (bare AI) translation — no Director, no memory injection."""
    text: str = Field(..., min_length=1, max_length=20000)
    source_lang: str = "auto"
    target_lang: str = "vi"
    project_id: str | None = None  # optional — inject minimal project context


class FastTranslateResponse(BaseModel):
    """Fast translate result."""
    translation: str
    chunks_processed: int
    latency_ms: int
    provider: str  # "claude" | "gpt" | "ollama" | etc.

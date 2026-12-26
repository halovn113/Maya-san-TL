import { applyPendingEdits } from '../hooks/useEditQueue'
// Origin of the backend. Dev default: localhost:8000. Web deploy: set
// VITE_API_BASE="" at build time so the backend that serves this SPA is used
// (same-origin → relative /api, no CORS).
const API_ORIGIN = (import.meta.env.VITE_API_BASE ?? 'http://localhost:8000').replace(/\/$/, '')
const API_BASE = `${API_ORIGIN}/api`

// ─── Health ─────────────────────────────────────────────────

export async function fetchHealth(): Promise<{ status: string; message: string }> {
  const res = await fetch(`${API_BASE}/health`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

// ─── Projects ──────────────────────────────────────────────

export interface ProjectData {
  id: string
  name: string
  root_path: string
  source_lang: string
  target_lang: string
  genre: string[]
  description: string
  cover: string | null
  metadata: Record<string, unknown>
  created_at: string
  updated_at: string
  path_exists?: boolean
}

export interface ProjectSummary {
  source_files: number
  sessions: number
  total_chunks: number
  translated_chunks: number
  glossary_terms: number
  characters: number
}

export async function listProjects(): Promise<ProjectData[]> {
  const res = await fetch(`${API_BASE}/projects`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return data.projects
}

export async function getProject(id: string): Promise<ProjectData> {
  const res = await fetch(`${API_BASE}/projects/${id}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return data
}

export async function createProject(payload: {
  name: string
  root_path: string
  source_lang?: string
  target_lang?: string
  genre?: string[]
  description?: string
  cover?: string
  metadata?: Record<string, unknown>
}): Promise<ProjectData> {
  const res = await fetch(`${API_BASE}/projects`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      name: payload.name,
      root_path: payload.root_path,
      source_lang: payload.source_lang || '',
      target_lang: payload.target_lang || 'vi',
      genre: payload.genre || [],
      description: payload.description || '',
      cover: payload.cover || null,
      metadata: payload.metadata || {},
    }),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function openProject(rootPath: string): Promise<ProjectData> {
  const res = await fetch(`${API_BASE}/projects/open`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ root_path: rootPath }),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function duplicateProject(id: string): Promise<ProjectData> {
  const res = await fetch(`${API_BASE}/projects/${encodeURIComponent(id)}/duplicate`, { method: 'POST' })
  if (!res.ok) {
    const error = await res.json().catch(() => ({}))
    throw new Error(error.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function deleteProject(id: string): Promise<void> {
  const res = await fetch(`${API_BASE}/projects/${id}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
}

export async function updateProject(
  projectId: string,
  data: { target_lang?: string; source_lang?: string; genre?: string[]; description?: string; cover?: string; metadata?: Record<string, unknown> }
): Promise<void> {
  const res = await fetch(`${API_BASE}/projects/${projectId}`, {
    method: 'PATCH',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
}


export interface GenreCatalogItem {
  id: string
  group: string
  vi: string
  en: string
}

export async function fetchGenres(): Promise<{ genres: string[]; genre_to_kb: Record<string, string>; catalog?: GenreCatalogItem[] }> {
  const res = await fetch(`${API_BASE}/genres`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function uploadCover(projectId: string, file: File): Promise<ProjectData> {
  const formData = new FormData()
  formData.append('file', file)
  const res = await fetch(`${API_BASE}/projects/${projectId}/cover`, {
    method: 'POST',
    body: formData,
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getProjectSummary(projectId: string): Promise<ProjectSummary> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/summary`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export function getCoverUrl(projectId: string): string {
  return `${API_BASE}/projects/${projectId}/cover`
}

// ─── Cost Estimate ──────────────────────────────────────────

export interface CostEstimate {
  model: string
  num_chunks: number
  num_items: number
  source_tokens: number
  context_tokens_per_chunk: number
  input_tokens: number
  output_tokens: number
  cost_low: number
  cost_high: number
  currency: string
  has_model: boolean
  is_free: boolean
  excludes: string[]
}

export async function getCostEstimate(projectId: string, fileId = '', model = ''): Promise<CostEstimate> {
  const params = new URLSearchParams()
  if (fileId) params.set('file_id', fileId)
  if (model) params.set('model', model)
  const res = await fetch(`${API_BASE}/projects/${projectId}/estimate?${params}`)
  if (!res.ok) throw new Error('estimate failed')
  return res.json()
}

export async function detectLanguage(text: string): Promise<{ detected: string | null; error?: string }> {
  const res = await fetch(`${API_BASE}/detect-language?text=${encodeURIComponent(text)}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export interface StorySummary {
  chapter_id?: string
  scene_id?: string
  volume_id?: string
  summary_text: string
  updated_at?: string
}

export async function getStorySummaries(projectId: string): Promise<Record<'chapter' | 'scene' | 'volume', StorySummary[]>> {
  const res = await fetch(`${API_BASE}/projects/${encodeURIComponent(projectId)}/knowledge/summaries`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function saveStorySummary(projectId: string, level: 'chapter' | 'scene' | 'volume', id: string, summary_text: string, expected_text?: string | null): Promise<void> {
  const res = await fetch(`${API_BASE}/projects/${encodeURIComponent(projectId)}/knowledge/summaries/${level}`, {
    method: 'PUT', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ id, summary_text, expected_text }),
  })
  if (!res.ok) {
    const error = await res.json().catch(() => ({}))
    throw new Error(error.detail || `HTTP ${res.status}`)
  }
}

// ─── Memory ─────────────────────────────────────────────────

export interface MemoryFileData {
  id: string
  project_id: string
  memory_type: string
  file_path: string
  content: string
  updated_at: string
}

export async function listMemoryFiles(projectId: string): Promise<MemoryFileData[]> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/memory`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return data.files
}

export async function readMemoryFile(
  projectId: string,
  memoryType: string,
): Promise<{ memory_type: string; content: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/memory/${memoryType}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function updateMemoryFile(
  projectId: string,
  memoryType: string,
  content: string,
  expected_content?: string,
): Promise<void> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/memory/${memoryType}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ content, expected_content }),
  })
  if (!res.ok) { const err = await res.json().catch(() => ({})); throw new Error(err.detail || `HTTP ${res.status}`) }
}

// ─── Sessions ───────────────────────────────────────────────

export interface SessionData {
  id: string
  project_id: string
  status: string
  source_path: string | null
  translated_path: string | null
  context_json: Record<string, unknown>
  created_at: string
  completed_at: string | null
  // v0.2 fields
  file_id?: string
  dirty_chunks?: string[]  // chunk IDs needing consistency check
  total_chunks?: number
  completed_chunks?: number
  failed_chunks?: number
}

export interface SessionProgress {
  progress: number  // percentage
  status: string  // "pending" | "in_progress" | "paused" | "completed" | "failed"
  completed_chunks: number
  total_chunks: number
  failed_chunks: number
  dirty_chunks: number  // count of dirty chunks
}

export async function listSessions(projectId: string): Promise<SessionData[]> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/sessions`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return data.sessions
}

export async function createSession(
  projectId: string,
  sourcePath?: string,
): Promise<SessionData> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/sessions`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project_id: projectId, source_path: sourcePath || null }),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

// ─── Import ─────────────────────────────────────────────────

export interface ImportResult {
  file_id: string
  original_name: string
  copied_path: string
  format: string
  content_type: string
  parsed: Record<string, unknown>
  chunks: {
    chunks: ChunkData[]
    total_chunks: number
    content_type: string
    subtitle_format?: string
  }
  chunks_file: string
}

export interface ChunkData {
  chunk_index: number
  content_type: string
  items: ChunkItem[]
  context: Record<string, unknown>
  item_count: number
}

export interface ChunkItem {
  type: string
  text: string
  translation?: string
  model?: string
  chapter?: string
  index?: number
  start?: string
  end?: string
  speaker?: string
}

export interface SourceFileInfo {
  name: string
  path: string
  size: number
  format: string
}

export async function importFile(
  projectId: string,
  fileName: string,
  fileContent: string,
): Promise<ImportResult> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/import`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project_id: projectId, file_name: fileName, file_content: fileContent }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function importFileByPath(
  projectId: string,
  filePath: string,
): Promise<ImportResult> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/import`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project_id: projectId, file_path: filePath }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

// ─── Paste Text (raw text → source file) ───────────────────

export async function pasteText(
  projectId: string,
  text: string,
  title?: string,
): Promise<ImportResult> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/paste`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ text, title }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function listSourceFiles(projectId: string): Promise<SourceFileInfo[]> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/files`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return data.files
}

export async function getChunks(
  projectId: string,
  fileId: string,
): Promise<{ chunks: ChunkData[]; total_chunks: number; content_type: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/chunks/${fileId}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  if (Array.isArray(data.chunks)) applyPendingEdits(projectId, fileId, data.chunks, false)
  return data
}

export interface ChunkItemUpdate {
  chunk_index: number
  item_index: number
  text?: string
  translation?: string
}

export async function updateChunkItems(
  projectId: string,
  fileId: string,
  updates: ChunkItemUpdate[],
): Promise<{ ok: boolean; applied: number }> {
  const res = await fetch(
    `${API_BASE}/projects/${encodeURIComponent(projectId)}/chunks/${encodeURIComponent(fileId)}`,
    {
      method: 'PATCH',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(updates),
    },
  )
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

// ─── Director AI ────────────────────────────────────────────

export interface DirectorStatus {
  connected: boolean
  provider: string
  model: string
  status: string
}

export async function testAiConfig(config: {
  mode?: string
  provider?: string
  model?: string
  base_url?: string
  api_key?: string
  temperature?: number | string
  max_tokens?: number | string
  gguf_path?: string
  api_version?: string
  api_format?: string
  load_strategy?: string
  director?: Record<string, unknown>
  translator?: Record<string, unknown>
}): Promise<DirectorStatus> {
  const res = await fetch(`${API_BASE}/ai/test-config`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(config),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export interface AiTestTranslateResult {
  ok: boolean
  output: string
  latency_ms: number
  provider: string
  model: string
  error?: string
}

export async function testAiTranslate(params: {
  config: Record<string, unknown>
  text?: string
  source_lang?: string
  target_lang?: string
}): Promise<AiTestTranslateResult> {
  const res = await fetch(`${API_BASE}/ai/test-translate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export interface DirectorAnalyzeResult {
  chunks_analyzed: number
  results: Array<{
    chunk_index: number
    glossary_new_count: number
    characters_new_count: number
    has_summary: boolean
    error?: string
  }>
  final: {
    glossary_terms: number
    characters: number
    chapter_summaries: number
  }
}

export async function getDirectorStatus(projectId: string): Promise<DirectorStatus> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/director/status`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function updateAiConfig(
  projectId: string,
  config: {
    mode?: string
    provider?: string
    model?: string
    base_url?: string
    api_key?: string
    temperature?: number
    max_tokens?: number
    gguf_path?: string
    api_version?: string
    api_format?: string
    load_strategy?: string
    director?: Record<string, unknown>
    translator?: Record<string, unknown>
  },
): Promise<void> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/director/config`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(config),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
}

export async function runDirectorAnalysis(
  projectId: string,
  fileId: string,
): Promise<DirectorAnalyzeResult> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/director/analyze`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project_id: projectId, file_id: fileId }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

// ─── Translation Pipeline ───────────────────────────────────

export interface TranslationResult {
  session_id: string
  total_chunks: number
  completed_chunks: number
  failed_chunks: number
  status: string
}

export interface TranslationProgress {
  progress: number
  status: string
  completed_chunks: number
  total_chunks: number
  failed_chunks: number
}

export async function startTranslation(
  projectId: string,
  fileId: string,
  ruleId?: string,
): Promise<TranslationResult> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project_id: projectId, file_id: fileId, rule_id: ruleId || '' }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function resumeTranslation(
  projectId: string,
  fileId: string,
  chapterIndices?: number[],
): Promise<{ task_id: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/resume`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project_id: projectId, file_id: fileId, chapter_indices: chapterIndices || [] }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function discardTranslation(projectId: string, fileId: string): Promise<{ abandoned: number }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/discard`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    // TranslationStartRequest requires project_id too; sending only file_id → 422.
    body: JSON.stringify({ project_id: projectId, file_id: fileId }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function startMultiTranslate(
  projectId: string,
  fileIds: string[],
  targetLang: string,
  enableDelta: boolean,
  enableHumanize: boolean,
  ruleId?: string,
  chapterIndices?: number[],
  mode = 'ai',
  tier = 'balanced',
): Promise<{ task_id: string; files_total: number; file_ids: string[] }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/start-multi`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      project_id: projectId,
      file_ids: fileIds,
      target_lang: targetLang,
      enable_delta: enableDelta,
      enable_humanize: enableHumanize,
      rule_id: ruleId || '',
      chapter_indices: chapterIndices,
      mode: mode,
      tier: tier,
    }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function resumeMultiTranslate(projectId: string, taskId: string): Promise<{ task_id: string; status: string; remaining?: number }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/resume-multi`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ task_id: taskId }),
  })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}

export async function discardMultiTranslate(projectId: string, taskId: string): Promise<{ abandoned: number }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/discard-multi`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ task_id: taskId }),
  })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}

// Multi-file progress flows through the existing /translate/status endpoint —
// the backend attaches a `multi` block there when a multi task is active for
// this project (see api/translation.py::get_translation_status). There is NO
// separate /translate/multi-status/{taskId} route; reuse getTranslationStatus.

export async function pauseTranslation(projectId: string): Promise<{ paused: boolean; session_id?: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/pause`, {
    method: 'POST',
  })
  return res.json()
}

export async function getTranslationStatus(projectId: string): Promise<{ status: string; running: boolean; session_id: string; multi?: { task_id: string; file_results: Record<string, { status: string; progress: number }> } }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/status`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getTranslationProgress(
  projectId: string,
): Promise<TranslationProgress> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/progress`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getTranslatedOutput(
  projectId: string,
  fileId: string,
): Promise<any[]> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translated/${fileId}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return Array.isArray(data) ? applyPendingEdits(projectId, fileId, data, true) : data
}

// ─── Export ─────────────────────────────────────────────────

export interface ExportResult {
  format: string
  output_path: string
  output_name: string
}

export interface ExportFile {
  name: string
  path: string
  size: number
  modified: number
}

export interface StoryClaim { id: string; kind: string; subject: string; listener: string; value: string; keywords: string[]; from_chunk: number | null; to_chunk: number | null; status: string; evidence: { ref: string; quote: string; passage: string; chunk: number }[] }
export interface StoryPreview { run_id: string; preview_token: string; memory_snapshot: string; provider: string; model: string; is_local: boolean; pricing_status: string; estimated_input_tokens: number; estimated_requests: number; output_token_budget: number; estimated_cost_upper_usd: number | null; total_batches: number; completed_batches: number; total_chunks: number; active: boolean; report: { status: string; claims: StoryClaim[]; failures: { batch: number; reason: string }[] } | null; existing: { confirmed_claims: StoryClaim[]; dictionary_count: number; character_count: number; locked_terms: { source: string; target: string }[] } }
export async function getStoryKnowledge(projectId: string, fileId: string, retryFailed = false): Promise<StoryPreview> {
  const response = await fetch(`${API_BASE}/projects/${projectId}/story/${encodeURIComponent(fileId)}?retry_failed=${retryFailed}`)
  if (!response.ok) throw new Error((await response.json()).detail || `HTTP ${response.status}`)
  return response.json()
}
export async function startStoryKnowledge(projectId: string, fileId: string, previewToken: string, retryFailed: boolean) {
  return postJson(`${API_BASE}/projects/${projectId}/story/${encodeURIComponent(fileId)}/start`, { preview_token: previewToken, confirmed: true, retry_failed: retryFailed })
}
export async function pauseStoryKnowledge(projectId: string, fileId: string) {
  return postJson(`${API_BASE}/projects/${projectId}/story/${encodeURIComponent(fileId)}/pause`, {})
}
export async function confirmStoryKnowledge(projectId: string, fileId: string, payload: { run_id: string; memory_snapshot: string; selections: { id: string; action?: 'reject'; value?: string; keywords?: string[]; from_chunk?: number | null; to_chunk?: number | null }[] }) {
  return postJson(`${API_BASE}/projects/${projectId}/story/${encodeURIComponent(fileId)}/confirm`, payload)
}

export interface BookStructureOptions { snapshot: string; selected_heading_ids: string[]; title_overrides: Record<string, string>; omit_toc_region_ids: string[] }
export interface BookStructurePreview { snapshot: string; headings: { id: string; source_title: string; target_title: string; chunk_index: number; item_index: number; reason: string; level: number }[]; toc_regions: { id: string; excerpt: string; item_count: number }[]; warnings: { code: string; item_id: string }[] }
export async function previewBookStructure(projectId: string, fileId: string): Promise<BookStructurePreview> {
  const response = await fetch(`${API_BASE}/projects/${projectId}/export-structure/${encodeURIComponent(fileId)}`)
  if (!response.ok) throw new Error((await response.json()).detail || `HTTP ${response.status}`)
  return response.json()
}

export async function exportTranslation(
  projectId: string,
  fileId: string,
  format: string,
  mode: string = 'translation_only',
  preserveSource: boolean = true,
  bookStructure?: BookStructureOptions,
): Promise<ExportResult> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/export`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      project_id: projectId,
      file_id: fileId,
      format,
      mode,
      preserve_source: preserveSource,
      book_structure: bookStructure,
    }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function listExports(projectId: string): Promise<ExportFile[]> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/exports`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return data.files
}

// ─── Humanizer (v0.3) ───────────────────────────────────────

export interface HumanizeResult {
  ok: boolean
  chunks?: number
  items?: number
  error?: string
}

export async function runHumanize(
  projectId: string,
  fileId: string,
  options?: { ruleId?: string; selective?: boolean },
): Promise<HumanizeResult> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/humanize/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      file_id: fileId,
      rule_id: options?.ruleId || '',
      selective: options?.selective ?? true,
    }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function importVietPhraseDict(file: File): Promise<{ ok: boolean; filename: string; entries: number }> {
  const form = new FormData()
  form.append('file', file)
  const res = await fetch(`${API_BASE}/global/vietphrase/import`, { method: 'POST', body: form })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

// ─── Providers ──────────────────────────────────────────────

export interface ProviderInfo {
  id: string
  label: string
  base_url: string
  default_model: string
  requires_key: boolean
  type: string
}

export async function listProviders(): Promise<ProviderInfo[]> {
  const res = await fetch(`${API_BASE}/providers`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return data.providers
}

export async function listAvailableModels(projectId: string): Promise<string[]> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/director/models`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return data.models || []
}

export async function fetchProviderModels(config: {
  provider?: string
  model?: string
  base_url?: string
  api_key?: string
  api_format?: string
  api_version?: string
}): Promise<{ models: string[]; error?: string }> {
  const res = await fetch(`${API_BASE}/ai/models`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(config),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function resetProjectAiConfig(projectId: string): Promise<{ reset: boolean; is_override: boolean }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/director/config`, {
    method: 'DELETE',
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getAiConfig(projectId: string): Promise<Record<string, unknown>> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/director/config`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

// ─── Global AI Config ──────────────────────────────────────

export async function getGlobalAiConfig(): Promise<Record<string, unknown>> {
  const res = await fetch(`${API_BASE}/config/global`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function updateGlobalAiConfig(config: Record<string, unknown>): Promise<void> {
  const res = await fetch(`${API_BASE}/config/global`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(config),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
}

// ─── llama-cpp-python Install ───────────────────────────────

export interface LlamaCppStatus {
  installed: boolean
  version: string | null
  variants: Record<string, string>
}

export async function getLlamaCppStatus(): Promise<LlamaCppStatus> {
  const res = await fetch(`${API_BASE}/llamacpp/status`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function installLlamaCpp(variant: string): Promise<{ success: boolean; message: string }> {
  const res = await fetch(`${API_BASE}/llamacpp/install`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ variant }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function listDownloadableModels(): Promise<Record<string, { name: string; size_mb: number; description: string }>> {
  const res = await fetch(`${API_BASE}/llamacpp/models`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return data.models || {}
}

export interface DownloadedModel {
  name: string
  path: string
  size_mb: number
}

export async function listDownloadedModels(): Promise<DownloadedModel[]> {
  const res = await fetch(`${API_BASE}/llamacpp/models`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return data.downloaded || []
}

export async function downloadModel(modelId: string): Promise<{ success: boolean; message: string; path?: string; size?: number }> {
  const res = await fetch(`${API_BASE}/llamacpp/download-model`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ model_id: modelId }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

// ─── Custom Rules (Prompt Maker) ──────────────────────

export interface Rule {
  id: string
  name: string
  custom_instructions: string
  toggles: {
    formality?: string
    honorific?: string
    prose?: string
    forbidden?: string[]
  }
  role: string
  scope: string
  created_at: string
  updated_at: string
}

export async function listRules(projectId: string): Promise<Rule[]> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/rules`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return data.rules || []
}

export async function createRule(projectId: string, rule: Partial<Rule>): Promise<Rule> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/rules`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(rule),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return (await res.json()).rule
}

export async function updateRule(projectId: string, ruleId: string, data: Partial<Rule>): Promise<Rule> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/rules/${ruleId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return (await res.json()).rule
}

export async function deleteRule(projectId: string, ruleId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/rules/${ruleId}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
}

export async function duplicateRule(projectId: string, ruleId: string): Promise<Rule> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/rules/${ruleId}/duplicate`, { method: 'POST' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return (await res.json()).rule
}

export async function previewRule(projectId: string, ruleId: string): Promise<{ prompt: string; custom_rule: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/rules/preview`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ rule_id: ruleId }),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function draftRule(projectId: string, description: string): Promise<{ draft: any }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/rules/draft`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ description }),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

// ─── Languages ──────────────────────────────────────────────

export interface LanguageInfo {
  code: string
  name: string
  native_name: string
  direction: string
}

export async function listLanguages(): Promise<LanguageInfo[]> {
  const res = await fetch(`${API_BASE}/languages`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  const data = await res.json()
  return data.languages
}

// ─── Background Tasks ───────────────────────────────────────

export interface TaskStatus {
  status: string
  progress: number
  total: number
  phase?: string
  step?: string
  last_status?: string
  completed_chunks?: number
  failed_chunks?: number
  results?: Array<{ chunk_index: number; glossary_new?: number; chars_new?: number; error?: string }>
  final?: Record<string, unknown>
  result?: Record<string, unknown>
  error?: string
  warning?: string
}

export async function getTaskStatus(taskId: string): Promise<TaskStatus> {
  const res = await fetch(`${API_BASE}/tasks/${taskId}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function startAnalyzeTask(projectId: string, fileId: string): Promise<{ task_id: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/director/analyze`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project_id: projectId, file_id: fileId }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export interface TranslationActionOptions {
  action: 'translate' | 'improve' | 'retranslate'
  memory_policy: 'keep' | 'fresh'
  review_scope: 'detected' | 'full' | 'retry' | 'retrospective' | 'style'
  evidence_ids?: string[]
  knowledge_snapshot?: string
  prior_review_run_id?: string
  retry_failed_review?: boolean
  chapter_indices?: number[]
  tier?: string
  expected_output_hash?: string
  rule_id?: string
}

export interface TranslationPreflight {
  content_type?: string
  resumable_style?: { run_id: string; reviewed: number; total: number; target_lang: string; chapter_indices: number[]; knowledge_snapshot: string; rule_id?: string; tier: string } | null
  source_format?: string
  has_translation: boolean
  output_hash: string
  eligible_items: number
  can_improve: boolean
  warning_code?: string
  pending_review_run?: string
  previous_reviews?: { kind?: string; run_id: string; failed_count: number; reviewed: number; status: string; target_lang: string }[]
  reason?: string
}

export interface DomainPreset { snapshot_hash: string; target_lang: string; terms: { source: string; target: string; action?: 'keep' | 'replace' | 'add'; existing?: { target: string; locked: boolean; origin?: string } | null }[]; context_rule: string }

export async function getOradoPreset(projectId: string): Promise<DomainPreset> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/dictionary/presets/orado`)
  if (!res.ok) throw new Error((await res.json()).detail || `HTTP ${res.status}`)
  return res.json()
}

export async function applyOradoPreset(projectId: string, preset: DomainPreset): Promise<{ rule_id: string; added: number; replaced: number; preserved: number }> {
  const terms = preset.terms.map(term => ({ source: term.source, target: term.target, action: term.action || (term.existing ? 'keep' : 'add') }))
  const res = await fetch(`${API_BASE}/projects/${projectId}/dictionary/presets/orado`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ target_lang: 'vi', confirmed: true, snapshot_hash: preset.snapshot_hash, context_rule: preset.context_rule, terms }) })
  if (!res.ok) throw new Error((await res.json()).detail || `HTTP ${res.status}`)
  return res.json()
}

export async function getDocxParagraphPreview(projectId: string, fileId: string): Promise<{ paragraphs: { paragraph_id: string; source: string; draft: string; protected: boolean }[] }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/docx-preview/${encodeURIComponent(fileId)}`)
  if (!res.ok) throw new Error((await res.json()).detail || `HTTP ${res.status}`)
  return res.json()
}

export interface ReviewEvidence { id: string; kind: string; keywords: string[]; knowledge: Record<string, unknown>; quote: string; chunk_index: number; item_index: number; origin: string; locked: boolean }
export interface ReviewSelection { batch_count?: number; selected: number; ai_paragraphs: number; deterministic_proposals: number; skipped_complex: number; reasons: Record<string, number>; evidence?: ReviewEvidence[]; skipped_evidence?: number; knowledge_snapshot?: string }

export async function previewReviewSelection(projectId: string, fileId: string, options: TranslationActionOptions & { target_lang?: string; chapter_indices?: number[] }): Promise<ReviewSelection> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translation-actions/${encodeURIComponent(fileId)}/preview`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ project_id: projectId, file_id: fileId, ...options }) })
  if (!res.ok) throw new Error((await res.json()).detail || `HTTP ${res.status}`)
  return res.json()
}

export interface ParagraphReviewReport {
  knowledge_snapshot?: string
  chapter_indices?: number[]
  rule_id?: string
  tier?: string
  kind?: string
  evidence?: ReviewEvidence[]
  reviewed?: number
  attempted?: number
  unchanged?: number
  selected_paragraph_ids?: string[]
  run_id: string
  file_id: string
  status: string
  skipped_complex: number
  failed_paragraphs?: { paragraph_id: string; reason: string; failure_code?: string; rejected_candidate?: unknown; source: string; draft: string }[]
  findings: { id: string; evidence_ids?: string[]; paragraph_id: string; issue_type: string; reason: string; source: string; draft: string; proposed: string; style_warning: boolean }[]
}

export async function getTranslationFindings(projectId: string, fileId: string, runId: string): Promise<ParagraphReviewReport> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translation-findings/${encodeURIComponent(fileId)}/${encodeURIComponent(runId)}`)
  if (!res.ok) throw new Error((await res.json()).detail || `HTTP ${res.status}`)
  return res.json()
}

export async function applyTranslationFindings(projectId: string, fileId: string, runId: string, ids: string[]): Promise<void> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translation-findings/${encodeURIComponent(fileId)}/${encodeURIComponent(runId)}/apply`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ selected_ids: ids }) })
  if (!res.ok) throw new Error((await res.json()).detail || `HTTP ${res.status}`)
}

export interface TranslationRevision { id: string; created_at: string; action: string; target_lang: string }

export async function getTranslationActions(projectId: string, fileId: string): Promise<TranslationPreflight> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translation-actions/${encodeURIComponent(fileId)}`)
  if (!res.ok) throw new Error((await res.json()).detail || `HTTP ${res.status}`)
  return res.json()
}

export async function getTranslationRevisions(projectId: string, fileId: string): Promise<{ revisions: TranslationRevision[] }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translation-revisions/${encodeURIComponent(fileId)}`)
  if (!res.ok) throw new Error((await res.json()).detail || `HTTP ${res.status}`)
  return res.json()
}

export async function restoreTranslationRevision(projectId: string, fileId: string, revisionId: string, hash: string): Promise<void> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translation-revisions/${encodeURIComponent(fileId)}/${encodeURIComponent(revisionId)}/restore`, {
    method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ output_hash: hash }),
  })
  if (!res.ok) throw new Error((await res.json()).detail || `HTTP ${res.status}`)
}

export async function startTranslateTask(
  projectId: string,
  fileId: string,
  targetLang = '',
  enableDelta = true,
  ruleId?: string,
  chapterIndices?: number[],
  enableHumanize = false,
  mode = 'ai',
  tier = 'balanced',
  pipelinePolish = true,
  options?: TranslationActionOptions,
): Promise<{ task_id: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/start`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({
      project_id: projectId, file_id: fileId, target_lang: targetLang,
      enable_delta: enableDelta, rule_id: ruleId || '',
      chapter_indices: chapterIndices || [],
      enable_humanize: enableHumanize,
      mode: mode,
      tier: tier,
      pipeline_polish: pipelinePolish,
      ...options,
    }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

// v0.2 Phase 0: Bootstrap analysis on the opening text (1-2 chapters).
export async function startBootstrapTask(projectId: string, sourceText: string): Promise<{ task_id: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/director/bootstrap`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ source_text: sourceText }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

// ─── v0.2 Knowledge API ───────────────────────────────────────

export interface DictionaryEntry {
  id: string
  source: string
  target: string
  locked: boolean
  context: string
  category: string
  origin?: string
  confidence?: string
  added_at: string
  updated_at: string
}

export interface WikiEntry {
  id: string
  name: string
  name_variants: string[]
  gender: string
  role: string
  description: string
  relationships: Array<{ with: string; type: string; note: string }>
  speech_pattern: string
  voice_profile: string
  self_term: string
  address_default: string
  updated_at?: string
}

export interface KnowledgeVersions {
  dictionary: number
  wiki: number
  style: number
  summary: number
  kb: number
}

export async function getKnowledgeVersions(projectId: string): Promise<{ versions: KnowledgeVersions }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/versions`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getDictionary(projectId: string): Promise<{ entries: Record<string, DictionaryEntry>; version: number }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/dictionary`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getWiki(projectId: string, category: string = 'character'): Promise<{ category: string; entries: WikiEntry[] }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/wiki?category=${category}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getStyle(projectId: string): Promise<{ style: Record<string, unknown>; version: number }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/style`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function updateWikiEntry(
  projectId: string,
  category: string,
  entryId: string,
  data: Record<string, unknown>,
): Promise<{ entry: WikiEntry }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/wiki/${category}/${entryId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  if (!res.ok) { const error = await res.json().catch(() => ({})); throw new Error(error.detail || `HTTP ${res.status}`) }
  return res.json()
}

export async function addDictionaryEntry(
  projectId: string,
  entry: { source: string; target: string; category?: string; context?: string; locked?: boolean },
): Promise<{ entry: DictionaryEntry }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/dictionary`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(entry),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function updateDictionaryEntry(
  projectId: string,
  entryId: string,
  updates: Record<string, unknown>,
): Promise<{ entry: DictionaryEntry }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/dictionary/${entryId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  })
  if (!res.ok) { const error = await res.json().catch(() => ({})); throw new Error(error.detail || `HTTP ${res.status}`) }
  return res.json()
}

export async function deleteDictionaryEntry(projectId: string, entryId: string): Promise<{ deleted: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/dictionary/${entryId}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function lockDictionaryEntry(
  projectId: string,
  entryId: string,
  locked: boolean,
  expected_updated_at?: string | null,
): Promise<{ entry: DictionaryEntry }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/dictionary/${entryId}/lock`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ locked, expected_updated_at }),
  })
  if (!res.ok) { const err = await res.json().catch(() => ({})); throw new Error(err.detail || `HTTP ${res.status}`) }
  return res.json()
}

export async function addWikiEntry(
  projectId: string,
  category: string,
  entry: Record<string, unknown>,
): Promise<{ entry: WikiEntry }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/wiki/${category}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(entry),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function deleteWikiEntry(
  projectId: string,
  category: string,
  entryId: string,
): Promise<{ deleted: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/wiki/${category}/${entryId}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function addWikiRelationship(
  projectId: string,
  category: string,
  entryId: string,
  data: { with_entity: string; rel_type?: string; note?: string; expected_updated_at?: string | null },
): Promise<{ entry: WikiEntry }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/wiki/${category}/${entryId}/relationship`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  if (!res.ok) { const err = await res.json().catch(() => ({})); throw new Error(err.detail || `HTTP ${res.status}`) }
  return res.json()
}

export async function deleteWikiRelationship(
  projectId: string,
  category: string,
  entryId: string,
  withEntity: string,
  expectedUpdatedAt?: string,
): Promise<{ entry: WikiEntry }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/wiki/${category}/${entryId}/relationship/${encodeURIComponent(withEntity)}${expectedUpdatedAt ? `?expected_updated_at=${encodeURIComponent(expectedUpdatedAt)}` : ''}`, {
    method: 'DELETE',
  })
  if (!res.ok) { const err = await res.json().catch(() => ({})); throw new Error(err.detail || `HTTP ${res.status}`) }
  return res.json()
}

export async function getWorldNotes(projectId: string): Promise<{ content: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/world-notes`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function updateWorldNotes(projectId: string, content: string, expected_content?: string): Promise<{ updated: boolean; content: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/world-notes`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ content, expected_content }),
  })
  if (!res.ok) { const err = await res.json().catch(() => ({})); throw new Error(err.detail || `HTTP ${res.status}`) }
  return res.json()
}

export interface TimelineEvent {
  id: string
  title: string
  description: string
  chapter: number
  order: number
  characters: string[]
  tags: string[]
  created_at: string
  updated_at: string
}

export interface ResearchFact {
  id: string
  topic: string
  note: string
  keywords: string[]
  category: string
  created_at: string
  updated_at: string
}

export interface WorldEntry {
  id: string
  category: string
  name: string
  description: string
  rules: string[]
  keywords: string[]
  created_at: string
  updated_at: string
}

export async function getTimeline(projectId: string): Promise<{ events: TimelineEvent[] }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/timeline`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function addTimelineEvent(
  projectId: string,
  event: { title: string; description?: string; chapter?: number; order?: number; characters?: string[]; tags?: string[] },
): Promise<{ event: TimelineEvent }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/timeline`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(event),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function updateTimelineEvent(
  projectId: string,
  eventId: string,
  updates: Record<string, unknown>,
): Promise<{ event: TimelineEvent }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/timeline/${eventId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  })
  if (!res.ok) { const error = await res.json().catch(() => ({})); throw new Error(error.detail || `HTTP ${res.status}`) }
  return res.json()
}

export async function deleteTimelineEvent(projectId: string, eventId: string): Promise<{ deleted: boolean }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/timeline/${eventId}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getResearch(projectId: string): Promise<{ facts: ResearchFact[] }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/research`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function addResearchFact(
  projectId: string,
  fact: { topic: string; note?: string; keywords?: string[]; category?: string },
): Promise<{ fact: ResearchFact }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/research`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(fact),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function updateResearchFact(
  projectId: string,
  factId: string,
  updates: Record<string, unknown>,
): Promise<{ fact: ResearchFact }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/research/${factId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  })
  if (!res.ok) { const error = await res.json().catch(() => ({})); throw new Error(error.detail || `HTTP ${res.status}`) }
  return res.json()
}

export async function deleteResearchFact(projectId: string, factId: string): Promise<{ deleted: boolean }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/research/${factId}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getWorldEntries(projectId: string, category: string = 'magic_system'): Promise<{ category: string; entries: WorldEntry[] }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/world?category=${category}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function addWorldEntry(
  projectId: string,
  category: string,
  entry: { name: string; description?: string; rules?: string[]; keywords?: string[] },
): Promise<{ entry: WorldEntry }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/world/${category}`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(entry),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function updateWorldEntry(
  projectId: string,
  category: string,
  entryId: string,
  updates: Record<string, unknown>,
): Promise<{ entry: WorldEntry }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/world/${category}/${entryId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  })
  if (!res.ok) { const error = await res.json().catch(() => ({})); throw new Error(error.detail || `HTTP ${res.status}`) }
  return res.json()
}

export async function deleteWorldEntry(projectId: string, category: string, entryId: string): Promise<{ deleted: boolean }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/world/${category}/${entryId}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function updateStyle(projectId: string, updates: Record<string, unknown>): Promise<{ style: Record<string, unknown>; version: number }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/style`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getCacheStats(projectId: string): Promise<{ total_entries: number; total_size_kb: number }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/cache/stats`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function clearTranslationCache(projectId: string): Promise<{ cleared: number }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/cache/translation`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function removeStyleTag(projectId: string, tag: string): Promise<{ style: Record<string, unknown>; removed: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/knowledge/style/tags/${encodeURIComponent(tag)}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

// ─── Chapter Workspace ───────────────────────────────────────

export interface ChapterInfo {
  name: string
  index: number
  total_items: number
  done_items: number
  status: 'pending' | 'in_progress' | 'done'
  chunk_indices: number[]
}

export interface ChapterListResponse {
  chapters: ChapterInfo[]
  file_id: string
  total_chapters: number
  total_items: number
  done_items: number
}

export async function getChapters(projectId: string, fileId: string): Promise<ChapterListResponse> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/chapters/${fileId}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function replaceInTranslation(
  projectId: string,
  data: { file_id: string; find: string; replace: string; scope?: 'source' | 'target' | 'both' },
): Promise<{ count: number; replaced_items: Array<{ chunk_index: number; item_index: number }> }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/replace`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

// ─── Consistency ─────────────────────────────────────────────

export interface ConsistencyIssue {
  chunk_id: string
  issue_type: 'term' | 'naming' | 'pronoun' | 'relationship'
  severity: 'error' | 'warning'
  original: string
  expected: string
  actual: string
  suggested_fix: string
}

export async function runConsistency(
  projectId: string,
  sessionId: string,
  apply = false,
): Promise<{ issues: ConsistencyIssue[]; count: number; applied?: { invalidated_terms: string[]; dirty_chunks: string[] } }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/consistency/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ session_id: sessionId, apply }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

// ─── Console (control chatbot) ──────────────────────────────

export interface ConsoleActionResult {
  ok: boolean
  message: string
  data?: unknown
  action_id?: string
}

export interface ConsoleChatResponse {
  reply: string
  action: string | null
  result: ConsoleActionResult | null
  needs_confirm: boolean
  proposed: { action: string; params: Record<string, unknown> } | null
}

export interface ConsoleLogEntry {
  id: string
  ts: string
  action: string
  target: string
  key: string
  summary: string
  reversible: boolean
  undone: boolean
}

async function postJson<T>(url: string, body: unknown): Promise<T> {
  const res = await fetch(url, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function getConsoleConfig(projectId: string): Promise<{ provider: string; model: string; is_local: boolean }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/console/config`)
  if (!res.ok) throw new Error((await res.json()).detail || `HTTP ${res.status}`)
  return res.json()
}

export async function consoleChat(projectId: string, message: string, fileId?: string): Promise<ConsoleChatResponse> {
  return postJson(`${API_BASE}/projects/${projectId}/console/chat`, { message, file_id: fileId })
}

export async function consoleExecute(
  projectId: string,
  action: string,
  params: Record<string, unknown>,
  fileId?: string,
): Promise<{ reply: string; action: string; result: ConsoleActionResult }> {
  return postJson(`${API_BASE}/projects/${projectId}/console/execute`, { action, params, file_id: fileId })
}

export async function consoleUndo(projectId: string, actionId: string): Promise<ConsoleActionResult> {
  return postJson(`${API_BASE}/projects/${projectId}/console/undo`, { action_id: actionId })
}

export async function consoleLog(projectId: string, limit = 50): Promise<{ entries: ConsoleLogEntry[] }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/console/log?limit=${limit}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

// ─── Learning API ─────────────────────────────────────────

export interface LearnSession {
  id: string
  mode: 'monolingual' | 'bilingual'
  status: 'uploaded' | 'parsed' | 'extracting' | 'extracted' | 'reviewing' | 'applied' | 'error'
  target_lang: string
  created_at: string
  stats: Record<string, unknown>
}

export interface LearnStaging {
  session_id: string
  mode: string
  status: string
  staging: {
    terms?: Array<{ source: string; target: string; category: string; confidence?: string }>
    translation_patterns?: Array<{ source_pattern: string; target_pattern?: string; note?: string; examples?: string[] }>
    style_patterns?: Array<{ pattern: string; example: string; note: string }>
    style_observations?: Array<{ aspect: string; description: string; example?: string }>
    name_conventions?: Array<{ original_form: string; vi_form?: string; type: string }>
    phrase_conventions?: Array<{ phrase: string; context: string; note: string }>
    pronoun_patterns?: Array<{ context: string; vi_pronoun: string; note: string }>
  }
  stats: Record<string, unknown>
}

export async function uploadLearningFiles(
  projectId: string,
  files: File[],
  mode: string = 'auto',
  targetLang: string = 'vi',
  sourceLang?: string,
): Promise<{ session_id: string; mode: string; status: string; stats: Record<string, unknown> }> {
  const formData = new FormData()
  files.forEach(f => formData.append('files', f))
  formData.append('mode', mode)
  formData.append('target_lang', targetLang)
  if (sourceLang) formData.append('source_lang', sourceLang)

  const res = await fetch(`${API_BASE}/projects/${projectId}/learn/upload`, {
    method: 'POST',
    body: formData,
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function parseLearningFiles(projectId: string, sessionId: string): Promise<{ session_id: string; status: string; stats: Record<string, unknown> }> {
  return postJson(`${API_BASE}/projects/${projectId}/learn/${sessionId}/parse`, { session_id: sessionId })
}

export async function extractKnowledge(projectId: string, sessionId: string): Promise<{ session_id: string; status: string; extracted: unknown; stats: Record<string, unknown> }> {
  return postJson(`${API_BASE}/projects/${projectId}/learn/${sessionId}/extract`, { session_id: sessionId })
}

export async function reviewKnowledge(projectId: string, sessionId: string): Promise<LearnStaging> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/learn/${sessionId}/review`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function applyKnowledge(
  projectId: string,
  sessionId: string,
  selections: Record<string, number[] | 'all'>,
  confidenceThreshold: string = 'medium',
): Promise<{ session_id: string; status: string; applied: Record<string, number> }> {
  return postJson(`${API_BASE}/projects/${projectId}/learn/${sessionId}/apply`, {
    session_id: sessionId,
    selections,
    confidence_threshold: confidenceThreshold,
  })
}

export async function listLearningSessions(projectId: string): Promise<{ sessions: LearnSession[] }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/learn/sessions`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}


// ─── Global Learning API ─────────────────────────────────

export interface GlobalLearningStats {
  total_terms: number
  total_patterns: number
  total_styles: number
  total_sessions: number
  by_scope: Record<string, { terms: number; patterns: number; styles: number }>
}

export interface GlobalLearningEntry {
  id: string
  source?: string
  target?: string
  source_pattern?: string
  target_pattern?: string
  content?: string
  category?: string
  aspect?: string
  note?: string
  scope_lang: string
  scope_genre: string
  confidence?: string
  source_session?: string
  source_project?: string
  usage_count?: number
  created_at?: string
  last_verified?: string
}

export interface GlobalLearningData {
  terms: GlobalLearningEntry[]
  patterns: GlobalLearningEntry[]
  styles: GlobalLearningEntry[]
}

export interface GlobalLearningSession {
  id: string
  source_project: string
  source_lang: string
  target_lang: string
  genre: string
  translation_style: string
  terms_applied: number
  patterns_applied: number
  styles_applied: number
  applied_at: string
  status: string
}

export async function getGlobalLearning(
  scopeLang?: string,
  scopeGenre?: string,
): Promise<GlobalLearningData> {
  const params = new URLSearchParams()
  if (scopeLang) params.set('scope_lang', scopeLang)
  if (scopeGenre) params.set('scope_genre', scopeGenre)
  const qs = params.toString()
  const res = await fetch(`${API_BASE}/knowledge/global-learning${qs ? '?' + qs : ''}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getRelevantLearning(
  scopeLang: string,
  scopeGenre: string,
): Promise<GlobalLearningData> {
  const res = await fetch(`${API_BASE}/knowledge/global-learning/relevant?scope_lang=${encodeURIComponent(scopeLang)}&scope_genre=${encodeURIComponent(scopeGenre)}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getGlobalLearningStats(): Promise<GlobalLearningStats> {
  const res = await fetch(`${API_BASE}/knowledge/global-learning/stats`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function addGlobalLearningTerm(entry: Record<string, unknown>): Promise<{ id: string }> {
  return postJson(`${API_BASE}/knowledge/global-learning/terms`, entry)
}

export async function editGlobalLearningTerm(entryId: string, updates: Record<string, unknown>): Promise<{ updated: boolean }> {
  const res = await fetch(`${API_BASE}/knowledge/global-learning/terms/${entryId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function deleteGlobalLearningTerm(entryId: string): Promise<{ removed: boolean }> {
  const res = await fetch(`${API_BASE}/knowledge/global-learning/terms/${entryId}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function addGlobalLearningPattern(entry: Record<string, unknown>): Promise<{ id: string }> {
  return postJson(`${API_BASE}/knowledge/global-learning/patterns`, entry)
}

export async function editGlobalLearningPattern(entryId: string, updates: Record<string, unknown>): Promise<{ updated: boolean }> {
  const res = await fetch(`${API_BASE}/knowledge/global-learning/patterns/${entryId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function deleteGlobalLearningPattern(entryId: string): Promise<{ removed: boolean }> {
  const res = await fetch(`${API_BASE}/knowledge/global-learning/patterns/${entryId}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function addGlobalLearningStyle(entry: Record<string, unknown>): Promise<{ id: string }> {
  return postJson(`${API_BASE}/knowledge/global-learning/styles`, entry)
}

export async function editGlobalLearningStyle(entryId: string, updates: Record<string, unknown>): Promise<{ updated: boolean }> {
  const res = await fetch(`${API_BASE}/knowledge/global-learning/styles/${entryId}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(updates),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function deleteGlobalLearningStyle(entryId: string): Promise<{ removed: boolean }> {
  const res = await fetch(`${API_BASE}/knowledge/global-learning/styles/${entryId}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function listGlobalLearningSessions(): Promise<{ sessions: GlobalLearningSession[] }> {
  const res = await fetch(`${API_BASE}/knowledge/global-learning-sessions`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function deleteGlobalLearningSession(sessionId: string): Promise<{ removed: Record<string, number> }> {
  const res = await fetch(`${API_BASE}/knowledge/global-learning-sessions/${sessionId}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

// ─── KB Convention Files ───────────────────────────────────

export interface KbFileInfo {
  name: string
  label: string
  genre_match: string[]
  keywords_count: number
  has_render: boolean
}

export async function listKbFiles(): Promise<{ files: KbFileInfo[] }> {
  const res = await fetch(`${API_BASE}/knowledge/kb`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getKbFile(fileName: string): Promise<Record<string, unknown>> {
  const res = await fetch(`${API_BASE}/knowledge/kb/${fileName}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function updateKbFile(fileName: string, data: Record<string, unknown>): Promise<{ updated: boolean; file: string }> {
  const res = await fetch(`${API_BASE}/knowledge/kb/${fileName}`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(data),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

// ─── Works DB ──────────────────────────────────────────────

export interface WorkInfo {
  id: string
  titles: string[]
  type: string
  genre: string
  author: string
  origin: string
  characters_count: number
  glossary_count: number
}

export async function listWorksDb(): Promise<{ works: WorkInfo[] }> {
  const res = await fetch(`${API_BASE}/knowledge/works-db`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getWork(workId: string): Promise<Record<string, unknown>> {
  const res = await fetch(`${API_BASE}/knowledge/works-db/${workId}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

// ─── Global Console (no project needed) ────────────────────

export async function globalConsoleChat(message: string): Promise<ConsoleChatResponse> {
  const res = await fetch(`${API_BASE}/global/console/chat`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ message }),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function globalConsoleExecute(action: string, params: Record<string, unknown>): Promise<ConsoleChatResponse> {
  const res = await fetch(`${API_BASE}/global/console/execute`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action, params }),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function globalConsoleUndo(actionId: string): Promise<ConsoleChatResponse> {
  const res = await fetch(`${API_BASE}/global/console/undo`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ action_id: actionId }),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

// ─── Global Learning (no project needed) ───────────────────

export async function globalUploadLearningFile(file: File, sourceLang?: string, targetLang?: string): Promise<{ session_id: string; file_name: string; format: string }> {
  const form = new FormData()
  form.append('files', file)
  if (sourceLang) form.append('source_lang', sourceLang)
  if (targetLang) form.append('target_lang', targetLang)
  const res = await fetch(`${API_BASE}/global/learn/upload`, { method: 'POST', body: form })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function globalParseLearningFiles(sessionId: string): Promise<{ session_id: string; status: string }> {
  const res = await fetch(`${API_BASE}/global/learn/${sessionId}/parse`, { method: 'POST' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function globalExtractKnowledge(sessionId: string): Promise<{ session_id: string; status: string; stats?: Record<string, unknown> }> {
  const res = await fetch(`${API_BASE}/global/learn/${sessionId}/extract`, { method: 'POST' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function globalReviewKnowledge(sessionId: string): Promise<{ staging: LearnStaging | null }> {
  const res = await fetch(`${API_BASE}/global/learn/${sessionId}/review`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function globalApplyKnowledge(sessionId: string, selections: Record<string, unknown>): Promise<{ applied: Record<string, number> }> {
  const res = await fetch(`${API_BASE}/global/learn/${sessionId}/apply`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ selections }),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}
// --- Web Import / Crawl ---
export interface CrawlPreviewResult {
  title: string
  text_preview: string
  char_count: number
  next_url: string
  guessed: {
    content_selector: string
    title_selector: string
    next_selector: string
  }
}

export async function crawlPreview(
  projectId: string,
  body: { url: string; content_selector?: string; title_selector?: string; next_selector?: string },
): Promise<CrawlPreviewResult> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/crawl/preview`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function startCrawl(
  projectId: string,
  body: { url: string; content_selector?: string; next_selector?: string; count?: number; delay?: number },
): Promise<{ task_id: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/crawl/run`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(body),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getCrawlStatus(projectId: string, taskId: string): Promise<{
  status: string; progress: number; total: number; phase: string; step: string; result?: { file_id?: string }; error?: string
}> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/crawl/status/${taskId}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getBatchSupport(projectId: string): Promise<{ supported: boolean; provider: string; model: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/batch-support`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getTranslationTier(projectId: string): Promise<{
  tier: string
  is_local_provider: boolean
  presets: Record<string, Record<string, unknown>>
}> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/tier`)
  if (!res.ok) throw new Error('Failed to get translation tier')
  return res.json()
}

export async function setTranslationTier(projectId: string, tier: string): Promise<{
  tier: string
  config: Record<string, unknown>
}> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/tier?tier=${tier}`, { method: 'POST' })
  if (!res.ok) throw new Error('Failed to set translation tier')
  return res.json()
}
// ─── Batch Translation API ──────────────────────────────────
export async function startBatchTranslation(
  projectId: string,
  fileId: string,
  targetLang = '',
  ruleId?: string,
): Promise<{ batch_id: string; status: string; total_items: number; provider: string }> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/start-batch`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ project_id: projectId, file_id: fileId, target_lang: targetLang, rule_id: ruleId || '' }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}
export async function getBatchStatus(
  projectId: string,
  batchId: string,
): Promise<{
  batch_id: string
  status: string
  total_items: number
  completed_items: number
  failed_items: number
  provider: string
  created_at: string
  updated_at: string
  error: string
  result: Record<string, unknown>
}> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/batch-status/${batchId}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}
export async function listBatchJobs(projectId: string): Promise<{
  jobs: Array<{
    batch_id: string
    status: string
    total_items: number
    completed_items: number
    failed_items: number
    provider: string
    file_id: string
    created_at: string
    updated_at: string
    error: string
  }>
}> {
  const res = await fetch(`${API_BASE}/projects/${projectId}/translate/batch-jobs`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

// ─── Usage & Cost ───────────────────────────────────────────

export interface UsageBucket {
  input_tokens: number
  output_tokens: number
  cache_tokens: number
  estimated_input_tokens: number
  estimated_output_tokens: number
  event_count: number
  cost: number
  estimated_cost: number
  unpriced_count: number
  approximate_count: number
}

export type UsageBreakdown = Record<'cloud' | 'local' | 'unknown', UsageBucket>

export interface ProcessingTime {
  elapsed_ms: number
  run_count: number
  active_runs: number
  interrupted_runs: number
}

export interface UsageSummary {
  timing?: ProcessingTime & {
    tracking_started_at: string | null
    by_file: Record<string, ProcessingTime>
    unassigned: ProcessingTime
  }
  breakdown: UsageBreakdown
  by_file: Record<string, UsageBreakdown>
  unassigned: UsageBreakdown
  total_cost: number
  total_input_tokens: number
  total_output_tokens: number
  total_cache_tokens: number
  event_count: number
  is_local?: boolean
  by_model: Record<string, {
    input_tokens: number
    output_tokens: number
    cache_tokens: number
    cost: number
    count: number
  }>
  by_project?: Record<string, {
    input_tokens: number
    output_tokens: number
    cache_tokens: number
    cost: number
    count: number
  }>
  project_names?: Record<string, string>
  file_names?: Record<string, string>
}

export interface UsageEvent {
  ts: string
  model: string
  role: string
  project_id: string
  file_id?: string
  project_name?: string
  file_name?: string
  input_tokens: number
  output_tokens: number
  cache_tokens: number
  cost: number
  estimated: boolean
}

export interface PricingData {
  default: Record<string, { in: number; out: number; cache: number }>
  overrides: Record<string, { in: number; out: number; cache: number }>
  effective: Record<string, { in: number; out: number; cache: number }>
}

export async function getUsageSummary(projectId?: string): Promise<UsageSummary> {
  const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''
  const res = await fetch(`${API_BASE}/usage/summary${qs}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getUsageHistory(limit = 100, projectId?: string): Promise<{ events: UsageEvent[] }> {
  let qs = `?limit=${limit}`
  if (projectId) qs += `&project_id=${encodeURIComponent(projectId)}`
  const res = await fetch(`${API_BASE}/usage/history${qs}`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function getPricing(): Promise<PricingData> {
  const res = await fetch(`${API_BASE}/usage/pricing`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function updatePricing(overrides: Record<string, { in: number; out: number; cache: number }>): Promise<{ updated: boolean }> {
  const res = await fetch(`${API_BASE}/usage/pricing`, {
    method: 'PUT',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ overrides }),
  })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

export async function resetUsage(projectId?: string): Promise<{ removed: number; project_id: string }> {
  const qs = projectId ? `?project_id=${encodeURIComponent(projectId)}` : ''
  const res = await fetch(`${API_BASE}/usage${qs}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

// ─── Ephemeral Sessions (no project) ────────────────────────

export async function getSession(): Promise<{session_id: string, created_at: string, source_lang: string, target_lang: string, mode: string, has_content: boolean}> {
  const res = await fetch(`${API_BASE}/session`)
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}

export async function deleteSession(sessionId: string): Promise<{status: string}> {
  const res = await fetch(`${API_BASE}/session/${sessionId}`, { method: 'DELETE' })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}

export async function saveSessionAsProject(sessionId: string, name: string, description?: string): Promise<{status: string, project_id: string}> {
  const res = await fetch(`${API_BASE}/session/${sessionId}/save-as-project`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ name, description: description || '' }),
  })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}

// ─── VietPhrase Dictionary API ──────────────────────────────

export interface VietPhraseStatus {
  loaded: boolean
  file_exists: boolean
  file_size_mb: number
  entry_count: number
}

export async function getVietPhraseStatus(): Promise<VietPhraseStatus> {
  const res = await fetch(`${API_BASE}/vietphrase/status`)
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}

export async function downloadVietPhrase(): Promise<{ status: string }> {
  const res = await fetch(`${API_BASE}/vietphrase/download`, { method: 'POST' })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}

// ─── Instant Translate API ──────────────────────────────────

// Instant is pure MT. No quality/AI toggle.
export async function instantTranslate(params: {
  text: string
  source_lang?: string
  target_lang?: string
}): Promise<{ translation: string; backend: string; latency_ms: number }> {
  const res = await fetch(`${API_BASE}/instant-translate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}


export interface FastTranslateRequest {
  text: string
  source_lang?: string
  target_lang?: string
  project_id?: string
}

export interface FastTranslateResponse {
  translation: string
  chunks_processed: number
  latency_ms: number
  provider: string
}

export async function fastTranslate(params: FastTranslateRequest): Promise<FastTranslateResponse> {
  const res = await fetch(`${API_BASE}/fast-translate`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}


// ─── Local Engine API ──────────────────────────────────────

export interface HardwareInfo {
  llama_cpp_installed: boolean
  llama_cpp_version: string | null
  gpu_backend: string
  gpu_name: string | null
  cuda_version: string | null
  platform: string
}

export interface EngineUpdates {
  pypi_latest: string | null
  installed: string | null
  pypi_update_available: boolean
  llama_cpp_latest_tag: string | null
  llama_cpp_latest_notes: string | null
  checked_at: number
}

export interface GpuInstallResponse {
  status: string
  message?: string
  hardware?: HardwareInfo
}

export async function getHardwareInfo(): Promise<HardwareInfo> {
  const res = await fetch(`${API_BASE}/engine/hardware`)
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}

export async function getEngineUpdates(): Promise<EngineUpdates> {
  const res = await fetch(`${API_BASE}/engine/updates`)
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}

export async function installGpuEngine(): Promise<GpuInstallResponse> {
  const res = await fetch(`${API_BASE}/engine/install-gpu`, { method: 'POST' })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}

// ─── Subtitle Alignment ─────────────────────────────────────

export interface AlignEntry {
  index: number
  start: string
  end: string
  text: string
}

export interface AlignResult {
  entries: AlignEntry[]
  warnings: string[]
  strategy: string
  source_count: number
  ref_count: number
  count_matched: boolean
  output_content: string
  output_filename: string
}

export async function subtitleAlign(params: {
  sourceFile: File
  refFile: File
  strategy?: 'sequential' | 'ai'
  project_id?: string
  cross_languages?: boolean
}): Promise<AlignResult> {
  const form = new FormData()
  form.append('source_file', params.sourceFile)
  form.append('ref_file', params.refFile)
  form.append('strategy', params.strategy ?? 'sequential')
  form.append('cross_languages', params.cross_languages ? 'true' : 'false')
  if (params.project_id) form.append('project_id', params.project_id)
  const res = await fetch(`${API_BASE}/api/subtitle-align`, { method: 'POST', body: form })
  if (!res.ok) throw new Error(await res.text())
  return res.json()
}
export async function updateTermTranslation(projectId: string, file_id: string, old: string, target: string): Promise<{ count: number; undo_id: string | null }> {
  const res = await fetch(`${API_BASE}/projects/${encodeURIComponent(projectId)}/term-replacement`, { method: 'POST', headers: { 'Content-Type': 'application/json' }, body: JSON.stringify({ file_id, old, new: target }) })
  if (!res.ok) { const err = await res.json().catch(() => ({})); throw new Error(err.detail || `HTTP ${res.status}`) }
  return res.json()
}
export async function undoTermTranslation(projectId: string, undoId: string): Promise<void> {
  const res = await fetch(`${API_BASE}/projects/${encodeURIComponent(projectId)}/term-replacement/${encodeURIComponent(undoId)}/undo`, { method: 'POST' })
  if (!res.ok) { const err = await res.json().catch(() => ({})); throw new Error(err.detail || `HTTP ${res.status}`) }
}

// ─── Instant Image OCR ──────────────────────────────────────

export interface OcrImageResult {
  text: string
  lines: string[]
  engine: string
  char_count: number
  latency_ms: number
}

export async function ocrImage(imageBase64: string, filename?: string): Promise<OcrImageResult> {
  const res = await fetch(`${API_BASE}/ocr/image`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ image_base64: imageBase64, filename }),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

// ─── Batch Folder Import / Export (1.2) ─────────────────────

export interface FolderImportResult {
  imported: { file_id: string; relative_path: string; chunks: number; format: string }[]
  skipped: { path: string; reason: string }[]
  total_imported: number
  total_chunks: number
}

export async function importFolder(
  projectId: string,
  params: { folder_path?: string; recursive?: boolean; files?: { relative_path: string; content: string }[] },
): Promise<FolderImportResult> {
  const res = await fetch(`${API_BASE}/projects/${encodeURIComponent(projectId)}/import-folder`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export interface FolderExportResult {
  exported_count: number
  output_dir: string
  files: { file_id: string; output_path: string; relative_path: string; format: string }[]
}

export async function exportFolder(
  projectId: string,
  params: { format?: string; mode?: 'translation_only' | 'bilingual'; output_dir?: string } = {},
): Promise<FolderExportResult> {
  const res = await fetch(`${API_BASE}/projects/${encodeURIComponent(projectId)}/export-folder`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

// ─── 1-Click Local AI Auto-Detect (1.3) ─────────────────────

export interface LocalProviderDiscovery {
  ollama: { running: boolean; base_url: string; models: { id: string; size_gb: number | null }[] }
  lmstudio: { running: boolean; base_url: string; models: { id: string; size_gb: number | null }[] }
  total_models: number
}

export async function discoverLocalProviders(): Promise<LocalProviderDiscovery> {
  const res = await fetch(`${API_BASE}/providers/discover-local`)
  if (!res.ok) throw new Error(`HTTP ${res.status}`)
  return res.json()
}

// ─── Live Screen Region OCR (2.2) & Whisper Media ASR (2.3) ─

export interface ScreenOcrResult {
  text: string
  translation: string
  ocr_engine: string
  translate_backend: string
  latency_ms: number
}

export async function ocrScreenRegion(params: {
  x: number
  y: number
  width: number
  height: number
  translate?: boolean
  mode?: 'instant' | 'fast'
  source_lang?: string
  target_lang?: string
}): Promise<ScreenOcrResult> {
  const res = await fetch(`${API_BASE}/ocr/screen-region`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function transcribeMedia(
  projectId: string,
  params: { file_path: string; language?: string; backend?: 'auto' | 'local' | 'api' },
): Promise<ImportResult & { asr_backend: string }> {
  const res = await fetch(`${API_BASE}/projects/${encodeURIComponent(projectId)}/transcribe-media`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

// ─── Glossary CSV / TSV / JSON Import & Export (2A) ─────────

export async function exportGlossary(
  projectId: string,
  format: 'csv' | 'tsv' | 'json' = 'csv',
): Promise<{ format: string; count: number; content: string }> {
  const res = await fetch(`${API_BASE}/projects/${encodeURIComponent(projectId)}/dictionary/export?format=${format}`)
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

export async function importGlossary(
  projectId: string,
  params: { content: string; format?: 'auto' | 'csv' | 'tsv' | 'json'; lock_imported?: boolean },
): Promise<{ added: number; updated: number; total_parsed: number }> {
  const res = await fetch(`${API_BASE}/projects/${encodeURIComponent(projectId)}/dictionary/import`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(params),
  })
  if (!res.ok) {
    const err = await res.json().catch(() => ({ detail: res.statusText }))
    throw new Error(err.detail || `HTTP ${res.status}`)
  }
  return res.json()
}

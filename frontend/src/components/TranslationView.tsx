/**
 * TranslationView — Main project translation workspace (extracted from App.tsx).
 */
import { useEffect, useState, useCallback, useRef, useMemo } from 'react'
import { useAppStore } from '../stores/app'
import { wsService } from '../services/websocket'
import {
  importFile,
  importFileByPath,
  importFolder,
  exportFolder,
  transcribeMedia,
  pasteText,
  listSourceFiles,
  getChunks,
  listSessions,
  getDirectorStatus,
  pauseTranslation,
  discardTranslation,
  resumeTranslation,
  getTranslationStatus,
  getTranslationProgress,
  getTranslatedOutput,
  replaceInTranslation,
  exportTranslation,
  startAnalyzeTask,
  startBootstrapTask,
  startTranslateTask,
  startBatchTranslation,
  getBatchStatus,
  getBatchSupport,
  listBatchJobs,
  startMultiTranslate,
  resumeMultiTranslate,
  discardMultiTranslate,
  runConsistency,
  getTaskStatus,
  readMemoryFile,
  updateProject,
  getProject,
  listProjects,
  detectLanguage,
  listLanguages,
  updateChunkItems,
  addDictionaryEntry,
  fastTranslate,
  getCostEstimate,
  getTranslationActions,
  previewReviewSelection,
  type ProjectData,
  type SourceFileInfo,
  type ChunkData,
  type ChunkItem,
  type DirectorAnalyzeResult,
  type TranslationResult,
  type ExportResult,
  type LanguageInfo,
  type CostEstimate,
  type TranslationActionOptions,
  type BookStructureOptions,
} from '../services/api'
import { getDesktopAdapter, readImportFile } from '../adapters/desktop'
import WebImportDialog from './WebImportDialog'
import ChunkPageEditor from './ChunkPageEditor'
import { useEditQueue } from '../hooks/useEditQueue'
import ResumeDialog from './ResumeDialog'
import TranslationActionDialog from './TranslationActionDialog'
import TranslationReviewFindings from './TranslationReviewFindings'
import DocxParagraphPreview from './DocxParagraphPreview'
import StoryKnowledgeDialog from './StoryKnowledgeDialog'
import UsageCostPanel from './UsageCostPanel'
import { useToast } from './Toast'
import { ImportExportDialog } from './ImportExportDialog'
import { Icons, Badge, StatusDot, ProgressBar } from './Icons'
import { MayaChan } from './Characters'
import { FloatingBusyCard, type BusyCardState } from './FloatingBusyCard'
import { notifyEvent } from '../utils/notifier'
import QaReviewPanel from './QaReviewPanel'
import {
  formatDuration,
  estimateModeSeconds,
  computeLiveEta,
  scanTranslationQa,
  type QaIssue,
} from '../utils/translationQa'
import { SegmentedControl, Notice } from './ui'
import { useI18n } from '../hooks/useI18n'

// ─── Translation View ───────────────────────────────────────

function hasUsefulMemoryContent(_type: string, content: string): boolean {
  const lines = content.split(/\r?\n/).map((line) => line.trim()).filter((line) => line && !line.startsWith('#'))
  return lines.length > 0
}

function localizeTaskStep(raw: string, t: (key: string, fallback?: string) => string): string {
  const s = (raw || '').trim()
  if (!s) return ''
  const lower = s.toLowerCase()
  const chunkMatch = s.match(/^Chunk\s+(\d+\/\d+)$/i)
  if (chunkMatch) return `${t('task.chunkProgress', 'Đoạn')} ${chunkMatch[1]}`
  if (lower.startsWith('translating + polishing')) return t('task.translatingPolish', 'Đang dịch + trau chuốt…')
  if (lower.startsWith('translating') || lower === 'translating') return t('task.translating', 'Đang dịch…')
  if (lower.startsWith('merging') || lower === 'merging') return t('task.mergingPolish', 'Đang ghép bản trau chuốt…')
  if (lower.startsWith('checking consistency') || lower === 'consistency') return t('task.consistency', 'Đang kiểm tra nhất quán…')
  if (lower.startsWith('polishing') || lower === 'humanize') return t('task.polishing', 'Đang trau chuốt câu văn…')
  if (lower.startsWith('bootstrap') || lower.includes('analyzing') || lower.includes('extracting')) return t('task.bootstrapping', 'Đang phân tích ngữ cảnh truyện…')
  if (lower.startsWith('preparing')) return t('task.preparing', 'Đang chuẩn bị…')
  return s
}

export default function TranslationView({ project }: { project: ProjectData }) {
  const [importing, setImporting] = useState(false)
  const [exportingFolder, setExportingFolder] = useState(false)
  const [analyzeResult, setAnalyzeResult] = useState<DirectorAnalyzeResult | null>(null)
  const [translationResult, setTranslationResult] = useState<TranslationResult | null>(null)
  const [taskProgress, setTaskProgress] = useState<{ id: string; phase: string; done: number; total: number } | null>(null)
  const [translatedChunks, setTranslatedChunks] = useState<Map<number, ChunkItem[]>>(new Map())
  const [error, setError] = useState('')
  const [detectingLang, setDetectingLang] = useState(false)
  const [targetLang, setTargetLang] = useState<string>(project.target_lang || 'vi')
  const [languages, setLanguages] = useState<LanguageInfo[]>([])
  // v0.2: learn new knowledge after each chunk (Director Delta). Default on.
  const [enableDelta, setEnableDelta] = useState(true)
  // Humanizer pass after translation (extra AI pass → +token/+time; default off, opt-in)
  const [enableHumanize, setEnableHumanize] = useState(false)
  const [enableBatch, setEnableBatch] = useState(false)
  const [activeBatchId, setActiveBatchId] = useState<string | null>(null)
  const [batchSupported, setBatchSupported] = useState<boolean | null>(null)
  const [batchSupportReason, setBatchSupportReason] = useState('')
  const [batchPolling, setBatchPolling] = useState(false)
  const [consistencyIssues, setConsistencyIssues] = useState<import('../services/api').ConsistencyIssue[] | null>(null)
  const [checkingConsistency, setCheckingConsistency] = useState(false)
  // Inline editing
  const editQueue = useEditQueue()
  const [showFindReplace, setShowFindReplace] = useState(false)
  const [findText, setFindText] = useState('')
  const [replaceText, setReplaceText] = useState('')
  const [replacingText, setReplacingText] = useState(false)
  const [showQuickLock, setShowQuickLock] = useState(false)
  const [showQaPanel, setShowQaPanel] = useState(false)
  const [lockSource, setLockSource] = useState('')
  const [lockTarget, setLockTarget] = useState('')
  const [lockingTerm, setLockingTerm] = useState(false)
  const [busyCard, setBusyCard] = useState<BusyCardState | null>(null)
  const busyTimerRef = useRef<number | null>(null)
  const showBusyCard = useCallback((next: BusyCardState | null, autoDismissMs?: number) => {
    if (busyTimerRef.current) {
      window.clearTimeout(busyTimerRef.current)
      busyTimerRef.current = null
    }
    setBusyCard(next)
    if (next && autoDismissMs) {
      busyTimerRef.current = window.setTimeout(() => {
        setBusyCard(null)
        busyTimerRef.current = null
      }, autoDismissMs)
    }
  }, [])
  const [selectionPopover, setSelectionPopover] = useState<{
    text: string
    pane: 'source' | 'target'
    x: number
    y: number
  } | null>(null)
  const handlePaneSelection = useCallback((pane: 'source' | 'target', e: React.MouseEvent) => {
    const activeEl = document.activeElement
    let selected = ''
    if (activeEl instanceof HTMLTextAreaElement || activeEl instanceof HTMLInputElement) {
      const s = activeEl.selectionStart ?? 0
      const end = activeEl.selectionEnd ?? 0
      if (end > s) selected = activeEl.value.slice(s, end).trim()
    } else {
      selected = (window.getSelection()?.toString() || '').trim()
    }
    if (selected.length >= 2 && selected.length <= 80 && !selected.includes('\n')) {
      const x = Math.min(Math.max(e.clientX, 130), window.innerWidth - 150)
      const y = Math.max(e.clientY - 46, 16)
      setSelectionPopover({ text: selected, pane, x, y })
    } else {
      setSelectionPopover(null)
    }
  }, [])
  const [previewingChunk, setPreviewingChunk] = useState(false)
  const [viewMode, setViewMode] = useState<'split' | 'source' | 'target'>('split')
  const [translationMode, setTranslationMode] = useState<'ai' | 'fast' | 'instant'>('ai')
  const [aiTier, setAiTier] = useState<'fast' | 'balanced' | 'quality'>('balanced')

  // Chapter selection
  const [selectedChapters, setSelectedChapters] = useState<Set<number>>(new Set())

  // Multi-file selection & translation — selectedFileIds and multiTranslateTaskId
  // live in the Zustand store so they reset on project switch (see app.ts).
  // multiFileResults is UI-only poll state, kept local.
  const selectedFileIds = useAppStore((s) => s.selectedFileIds)
  const setSelectedFileIds = useAppStore((s) => s.setSelectedFileIds)
  const multiTranslateTaskId = useAppStore((s) => s.multiTranslateTaskId)
  const setMultiTranslateTaskId = useAppStore((s) => s.setMultiTranslateTaskId)
  const [multiFileResults, setMultiFileResults] = useState<Record<string, { status: string; progress: number }> | null>(null)
  const [multiCurrentFileId, setMultiCurrentFileId] = useState<string | null>(null)
  const [chapters, setChapters] = useState<Array<{ idx: number; name: string; count: number }>>([])
  const [estimate, setEstimate] = useState<import('../services/api').CostEstimate | null>(null)

  // Pause/resume state
  const [isPaused, setIsPaused] = useState(false)
  const [showResumeDialog, setShowResumeDialog] = useState(false)

  // Re-translate confirmation
  const [showReTranslateDialog, setShowReTranslateDialog] = useState(false)
  const [reviewRunId, setReviewRunId] = useState<string | null>(null)
  const [showStoryKnowledge, setShowStoryKnowledge] = useState(false)
  const [retryReviewRunId, setRetryReviewRunId] = useState<string | undefined>()
  const pendingTranslateChapters = useRef<number[] | undefined>(undefined)

  // Paste text
  const [pasteOpen, setPasteOpen] = useState(false)
  const [pasteContent, setPasteContent] = useState('')
  const [pasteTitle, setPasteTitle] = useState('')
  const [pasting, setPasting] = useState(false)
  const [webImportOpen, setWebImportOpen] = useState(false)
  // Elapsed translation time (seconds) — persisted via localStorage across app restarts
  const [elapsedSec, setElapsedSec] = useState(0)
  const elapsedRef = useRef(0)
  // Baseline for accurate live ETA (handles Resume cleanly without paused-time skew)
  const etaBaseRef = useRef<{ taskId: string | null; startDone: number; startElapsed: number }>({
    taskId: null,
    startDone: 0,
    startElapsed: 0,
  })
  const startTimeRef = useRef<number | null>(null)
  const {
    setDirectorStatus, setTranslatorStatus, addActivityEntry, setCurrentProject,
    setActiveAnalyzeTaskId, setActiveTranslateTaskId,
    activeAnalyzeTaskId, activeTranslateTaskId,
    activeFileId, setActiveFileId,
    activeRuleId,
    sourceFiles, setSourceFiles,
    chunks, setChunks,
    activeChunkIdx, setActiveChunkIdx,
    directorConnected, setDirectorConnected,
    analyzeComplete, setAnalyzeComplete,
    bootstrapStats, setBootstrapStats,
    translateStep, setTranslateStep,
    estimateRefresh,
  } = useAppStore()
  const timeKey = `translate_elapsed_${project.id}_${activeFileId || ''}`
  // Restore saved elapsed time on mount
  useEffect(() => {
    const saved = localStorage.getItem(timeKey)
    if (saved) {
      const val = parseInt(saved, 10)
      if (!isNaN(val)) {
        elapsedRef.current = val
        setElapsedSec(val)
      }
    }
  }, [timeKey])
  // Save elapsed time to localStorage periodically
  useEffect(() => {
    if (elapsedSec > 0) {
      localStorage.setItem(timeKey, String(elapsedSec))
    }
  }, [elapsedSec, timeKey])

  // Global keyboard shortcuts: Alt+Left/Right = prev/next chunk, Ctrl+F = Find & Replace
  useEffect(() => {
    const onKeyDown = (e: KeyboardEvent) => {
      if (e.altKey && e.key === 'ArrowLeft') {
        e.preventDefault()
        setActiveChunkIdx(Math.max(0, activeChunkIdx - 1))
      } else if (e.altKey && e.key === 'ArrowRight') {
        e.preventDefault()
        setActiveChunkIdx(Math.min(Math.max(0, chunks.length - 1), activeChunkIdx + 1))
      } else if ((e.ctrlKey || e.metaKey) && e.key.toLowerCase() === 'f' && activeFileId) {
        e.preventDefault()
        setShowFindReplace((v) => !v)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [activeChunkIdx, chunks.length, activeFileId, setActiveChunkIdx])
  const analyzing = !!activeAnalyzeTaskId
  const translating = !!activeTranslateTaskId
  const { t } = useI18n()
  const adapter = getDesktopAdapter()
  const selectedSourceFile = activeFileId
    ? sourceFiles.find((f) => f.name.startsWith(`${activeFileId}_`) || f.name.startsWith(activeFileId))
    : undefined

  // Toast notifications for this view
  const { toast } = useToast()

  // Load language list for target lang picker
  useEffect(() => {
    listLanguages().then(setLanguages).catch(() => {})
  }, [])

  // Load source files on mount (persists in store across tab switches)
  useEffect(() => {
    if (sourceFiles.length === 0) {
      listSourceFiles(project.id)
        .then(setSourceFiles)
        .catch(() => {})
    }

    // Check Director AI
    getDirectorStatus(project.id)
      .then((s) => setDirectorConnected(s.connected))
      .catch(() => {})
  }, [project.id])
  // Check batch API support for current provider
  useEffect(() => {
    if (!project.id) return
    getBatchSupport(project.id)
      .then((s) => {
        setBatchSupported(s.supported)
        if (!s.supported) {
          setBatchSupportReason(`${s.provider} (${s.model}) does not support batch API`)
          setEnableBatch(false)
        }
      })
      .catch(() => setBatchSupported(false))
  }, [project.id])
  // Resume polling any in-progress batch job for this file (survives app restart)
  useEffect(() => {
    if (!project.id || !activeFileId) return
    listBatchJobs(project.id)
      .then((data) => {
        const running = data.jobs.find((j) => j.file_id === activeFileId && j.status === 'in_progress')
        if (running) {
          setActiveBatchId(running.batch_id)
          setBatchPolling(true)
        } else {
          // No running job for this file — clear any stale batch state
          setActiveBatchId(null)
          setBatchPolling(false)
        }
      })
      .catch(() => {})
  }, [project.id, activeFileId])

  // Auto-detect if project has already been analyzed
  // Priority: memory files (primary) > completed sessions (fallback)
  // analyzeComplete resets on page reload but memory files persist on disk
  useEffect(() => {
    if (sourceFiles.length > 0 && !analyzeComplete && !analyzing && !activeAnalyzeTaskId) {
      const checkMemory = async () => {
        try {
          const types = ['glossary', 'characters', 'relationship', 'summaries']
          const results = await Promise.all(
            types.map(async (type) => {
              try {
                const data = await readMemoryFile(project.id, type)
                return hasUsefulMemoryContent(type, data.content)
              } catch {
                return false
              }
            }),
          )
          if (results.some(Boolean)) {
            setAnalyzeComplete(true)
            return
          }
        } catch {
          // fall through to session check
        }

        // Fallback: check translation sessions
        try {
          const sessions = await listSessions(project.id)
          const hasCompletedSession = sessions.some((s: any) => s.status === 'completed')
          if (hasCompletedSession || sessions.length > 0) {
            setAnalyzeComplete(true)
          }
        } catch {
          // If we can't check anything, don't assume analysis was done
        }
      }
      checkMemory()
    }
  }, [sourceFiles.length, analyzeComplete, analyzing, activeAnalyzeTaskId, project.id])

  // Re-load chunks when activeFileId is set but chunks are empty (tab switch recovery)
  useEffect(() => {
    if (activeFileId && chunks.length === 0) {
      getChunks(project.id, activeFileId)
        .then((data) => {
          setChunks(data.chunks)
          setActiveChunkIdx(0)
        })
        .catch(() => {})
    }
  }, [activeFileId, project.id])

  // Auto-detect source language from first chunk content
  const detectSourceLang = useCallback(async () => {
    const chunk = chunks[activeChunkIdx]
    if (!chunk || !chunk.items?.length) return
    setDetectingLang(true)
    try {
      // Take first few items' text
      const sample = chunk.items.slice(0, 5).map((i: ChunkItem) => i.text).join('\n')
      const result = await detectLanguage(sample)
      if (result.detected) {
        // Update project source lang
        await updateProject(project.id, { source_lang: result.detected })
        setCurrentProject((prev: ProjectData | null) => prev ? { ...prev, source_lang: result.detected as string } : null)
      }
    } catch { /* ignore */ }
    finally { setDetectingLang(false) }
  }, [project.id, activeChunkIdx, chunks])

  // Load chunks when a file is selected
  const selectFile = useCallback(async (file: SourceFileInfo) => {
    try {
      const fileId = file.name.split('_')[0]
      if (!fileId || fileId === file.name) {
        setError('Invalid file format - re-import the file')
        return
      }
      const data = await getChunks(project.id, fileId)
      setActiveFileId(fileId)
      setSelectedChapters(new Set())
      setChunks(data.chunks)
      setActiveChunkIdx(0)
      setError('')
    } catch {
      setError('Cannot load chunks for this file. It may have been imported with an older version. Try re-importing.')
    }
  }, [project.id])

  // If the project has exactly one imported file and nothing is active yet,
  // auto-load it so reopened projects are immediately usable.
  useEffect(() => {
    if (!activeFileId && sourceFiles.length === 1 && chunks.length === 0) {
      void selectFile(sourceFiles[0])
    }
  }, [activeFileId, sourceFiles, chunks.length, selectFile])

  // Extract chapter info from chunks
  useEffect(() => {
    if (chunks.length === 0) return
    const seen = new Map<number, { name: string; count: number }>()
    for (const ch of chunks) {
      const ctx = (ch as any).context || {}
      let chNum: number = (ch as any).chunk_index + 1
      let chName = ''
      const rawChapter = ctx.chapter || (ch.items?.[0] as any)?.chapter || ''
      if (typeof rawChapter === 'number') {
        chNum = rawChapter
        chName = `Chapter ${rawChapter}`
      } else if (typeof rawChapter === 'string') {
        chName = rawChapter
        const m = rawChapter.match(/(\d+)/)
        if (m) chNum = parseInt(m[1])
      }
      const existing = seen.get(chNum)
      if (existing) {
        existing.count++
      } else {
        seen.set(chNum, { name: chName || `Chapter ${chNum}`, count: 1 })
      }
    }
    const chList = Array.from(seen.entries())
      .map(([idx, info]) => ({ idx, name: info.name, count: info.count }))
      .sort((a, b) => a.idx - b.idx)
    setChapters(chList)
  }, [chunks])

  // Source word count (for estimate display)
  const sourceWordCount = useMemo(() => {
    let count = 0
    const srcLang = (project as any).source_lang || ''
    const isCjk = ['ja', 'zh', 'ko', 'cmn', 'yue'].includes(srcLang.toLowerCase())
    for (const chunk of chunks) {
      for (const item of chunk.items) {
        const text = item.text || ''
        if (!text) continue
        if (isCjk) count += [...text].length
        else count += text.split(/\s+/).filter(Boolean).length
      }
    }
    return count
  }, [chunks, (project as any).source_lang])
  const [estimating, setEstimating] = useState(false)

  // Memoize 0-cost QA scan so large books (300+ chunks) never re-scan on unrelated renders
  const qaIssues = useMemo(
    () => (translatedChunks.size > 0 ? scanTranslationQa(chunks, translatedChunks, targetLang) : []),
    [chunks, translatedChunks, targetLang],
  )

  const handleEstimate = useCallback(async () => {
    if (!activeFileId || estimating) return
    setEstimating(true)
    setEstimate(null)
    try {
      const result = await getCostEstimate(project.id, activeFileId)
      setEstimate(result)
    } catch { toast.error('Estimate failed', 'Could not calculate cost estimate') }
    finally { setEstimating(false) }
  }, [project.id, activeFileId, estimating])

  // Cost estimate control — rendered in idle AND paused/running states so the
  // price can always be checked (e.g. after pausing to decide whether to go on).
  const estimateControl = (
    <div className="flex items-center gap-2">
      <button
        onClick={handleEstimate}
        disabled={estimating || !activeFileId}
        className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-surface-alt border border-line hover:border-accent/40 text-muted hover:text-ink text-[11px] font-medium transition-colors disabled:opacity-40"
        title={t('estimate.note')}
      >
        {estimating ? (
          <Icons.Loader size={11} className="animate-spin" />
        ) : (
          <svg width="11" height="11" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <line x1="12" y1="20" x2="12" y2="10" /><line x1="18" y1="20" x2="18" y2="4" /><line x1="6" y1="20" x2="6" y2="16" />
          </svg>
        )}
        {t('estimate.action')}
      </button>
      {estimate && estimate.num_chunks > 0 && (() => {
        const estSec = enableBatch
          ? null
          : estimateModeSeconds(estimate.num_chunks, translationMode, enableHumanize)
        const vndHigh = estimate.cost_high > 0 ? Math.round(estimate.cost_high * 25500) : 0
        const modeBreakdown = [
          `Instant (0đ): ~${formatDuration(estimateModeSeconds(estimate.num_chunks, 'instant'))}`,
          `Quick AI: ~${formatDuration(estimateModeSeconds(estimate.num_chunks, 'fast'))}`,
          `Story AI: ~${formatDuration(estimateModeSeconds(estimate.num_chunks, 'ai', enableHumanize))}`,
          `Batch (-50%): ~15–60m`,
        ].join(' | ')
        return (
          <span
            className="text-[11px] text-muted flex items-center gap-1.5 flex-wrap"
            title={modeBreakdown}
          >
            {translationMode === 'instant' ? (
              <span className="text-emerald-400 font-medium">0đ</span>
            ) : !estimate.has_model ? (
              t('estimate.unknownModel')
            ) : estimate.is_free ? (
              t('estimate.free')
            ) : estimate.cost_high > 0 ? (
              <span className="text-emerald-400 font-medium">
                ≈ ${estimate.cost_low}–${estimate.cost_high}
                {vndHigh > 0 ? ` (~${vndHigh.toLocaleString()}₫)` : ''}
              </span>
            ) : (
              t('estimate.unknownPricing')
            )}
            <span className="text-muted/70">
              · {enableBatch ? '~15–60m (Batch)' : `~${formatDuration(estSec ?? 0)}`}
            </span>
            {estimate.has_model && (
              <span className="text-muted/60">
                · {(estimate.source_tokens / 1000).toFixed(1)}k tok · {estimate.num_chunks} {t('estimate.chunks')}
              </span>
            )}
          </span>
        )
      })()}
    </div>
  )

  const importBusy = useRef(false)
  const [draggingFile, setDraggingFile] = useState(false)

  const importOne = useCallback(async (file: { name: string; content?: string; filePath?: string }) => {
      const result = file.filePath
        ? await importFileByPath(project.id, file.filePath)
        : await importFile(project.id, file.name, file.content || '')
      toast.success(`Imported ${result.original_name}`, `${result.chunks.total_chunks} chunks`)
      addActivityEntry({ type: 'import', message: `Imported ${result.original_name}`, detail: `${result.chunks.total_chunks} chunks` })
      // Refresh file list
      const files = await listSourceFiles(project.id)
      setSourceFiles(files)
      // Auto-select the newly imported file
      const newFile = files.find((f) => f.name.startsWith(result.file_id))
      if (newFile) {
        await selectFile(newFile)
      }
      // Refresh project metadata in case cover & synopsis were auto-extracted
      getProject(project.id).then((fresh) => {
        useAppStore.getState().setCurrentProject(fresh)
        listProjects().then((all) => useAppStore.getState().setProjects(all)).catch(() => {})
      }).catch(() => {})
  }, [project.id, selectFile, toast, addActivityEntry, setSourceFiles])

  const handleImportFromDialog = useCallback(async (file: { name: string; content?: string; filePath?: string }) => {
    if (importBusy.current) throw new Error('Import already in progress')
    importBusy.current = true
    setImporting(true)
    setError('')
    showBusyCard({
      mood: 'reading',
      title: t('maya.importingTitle', 'Maya-san đang đọc & tách đoạn tệp…'),
      detail: file.name,
      spinning: true,
    })
    try {
      await importOne(file)
      showBusyCard({
        mood: 'celebrate',
        title: t('maya.importDone', 'Đã nhập tệp xong rồi~'),
        detail: file.name,
      }, 3500)
    } catch (error) {
      const msg = error instanceof Error ? error.message : 'Import failed'
      setError(msg)
      showBusyCard({
        mood: 'error',
        title: t('maya.importFail', 'Nhập tệp thất bại'),
        detail: msg,
      }, 5000)
      throw error
    } finally {
      importBusy.current = false
      setImporting(false)
    }
  }, [importOne, showBusyCard, t])

  const handleImport = useCallback(async () => {
    // Electron fast path: pass native file_path directly to backend (zero Base64 / IPC copy)
    const nativePath = await adapter.selectFilePath?.()
    if (nativePath) {
      const name = nativePath.split(/[\\/]/).pop() || nativePath
      try { await handleImportFromDialog({ name, filePath: nativePath }) } catch { /* handler reports the error */ }
      return
    }
    const file = await adapter.openFileDialog?.()
    if (file) {
      try { await handleImportFromDialog(file) } catch { /* handler reports the error */ }
    }
  }, [adapter, handleImportFromDialog])

  const handleFileDrop = async (event: React.DragEvent) => {
    if (!event.dataTransfer.types.includes('Files')) return
    event.preventDefault()
    event.stopPropagation()
    setDraggingFile(false)
    if (importBusy.current || importing) return
    importBusy.current = true
    setImporting(true)
    setError('')
    const failures: string[] = []
    try {
      for (const file of Array.from(event.dataTransfer.files)) {
        try {
          await importOne(await readImportFile(file))
        } catch (error) {
          failures.push(`${file.name}: ${error instanceof Error ? error.message : 'Import failed'}`)
        }
      }
    } finally {
      importBusy.current = false
      setImporting(false)
      if (failures.length) setError(failures.join('; '))
    }
  }

  // Paste text handler
  const handlePaste = useCallback(async () => {
    const text = pasteContent.trim()
    if (!text) return
    setPasting(true)
    setError('')
    try {
      const result = await pasteText(project.id, text, pasteTitle.trim() || undefined)
      toast.success(`Pasted "${result.original_name}"`, `${result.parsed?.char_count || text.length} chars, ${result.chunks?.total_chunks || '?'} chunks`)
      addActivityEntry({ type: 'import', message: `Pasted ${result.original_name}`, detail: `${result.chunks?.total_chunks || '?'} chunks` })
      // Refresh file list
      const files = await listSourceFiles(project.id)
      setSourceFiles(files)
      // Auto-select the newly created file
      const newFile = files.find((f) => f.name.startsWith(result.file_id))
      if (newFile) {
        await selectFile(newFile)
      }
      // Reset paste UI
      setPasteContent('')
      setPasteTitle('')
      setPasteOpen(false)
    } catch (e: any) {
      setError(e.message || 'Paste failed')
    } finally {
      setPasting(false)
    }
  }, [project.id, pasteContent, pasteTitle, selectFile, setSourceFiles, addActivityEntry, toast])

  // v0.2 Phase 0: Bootstrap — read the opening text (first chunks) and extract
  // initial dictionary/wiki/style. Fast, optional; knowledge grows during delta.
  const handleBootstrap = useCallback(async () => {
    if (!activeFileId || activeAnalyzeTaskId) return
    setBootstrapStats(null)
    setError('')
    setDirectorStatus('working')
    setAnalyzeComplete(false)
    try {
      // Build source text from the first few chunks (cap ~6000 chars)
      const sample: string[] = []
      let total = 0
      for (const ch of chunks.slice(0, 4)) {
        for (const it of (ch.items || [])) {
          const txt = (it as ChunkItem).text || ''
          if (txt) { sample.push(txt); total += txt.length }
          if (total >= 6000) break
        }
        if (total >= 6000) break
      }
      const sourceText = sample.join('\n')
      if (!sourceText.trim()) {
        setError('No text to bootstrap. Import a file first.')
        setDirectorStatus('idle')
        return
      }
      const { task_id } = await startBootstrapTask(project.id, sourceText)
      setActiveAnalyzeTaskId(task_id)
      toast.info('Bootstrap started', `task ${task_id}`)
      addActivityEntry({ type: 'analyze', message: 'Bootstrap analysis started', detail: `task ${task_id}` })
    } catch (e: any) {
      toast.error('Bootstrap failed', e.message)
      setError(e.message || 'Bootstrap failed')
      setDirectorStatus('error')
    }
  }, [project.id, activeFileId, activeAnalyzeTaskId, chunks, setDirectorStatus, setActiveAnalyzeTaskId, addActivityEntry, setAnalyzeComplete])

  // Change target language — stop any in-progress translation and clear state
  const handleTargetLangChange = useCallback(async (lang: string) => {
    if (lang === targetLang) return
    // Stop running translation first to avoid stale task/file race
    if (translating) {
      try { await pauseTranslation(project.id) } catch { /* ignore */ }
      setActiveTranslateTaskId(null)
      setTranslatorStatus('idle')
    }
    try {
      await updateProject(project.id, { target_lang: lang })
      setCurrentProject((prev: ProjectData | null) => prev ? { ...prev, target_lang: lang } : prev)
    } catch { /* ignore persistence error */ }
    setTargetLang(lang)
    setTranslatedChunks(new Map())
    setTranslationResult(null)
    setConsistencyIssues(null)
    addActivityEntry({ type: 'system', message: `Target language changed to ${lang.toUpperCase()}. Click Translate All to re-translate.` })
  }, [targetLang, translating, project.id, setActiveTranslateTaskId, setTranslatorStatus, addActivityEntry, setCurrentProject])

  // Pause running translation
  const handlePauseTranslation = useCallback(async () => {
    try {
      const result = await pauseTranslation(project.id)
      if (result.paused) {
        setIsPaused(true)
        addActivityEntry({ type: 'system', message: 'Translation paused' })
      }
    } catch { /* ignore */ }
  }, [project.id, addActivityEntry])

  // Resume paused translation
  const handleResumeTranslation = useCallback(async () => {
    if (!activeFileId) return
    setIsPaused(false)
    setTranslatorStatus('working')
    const chapIndices = selectedChapters.size > 0 ? Array.from(selectedChapters) : []
    try {
      const { task_id } = await resumeTranslation(project.id, activeFileId, chapIndices.length > 0 ? chapIndices : undefined)
      setActiveTranslateTaskId(task_id)
      toast.info('Translation resumed')
      addActivityEntry({ type: 'system', message: 'Translation resumed' })
    } catch (e: any) {
      toast.error('Resume failed', e.message)
      setError(e.message || 'Resume failed')
      setTranslatorStatus('idle')
    }
  }, [project.id, activeFileId, selectedChapters, setActiveTranslateTaskId, setTranslatorStatus, addActivityEntry])

  // Stop/cancel running translation — pauses backend and shows resume dialog
  const handleStopTranslation = useCallback(async () => {
    try {
      const result = await pauseTranslation(project.id)
      if ('cancelled' in result && result.cancelled) {
        setActiveTranslateTaskId(null)
        setTranslatorStatus('idle')
        setIsPaused(false)
        return
      }
    } catch { /* ignore */ }
    setActiveTranslateTaskId(null)
    setTranslatorStatus('idle')
    setIsPaused(true)
    setShowResumeDialog(true)
    addActivityEntry({ type: 'system', message: 'Translation paused. Choose Continue or Start Over.' })
  }, [project.id, setActiveTranslateTaskId, setTranslatorStatus, addActivityEntry])

  const handleTranslate = useCallback(async (chapterOnly?: number[], options?: TranslationActionOptions) => {
    if (!activeFileId) return
    // Clear stale state from previous runs
    setTranslationResult(null)
    setError('')
    setIsPaused(false)
    setTranslatorStatus('working')
    setTranslateStep('')
    elapsedRef.current = 0
    setElapsedSec(0)
    localStorage.removeItem(timeKey)
    const chapIndices = chapterOnly || (selectedChapters.size > 0 ? Array.from(selectedChapters) : [])
    try {
      const { task_id } = await startTranslateTask(project.id, activeFileId, targetLang, enableDelta, activeRuleId || undefined, chapIndices.length > 0 ? chapIndices : undefined, enableHumanize, translationMode, aiTier, true, options)
      setActiveTranslateTaskId(task_id)
      const chapNote = chapIndices.length > 0 ? ` (chapters ${chapIndices.join(',')})` : ''
      toast.info('Translation started', `${chunks.length} chunks → ${targetLang}${enableDelta ? ' (delta on)' : ''}${enableHumanize ? ' (humanize)' : ''}${chapNote}`)
      addActivityEntry({ type: 'translate', message: 'Translation started', detail: `task ${task_id}${chapNote}` })
    } catch (e: any) {
      setError(e.message || 'Translation failed')
      setTranslatorStatus('error')
      if (options) throw e
    }
  }, [project.id, activeFileId, targetLang, enableDelta, enableHumanize, activeRuleId, selectedChapters, chunks.length, setTranslatorStatus, setActiveTranslateTaskId, setTranslateStep, addActivityEntry, translationMode, aiTier])

  // Pre-check before translate: if file already has translations, warn and confirm
  const handleTranslateClick = useCallback(async (chapterOnly?: number[]) => {
    if (!activeFileId) return
    const fileId = activeFileId
    try {
      const info = await getTranslationActions(project.id, fileId)
      if (useAppStore.getState().activeFileId !== fileId || useAppStore.getState().currentProject?.id !== project.id) return
      if (info.pending_review_run) {
        setReviewRunId(info.pending_review_run)
        return
      }
      if (info.has_translation || translatedChunks.size > 0) {
        pendingTranslateChapters.current = chapterOnly
        setShowReTranslateDialog(true)
      } else {
        await handleTranslate(chapterOnly)
      }
    } catch (error) { setError(error instanceof Error ? error.message : String(error)) }
  }, [project.id, activeFileId, translatedChunks, handleTranslate])

  useEffect(() => { setShowReTranslateDialog(false); setReviewRunId(null) }, [project.id, activeFileId])
  // v0.2 D2: Batch translation (async, cheaper, ~1h)
  const handleBatchTranslate = useCallback(async () => {
    if (!activeFileId) return
    setTranslationResult(null)
    setError('')
    setBatchPolling(true)
    try {
      const { batch_id } = await startBatchTranslation(project.id, activeFileId, targetLang, activeRuleId || undefined)
      setActiveBatchId(batch_id)
      toast.info('Batch translation submitted', `Batch ${batch_id.slice(-8)} (~1h, -50%)`)
      addActivityEntry({ type: 'translate', message: 'Batch submitted', detail: `batch ${batch_id}` })
    } catch (e: any) {
      setError(e.message || 'Batch translation failed')
      setBatchPolling(false)
    }
  }, [project.id, activeFileId, targetLang, activeRuleId, addActivityEntry])

  // Multi-file translation
  const handleStartMultiTranslate = useCallback(async () => {
    if (!project.id || selectedFileIds.length === 0) return
    setError('')
    setMultiTranslateTaskId('__pending__')
    setMultiFileResults(null)
    try {
      const { task_id } = await startMultiTranslate(project.id, selectedFileIds, targetLang, enableDelta, enableHumanize, activeRuleId || undefined, undefined, 'ai', aiTier)
      setMultiTranslateTaskId(task_id)
      toast.info('Multi-file translation started', `${selectedFileIds.length} files`)
      addActivityEntry({ type: 'translate', message: 'Multi-file translation started', detail: `${selectedFileIds.length} files, task ${task_id}` })
    } catch (e: any) {
      setError(e.message || 'Multi-file translation failed')
      setMultiTranslateTaskId(null)
    }
  }, [project.id, selectedFileIds, targetLang, enableDelta, enableHumanize, activeRuleId, addActivityEntry, aiTier])

  // v0.2 Phase 3: run a consistency pass over the most recent session
  const handleConsistency = useCallback(async () => {
    setCheckingConsistency(true)
    setError('')
    try {
      const sessions = await listSessions(project.id)
      const recent = sessions.filter((s: any) => s.file_id === activeFileId)
      const session = recent[0] || sessions[0]
      if (!session) { setError('No translation session to check yet.'); return }
      const res = await runConsistency(project.id, session.id)
      setConsistencyIssues(res.issues)
      toast.info('Consistency check done', `${res.count} issue(s)`)
      addActivityEntry({ type: 'system', message: 'Consistency check', detail: `${res.count} issue(s)` })
    } catch (e: any) {
      setError(e.message || 'Consistency check failed')
    } finally {
      setCheckingConsistency(false)
    }
  }, [project.id, activeFileId, addActivityEntry])

  // Poll translation progress
  useEffect(() => {
    if (!translating || !activeFileId) return
    let failCount = 0
    let cancelled = false
    let polling = false
    setTaskProgress(null)
    const taskId = activeTranslateTaskId
    const isReconnect = taskId === '__reconnect__'
    const interval = setInterval(async () => {
      if (polling || cancelled) return
      polling = true
      try {
        // For reconnect: check backend status directly instead of task status
        let taskStatus: any = null
        let taskDone = false
        let taskPaused = false
        if (isReconnect) {
          const st = await getTranslationStatus(project.id).catch(() => null)
          if (st) {
            taskPaused = st.status === 'paused'
            taskDone = st.status === 'idle'  // backend finished or was never running
            taskStatus = st
          }
        } else if (taskId) {
          taskStatus = await getTaskStatus(taskId).catch(() => null)
          taskDone = taskStatus?.status === 'completed' || taskStatus?.status === 'failed' || taskStatus?.status === 'awaiting_approval'
          taskPaused = taskStatus?.status === 'paused'
        }

        if (cancelled) return
        if (taskStatus && taskId) setTaskProgress({ id: taskId, phase: taskStatus.phase || 'preparing', done: Math.max(0, taskStatus.progress || 0), total: Math.max(0, taskStatus.total || 0) })

        // Surface the current phase/step (bootstrap → translating → consistency →
        // humanize) while running. Sole setter since the duplicate App-level poll
        // was removed.
        if (taskStatus?.status === 'running') {
          setTranslateStep(taskStatus.step || taskStatus.phase || '')
        }

        const output = await getTranslatedOutput(project.id, activeFileId)
        if (cancelled) return
        failCount = 0
        const tc = new Map<number, ChunkItem[]>()
        for (const chunk of output) {
          if (chunk.translated && chunk.items) tc.set(chunk.chunk_index, chunk.items)
        }
        if (tc.size > 0) {
          setTranslatedChunks(new Map(tc))
        }

        // Paused — switch to paused state, show resume dialog
        if (taskPaused) {
          setIsPaused(true)
          setShowResumeDialog(true)
          setActiveTranslateTaskId(null)
          setTranslatorStatus('idle')
          const completedChunks = taskStatus?.progress ?? tc.size
          if (!isPaused) {
            addActivityEntry({ type: 'system', message: 'Translation paused', detail: `${completedChunks} chunks done` })
          }
          return
        }

        // Done — cleanup reconnect
        if (taskDone && (isReconnect || activeTranslateTaskId === taskId)) {
          setActiveTranslateTaskId(null)
          setTranslateStep('')
          elapsedRef.current = 0
          setElapsedSec(0)
          localStorage.removeItem(timeKey)
          if (taskStatus?.status === 'awaiting_approval' && taskStatus?.result?.review_run_id) {
            setReviewRunId(taskStatus.result.review_run_id)
            setTranslatorStatus('idle')
            return
          }
          if (!isReconnect) {
            // Backend task explicitly failed — surface the error, don't report "completed"
            if (taskStatus?.status === 'failed') {
              setTranslatorStatus('error')
              const reason = taskStatus?.error || t('translate.failedTitle', 'Dịch thất bại')
              toast.error(t('translate.failedTitle', 'Dịch thất bại'), reason)
              setError(`${t('translate.failedTitle', 'Dịch thất bại')}: ${reason}`)
              notifyEvent('error', `Maya-san TL — ${project.name}`, `${t('translate.failedTitle', 'Dịch thất bại')}: ${reason}`)
              addActivityEntry({ type: 'error', message: t('translate.failedTitle', 'Dịch thất bại'), detail: reason })
              return
            }
            const rawDone = (taskStatus?.result?.completed_chunks ?? 0) + (taskStatus?.result?.cached_chunks ?? 0)
            const completedChunks = Math.min(chunks.length, Math.max(rawDone, tc.size))
            const failedChunks = taskStatus?.result?.failed_chunks ?? 0
            const done = completedChunks >= chunks.length && failedChunks === 0
            if (done) {
              setIsPaused(false)
              setShowResumeDialog(false)
              toast.success(t('translate.completedTitle', 'Hoàn thành bản dịch'), `${completedChunks}/${chunks.length} ${t('translate.chunksUnit', 'đoạn')}`)
              notifyEvent('success', `Maya-san TL — ${t('translate.completedTitle', 'Hoàn thành bản dịch')} "${project.name}"`, `${completedChunks}/${chunks.length} ${t('translate.chunksUnit', 'đoạn')}~`)
            } else {
              toast.warning(t('translate.partialTitle', 'Hoàn thành một phần'), `${completedChunks}/${chunks.length} ${t('translate.chunksUnit', 'đoạn')}`)
              notifyEvent('error', `Maya-san TL — ${t('translate.partialTitle', 'Hoàn thành một phần')} "${project.name}"`, `${completedChunks}/${chunks.length} ${t('translate.chunksUnit', 'đoạn')} (${failedChunks} lỗi).`)
            }
          }
          setTranslatorStatus('idle')
          addActivityEntry({ type: 'translate', message: 'Translation completed', detail: `${tc.size}/${chunks.length} chunks` })
          return
        }
      } catch (err: any) {
        if (cancelled) return
        failCount++
        console.warn(`Poll error ${failCount}/15:`, err?.message)
        if (failCount >= 15) {
          setActiveTranslateTaskId(null)
          setTranslateStep('')
          setTranslatorStatus('error')
          addActivityEntry({ type: 'error', message: 'Translation stalled — check connection' })
        }
      } finally { polling = false }
    }, 3000)
    return () => { cancelled = true; clearInterval(interval) }
  }, [translating, project.id, activeFileId, chunks.length, activeTranslateTaskId, setActiveTranslateTaskId, setTranslatorStatus, setTranslateStep, addActivityEntry])

  // Elapsed time counter
  // Elapsed time counter — persists via elapsedRef across tab switches
  useEffect(() => {
    if (translating) {
      if (!startTimeRef.current) startTimeRef.current = Date.now()
      const tick = setInterval(() => {
        if (startTimeRef.current) {
          const delta = Math.floor((Date.now() - startTimeRef.current) / 1000) + elapsedRef.current
          setElapsedSec(delta)
        }
      }, 1000)
      return () => clearInterval(tick)
    } else {
      startTimeRef.current = null
      if (!isPaused) {
        elapsedRef.current = 0
        setElapsedSec(0)
      }
    }
  }, [translating, isPaused])

  // Word count from translated chunks
  const totalWords = useMemo(() => {
    let count = 0
    const isCjk = ['ja', 'zh', 'ko', 'cmn', 'yue'].includes((project.target_lang || '').toLowerCase())
    for (const [, items] of translatedChunks) {
      for (const item of items) {
        const text = item.translation || ''
        if (!text) continue
        if (isCjk) {
          count += [...text].length
        } else {
          count += text.split(/\s+/).filter(Boolean).length
        }
      }
    }
    return count
  }, [translatedChunks, project.target_lang])
  // Poll batch translation progress
  useEffect(() => {
    if (!activeBatchId || !batchPolling) return
    const interval = setInterval(async () => {
      try {
        const status = await getBatchStatus(project.id, activeBatchId)
        if (status.status === 'completed') {
          setBatchPolling(false)
          setActiveBatchId(null)
          toast.success('Batch translation completed', `${status.completed_items}/${status.total_items} items`)
          addActivityEntry({ type: 'translate', message: 'Batch completed', detail: `${status.completed_items}/${status.total_items} items` })
          // Load translated output
          if (activeFileId) {
            const output = await getTranslatedOutput(project.id, activeFileId)
            const tc = new Map<number, ChunkItem[]>()
            for (const chunk of output) {
              if (chunk.translated && chunk.items) tc.set(chunk.chunk_index, chunk.items)
            }
            if (tc.size > 0) setTranslatedChunks(new Map(tc))
          }
        } else if (status.status === 'failed' || status.status === 'cancelled') {
          setBatchPolling(false)
          setActiveBatchId(null)
          toast.error('Batch translation failed', status.error || 'Unknown error')
          addActivityEntry({ type: 'error', message: 'Batch failed', detail: status.error || '' })
        }
      } catch (err: any) {
        console.warn('Batch poll error:', err?.message)
      }
    }, 10000)
    return () => clearInterval(interval)
  }, [activeBatchId, batchPolling, project.id, activeFileId, addActivityEntry])

  // Poll multi-file translation progress — flows through the standard
  // /translate/status endpoint's `multi` block (no separate multi-status route).
  useEffect(() => {
    if (!multiTranslateTaskId || multiTranslateTaskId === '__pending__') return
    const poll = setInterval(async () => {
      try {
        const status = await getTranslationStatus(project.id)
        const multi = status.multi
        if (multi && Array.isArray(multi.file_results)) {
          const rec: Record<string, { status: string; progress: number }> = {}
          for (const r of multi.file_results as Array<{ file_id: string; status: string; chunks: number }>) {
            rec[r.file_id] = { status: r.status, progress: r.chunks ?? 0 }
          }
          setMultiFileResults(rec)
          setMultiCurrentFileId((multi as any).current_file_id ?? null)
        }
        if (status.status === 'completed' || status.status === 'completed_with_errors') {
          setMultiTranslateTaskId(null)
          const failed = multi
            ? Object.values(multi.file_results as any).filter((r: any) => r.status === 'failed').length
            : 0
          if (failed > 0) {
            toast.warning('Multi-file completed with errors', `${failed} file(s) failed`)
            addActivityEntry({ type: 'error', message: `Multi-file completed with ${failed} failure(s)` })
          } else {
            toast.success('Multi-file translation completed')
            addActivityEntry({ type: 'translate', message: 'Multi-file translation completed' })
          }
        } else if (status.status === 'failed' || status.status === 'cancelled' || status.status === 'discarded') {
          setMultiTranslateTaskId(null)
          toast.error('Multi-file translation failed', 'Queue was stopped')
          addActivityEntry({ type: 'error', message: 'Multi-file translation stopped' })
        }
      } catch (err: any) {
        console.warn('Multi-file poll error:', err?.message)
      }
    }, 3000)
    return () => clearInterval(poll)
  }, [multiTranslateTaskId, project.id, addActivityEntry])

  // Check for paused/in-progress translation ONLY on mount or project/file switch
  // (NOT when `translating` flips true→false after finishing, which previously popped up "Translation Paused"!)
  const busyStatusRef = useRef({ translating: false, analyzing: false })
  busyStatusRef.current = { translating, analyzing }
  useEffect(() => {
    if (!activeFileId || busyStatusRef.current.translating || busyStatusRef.current.analyzing) return
    getTranslationStatus(project.id).then(status => {
      if (busyStatusRef.current.translating || busyStatusRef.current.analyzing) return
      const statusFileId = (status as { file_id?: string }).file_id || ''
      const sameFile = !statusFileId || statusFileId === activeFileId
      const alreadyFullyTranslated = chunks.length > 0 && translatedChunks.size >= chunks.length
      if (status.status === 'paused' && status.session_id && sameFile && !alreadyFullyTranslated) {
        // Session exists (in-memory or on disk after backend restart)
        setIsPaused(true)
        setShowResumeDialog(true)
        addActivityEntry({ type: 'system', message: t('translation.resume.title', 'Đã tạm dừng dịch') })
      } else if (status.status === 'running') {
        // Backend still translating from a previous session — start polling
        setActiveTranslateTaskId('__reconnect__')
        addActivityEntry({ type: 'system', message: t('task.translating', 'Đang dịch…') })
      }
      // Also check for multi-file translation status
      if (status.multi && status.multi.task_id) {
        setMultiTranslateTaskId(status.multi.task_id)
        if (Array.isArray(status.multi.file_results)) {
          const rec: Record<string, { status: string; progress: number }> = {}
          for (const r of status.multi.file_results as Array<{ file_id: string; status: string; chunks: number }>) {
            rec[r.file_id] = { status: r.status, progress: r.chunks ?? 0 }
          }
          setMultiFileResults(rec)
          setMultiCurrentFileId((status.multi as any).current_file_id ?? null)
        }
      }
    }).catch(() => {})
  }, [project.id, activeFileId, addActivityEntry, setActiveTranslateTaskId, t])

  // Listen for WS reconnect → check backend state
  useEffect(() => {
    const handler = () => {
      if (!activeFileId || translating || analyzing) return
      getTranslationStatus(project.id).then(status => {
        const statusFileId = (status as { file_id?: string }).file_id || ''
        const sameFile = !statusFileId || statusFileId === activeFileId
        const alreadyFullyTranslated = chunks.length > 0 && translatedChunks.size >= chunks.length
        if (status.status === 'paused' && status.session_id && sameFile && !alreadyFullyTranslated) {
          setIsPaused(true)
          setShowResumeDialog(true)
        } else if (status.status === 'running') {
          setActiveTranslateTaskId('__reconnect__')
        }
      }).catch(() => {})
    }
    wsService.on('__ws_open__', handler)
    return () => wsService.off('__ws_open__', handler)
  }, [project.id, activeFileId, translating, analyzing, addActivityEntry, setActiveTranslateTaskId])

  // Listen for multi-file WS push events (file_start / file_done)
  // Falls back to the 3s poll above if WS is unavailable.
  useEffect(() => {
    const onFileStart = (msg: any) => {
      if (msg.project_id !== project.id) return
      setMultiCurrentFileId(msg.file_id ?? null)
    }
    const onFileDone = (msg: any) => {
      if (msg.project_id !== project.id) return
      setMultiCurrentFileId((prev) => prev === msg.file_id ? null : prev)
      setMultiFileResults((prev) => {
        if (!prev) return prev
        return { ...prev, [msg.file_id]: { status: msg.status, progress: prev[msg.file_id]?.progress ?? 0 } }
      })
    }
    wsService.on('multi:file_start', onFileStart)
    wsService.on('multi:file_done', onFileDone)
    return () => {
      wsService.off('multi:file_start', onFileStart)
      wsService.off('multi:file_done', onFileDone)
    }
  }, [project.id])

  // Load translated output when translation completes (or on mount)
  useEffect(() => {
    if (translating || !activeFileId) return
    getTranslatedOutput(project.id, activeFileId).then(output => {
      const tc = new Map<number, ChunkItem[]>()
      for (const chunk of output) {
        if (chunk.translated && chunk.items) tc.set(chunk.chunk_index, chunk.items)
      }
      if (tc.size > 0) setTranslatedChunks(new Map(tc))
    }).catch(() => {})
  }, [translating, project.id, activeFileId])

  // Export handler
  const [exporting, setExporting] = useState(false)
  const [showExportMenu, setShowExportMenu] = useState(false)
  const [showImportExport, setShowImportExport] = useState(false)

  const handleExport = useCallback(async (format: string, mode: string = 'translation_only', preserveSource = true, bookStructure?: BookStructureOptions, customFileName?: string) => {
    if (!activeFileId) return
    setExporting(true)
    setShowExportMenu(false)
    try {
      const adapter = getDesktopAdapter()
      const desktop = navigator.userAgent.includes('Electron')
      const source = sourceFiles.find(file => file.name.startsWith(activeFileId + '_'))?.name.replace(/^[^_]+_/, '').replace(/\.[^.]+$/, '') || activeFileId
      const rawBaseName = customFileName?.trim() ? customFileName.trim().replace(/\.[^.]+$/, '') : `${project.name} - ${source}`
      const safeName = rawBaseName.replace(/[<>:"/\\|?*\x00-\x1f]/g, '_')
      const separator = project.root_path.includes('\\') ? '\\' : '/'
      let savedDefaultDir = ''
      let askSave = false
      try {
        savedDefaultDir = localStorage.getItem('maya-export-default-dir') || ''
        askSave = localStorage.getItem('maya-export-ask-save') === 'true'
      } catch { /* ignore */ }
      const defaultDir = savedDefaultDir.replace(/[\\/]+$/, '') || `${project.root_path}${separator}exports`
      const defaultDest = `${defaultDir}${separator}${safeName}.${format}`
      let destination: string | null = null
      if (desktop && askSave) {
        destination = await adapter.saveFileDialog(defaultDest)
        if (!destination) return
      } else if (desktop && (savedDefaultDir || customFileName?.trim())) {
        destination = defaultDest
      }
      if (destination && sourceFiles.some(file => file.path.replace(/\\/g, '/').toLowerCase() === destination.replace(/\\/g, '/').toLowerCase())) {
        throw new Error('Choose a different destination; the original source must not be overwritten')
      }
      showBusyCard({
        mood: 'working',
        title: t('maya.exportingTitle', `Maya-san đang đóng gói file ${format.toUpperCase()}…`),
        detail: destination || defaultDest,
        spinning: true,
      })
      const result = await exportTranslation(project.id, activeFileId, format, mode, preserveSource, bookStructure)
      if (destination) {
        await adapter.copyFile(result.output_path, destination)
        result.output_path = destination
      }
      toast.success(
        `${t('translate.exportSuccess', 'Đã xuất tệp')} ${result.format.toUpperCase()}`,
        result.output_path,
        adapter.openPath
          ? { label: t('common.openFolder', 'Mở thư mục'), onClick: () => adapter.openPath(result.output_path) }
          : undefined,
      )
      notifyEvent('success', `Maya-san TL — Xuất ${result.format.toUpperCase()} xong`, result.output_path)
      showBusyCard({
        mood: 'celebrate',
        title: t('maya.exportDone', `Đã xuất xong file ${result.format.toUpperCase()}!`),
        detail: result.output_path,
        actionLabel: t('common.openFile', 'Mở tệp'),
        onAction: () => { void adapter.openPath(result.output_path) },
      }, 8000)
      addActivityEntry({
        type: 'export',
        message: `Exported as ${result.format.toUpperCase()}`,
        detail: result.output_name,
      })
    } catch (e: any) {
      toast.error('Export failed', e.message)
      setError(e.message || 'Export failed')
      notifyEvent('error', 'Maya-san TL — Xuất tệp thất bại', e?.message || '')
      showBusyCard({
        mood: 'error',
        title: t('maya.exportFail', 'Xuất tệp thất bại'),
        detail: e?.message || '',
      }, 6000)
    } finally {
      setExporting(false)
    }
  }, [project.id, project.name, project.root_path, sourceFiles, activeFileId, toast, addActivityEntry, showBusyCard, t])

  // ─── Inline Edit Handlers ──────────────────────────────

  const handleEditSource = useCallback((chunkIndex: number, itemIndex: number, text: string) => {
    // Update local chunks immediately
    setChunks(chunks.map((ch) => {
      if (ch.chunk_index !== chunkIndex) return ch
      return { ...ch, items: ch.items.map((it, ii) => ii === itemIndex ? { ...it, text } : it) }
    }))
    editQueue.enqueue(project.id, activeFileId, { chunk_index: chunkIndex, item_index: itemIndex, text })
  }, [chunks, setChunks, editQueue.enqueue, project.id, activeFileId])

  const handleEditTranslation = useCallback((chunkIndex: number, itemIndex: number, translation: string) => {
    // Update local translatedChunks immediately
    setTranslatedChunks(prev => {
      const next = new Map(prev)
      const items = next.get(chunkIndex)
      if (items) {
        next.set(chunkIndex, items.map((it, ii) => ii === itemIndex ? { ...it, translation } : it))
      }
      return next
    })
    editQueue.enqueue(project.id, activeFileId, { chunk_index: chunkIndex, item_index: itemIndex, translation })
  }, [editQueue.enqueue, project.id, activeFileId])

  const activeChunk = chunks[activeChunkIdx]
  const isSubtitle = activeChunk?.content_type === 'subtitle'

  return (<>
    <section className={`flex-1 flex flex-col min-w-0 overflow-hidden ${draggingFile ? 'ring-2 ring-inset ring-accent' : ''}`}
      onDragOver={event => { if (event.dataTransfer.types.includes('Files')) { event.preventDefault(); setDraggingFile(true) } }}
      onDragLeave={event => { if (!event.currentTarget.contains(event.relatedTarget as Node)) setDraggingFile(false) }}
      onDrop={handleFileDrop}>
      <div role="status" className="px-4 py-1 text-xs text-muted">
        {draggingFile
          ? t('translate.dropHint', 'Thả tệp vào đây để nhập')
          : importing
            ? t('translation.importing', 'Đang nhập…')
            : t('translate.dragHint', 'Kéo thả tệp vào đây, hoặc bấm Nhập nguồn')}
      </div>
      {selectedSourceFile?.format === 'docx' && activeFileId && <DocxParagraphPreview key={`${project.id}:${activeFileId}:${translating}`} projectId={project.id} fileId={activeFileId} />}
      {/* Redesigned Toolbar — 3 rows: File+target / setup / action */}
      <div className="border-b border-line px-4 py-2 flex flex-col gap-2 shrink-0 bg-paper/50 backdrop-blur-sm">

      {/* ── Row 1: File + target ─────────────────────────── */}
      <div className="flex items-center gap-x-4 gap-y-2 flex-wrap">
        {/* Section 1: Source File */}
        <div className="flex items-center gap-2">
          <span className="text-[10px] text-muted uppercase tracking-wider font-medium">{t('translate.fileLabel', 'Tệp')}</span>
          <div className="h-4 w-px bg-surface-alt" />

          {sourceFiles.length > 0 ? (
            <select
              onChange={(e) => {
                const file = sourceFiles.find((f) => f.name === e.target.value)
                if (file) selectFile(file)
              }}
              className="bg-surface-alt border border-line rounded-lg px-3 py-1.5 text-xs text-ink focus:outline-none focus:border-accent max-w-[200px]"
              value={selectedSourceFile?.name || ''}
              style={{
                overflow: 'hidden',
                textOverflow: 'ellipsis',
                whiteSpace: 'nowrap',
              }}
            >
              <option value="">{t('translation.selectFile', 'Chọn tệp...')}</option>
              {sourceFiles.map((f) => (
                <option key={f.name} value={f.name} title={f.name.replace(/^[^_]+_/, '')}>
                  {f.name.replace(/^[^_]+_/, '').length > 22
                    ? f.name.replace(/^[^_]+_/, '').slice(0, 20) + '…'
                    : f.name.replace(/^[^_]+_/, '')}
                  {' '}({(f.size / 1024).toFixed(1)} KB)
                </option>
              ))}
            </select>
          ) : (
            <span className="text-xs text-muted/60">No files</span>
          )}

          {/* Clean labeled Import Source menu (replaces 6 unlabeled icon buttons) */}
          <details className="relative">
            <summary
              className="list-none cursor-pointer flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium select-none transition-colors"
              title={t('translate.importMenuHint', 'Import file, folder, text, web chapters, or Video/Audio subtitles')}
            >
              {importing ? <Icons.Loader size={13} className="animate-spin" /> : <Icons.Upload size={13} />}
              <span>{importing ? t('common.importing', 'Đang nhập...') : t('translate.importSource', 'Nhập nguồn')}</span>
              <span className="text-[10px] opacity-80">▾</span>
            </summary>
            <div className="absolute left-0 mt-1.5 w-60 rounded-xl border border-line bg-surface shadow-lg p-1.5 space-y-0.5 z-40">
              <button
                onClick={(e) => { (e.currentTarget.closest('details') as HTMLDetailsElement | null)?.removeAttribute('open'); void handleImport() }}
                disabled={importing}
                className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left text-xs text-ink hover:bg-surface-alt disabled:opacity-40 transition-colors"
              >
                <Icons.Upload size={14} className="text-emerald-500 shrink-0" />
                <div>
                  <div className="font-medium">{t('translate.importFile', 'Chọn file')}</div>
                  <div className="text-[10px] text-muted">TXT, EPUB, PDF, DOCX, SRT, JSON, RPY…</div>
                </div>
              </button>
              <button
                onClick={async (e) => {
                  (e.currentTarget.closest('details') as HTMLDetailsElement | null)?.removeAttribute('open')
                  if (importing) return
                  try {
                    const folderPath = await getDesktopAdapter().openFolderDialog()
                    if (!folderPath) return
                    setImporting(true)
                    showBusyCard({
                      mood: 'reading',
                      title: t('maya.importFolderTitle', 'Maya-san đang quét & nhập thư mục…'),
                      detail: folderPath,
                      spinning: true,
                    })
                    const res = await importFolder(project.id, { folder_path: folderPath, recursive: true })
                    const files = await listSourceFiles(project.id)
                    setSourceFiles(files)
                    if (res.imported.length > 0 && files.length > 0) {
                      const firstFid = res.imported[0].file_id
                      const first = files.find(f => f.name.startsWith(firstFid))
                      if (first) await selectFile(first)
                    }
                    toast.success(
                      `Imported ${res.total_imported} files`,
                      `${res.total_chunks} chunks${res.skipped.length ? ` · ${res.skipped.length} skipped` : ''}`
                    )
                    showBusyCard({
                      mood: 'celebrate',
                      title: t('maya.importFolderDone', `Đã nhập ${res.total_imported} tệp (${res.total_chunks} đoạn)`),
                      detail: folderPath,
                    }, 4500)
                  } catch (err: any) {
                    toast.error('Folder import failed', err?.message || '')
                    showBusyCard({
                      mood: 'error',
                      title: t('maya.importFolderFail', 'Nhập thư mục thất bại'),
                      detail: err?.message || '',
                    }, 5000)
                  } finally {
                    setImporting(false)
                  }
                }}
                disabled={importing}
                className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left text-xs text-ink hover:bg-surface-alt disabled:opacity-40 transition-colors"
              >
                <Icons.FolderOpen size={14} className="text-accent shrink-0" />
                <div>
                  <div className="font-medium">{t('translate.importFolder', 'Chọn cả thư mục')}</div>
                  <div className="text-[10px] text-muted">{t('translate.importFolderDesc', 'Quét đệ quy file game, sub, truyện')}</div>
                </div>
              </button>
              <button
                onClick={(e) => { (e.currentTarget.closest('details') as HTMLDetailsElement | null)?.removeAttribute('open'); setPasteOpen(true) }}
                className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left text-xs text-ink hover:bg-surface-alt transition-colors"
              >
                <Icons.FileText size={14} className="text-blue-400 shrink-0" />
                <div>
                  <div className="font-medium">{t('translate.pasteText', 'Dán văn bản')}</div>
                  <div className="text-[10px] text-muted">{t('translate.pasteTextDesc', 'Dán trực tiếp nội dung cần dịch')}</div>
                </div>
              </button>
              <button
                onClick={(e) => { (e.currentTarget.closest('details') as HTMLDetailsElement | null)?.removeAttribute('open'); setWebImportOpen(true) }}
                className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left text-xs text-ink hover:bg-surface-alt transition-colors"
              >
                <Icons.Globe size={14} className="text-purple-400 shrink-0" />
                <div>
                  <div className="font-medium">{t('translate.webImport', 'Lấy từ Web (URL)')}</div>
                  <div className="text-[10px] text-muted">{t('translate.webImportDesc', 'Tải chương trực tiếp từ đường link')}</div>
                </div>
              </button>
              <button
                onClick={async (e) => {
                  (e.currentTarget.closest('details') as HTMLDetailsElement | null)?.removeAttribute('open')
                  if (importing) return
                  const adapter = getDesktopAdapter()
                  let mediaPath = await adapter.selectFilePath([
                    { name: 'Video / Audio', extensions: ['mp4', 'mkv', 'mov', 'webm', 'avi', 'mp3', 'wav', 'm4a', 'flac', 'ogg'] },
                  ])
                  if (!mediaPath) {
                    mediaPath = window.prompt(t('translate.mediaPrompt', 'Nhập đường dẫn file Video / Audio (.mp4, .mkv, .mp3, .wav):'))
                  }
                  if (!mediaPath || !mediaPath.trim()) return
                  setImporting(true)
                  showBusyCard({
                    mood: 'reading',
                    title: t('maya.whisperTitle', 'Maya-san đang nghe & tách phụ đề (Whisper)…'),
                    detail: mediaPath.trim(),
                    spinning: true,
                  })
                  try {
                    const res = await transcribeMedia(project.id, { file_path: mediaPath.trim(), backend: 'auto' })
                    const files = await listSourceFiles(project.id)
                    setSourceFiles(files)
                    const matched = files.find(f => f.name.startsWith(res.file_id))
                    if (matched) await selectFile(matched)
                    toast.success('Đã tách phụ đề SRT (Whisper)', `${res.original_name} · ${res.asr_backend}`)
                    showBusyCard({
                      mood: 'celebrate',
                      title: t('maya.whisperDone', 'Đã tách phụ đề SRT xong!'),
                      detail: `${res.original_name} · ${res.asr_backend}`,
                    }, 5000)
                  } catch (err: any) {
                    toast.error('Tách phụ đề thất bại', err?.message || '')
                    showBusyCard({
                      mood: 'error',
                      title: t('maya.whisperFail', 'Tách phụ đề thất bại'),
                      detail: err?.message || '',
                    }, 5000)
                  } finally {
                    setImporting(false)
                  }
                }}
                disabled={importing}
                className="w-full flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-left text-xs text-ink hover:bg-surface-alt disabled:opacity-40 transition-colors"
              >
                <Icons.Film size={14} className="text-amber-500 shrink-0" />
                <div>
                  <div className="font-medium">{t('translate.transcribeMedia', 'Video / Audio → Phụ đề')}</div>
                  <div className="text-[10px] text-muted">{t('translate.transcribeMediaDesc', 'Tách SRT tự động bằng Whisper')}</div>
                </div>
              </button>
            </div>
          </details>

          {/* Clean labeled Export button (+ Export Folder when multi-file) */}
          <button
            onClick={() => setShowImportExport(true)}
            className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-surface-alt hover:bg-line border border-line text-xs font-medium text-ink transition-colors"
            title={t('translate.exportMenuHint', 'Export translated file (mono, bilingual, or layout-preserving PDF)')}
          >
            <Icons.Download size={13} className="text-amber-500" />
            <span>{t('export.title', 'Xuất file')}</span>
          </button>

          {sourceFiles.length > 1 && (
            <button
              onClick={async () => {
                if (exportingFolder) return
                setExportingFolder(true)
                showBusyCard({
                  mood: 'working',
                  title: t('maya.exportFolderTitle', 'Maya-san đang xuất toàn bộ thư mục…'),
                  detail: `${sourceFiles.length} tệp`,
                  spinning: true,
                })
                try {
                  const res = await exportFolder(project.id, { format: 'auto', mode: 'translation_only' })
                  toast.success(
                    `Exported ${res.exported_count} files`,
                    res.output_dir
                  )
                  const desktopAdapter = getDesktopAdapter()
                  showBusyCard({
                    mood: 'celebrate',
                    title: t('maya.exportFolderDone', `Đã xuất ${res.exported_count} tệp xong!`),
                    detail: res.output_dir,
                    actionLabel: t('common.openFolder', 'Mở thư mục'),
                    onAction: () => { void desktopAdapter.openPath(res.output_dir) },
                  }, 8000)
                } catch (err: any) {
                  toast.error('Folder export failed', err?.message || '')
                  showBusyCard({
                    mood: 'error',
                    title: t('maya.exportFolderFail', 'Xuất thư mục thất bại'),
                    detail: err?.message || '',
                  }, 6000)
                } finally {
                  setExportingFolder(false)
                }
              }}
              disabled={exportingFolder}
              className="flex items-center gap-1 px-2.5 py-1.5 rounded-lg bg-surface-alt hover:bg-line border border-line text-xs font-medium text-amber-500 disabled:opacity-40 transition-colors"
              title={t('translate.exportFolderHint', 'Export all translated files preserving folder structure')}
            >
              {exportingFolder ? <Icons.Loader size={12} className="animate-spin" /> : <Icons.FolderOpen size={12} />}
              <span>{t('translate.exportFolder', 'Xuất thư mục')}</span>
            </button>
          )}
        </div>

        {/* File multi-select (visible when >1 file) */}
        {sourceFiles.length > 1 && (
          <div className="flex items-center gap-2">
            <span className="text-[10px] text-muted uppercase tracking-wider font-medium">Multi</span>
            <div className="h-4 w-px bg-surface-alt" />
            <div className="flex items-center gap-1.5 flex-wrap">
              {sourceFiles.map(f => {
                const fid = f.name.split('_')[0] || f.name
                const checked = selectedFileIds.includes(fid)
                return (
                  <label key={f.name} className="flex items-center gap-0.5 cursor-pointer">
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => setSelectedFileIds(
                        checked ? selectedFileIds.filter(id => id !== fid) : [...selectedFileIds, fid]
                      )}
                      style={{ accentColor: "var(--color-accent)" }}
                      className="w-3 h-3"
                    />
                    <span className="text-[10px] text-muted hover:text-ink whitespace-nowrap">
                      {f.name.replace(/^[^_]+_/, '').slice(0, 12)}
                    </span>
                  </label>
                )
              })}
              <button
                onClick={() => {
                  const all = sourceFiles.map(f => f.name.split('_')[0] || f.name)
                  setSelectedFileIds(all.length === selectedFileIds.length ? [] : all)
                }}
                className="text-[10px] text-muted hover:text-ink underline underline-offset-2 whitespace-nowrap"
              >
                {selectedFileIds.length === sourceFiles.length ? t('common.clear', 'Clear') : t('common.selectAll', 'All')}
              </button>
              {selectedFileIds.length > 0 && (
                <span className="text-[10px] text-accent whitespace-nowrap font-medium">
                  {selectedFileIds.length} selected
                </span>
              )}
            </div>
          </div>
        )}

        {/* Section 2: Language */}
        <div className="flex items-center gap-2">
          <span className="text-[10px] text-muted uppercase tracking-wider font-medium">{t('translate.targetLabel', 'Đích')}</span>
          <div className="h-4 w-px bg-surface-alt" />
          <Badge variant="info">
            {detectingLang ? t('translate.detecting', 'Đang nhận diện...') : 'AUTO'}
          </Badge>

          <span className="text-muted/60">→</span>

          <select
            value={targetLang}
            onChange={(e) => void handleTargetLangChange(e.target.value)}
            className="bg-surface-alt border border-line rounded-lg px-2 py-1 text-xs text-accent focus:outline-none focus:border-accent cursor-pointer"
            title="Output language — change to re-translate"
          >
            {languages.length > 0
              ? languages.map(l => <option key={l.code} value={l.code}>{l.native_name || l.name}</option>)
              : <>
                  <option value="vi">Tiếng Việt</option>
                  <option value="en">English</option>
                  <option value="ja">日本語</option>
                  <option value="zh">中文</option>
                  <option value="ko">한국어</option>
                </>
            }
          </select>
        </div>
      </div>

      {/* ── Row 2: Translation setup ──────────────────────── */}
      <div className="flex items-center gap-x-4 gap-y-2 flex-wrap">

        {/* Section 3: AI status (Bootstrap is now automatic inside Translate) */}
        {activeFileId && chunks.length > 0 && (
          <div className="flex items-center gap-2">
            <div className="h-4 w-px bg-surface-alt" />
            <StatusDot
              status={directorConnected ? 'online' : 'offline'}
              label={directorConnected ? t('translate.aiReady', 'AI sẵn sàng') : t('translate.aiOffline', 'AI ngoại tuyến')}
            />
          </div>
        )}
        {activeFileId && chunks.length > 0 && chapters.length > 1 && !translating && (
          <div className="flex items-center gap-2">
            <span className="text-[10px] text-muted uppercase tracking-wider font-medium">{t('translate.chapterLabel', 'Chương')}</span>
            <div className="h-4 w-px bg-surface-alt" />
            <select
              value=""
              onChange={(e) => {
                const val = e.target.value
                if (val === '__all__') {
                  setSelectedChapters(new Set())
                } else if (val === '__none__') {
                  setSelectedChapters(new Set())
                } else {
                  const ch = parseInt(val)
                  setSelectedChapters(prev => {
                    const next = new Set(prev)
                    if (next.has(ch)) next.delete(ch)
                    else next.add(ch)
                    return next
                  })
                }
              }}
              className="bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent max-w-[140px]"
              style={{ overflow: 'hidden', textOverflow: 'ellipsis', whiteSpace: 'nowrap' }}
            >
              <option value="__all__">{t('translate.allChapters', 'Tất cả chương')}</option>
              {chapters.map(ch => (
                <option key={ch.idx} value={ch.idx}>
                  {selectedChapters.has(ch.idx) ? '✓ ' : ''}{ch.name.length > 18 ? ch.name.slice(0, 16) + '…' : ch.name} ({ch.count})
                </option>
              ))}
            </select>
            {selectedChapters.size > 0 && (
              <span className="text-[10px] text-accent whitespace-nowrap">
                {selectedChapters.size} ch.
              </span>
            )}
          </div>
        )}

        {/* Spacer */}
        <div className="flex-1" />

        {activeFileId && chunks.length > 0 && chunks[0]?.content_type === 'novel' && <button disabled={translating} className="border border-line rounded px-3 py-2 text-xs hover:bg-surface-alt disabled:opacity-40" onClick={() => setShowStoryKnowledge(true)}>{t('story.title')}</button>}
        {/* Section 5: Translation */}
        {activeFileId && chunks.length > 0 && (
          <div className="flex flex-wrap items-center gap-2">
            {translating ? (
              <>
                <div className="flex items-center gap-2">
                  <div className="w-32">
                    <ProgressBar
                      value={taskProgress?.id === activeTranslateTaskId && taskProgress.total > 0 ? Math.min(100, taskProgress.done / taskProgress.total * 100) : 0}
                      size="sm"
                      showLabel
                    />
                  </div>
                  <span className="text-[10px] text-muted">
                    {taskProgress?.id === activeTranslateTaskId ? `${t(`taskPhase.${taskProgress.phase}`, taskProgress.phase)} ${taskProgress.done}/${taskProgress.total}` : t('taskPhase.preparing')}
                    <span className="block">{t('taskPhase.savedTranslation')}: {translatedChunks.size}/{chunks.length}</span>
                  </span>
                </div>
                <span className="text-[10px] text-muted tabular-nums">
                  {formatDuration(elapsedSec)}
                  {(() => {
                    if (etaBaseRef.current.taskId !== activeTranslateTaskId) {
                      etaBaseRef.current = {
                        taskId: activeTranslateTaskId,
                        startDone: taskProgress?.id === activeTranslateTaskId ? taskProgress.done : 0,
                        startElapsed: elapsedSec,
                      }
                    }
                    const done = taskProgress?.id === activeTranslateTaskId ? taskProgress.done : 0
                    const total = taskProgress?.id === activeTranslateTaskId ? taskProgress.total : chunks.length
                    const runElapsed = Math.max(0, elapsedSec - etaBaseRef.current.startElapsed)
                    const runDelta = Math.max(0, done - etaBaseRef.current.startDone)
                    const { etaSec, secPerChunk } = computeLiveEta(done, total, runElapsed, runDelta)
                    if (etaSec === null) return null
                    return (
                      <span className="text-accent ml-1.5 font-medium" title={`${secPerChunk}s / chunk`}>
                        · ETA ~{formatDuration(etaSec)} ({secPerChunk}s/ch)
                      </span>
                    )
                  })()}
                </span>
                {totalWords > 0 && (
                  <span className="text-[10px] text-muted">{totalWords.toLocaleString()} words</span>
                )}
                <span title={t('taskPhase.projectUsage')} className="flex flex-col text-[10px] text-muted"><span>{t('taskPhase.projectUsage')}</span><UsageCostPanel projectId={project.id} compact /></span>
                {/* Pause button */}
                <button
                  onClick={handlePauseTranslation}
                  className="p-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 text-white transition-colors"
                  title="Pause translation (can resume later)"
                >
                  <Icons.Pause size={12} />
                </button>
                {/* Stop button */}
                <button
                  onClick={handleStopTranslation}
                  className="p-1.5 rounded-lg bg-red-600 hover:bg-red-500 text-white transition-colors"
                  title="Stop translation completely"
                >
                  <Icons.Square size={12} />
                </button>
              </>
            ) : isPaused ? (
              <>
                <span className="text-[10px] text-amber-400">⏸ {t('translate.pausedBadge', 'Tạm dừng')}</span>
                <span className="text-[10px] text-muted tabular-nums">
                  {formatDuration(elapsedSec)}
                  {(() => {
                    if (etaBaseRef.current.taskId !== activeTranslateTaskId) {
                      etaBaseRef.current = {
                        taskId: activeTranslateTaskId,
                        startDone: taskProgress?.id === activeTranslateTaskId ? taskProgress.done : 0,
                        startElapsed: elapsedSec,
                      }
                    }
                    const done = taskProgress?.id === activeTranslateTaskId ? taskProgress.done : 0
                    const total = taskProgress?.id === activeTranslateTaskId ? taskProgress.total : chunks.length
                    const runElapsed = Math.max(0, elapsedSec - etaBaseRef.current.startElapsed)
                    const runDelta = Math.max(0, done - etaBaseRef.current.startDone)
                    const { etaSec, secPerChunk } = computeLiveEta(done, total, runElapsed, runDelta)
                    if (etaSec === null) return null
                    return (
                      <span className="text-accent ml-1.5 font-medium" title={`${secPerChunk}s / chunk`}>
                        · ETA ~{formatDuration(etaSec)} ({secPerChunk}s/ch)
                      </span>
                    )
                  })()}
                </span>
                <UsageCostPanel projectId={project.id} compact />
                {estimateControl}
                <button
                  onClick={handleResumeTranslation}
                  className="flex items-center gap-1.5 px-4 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-xs font-medium transition-colors"
                >
                  <Icons.Play size={12} />
                  {t('translate.resume', 'Tiếp tục')}
                </button>
                <button
                  onClick={handleStopTranslation}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-red-600 hover:bg-red-500 text-white text-xs font-medium transition-colors"
                >
                  <Icons.Square size={12} />
                  {t('translate.stop', 'Dừng')}
                </button>
              </>
            ) : (
              <>
                {batchPolling && activeBatchId ? (
                  <span className="text-[10px] text-purple-300 animate-pulse">
                    Batch {activeBatchId.slice(-8)} polling…
                  </span>
                ) : (
                  <>
                  {estimateControl}

                  {/* 3 Clean Translation Modes: Instant (0đ) | Quick AI | Story AI */}
                  {!enableBatch && (
                    <SegmentedControl
                      value={translationMode}
                      onChange={(v) => setTranslationMode(v)}
                      options={[
                        {
                          value: 'instant',
                          label: t('translate.modeSelector.instant', 'Instant (0đ)'),
                          icon: <Icons.Zap size={11} className="text-amber-500" />,
                          description: t('translate.modeWarning.instant', 'Offline VietPhrase / MT — no API needed'),
                        },
                        {
                          value: 'fast',
                          label: t('translate.modeSelector.fast', 'Quick AI'),
                          icon: <Icons.Sparkles size={11} className="text-blue-500" />,
                          description: t('translate.modeWarning.fast', 'Fast 1-pass LLM — best for UI, slides & short docs'),
                        },
                        {
                          value: 'ai',
                          label: t('translate.modeSelector.ai', 'Story AI'),
                          icon: <Icons.Brain size={11} className="text-accent" />,
                          description: t('translate.modeWarning.ai', 'Full memory: Glossary, Pronoun Matrix & Scene State'),
                        },
                      ]}
                    />
                  )}

                  {/* Compact Advanced popover (Delta / Humanize / Batch / Tier) */}
                  <details className="relative">
                    <summary className="list-none cursor-pointer flex items-center gap-1 px-2.5 py-1.5 rounded-lg border border-line bg-surface-alt hover:bg-line text-[11px] text-muted hover:text-ink transition-colors select-none">
                      <Icons.Settings size={11} />
                      <span>{t('common.advanced', 'Advanced')}</span>
                      {(enableHumanize || enableBatch || !enableDelta) && (
                        <span className="w-1.5 h-1.5 rounded-full bg-accent" />
                      )}
                    </summary>
                    <div className="absolute right-0 mt-1.5 z-30 w-56 rounded-xl border border-line bg-surface p-3 shadow-xl space-y-2.5 text-xs">
                      <label className="flex items-center justify-between gap-2 text-ink cursor-pointer select-none" title="Learn new terms/characters while translating (Director Delta)">
                        <span>Director Delta</span>
                        <input type="checkbox" checked={enableDelta} onChange={(e) => setEnableDelta(e.target.checked)} style={{ accentColor: 'var(--color-accent)' }} />
                      </label>
                      <label className="flex items-center justify-between gap-2 text-ink cursor-pointer select-none" title="Extra polish pass after translating (+token/+time)">
                        <span>Humanize pass</span>
                        <input type="checkbox" checked={enableHumanize} onChange={(e) => setEnableHumanize(e.target.checked)} style={{ accentColor: 'var(--color-accent)' }} />
                      </label>
                      <label className={`flex items-center justify-between gap-2 select-none ${batchSupported === false ? 'text-muted/40 cursor-not-allowed' : 'text-ink cursor-pointer'}`} title={batchSupported === false ? batchSupportReason || 'Batch API not supported' : 'Async Batch API (~1h, -50% cost)'}>
                        <span>Batch API (-50%)</span>
                        <input type="checkbox" checked={enableBatch} disabled={batchSupported === false} onChange={(e) => setEnableBatch(e.target.checked)} style={{ accentColor: 'var(--color-accent)' }} />
                      </label>
                      {translationMode === 'ai' && !enableBatch && (
                        <div className="pt-2 border-t border-line flex items-center justify-between gap-2">
                          <span className="text-muted">{t('translate.aiTierLabel', 'AI tier')}</span>
                          <select
                            value={aiTier}
                            onChange={(e) => setAiTier(e.target.value as 'fast' | 'balanced' | 'quality')}
                            className="px-2 py-1 rounded-md text-xs bg-surface-alt text-ink border border-line cursor-pointer"
                          >
                            <option value="fast">Fast</option>
                            <option value="balanced">Balanced</option>
                            <option value="quality">Quality</option>
                          </select>
                        </div>
                      )}
                    </div>
                  </details>

                  {!enableBatch && chunks.length > 1 && translationMode !== 'instant' && (
                    <button
                      onClick={async () => {
                        const chunk = chunks[activeChunkIdx]
                        if (!chunk || previewingChunk) return
                        setPreviewingChunk(true)
                        try {
                          const sample = chunk.items.map(it => it.text).join('\n\n')
                          const res = await fastTranslate({ text: sample, target_lang: targetLang, project_id: project.id })
                          const lines = res.translation.split(/\n+/).map(s => s.trim()).filter(Boolean)
                          const previewItems = chunk.items.map((it, idx) => ({ ...it, translation: lines[idx] || lines[lines.length - 1] || '' }))
                          setTranslatedChunks(prev => new Map(prev).set(chunk.chunk_index, previewItems))
                          const estSec = Math.round(((res.latency_ms || 3000) / 1000) * Math.ceil(chunks.length / 4))
                          toast.success(
                            t('translate.previewDone', `Preview chunk ${activeChunkIdx + 1} done`),
                            `${(res.latency_ms / 1000).toFixed(1)}s (${res.provider}) · ~${estSec}s est. for ${chunks.length} chunks`
                          )
                        } catch (e: any) {
                          toast.error(t('translate.previewFailed', 'Preview failed'), e?.message || '')
                        } finally {
                          setPreviewingChunk(false)
                        }
                      }}
                      disabled={!directorConnected || previewingChunk}
                      className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg border border-line bg-surface-alt hover:bg-line text-ink text-xs font-medium disabled:opacity-40 transition-colors"
                      title={t('translate.previewHint', 'Translate just the current chunk to check quality & speed before translating the whole file')}
                    >
                      {previewingChunk ? <Icons.Loader size={12} /> : <Icons.Play size={12} />}
                      {previewingChunk ? t('common.translating', 'Translating...') : t('translate.previewChunk', 'Preview 1 chunk')}
                    </button>
                  )}

                  <button
                    onClick={enableBatch ? handleBatchTranslate : () => handleTranslateClick()}
                    disabled={translationMode !== 'instant' && !directorConnected}
                    className={`flex items-center gap-1.5 px-4 py-1.5 rounded-lg text-white text-xs font-medium transition-colors ${enableBatch ? 'bg-purple-600 hover:bg-purple-500 disabled:bg-purple-800/50' : 'bg-accent hover:bg-accent-hover disabled:opacity-50'}`}
                    title={translationMode !== 'instant' && !directorConnected ? t('translate.aiOffline', 'AI chưa kết nối') : enableBatch ? t('translate.batchHint', 'Gửi dịch Batch (-50% chi phí)') : translationMode === 'instant' ? t('translate.modeWarning.instant', 'Dịch tức thì 0đ') : t('translate.translateAllHint', 'Dịch toàn bộ tệp')}
                  >
                    <Icons.Globe size={12} />
                    {enableBatch
                      ? t('translate.batchTranslate', 'Dịch Batch (-50%)')
                      : selectedChapters.size > 0
                        ? `${t('translate.translateChapters', 'Dịch')} ${selectedChapters.size} ${t('translate.chShort', 'chương')}`
                        : t('translation.translateAll', 'Dịch toàn bộ')}
                  </button>
                  {/* Multi-file translate button */}
                  {sourceFiles.length > 1 && selectedFileIds.length > 0 && !enableBatch && translationMode === 'ai' && (
                    <button
                      onClick={handleStartMultiTranslate}
                      disabled={!directorConnected}
                      className="px-3 py-1.5 rounded-lg bg-indigo-600 hover:bg-indigo-500 disabled:bg-indigo-800/50 text-white text-xs font-medium transition-colors"
                    >
                      {t('translate.multi.selectedFiles', 'Translate selected')} ({selectedFileIds.length})
                    </button>
                  )}
                </>)}
              </>
            )}
          </div>
        )}
      </div>

      {/* ── Row 3: Action + progress ──────────────────────── */}
      <div className="flex items-center gap-x-4 gap-y-2 flex-wrap">

        {/* Multi-file translation progress */}
        {multiTranslateTaskId && (
          <div className="flex items-center gap-2">
            <div className="h-4 w-px bg-surface-alt" />
            {multiFileResults ? (
              <>
                <span className="text-[10px] text-muted">
                  {Object.values(multiFileResults).filter(r => r.status === 'completed').length}/{Object.keys(multiFileResults).length} files
                  {multiCurrentFileId && (
                    <span className="text-muted/70"> · {multiCurrentFileId.slice(0, 14)}</span>
                  )}
                </span>
                {Object.entries(multiFileResults).slice(0, 8).map(([fid, res]) => (
                  <span key={fid} className={`text-[10px] font-medium ${
                    res.status === 'completed' ? 'text-emerald-400' :
                    res.status === 'failed' ? 'text-red-400' :
                    fid === multiCurrentFileId ? 'text-blue-400 animate-pulse' :
                    'text-muted'
                  }`}>
                    {fid.slice(0, 6)}{
                      res.status === 'completed' ? '✓' :
                      res.status === 'failed' ? '✗' :
                      fid === multiCurrentFileId ? '●' :
                      '○'
                    }
                  </span>
                ))}
                {Object.keys(multiFileResults).length > 8 && (
                  <span className="text-[10px] text-muted">+{Object.keys(multiFileResults).length - 8}</span>
                )}
              </>
            ) : (
              <span className="text-[10px] text-muted animate-pulse">Starting multi-file translation...</span>
            )}
          </div>
        )}

        {/* Section 6: Export */}
        {translatedChunks.size > 0 && (() => {
          const origFmt = ({ ssa: 'ass', htm: 'html', yml: 'yaml', properties: 'ini', png: 'txt', jpg: 'txt', jpeg: 'txt', webp: 'txt', bmp: 'txt' } as Record<string, string>)[(selectedSourceFile?.format || '').toLowerCase()] || (selectedSourceFile?.format || '').toLowerCase()
          return (
            <div className="flex items-center gap-2">
              <div className="h-4 w-px bg-surface-alt" />
              <Badge variant="success">
                <Icons.Check size={10} />
                {translatedChunks.size} {t('translate.chunksUnit', 'đoạn')}
              </Badge>
              {origFmt && (
                <button
                  onClick={() => void handleExport(origFmt, 'translation_only', true)}
                  className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-xs font-medium transition-colors"
                  title={t('translate.exportOriginalHint', 'Xuất nhanh đúng định dạng tệp gốc (giữ bố cục nếu hỗ trợ)')}
                >
                  <Icons.Download size={12} />
                  {t('translate.exportOriginal', 'Xuất gốc')} (.{origFmt.toUpperCase()})
                </button>
              )}
              <button
                onClick={() => setShowImportExport(true)}
                className="flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg border border-line bg-surface-alt hover:bg-line text-ink text-xs font-medium transition-colors"
              >
                <Icons.Package size={12} />
                {t('importExport.title', 'Xuất định dạng khác')}
              </button>
            </div>
          )
        })()}
        {editQueue.status !== 'saved' && <span role="status" className="text-xs text-amber-400">{editQueue.status === 'error' ? <button onClick={() => void editQueue.retry()}>Save failed — retry</button> : 'Saving…'}</span>}
        <button onClick={() => setShowFindReplace(v => !v)} disabled={!activeFileId} className="rounded-lg border border-line px-3 py-1.5 text-xs text-ink hover:bg-surface-alt disabled:opacity-40 transition-colors">{t('translate.findReplace', 'Find & Replace')}</button>
        {translatedChunks.size > 0 && (() => {
          const qaCount = qaIssues.length
          return (
            <button
              onClick={() => setShowQaPanel(v => !v)}
              className={`flex items-center gap-1 rounded-lg border px-3 py-1.5 text-xs font-medium transition-colors ${
                showQaPanel
                  ? 'border-accent bg-accent/10 text-accent'
                  : qaCount > 0
                    ? 'border-amber-500/40 bg-amber-500/8 text-amber-500 hover:bg-amber-500/15'
                    : 'border-emerald-500/40 bg-emerald-500/8 text-emerald-500 hover:bg-emerald-500/15'
              }`}
              title={t('translate.qaHint', 'Quét tự động 0đ: sót chữ gốc, thiếu mã game/sub, dòng trống, độ dài bất thường')}
            >
              <Icons.Check size={12} />
              QA {qaCount > 0 ? `(${qaCount})` : '✓'}
            </button>
          )
        })()}
        <button
          onClick={() => {
            const sel = window.getSelection()?.toString().trim() || ''
            if (sel && sel.length <= 60) setLockSource(sel)
            setShowQuickLock(v => !v)
          }}
          disabled={!activeFileId}
          className="rounded-lg border border-line px-3 py-1.5 text-xs text-ink hover:bg-surface-alt disabled:opacity-40 transition-colors"
          title={t('translate.lockTermHint', 'Select text or type a term to lock it in the project glossary')}
        >
          {t('translate.lockTerm', 'Lock Term')}
        </button>
        {/* Section 6: Chunk Navigation */}
        {chunks.length > 0 && (
          <div className="flex items-center gap-2">
            <div className="h-4 w-px bg-surface-alt" />
            <label className="flex items-center gap-1 text-[10px] text-muted">
              <span>{t('translate.chunkLabel', 'Đoạn')}</span><input type="number" min={1} max={chunks.length} defaultValue={activeChunkIdx + 1} key={activeChunkIdx}
                onKeyDown={e => { if (e.key === 'Enter') e.currentTarget.blur() }}
                onBlur={e => { const n = Number(e.target.value); if (Number.isInteger(n) && n >= 1 && n <= chunks.length) setActiveChunkIdx(n - 1); else e.target.value = String(activeChunkIdx + 1) }}
                aria-label="Go to chunk" className="w-14 rounded border border-line bg-surface-alt px-1 py-1 text-ink" /><span>/ {chunks.length}</span>
            </label>
            <div className="flex gap-1">
              <button
                onClick={() => setActiveChunkIdx(Math.max(0, activeChunkIdx - 1))}
                disabled={activeChunkIdx === 0}
                className="p-1.5 rounded-lg bg-surface-alt hover:bg-line disabled:opacity-30 border border-line text-muted transition-colors"
              >
                <Icons.ChevronLeft size={12} />
              </button>
              <button
                onClick={() => setActiveChunkIdx(Math.min(chunks.length - 1, activeChunkIdx + 1))}
                disabled={activeChunkIdx >= chunks.length - 1}
                className="p-1.5 rounded-lg bg-surface-alt hover:bg-line disabled:opacity-30 border border-line text-muted transition-colors"
              >
                <Icons.ChevronRight size={12} />
              </button>
            </div>
          </div>
        )}

      </div>
      </div>

      {showQuickLock && (
        <div className="flex flex-wrap items-center gap-2 border-b border-line bg-surface px-3 py-2.5">
          <span className="text-xs font-medium text-muted">{t('translate.lockTerm', 'Lock Term')}:</span>
          <input
            value={lockSource}
            onChange={e => setLockSource(e.target.value)}
            placeholder={t('translate.lockSourcePlaceholder', 'Source term (e.g. Cheddar-Man)')}
            className="rounded border border-line bg-surface-alt px-2 py-1 text-xs text-ink min-w-[170px]"
          />
          <span className="text-xs text-muted">→</span>
          <input
            value={lockTarget}
            onChange={e => setLockTarget(e.target.value)}
            placeholder={t('translate.lockTargetPlaceholder', 'Locked translation')}
            className="rounded border border-line bg-surface-alt px-2 py-1 text-xs text-ink min-w-[170px]"
          />
          <button
            disabled={!lockSource.trim() || !lockTarget.trim() || lockingTerm}
            onClick={async () => {
              setLockingTerm(true)
              try {
                await addDictionaryEntry(project.id, {
                  source: lockSource.trim(),
                  target: lockTarget.trim(),
                  category: 'name',
                  locked: true,
                })
                toast.success(t('translate.termLocked', 'Term locked in glossary'), `${lockSource.trim()} → ${lockTarget.trim()}`)
                setLockSource('')
                setLockTarget('')
                setShowQuickLock(false)
              } catch (e: any) {
                toast.error(t('translate.termLockFailed', 'Could not lock term'), e?.message || '')
              } finally {
                setLockingTerm(false)
              }
            }}
            className="rounded bg-accent hover:bg-accent-hover px-3 py-1 text-xs font-medium text-white disabled:opacity-40"
          >
            {lockingTerm ? '…' : t('common.save', 'Lock')}
          </button>
        </div>
      )}
      {showFindReplace && <div className="flex flex-wrap gap-2 border-b border-line bg-surface p-3">
        <input value={findText} onChange={e => setFindText(e.target.value)} placeholder={t('translate.findPlaceholder', 'Find in translation')} className="rounded border border-line bg-surface-alt px-2 py-1 text-sm text-ink" />
        <input value={replaceText} onChange={e => setReplaceText(e.target.value)} placeholder={t('translate.replacePlaceholder', 'Replace with')} className="rounded border border-line bg-surface-alt px-2 py-1 text-sm text-ink" />
        <span className="text-xs text-muted self-center">{findText ? Array.from(translatedChunks.values()).reduce((total, items) => total + items.reduce((n, item) => n + ((item.translation || '').split(findText).length - 1), 0), 0) : 0} {t('translate.matches', 'matches')}</span>
        <button disabled={!findText} onClick={() => {
          const matches = chunks.map((chunk, index) => ({ index, items: translatedChunks.get(chunk.chunk_index) || [] })).filter(row => row.items.some(item => (item.translation || '').includes(findText)))
          if (matches.length) setActiveChunkIdx((matches.find(row => row.index > activeChunkIdx) || matches[0]).index)
        }} className="rounded border border-line px-3 py-1 text-sm text-ink hover:bg-surface-alt disabled:opacity-40">{t('translate.nextMatch', 'Next match')}</button>
        <button disabled={!findText || !activeFileId || replacingText || translating || editQueue.status !== 'saved'} onClick={async () => {
          if (!activeFileId || !window.confirm(t('translate.replaceAllConfirm', 'Replace all matches in this file translation?'))) return
          setReplacingText(true)
          try { const result = await replaceInTranslation(project.id, { file_id: activeFileId, find: findText, replace: replaceText, scope: 'target' }); const output = await getTranslatedOutput(project.id, activeFileId); setTranslatedChunks(new Map(output.filter(c => c.translated && c.items).map(c => [c.chunk_index, c.items]))); toast.success(t('translate.replacedCount', `Replaced ${result.count} matches`)) }
          catch (e: any) { toast.error(t('translate.replaceFailed', 'Could not replace'), e.message) } finally { setReplacingText(false) }
        }} className="rounded bg-accent hover:bg-accent-hover px-3 py-1 text-sm text-white disabled:opacity-40">{t('translate.replaceAll', 'Replace all')}</button>
      </div>}
      {/* Web Import (Crawl) Dialog */}
      <WebImportDialog
        projectId={project.id}
        show={webImportOpen}
        onClose={() => setWebImportOpen(false)}
        onImported={async (fileId) => {
          const files = await listSourceFiles(project.id)
          setSourceFiles(files)
          const newFile = files.find((f) => f.name.startsWith(fileId))
          if (newFile) await selectFile(newFile)
          toast.success('Imported from web', `${files.length} source files`)
          addActivityEntry({ type: 'import', message: 'Imported chapters from web', detail: fileId })
        }}
      />

      {/* Paste Text Input Panel */}
      {pasteOpen && (
        <div className="border-b border-line px-4 py-3 bg-surface-alt/50 space-y-2">
          <div className="flex items-center gap-3">
            <Icons.FileText size={14} className="text-muted" />
            <input
              type="text"
              value={pasteTitle}
              onChange={(e) => setPasteTitle(e.target.value)}
              placeholder="Title (optional)"
              className="flex-1 bg-surface border border-line rounded-lg px-3 py-1.5 text-xs text-ink placeholder-muted/60 focus:outline-none focus:border-accent"
              autoFocus
            />
            <button
              onClick={() => { setPasteOpen(false); setPasteContent(''); setPasteTitle('') }}
              className="text-xs text-muted hover:text-ink/80 transition-colors px-2"
            >
              Cancel
            </button>
          </div>
          <textarea
            value={pasteContent}
            onChange={(e) => setPasteContent(e.target.value)}
            placeholder="Paste your text, story, or subtitles here..."
            className="w-full bg-surface border border-line rounded-xl p-3 text-sm text-ink placeholder-muted/60 focus:outline-none focus:border-accent resize-y min-h-[200px] max-h-[500px] font-mono"
            rows={8}
          />
          <div className="flex items-center justify-between">
            <span className="text-[10px] text-muted/60">
              {pasteContent.length.toLocaleString()} characters
            </span>
            <button
              onClick={() => void handlePaste()}
              disabled={pasting || !pasteContent.trim()}
              className="px-4 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:bg-emerald-800 disabled:opacity-50 text-white text-xs font-medium transition-colors flex items-center gap-1.5"
            >
              {pasting ? (
                <><Icons.Loader size={12} className="animate-spin" /> Saving...</>
              ) : (
                'Done'
              )}
            </button>
          </div>
        </div>
      )}

      {/* Missing API / Offline AI Scold Banner */}
      {activeFileId && chunks.length > 0 && translationMode !== 'instant' && !directorConnected && !error && (
        <div className="mx-4 mt-2 px-3 py-2 bg-surface-alt border border-amber-500/30 rounded-xl flex items-center gap-3">
          <MayaChan size={40} mood="scold" />
          <div className="min-w-0 flex-1 text-xs text-ink">
            <span className="font-medium">{t('maya.scoldTitle', 'Chưa kết nối AI Provider')}</span>
            <span className="text-muted ml-1.5">
              {t('maya.scoldHint', '— Nhập API key trong AI Providers hoặc chuyển sang Instant (0đ) để dịch ngay~')}
            </span>
          </div>
          <button
            onClick={() => useAppStore.getState().setActiveView('providers')}
            className="px-2.5 py-1 rounded-lg bg-accent hover:bg-accent-hover text-white text-[11px] font-medium shrink-0 transition-colors"
          >
            {t('sidebar.providers', 'AI Providers')}
          </button>
        </div>
      )}

      {/* Celebrate Completion Banner */}
      {translationResult && !translating && !error && (
        <div className="mx-4 mt-2 px-3 py-2 bg-emerald-500/8 border border-emerald-500/25 rounded-xl flex items-center gap-3">
          <MayaChan size={42} mood="celebrate" />
          <div className="min-w-0 flex-1 text-xs text-ink">
            <span className="font-medium text-emerald-500">{t('maya.celebrateTitle', 'Hoàn thành bản dịch!')}</span>
            <span className="text-muted ml-1.5">
              {t('maya.celebrateHint', `Đã xử lý ${translatedChunks.size} chunk — kiểm tra nhanh hoặc xuất file thôi nào~`)}
            </span>
          </div>
          <button
            onClick={() => setShowImportExport(true)}
            className="px-2.5 py-1 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-[11px] font-medium shrink-0 transition-colors"
          >
            {t('export.title', 'Export')}
          </button>
          <button
            onClick={() => setTranslationResult(null)}
            className="p-1 text-muted hover:text-ink text-xs"
            aria-label="Dismiss"
          >
            ×
          </button>
        </div>
      )}

      {/* Error Banner */}
      {error && (
        <div className="mx-4 mt-2 p-3 bg-surface-alt border border-red-500/30 rounded-xl flex items-center gap-3">
          <MayaChan
            size={42}
            mood={/api.?key|401|403|unauthorized|not configured/i.test(error) ? 'scold' : 'error'}
          />
          <span className="text-xs text-ink flex-1">{error}</span>
          <button
            onClick={() => setError('')}
            className="p-1 text-muted hover:text-ink text-xs"
            aria-label="Dismiss error"
          >
            ×
          </button>
        </div>
      )}

      {/* Post-translation QA Review Panel */}
      {showQaPanel && translatedChunks.size > 0 && (
        <QaReviewPanel
          issues={qaIssues}
          onClose={() => setShowQaPanel(false)}
          onJumpToChunk={(chunkPos) => setActiveChunkIdx(chunkPos)}
          canRetranslate={!!activeFileId && !translating && directorConnected}
          onPreviewRetranslate={async (issue: QaIssue) => {
            try {
              const res = await fastTranslate({
                text: issue.source,
                target_lang: targetLang,
                project_id: project.id,
              })
              const nextText = (res.translation || '').trim()
              if (!nextText) {
                toast.error('Dịch lại thất bại', 'AI trả về rỗng')
                return null
              }
              return nextText
            } catch (e: any) {
              toast.error('Dịch lại thất bại', e?.message || '')
              return null
            }
          }}
          onApplyRetranslate={async (issue: QaIssue, nextText: string) => {
            if (!activeFileId) return
            try {
              await updateChunkItems(project.id, activeFileId, [
                { chunk_index: issue.chunkIndex, item_index: issue.itemIndex, translation: nextText },
              ])
              setTranslatedChunks((prev) => {
                const copy = new Map(prev)
                const list = [...(copy.get(issue.chunkIndex) || [])]
                if (list[issue.itemIndex]) {
                  list[issue.itemIndex] = { ...list[issue.itemIndex], translation: nextText }
                  copy.set(issue.chunkIndex, list)
                }
                return copy
              })
              toast.success('Đã áp dụng bản dịch mới', `Chunk ${issue.chunkPos + 1} · #${issue.itemIndex + 1}`)
            } catch (e: any) {
              toast.error('Lưu bản dịch thất bại', e?.message || '')
            }
          }}
        />
      )}

      {/* Consistency issues */}
      {consistencyIssues && (
        <div className="mx-4 mt-2 p-3 bg-surface/60 border border-line rounded-xl">
          <div className="flex items-center justify-between mb-2">
            <span className="text-xs font-medium text-ink">
              Consistency: {consistencyIssues.length} issue(s)
            </span>
            <button onClick={() => setConsistencyIssues(null)} className="text-muted hover:text-ink/80 text-xs">×</button>
          </div>
          {consistencyIssues.length === 0 ? (
            <p className="text-[11px] text-emerald-400">No issues found — translation is consistent.</p>
          ) : (
            <div className="space-y-1 max-h-40 overflow-y-auto">
              {consistencyIssues.map((iss, i) => (
                <div key={i} className="text-[11px] text-muted flex gap-2">
                  <span className={iss.severity === 'error' ? 'text-red-400' : 'text-amber-400'}>[{iss.issue_type}]</span>
                  <span className="text-ink">{iss.original}</span>
                  <span className="text-muted/60">→ expected</span>
                  <span className="text-emerald-400">{iss.expected}</span>
                </div>
              ))}
            </div>
          )}
        </div>
      )}

      {/* Content area: split or single-pane expanded */}
      <div className="flex-1 flex overflow-hidden px-3 pb-3 gap-3">
        {/* Source pane — hidden when target expanded */}
        {viewMode !== 'target' && (
          <div
            onMouseUp={(e) => handlePaneSelection('source', e)}
            className={`${viewMode === 'source' ? 'flex-1' : 'flex-1 min-w-0'} border border-line rounded-xl overflow-y-auto p-4 bg-surface/30`}
          >
            <div className="text-xs text-muted uppercase tracking-wider mb-3 font-medium flex items-center gap-2">
              <Icons.File size={12} className="text-muted/60" />
              {t('translation.source')} (AUTO)
              {activeChunk && (
                <span className="ml-2 text-muted/60 normal-case font-normal">
                  — {(activeChunk.context as Record<string, string>)?.chapter || (activeChunk.context as Record<string, string>)?.source || ''}
                </span>
              )}
              <button
                onClick={() => setViewMode(viewMode === 'source' ? 'split' : 'source')}
                className="ml-auto p-1 rounded hover:bg-surface-alt text-muted hover:text-ink transition-colors"
                title={viewMode === 'source' ? 'Collapse' : 'Expand source'}
              >
                {viewMode === 'source' ? '◧' : '⛶'}
              </button>
            </div>

            {!activeChunk ? (
              <div className="flex flex-col items-center justify-center h-full text-center py-12">
                <div className="w-12 h-12 rounded-full bg-surface-alt/50 flex items-center justify-center mb-3">
                  <Icons.Upload size={20} className="text-muted/60" />
                </div>
                <p className="text-sm text-muted italic">{t('translate.importToSeeSource', 'Nhập tệp để xem nội dung gốc')}</p>
                <p className="text-xs text-muted/60 mt-1">EPUB, DOCX, TXT, SRT, VTT supported</p>
              </div>
            ) : isSubtitle ? (
              <SubtitleChunkView items={activeChunk.items} chunkIndex={activeChunk.chunk_index} onEdit={handleEditSource} />
            ) : (
              <ChunkPageEditor items={activeChunk.items} chunkIndex={activeChunk.chunk_index} onEdit={handleEditSource} />
            )}
          </div>
        )}

        {/* Target/Translation pane — hidden when source expanded */}
        {viewMode !== 'source' && (
          <div
            onMouseUp={(e) => handlePaneSelection('target', e)}
            className={`${viewMode === 'target' ? 'flex-1' : 'flex-1 min-w-0'} border border-line rounded-xl overflow-y-auto p-4 bg-surface/30`}
          >
            <div className="text-xs text-muted uppercase tracking-wider mb-3 font-medium flex items-center gap-2">
              <Icons.Globe size={12} className="text-muted/60" />
              {t('translation.translation')} ({targetLang.toUpperCase()})
              {translatedChunks.size > 0 && (
                <span className="ml-2 text-blue-400 normal-case font-normal">
                  — {translatedChunks.size}/{chunks.length} chunks
                </span>
              )}
              {translating && (
                <span className="ml-2 inline-flex items-center gap-1.5 text-blue-400 normal-case font-normal">
                  <Icons.Loader size={11} className="animate-spin" />
                  {localizeTaskStep(translateStep, t) || t('task.translating', 'Đang dịch…')}
                </span>
              )}
              <div className="ml-auto flex items-center gap-1">
                {activeChunk && translatedChunks.get(activeChunk.chunk_index) && (
                  <button
                    onClick={async () => {
                      const items = translatedChunks.get(activeChunk.chunk_index) || []
                      const text = items.map((it) => (it.translation ?? it.text).trim()).filter(Boolean).join('\n\n')
                      if (!text) return
                      try {
                        await navigator.clipboard.writeText(text)
                        toast.success(t('translate.copiedChunk', 'Đã copy bản dịch đoạn này'), `${items.length} đoạn`)
                      } catch {
                        toast.error(t('translate.copyFailed', 'Không thể copy vào clipboard'))
                      }
                    }}
                    className="px-2 py-0.5 rounded hover:bg-surface-alt text-muted hover:text-ink text-[11px] normal-case font-normal transition-colors flex items-center gap-1"
                    title={t('translate.copyChunkHint', 'Copy toàn bộ bản dịch của chunk hiện tại')}
                  >
                    <Icons.Copy size={11} />
                    <span>{t('common.copy', 'Copy')}</span>
                  </button>
                )}
                <button
                  onClick={() => setViewMode(viewMode === 'target' ? 'split' : 'target')}
                  className="p-1 rounded hover:bg-surface-alt text-muted hover:text-ink transition-colors"
                  title={viewMode === 'target' ? 'Collapse' : 'Expand translation'}
                >
                  {viewMode === 'target' ? '◧' : '⛶'}
                </button>
              </div>
            </div>

            {(() => {
              const translated = activeChunk ? translatedChunks.get(activeChunk.chunk_index) : undefined

              // Bootstrap has no content yet — show analyzing spinner.
              if (analyzing) {
                return (
                  <div className="flex flex-col items-center justify-center h-full text-center space-y-4 px-6">
                    <div className="w-14 h-14 rounded-2xl bg-surface-alt/60 flex items-center justify-center">
                      <Icons.Brain size={24} className="text-accent animate-pulse" />
                    </div>
                    <div>
                      <p className="text-sm text-ink/80 font-medium">{t('translate.bootstrapTitle', 'Đang trích xuất kiến thức truyện…')}</p>
                      <p className="text-xs text-muted mt-1">{t('translate.bootstrapHint', 'Thu thập thuật ngữ, nhân vật và văn phong ban đầu')}</p>
                    </div>
                    <p className="text-[10px] text-muted/60">{t('translate.aiWorkingHint', 'Bạn có thể chuyển tab — tác vụ vẫn chạy nền')}</p>
                  </div>
                )
              }

              if (!activeChunk) {
                return (
                  <div className="flex flex-col items-center justify-center h-full text-center py-12">
                    <div className="w-12 h-12 rounded-full bg-surface-alt/50 flex items-center justify-center mb-3">
                      <Icons.Upload size={20} className="text-muted/60" />
                    </div>
                    <p className="text-sm text-muted italic">{t('translate.importToSeeResult', 'Nhập tệp và bấm dịch để xem kết quả')}</p>
                  </div>
                )
              }

              // Show the translation as soon as THIS chunk has one — even while the
              // rest of the book is still translating — so chunks appear live.
              if (translated) {
                return isSubtitle
                  ? <SubtitleChunkView items={translated} translated chunkIndex={activeChunk.chunk_index} onEdit={handleEditTranslation} />
                  : <ChunkPageEditor items={translated} translated chunkIndex={activeChunk.chunk_index} onEdit={handleEditTranslation} />
              }

              // Active chunk not translated yet, but a run is in progress.
              if (translating) {
                return (
                  <div className="flex flex-col items-center justify-center h-full text-center space-y-4 px-6">
                    <div className="w-14 h-14 rounded-2xl bg-surface-alt/60 flex items-center justify-center">
                      <Icons.Globe size={24} className="text-blue-400 animate-pulse" />
                    </div>
                    <div>
                      <p className="text-sm text-ink/80 font-medium">{t('translate.aiWorkingTitle', 'AI đang dịch…')}</p>
                      <p className="text-xs text-muted mt-1">
                        {localizeTaskStep(translateStep, t) || `${t('task.translating', 'Đang dịch…')} (${chunks.length} ${t('translate.chunksUnit', 'đoạn')} → ${targetLang.toUpperCase()})`}
                      </p>
                    </div>
                    <div className="w-48">
                      <div className="h-2 bg-surface-alt rounded-full overflow-hidden">
                        <div
                          className="h-full rounded-full bg-blue-500 transition-all duration-1000 animate-pulse"
                          style={{ width: `${translatedChunks.size > 0 ? (translatedChunks.size / chunks.length) * 100 : 15}%` }}
                        />
                      </div>
                      <p className="text-[10px] text-muted/60 mt-1">
                        {translatedChunks.size || 0} / {chunks.length} chunks translated — switch chunks to view finished ones
                      </p>
                    </div>
                    <p className="text-[10px] text-muted/60">You can switch tabs — tasks run in background</p>
                  </div>
                )
              }

              return (
                <div className="flex flex-col items-center justify-center h-full text-center py-12">
                  <div className="w-12 h-12 rounded-full bg-surface-alt/50 flex items-center justify-center mb-3">
                    <Icons.Globe size={20} className="text-muted/60" />
                  </div>
                  <p className="text-sm text-muted italic">{t('translate.clickTranslateHint', 'Bấm "Dịch tất cả" để bắt đầu dịch')}</p>
                </div>
              )
            })()}
          </div>
        )}
      </div>
    </section>

      {/* Resume dialog */}
      {showResumeDialog && (
        <ResumeDialog
          t={t}
          onContinue={() => { setShowResumeDialog(false); handleResumeTranslation() }}
          onStartOver={async () => {
            setShowResumeDialog(false)
            if (activeFileId) { try { await discardTranslation(project.id, activeFileId) } catch { /* ignore */ } }
            handleTranslate()
          }}
          onDismiss={() => setShowResumeDialog(false)}
        />
      )}

      {showStoryKnowledge && activeFileId && <StoryKnowledgeDialog key={`${project.id}:${activeFileId}`} projectId={project.id} fileId={activeFileId} onClose={() => setShowStoryKnowledge(false)} />}
      {reviewRunId && activeFileId && <TranslationReviewFindings
        key={`${project.id}:${activeFileId}:${reviewRunId}`}
        projectId={project.id} fileId={activeFileId} runId={reviewRunId}
        onClose={() => setReviewRunId(null)}
        onResumeStyle={async options => {
          const info = await getTranslationActions(project.id, activeFileId)
          const { previewReviewSelection } = await import('../services/api')
          const preview = await previewReviewSelection(project.id, activeFileId, { ...options, knowledge_snapshot: undefined, target_lang: targetLang })
          if (!preview.selected) throw new Error(t('selectiveStyle.noFailedCandidates'))
          if (!window.confirm(`${t('selectiveStyle.confirmRetry')} (${preview.selected})`)) return
          await handleTranslate(options.chapter_indices, { ...options, knowledge_snapshot: preview.knowledge_snapshot, expected_output_hash: info.output_hash })
        }}
        onRetry={() => { setRetryReviewRunId(reviewRunId); setReviewRunId(null); setShowReTranslateDialog(true) }}
        onApplied={async () => {
          const output = await getTranslatedOutput(project.id, activeFileId)
          const next = new Map<number, ChunkItem[]>()
          for (const chunk of output) if (chunk.translated && chunk.items) next.set(chunk.chunk_index, chunk.items)
          setTranslatedChunks(next)
        }}
      />}
      {showReTranslateDialog && activeFileId && <TranslationActionDialog
        key={`${project.id}:${activeFileId}`}
        projectId={project.id} fileId={activeFileId} aiMode={translationMode === 'ai'} targetLang={targetLang}
        chapterIndices={pendingTranslateChapters.current || (selectedChapters.size ? Array.from(selectedChapters) : undefined)} ruleId={activeRuleId || undefined} retryRunId={retryReviewRunId}
        onClose={() => { setShowReTranslateDialog(false); setRetryReviewRunId(undefined) }}
        onStoryKnowledge={() => { setShowReTranslateDialog(false); setRetryReviewRunId(undefined); setShowStoryKnowledge(true) }}
        onStart={options => handleTranslate(pendingTranslateChapters.current, options)}
        onRestored={async () => {
          const output = await getTranslatedOutput(project.id, activeFileId)
          const restored = new Map<number, ChunkItem[]>()
          for (const chunk of output) {
            if (chunk.translated && chunk.items) restored.set(chunk.chunk_index, chunk.items)
          }
          setTranslatedChunks(restored)
          setTranslationResult(null)
        }}
      />}

          {/* Import / Export Dialog */}
          <ImportExportDialog
            open={showImportExport}
            onClose={() => setShowImportExport(false)}
            projectId={project.id}
            activeFileId={activeFileId}
            sourceFormat={selectedSourceFile?.format}
            translatedChunksSize={translatedChunks.size}
            onExport={handleExport}
            onImportFile={handleImportFromDialog}
          />

          {/* Selection Popover (Word-mini quick actions) */}
          {selectionPopover && (
            <div
              style={{ left: selectionPopover.x, top: selectionPopover.y }}
              className="fixed -translate-x-1/2 z-50 flex items-center gap-1 rounded-xl border border-line bg-surface/95 backdrop-blur-md shadow-xl px-1.5 py-1 text-[11px]"
              onMouseDown={(e) => e.preventDefault()}
            >
              <button
                onClick={() => {
                  if (selectionPopover.pane === 'source') setLockSource(selectionPopover.text)
                  else setLockTarget(selectionPopover.text)
                  setShowQuickLock(true)
                  setSelectionPopover(null)
                }}
                className="px-2 py-1 rounded-lg hover:bg-surface-alt text-ink font-medium transition-colors"
              >
                {t('translate.lockTerm', 'Khóa thuật ngữ')}
              </button>
              <span className="text-line">·</span>
              <button
                onClick={() => {
                  setFindText(selectionPopover.text)
                  setShowFindReplace(true)
                  setSelectionPopover(null)
                }}
                className="px-2 py-1 rounded-lg hover:bg-surface-alt text-ink transition-colors"
              >
                {t('translate.findReplace', 'Tìm & Thay')}
              </button>
              <span className="text-line">·</span>
              <button
                onClick={async () => {
                  try {
                    await navigator.clipboard.writeText(selectionPopover.text)
                    toast.success(t('common.copied', 'Đã copy'), selectionPopover.text)
                  } catch { /* ignore */ }
                  setSelectionPopover(null)
                }}
                className="px-2 py-1 rounded-lg hover:bg-surface-alt text-muted hover:text-ink transition-colors"
              >
                {t('common.copy', 'Copy')}
              </button>
              <button
                onClick={() => setSelectionPopover(null)}
                className="px-1 text-muted hover:text-ink"
                aria-label="Đóng"
              >
                ×
              </button>
            </div>
          )}

          {/* Maya-san Floating Busy Card */}
          <FloatingBusyCard state={busyCard} onDismiss={() => setBusyCard(null)} />
    </>
  )
}

// ─── Sub-chunk views ──────────────────────────────────────

/** Inline editable paragraph */
function EditableParagraph({
  text, onChange, className, placeholder,
}: {
  text: string
  onChange: (value: string) => void
  className?: string
  placeholder?: string
}) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(text)
  const taRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => { setDraft(text) }, [text])

  useEffect(() => {
    if (editing && taRef.current) {
      taRef.current.focus()
      taRef.current.style.height = 'auto'
      taRef.current.style.height = taRef.current.scrollHeight + 'px'
    }
  }, [editing])

  const commit = () => {
    setEditing(false)
    if (draft !== text) onChange(draft)
  }

  if (editing) {
    return (
      <textarea
        ref={taRef}
        value={draft}
        onChange={e => setDraft(e.target.value)}
        onBlur={commit}
        onKeyDown={e => {
          if (e.key === 'Enter' && e.ctrlKey) { commit(); return }
          if (e.key === 'Escape') { setDraft(text); setEditing(false); return }
          if ((e.ctrlKey || e.metaKey) && (e.key.toLowerCase() === 'i' || e.key.toLowerCase() === 'b')) {
            const el = taRef.current
            if (!el) return
            e.preventDefault()
            const start = el.selectionStart ?? 0
            const end = el.selectionEnd ?? 0
            const marker = e.key.toLowerCase() === 'b' ? '**' : '*'
            const sel = draft.slice(start, end)
            setDraft(draft.slice(0, start) + marker + sel + marker + draft.slice(end))
            requestAnimationFrame(() => {
              if (!taRef.current) return
              taRef.current.focus()
              taRef.current.setSelectionRange(start + marker.length, end + marker.length)
            })
          }
        }}
        className={`bg-surface-alt border border-accent/40 rounded-lg px-2 py-1 text-sm leading-relaxed w-full resize-none focus:outline-none focus:border-accent ${className || ''}`}
        placeholder={placeholder}
      />
    )
  }

  return (
    <p
      onDoubleClick={() => setEditing(true)}
      className={`cursor-text hover:bg-surface-alt/50 rounded px-1 -mx-1 transition-colors ${className || ''}`}
      title="Double-click to edit"
    >
      {text}
    </p>
  )
}

function NovelChunkView({
  items, translated = false, chunkIndex, onEdit,
}: {
  items: ChunkItem[]
  translated?: boolean
  chunkIndex: number
  onEdit: (chunkIndex: number, itemIndex: number, value: string) => void
}) {
  return (
    <div className="space-y-3">
      {items.map((item, i) => (
        <EditableParagraph
          key={i}
          text={translated ? (item.translation ?? item.text) : item.text}
          onChange={v => onEdit(chunkIndex, i, v)}
          className={translated ? 'text-muted italic' : 'text-ink'}
        />
      ))}
    </div>
  )
}

function SubtitleChunkView({
  items, translated = false, chunkIndex, onEdit,
}: {
  items: ChunkItem[]
  translated?: boolean
  chunkIndex: number
  onEdit: (chunkIndex: number, itemIndex: number, value: string) => void
}) {
  const [editingIdx, setEditingIdx] = useState<number | null>(null)
  const [draft, setDraft] = useState('')
  const taRef = useRef<HTMLTextAreaElement>(null)

  useEffect(() => {
    if (editingIdx !== null && taRef.current) {
      taRef.current.focus()
    }
  }, [editingIdx])

  const commit = (idx: number) => {
    if (editingIdx === null) return
    const item = items[idx]
    const currentText = translated ? (item.translation ?? item.text) : item.text
    if (draft !== currentText) onEdit(chunkIndex, idx, draft)
    setEditingIdx(null)
  }

  return (
    <div className="space-y-2">
      {items.map((item, i) => {
        const text = translated ? (item.translation ?? item.text) : item.text
        const isEditing = editingIdx === i
        return (
          <div key={i} className="flex gap-3 text-xs group hover:bg-surface/50 rounded p-1 -mx-1">
            <span className="text-muted/60 font-mono w-8 shrink-0">
              #{item.index ?? i + 1}
            </span>
            <span className="text-muted/60 font-mono w-24 shrink-0">
              {item.start}
            </span>
            {isEditing ? (
              <textarea
                ref={taRef}
                value={draft}
                onChange={e => setDraft(e.target.value)}
                onBlur={() => commit(i)}
                onKeyDown={e => { if (e.key === 'Enter' && e.ctrlKey) commit(i); if (e.key === 'Escape') setEditingIdx(null) }}
                className="flex-1 bg-surface-alt border border-accent/40 rounded px-1 py-0.5 text-xs resize-none focus:outline-none focus:border-accent"
                rows={2}
              />
            ) : (
              <span
                onDoubleClick={() => { setEditingIdx(i); setDraft(text) }}
                className={`flex-1 cursor-text hover:bg-surface-alt/50 rounded px-1 -mx-1 ${translated ? 'text-muted italic' : 'text-ink'}`}
                title="Double-click to edit"
              >
                {item.speaker && (
                  <span className="text-emerald-500 font-medium mr-1">
                    [{item.speaker}]
                  </span>
                )}
                {text}
              </span>
            )}
          </div>
        )
      })}
    </div>
  )
}




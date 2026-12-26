/**
 * NovelFlow AI — Application shell.
 *
 * Architecture: React UI → Service Layer → Desktop Adapter → Electron/Tauri
 * Never import Electron APIs directly in UI components.
 */

import { useEffect, useState, useCallback, useRef, useMemo, lazy, Suspense } from 'react'
import { useAppStore, type ViewId } from './stores/app'
import { wsService } from './services/websocket'
import {
  isSoundEnabled,
  setSoundEnabled,
  setDesktopNotifyEnabled,
  ensureNotifyPermission,
  playChime,
} from './utils/notifier'
import {
  fetchHealth,
  listProjects,
  importFile,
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
  listMemoryFiles,
  readMemoryFile,
  updateProject,
  detectLanguage,
  listLanguages,
  updateChunkItems,
  addDictionaryEntry,
  fastTranslate,
  type ProjectData,
  type SourceFileInfo,
  type ChunkData,
  type ChunkItem,
  type DirectorAnalyzeResult,
  type MemoryFileData,
  type TranslationResult,
  type ExportResult,
  type LanguageInfo,
  getCostEstimate,
  getSession,
  saveSessionAsProject,
  deleteSession,
  type CostEstimate,
} from './services/api'
import { getDesktopAdapter, readImportFile } from './adapters/desktop'
import ProjectDialog from './components/ProjectDialog'
import ProjectDashboard from './components/ProjectDashboard'
import ProjectFeed from './components/ProjectFeed'
import ChunkPageEditor from './components/ChunkPageEditor'
import { useEditQueue } from './hooks/useEditQueue'
import ResumeDialog from './components/ResumeDialog'
import TranslationReviewFindings from './components/TranslationReviewFindings'
import DocxParagraphPreview from './components/DocxParagraphPreview'
import { getTranslationActions, type TranslationActionOptions, type BookStructureOptions } from './services/api'
import ActivityFeed, { type ActivityEntry } from './components/ActivityFeed'
import ToastContainer, { useToast } from './components/Toast'
import { Icons, Badge, StatusDot, ProgressBar } from './components/Icons'
import { MayaChan, DirectorAvatar, TranslatorAvatar } from './components/Characters'
import { StandaloneHomeScreen } from './components/StandaloneHomeScreen'
import { SessionBanner } from './components/SessionBanner'
import { SaveSessionDialog } from './components/SaveSessionDialog'
import { SegmentedControl, Notice } from './components/ui'
import { useI18n, SUPPORTED } from './hooks/useI18n'
import './index.css'

// Lazy-loaded secondary views & dialogs (code-split from main bundle)
const TranslationView = lazy(() => import('./components/TranslationView'))
const FirstRunWizard = lazy(() => import('./components/FirstRunWizard'))
const ProviderHub = lazy(() => import('./components/ProviderHub'))
const WorldBuilding = lazy(() => import('./components/WorldBuilding'))
const ChapterWorkspace = lazy(() => import('./components/ChapterWorkspace'))
const KnowledgePanel = lazy(() => import('./components/KnowledgePanel'))
const UsageCostPanel = lazy(() => import('./components/UsageCostPanel'))
const ConsolePanel = lazy(() => import('./components/ConsolePanel'))
const LearnPanel = lazy(() => import('./components/LearnPanel'))
const GlobalKnowledgeManager = lazy(() => import('./components/GlobalKnowledgeManager'))
const PromptMaker = lazy(() => import('./components/PromptMaker'))
const ReaderView = lazy(() => import('./components/ReaderView'))
const WebImportDialog = lazy(() => import('./components/WebImportDialog'))
const TranslationActionDialog = lazy(() => import('./components/TranslationActionDialog'))
const StoryKnowledgeDialog = lazy(() => import('./components/StoryKnowledgeDialog'))
const ImportExportDialog = lazy(() => import('./components/ImportExportDialog').then(m => ({ default: m.ImportExportDialog })))
const InstantTranslatePanel = lazy(() => import('./components/InstantTranslatePanel').then(m => ({ default: m.InstantTranslatePanel })))
const FastTranslatePanel = lazy(() => import('./components/FastTranslatePanel').then(m => ({ default: m.FastTranslatePanel })))
const SubtitleAlignDialog = lazy(() => import('./components/SubtitleAlignDialog').then(m => ({ default: m.SubtitleAlignDialog })))
const UtilityHub = lazy(() => import('./components/UtilityHub').then(m => ({ default: m.UtilityHub })))
const DirectorTaskPanel = lazy(() => import('./components/DirectorTaskPanel').then(m => ({ default: m.DirectorTaskPanel })))
const ImportPresetDialog = lazy(() => import('./components/ImportPresetDialog').then(m => ({ default: m.ImportPresetDialog })))

const LazyFallback = () => (
  <div className="flex-1 flex items-center justify-center py-12 text-xs text-muted gap-2">
    <Icons.Loader size={14} />
    <span>Loading…</span>
  </div>
)

// ─── App Shell ─────────────────────────────────────────────

function App() {
  const {
    backendStatus,
    setBackendStatus,
    activeView,
    setActiveView,
    currentProject,
    setCurrentProject,
    setProjects,
    showProjectDialog,
    setShowProjectDialog,
    directorStatus,
    translatorStatus,
    setDirectorStatus,
    setTranslatorStatus,
    activityEntries,
    addActivityEntry,
    clearActivity,
    activityPanelCollapsed,
    setActivityPanelCollapsed,
    activeAnalyzeTaskId,
    setActiveAnalyzeTaskId,
    activeTranslateTaskId,
    setActiveTranslateTaskId,
    setAnalyzeComplete,
    setBootstrapStats,
    setTranslateStep,
    session,
    setSession,
  } = useAppStore()

  const [showInstantTranslate, setShowInstantTranslate] = useState(false)
  const [showSubtitleAlign, setShowSubtitleAlign] = useState(false)
  const [showFastTranslate, setShowFastTranslate] = useState(false)
  const [showImportPreset, setShowImportPreset] = useState(false)
  const [wsConnected, setWsConnected] = useState(false)
  const [onboarded, setOnboarded] = useState(() =>
    localStorage.getItem('mayachan_onboarded') === 'true'
  )
  const [showSaveDialog, setShowSaveDialog] = useState(false)
  const [sessionConflictProject, setSessionConflictProject] = useState<string | null>(null)

  // Toast notifications
  const { toasts, toast, dismissToast } = useToast()

  useEffect(() => {
    const preventFileNavigation = (event: DragEvent) => {
      if (!event.dataTransfer?.types.includes('Files')) return
      event.preventDefault()
      if (event.type === 'drop' && !currentProject) {
        toast.info('Open or create a project before importing files')
        setShowProjectDialog(true)
      }
    }
    window.addEventListener('dragover', preventFileNavigation)
    window.addEventListener('drop', preventFileNavigation)
    return () => {
      window.removeEventListener('dragover', preventFileNavigation)
      window.removeEventListener('drop', preventFileNavigation)
    }
  }, [currentProject, setShowProjectDialog, toast])

  // Backend health check
  const prevStatusRef = useRef<string | null>(null)

  useEffect(() => {
    const checkBackend = async () => {
      try {
        const data = await fetchHealth()
        if (prevStatusRef.current !== 'connected') {
          toast.success('Backend connected', data.message)
        }
        prevStatusRef.current = 'connected'
        setBackendStatus('connected')
      } catch {
        if (prevStatusRef.current !== 'disconnected') {
          toast.warning('Backend disconnected', 'Retrying...')
        }
        prevStatusRef.current = 'disconnected'
        setBackendStatus('disconnected')
      }
    }
    checkBackend()
    const interval = setInterval(checkBackend, 5000)
    return () => clearInterval(interval)
  }, [setBackendStatus, toast])

  // WebSocket
  useEffect(() => {
    if (backendStatus !== 'connected') return

    wsService.connect()
    wsService.on('project:created', () => {})
    wsService.on('project:opened', () => {})

    const checkWs = setInterval(() => {
      const ws = (wsService as any).ws
      setWsConnected(ws?.readyState === WebSocket.OPEN)
    }, 2000)

    return () => {
      clearInterval(checkWs)
      wsService.disconnect()
    }
  }, [backendStatus])

  // Load projects on connect
  useEffect(() => {
    if (backendStatus !== 'connected') return
    listProjects()
      .then(setProjects)
      .catch(() => {})
  }, [backendStatus, setProjects])

  // Session bootstrap - fetch or create session on mount
  useEffect(() => {
    getSession().then((s) => {
      setSession({ session_id: s.session_id, has_content: s.has_content || false })
    }).catch(() => {})
  }, [])

  // Target language change
  const handleTargetLangChange = useCallback(async (code: string) => {
    if (!currentProject) return
    if (code === currentProject.target_lang) return
    try {
      await updateProject(currentProject.id, { target_lang: code })
      setCurrentProject({ ...currentProject, target_lang: code })
      addActivityEntry({
        type: 'system',
        message: `Target language changed to ${code.toUpperCase()}`,
        detail: 'Run Analyze again to regenerate memory in new language',
      })
    } catch (e: any) {
      console.error('Failed to update language:', e)
    }
  }, [currentProject, setCurrentProject, addActivityEntry])

  const handleSaveSession = useCallback(async (name: string) => {
    const s = useAppStore.getState().session
    if (!s?.session_id) return
    try {
      const result = await saveSessionAsProject(s.session_id, name)
      setShowSaveDialog(false)
      // Navigate to new project
      const projects = await listProjects()
      const newProject = projects.find(p => p.id === result.project_id)
      if (newProject) {
        setCurrentProject(newProject)
      }
    } catch (e) {
      console.error('Failed to save session', e)
    }
  }, [])

  const handleDiscardSession = useCallback(async () => {
    const s = useAppStore.getState().session
    if (!s?.session_id) return
    try {
      await deleteSession(s.session_id)
      setSession(null)
      setShowSaveDialog(false)
      // Re-create a fresh session
      const fresh = await getSession()
      setSession({ session_id: fresh.session_id, has_content: false })
    } catch (e) {
      console.error('Failed to discard session', e)
    }
  }, [])

  const handleStandaloneTranslate = useCallback(async (text: string, mode: string, sourceLang: string, targetLang: string) => {
    // For now, just trigger the translate flow — the actual implementation
    // will be connected in [16-PLAN] and [18-PLAN]
    console.log('Standalone translate:', { text, mode, sourceLang, targetLang })
    // Update session has_content flag
    const s = useAppStore.getState().session
    if (s?.session_id) {
      setSession({ session_id: s.session_id, has_content: true })
    }
  }, [])

  // Background task polling (survives tab switches)
  useEffect(() => {
    if (!activeAnalyzeTaskId) return
    const poll = setInterval(async () => {
      try {
        if (activeAnalyzeTaskId) {
          const s = await getTaskStatus(activeAnalyzeTaskId)
          if (s.status === 'completed') {
            setActiveAnalyzeTaskId(null)
            setDirectorStatus('idle')
            setAnalyzeComplete(true)
            // v0.2 bootstrap result shape: {dictionary_count, character_count, ...}
            const r = ((s as any).result || s.final || {}) as Record<string, unknown>
            const terms = Number(r.dictionary_count ?? r.glossary_terms ?? 0)
            const chars = Number(r.character_count ?? r.characters ?? 0)
            setBootstrapStats({ terms, chars })
            addActivityEntry({
              type: 'analyze',
              message: 'Bootstrap completed',
              detail: `${terms} terms, ${chars} characters`,
            })
          } else if (s.status === 'failed') {
            setActiveAnalyzeTaskId(null)
            setDirectorStatus('error')
            const errMsg = (s as any).error || 'Unknown error'
            addActivityEntry({ type: 'error', message: 'Bootstrap failed', detail: errMsg })
          }
        }
      } catch { /* task not ready */ }
    }, 3000)
    return () => clearInterval(poll)
  }, [activeAnalyzeTaskId, activeTranslateTaskId, setActiveAnalyzeTaskId, setActiveTranslateTaskId, setDirectorStatus, setTranslatorStatus, addActivityEntry, setAnalyzeComplete, setBootstrapStats, setTranslateStep])

  // Status dots
  const statusColor = {
    connected: 'text-emerald-400',
    connecting: 'text-amber-400',
    disconnected: 'text-red-400',
  }[backendStatus]

  return (
    <>
      {!onboarded && (
        <Suspense fallback={null}>
          <FirstRunWizard onComplete={() => {
            localStorage.setItem('mayachan_onboarded', 'true')
            setOnboarded(true)
          }} />
        </Suspense>
      )}
      <div className="h-screen overflow-hidden bg-paper text-ink font-sans flex flex-col transition-colors">
      <EditQueueBanner />
      {/* Title bar */}
      <Header
        backendStatus={backendStatus}
        wsConnected={wsConnected}
        statusColor={statusColor}
        onNewProject={() => { setShowInstantTranslate(false); setShowFastTranslate(false); setShowSubtitleAlign(false); setShowProjectDialog(true) }}
        onAiSettings={() => { setShowInstantTranslate(false); setShowFastTranslate(false); setShowSubtitleAlign(false); setActiveView('providers') }}
        onUtilities={() => { setShowInstantTranslate(false); setShowFastTranslate(false); setShowSubtitleAlign(false); setActiveView('utilities') }}
      />

      {session?.session_id && !currentProject && (
        <SessionBanner onSaveAsProject={() => setShowSaveDialog(true)} />
      )}

      <div className="flex flex-1 overflow-hidden">
        {/* Sidebar */}
        <Sidebar
          activeView={activeView}
          onNavigate={setActiveView}
          directorStatus={directorStatus}
          translatorStatus={translatorStatus}
          backendStatus={backendStatus}
          currentProject={currentProject}
          onAiSettings={() => { setShowInstantTranslate(false); setShowFastTranslate(false); setShowSubtitleAlign(false); setActiveView('providers') }}
        />

        {/* Content + Activity */}
        <div className="flex-1 flex flex-col overflow-hidden min-w-0">
          <Suspense fallback={<LazyFallback />}>
          <ContentArea
            activeView={activeView}
            currentProject={currentProject}
            onOpenProject={() => setShowProjectDialog(true)}
            onTranslate={handleStandaloneTranslate}
            onOpenInstant={() => { setShowFastTranslate(false); setShowSubtitleAlign(false); setShowInstantTranslate(v => !v) }}
            onOpenFast={() => { setShowInstantTranslate(false); setShowSubtitleAlign(false); setShowFastTranslate(v => !v) }}
            onOpenSubtitleAlign={() => { setShowInstantTranslate(false); setShowFastTranslate(false); setShowSubtitleAlign(v => !v) }}
            onOpenModelManager={() => { setShowInstantTranslate(false); setShowFastTranslate(false); setShowSubtitleAlign(false); setActiveView('providers') }}
            onOpenDirectorTasks={() => { setShowInstantTranslate(false); setShowFastTranslate(false); setShowSubtitleAlign(false); setActiveView('director-tasks') }}
            onOpenImportPreset={() => { setShowInstantTranslate(false); setShowFastTranslate(false); setShowSubtitleAlign(false); setShowImportPreset(true) }}
          />
          </Suspense>

          {/* Activity feed (bottom panel) */}
          <ActivityFeed
            entries={activityEntries}
            onClear={clearActivity}
            collapsed={activityPanelCollapsed}
            onToggle={() => setActivityPanelCollapsed(!activityPanelCollapsed)}
          />

          {/* Toast notifications */}
          <ToastContainer toasts={toasts} onDismiss={dismissToast} />
        </div>
      </div>
      {/* Status bar */}
      <StatusBar currentProject={currentProject} />

      {/* Dialog */}
      <ProjectDialog />

      <Suspense fallback={null}>
      {showInstantTranslate && (
        <InstantTranslatePanel onClose={() => setShowInstantTranslate(false)} />
      )}

      {showFastTranslate && (
        <FastTranslatePanel onClose={() => setShowFastTranslate(false)} />
      )}

      {showSubtitleAlign && (
        <SubtitleAlignDialog onClose={() => setShowSubtitleAlign(false)} />
      )}

      {showImportPreset && (
        <ImportPresetDialog
          onClose={() => setShowImportPreset(false)}
          onPick={(presetId) => {
            setShowImportPreset(false)
            if (presetId === 'subtitle') {
              setShowSubtitleAlign(true)
            } else if (currentProject) {
              setActiveView('translation')
            } else {
              setShowProjectDialog(true)
            }
          }}
        />
      )}
      </Suspense>

      {showSaveDialog && (
        <SaveSessionDialog
          onSave={handleSaveSession}
          onDiscard={handleDiscardSession}
          onClose={() => setShowSaveDialog(false)}
        />
      )}
    </div>
    </>
  )
}
function Header({
  backendStatus,
  wsConnected,
  statusColor,
  onNewProject,
  onAiSettings,
  onUtilities,
}: {
  backendStatus: string
  wsConnected: boolean
  statusColor: string
  onNewProject: () => void
  onAiSettings: () => void
  onUtilities: () => void
}) {
  const { t, lang, setLang } = useI18n()
  const currentProject = useAppStore((s) => s.currentProject)
  const setCurrentProject = useAppStore((s) => s.setCurrentProject)
  const setActiveView = useAppStore((s) => s.setActiveView)
  const [isDark, setIsDark] = useState(() => document.documentElement.classList.contains('dark'))
  const [notifyOn, setNotifyOn] = useState<boolean>(() => isSoundEnabled())
  void onUtilities

  const toggleNotify = () => {
    const next = !notifyOn
    setNotifyOn(next)
    setSoundEnabled(next)
    setDesktopNotifyEnabled(next)
    if (next) {
      ensureNotifyPermission()
      playChime('info')
    }
  }

  const toggleDark = () => {
    const next = !document.documentElement.classList.contains('dark')
    document.documentElement.classList.toggle('dark', next)
    setIsDark(next)
  }

  return (
    <header className="h-13 border-b border-line px-4 md:px-5 flex items-center justify-between gap-3 shrink-0 bg-surface/90 backdrop-blur-md z-20">
      {/* Left: Brand + Active Project Breadcrumb */}
      <div className="flex items-center gap-3 min-w-0">
        <button
          onClick={() => setActiveView('feed')}
          className="flex items-center gap-2.5 group shrink-0 text-left"
          title={t('feed.title', 'Projects')}
        >
          <img
            src="/assets/maya-icon.png"
            alt="Maya-san TL"
            className="w-8 h-8 rounded-lg object-cover border border-line/80 shadow-xs"
            onError={(e) => { (e.currentTarget as HTMLImageElement).src = '/assets/maya-logo.svg' }}
          />
          <div className="flex items-baseline gap-2">
            <h1 className="text-[15px] font-display font-semibold tracking-tight text-ink group-hover:text-accent transition-colors select-none">
              {t('app.title', 'Maya-san TL')}
            </h1>
            <span className="hidden sm:inline-block text-[10px] font-medium uppercase tracking-widest px-1.5 py-0.5 rounded bg-accent/10 text-accent">
              Studio
            </span>
          </div>
        </button>

        {currentProject && (
          <div className="hidden md:flex items-center gap-2 pl-3 border-l border-line min-w-0">
            <button
              onClick={() => setActiveView('dashboard')}
              className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg bg-surface-alt border border-line hover:border-accent/40 text-xs text-ink truncate max-w-[240px] transition-colors"
            >
              <Icons.Book size={12} className="text-accent shrink-0" />
              <span className="truncate font-medium">{currentProject.name}</span>
              <span className="text-[10px] text-muted shrink-0">
                {(currentProject.source_lang || 'AUTO').toUpperCase()}→{(currentProject.target_lang || 'VI').toUpperCase()}
              </span>
            </button>
            <button
              onClick={() => { setCurrentProject(null); setActiveView('dashboard') }}
              className="p-1 rounded-md text-muted hover:text-ink hover:bg-surface-alt transition-colors"
              title={t('header.closeProject', 'Close project')}
            >
              <Icons.X size={13} />
            </button>
          </div>
        )}
      </div>

      {/* Right: Status, Controls, CTA */}
      <div className="flex items-center gap-2 shrink-0">
        {/* Compact Connection Pill */}
        <div
          className="hidden sm:flex items-center gap-2.5 px-2.5 py-1 rounded-full bg-surface-alt/80 border border-line text-[11px]"
          title={`API: ${backendStatus} · WebSocket: ${wsConnected ? 'connected' : 'disconnected'}`}
        >
          <span className="flex items-center gap-1.5">
            <span className={`inline-block w-1.5 h-1.5 rounded-full ${statusColor.replace('text', 'bg')}`} />
            <span className="text-muted font-medium">{t('header.apiStatus', 'API')}</span>
          </span>
          <span className="w-px h-3 bg-line" />
          <span className="flex items-center gap-1.5">
            <span className={`inline-block w-1.5 h-1.5 rounded-full ${wsConnected ? 'bg-emerald-500' : 'bg-muted/50'}`} />
            <span className="text-muted font-medium">WS</span>
          </span>
        </div>

        {/* Language switcher */}
        <select
          value={lang}
          onChange={(e) => setLang(e.target.value)}
          aria-label="UI Language"
          className="bg-surface-alt border border-line rounded-lg px-2 py-1 text-xs text-ink focus:outline-none focus:border-accent cursor-pointer"
        >
          {Object.entries(SUPPORTED).map(([code, name]) => (
            <option key={code} value={code}>{name}</option>
          ))}
        </select>

        {/* AI Settings */}
        <button
          onClick={onAiSettings}
          className="p-1.5 rounded-lg border border-transparent hover:border-line hover:bg-surface-alt text-muted hover:text-ink transition-colors"
          title={t('ai.settings', 'AI Providers & Settings')}
        >
          <Icons.Settings size={15} />
        </button>

        {/* Sound & Desktop Notification toggle */}
        <button
          onClick={toggleNotify}
          className={`p-1.5 rounded-lg border border-transparent hover:border-line hover:bg-surface-alt transition-colors ${
            notifyOn ? 'text-accent' : 'text-muted/60 hover:text-ink'
          }`}
          title={notifyOn ? t('header.notifyOn', 'Thông báo & âm thanh: Đang bật (bấm để tắt)') : t('header.notifyOff', 'Thông báo & âm thanh: Đang tắt (bấm để bật)')}
        >
          {notifyOn ? <Icons.Bell size={15} /> : <Icons.BellOff size={15} />}
        </button>

        {/* Dark mode toggle */}
        <button
          onClick={toggleDark}
          className="p-1.5 rounded-lg border border-transparent hover:border-line hover:bg-surface-alt text-muted hover:text-ink transition-colors"
          title={isDark ? 'Switch to light mode' : 'Switch to dark mode'}
        >
          {isDark ? <Icons.Sun size={15} /> : <Icons.Moon size={15} />}
        </button>

        {/* New project CTA */}
        <button
          onClick={onNewProject}
          className="flex items-center gap-1.5 px-3 py-1.5 text-xs font-medium bg-accent hover:bg-accent-hover text-accent-text rounded-lg shadow-xs transition-colors"
        >
          <Icons.Plus size={14} />
          <span>{t('header.newProject', 'New Project')}</span>
        </button>
      </div>
    </header>
  )
}

// ─── Language Switcher ─────────────────────────────────────

function LanguageSwitcher({
  currentLang,
  onChange,
}: {
  currentLang: string
  onChange: (code: string) => void
}) {
  const [langs, setLangs] = useState<any[]>([])
  const [open, setOpen] = useState(false)

  useEffect(() => {
    listLanguages().then(setLangs).catch(() => {})
  }, [])

  return (
    <div className="relative mt-0.5">
      <button
        onClick={() => setOpen(!open)}
        className="flex items-center gap-1 text-xs px-1.5 py-0.5 rounded bg-accent/10 text-accent font-medium hover:bg-accent/20 transition-colors"
      >
        {currentLang?.toUpperCase?.() || currentLang}
        <span className="text-[10px] opacity-60">▼</span>
      </button>
      {open && (
        <>
        <div className="absolute top-full left-0 mt-1 w-48 bg-surface-alt border border-line rounded-lg shadow-xl z-50 py-1 max-h-52 overflow-y-auto"
          onMouseLeave={() => setOpen(false)}>
          {langs.map((l: any) => (
            <button
              key={l.code}
              onClick={() => { onChange(l.code); setOpen(false) }}
              className={`w-full text-left px-3 py-1.5 text-xs transition-colors ${
                l.code === currentLang
                  ? 'bg-accent/10 text-accent'
                  : 'text-ink hover:bg-line'
              }`}
            >
              {l.native_name} ({l.name})
            </button>
          ))}
        </div>
        <p className="absolute top-full left-0 mt-[200px] w-48 text-[10px] text-muted px-1 z-50">
          Memory shows in target language.<br/>Re-run 🧠 Analyze to update.
        </p>
        </>
      )}
    </div>
  )
}

// ─── Sidebar ────────────────────────────────────────────────

function Sidebar({
  activeView,
  onNavigate,
  directorStatus,
  translatorStatus,
  backendStatus,
  currentProject,
  onAiSettings,
}: {
  activeView: ViewId
  onNavigate: (view: ViewId) => void
  directorStatus: string
  translatorStatus: string
  backendStatus: 'connected' | 'connecting' | 'disconnected'
  currentProject: ProjectData | null
  onAiSettings: () => void
}) {
  const { t } = useI18n()
  const [showMore, setShowMore] = useState(false)

  const primaryItems: { id: ViewId; icon: React.ReactNode; label: string }[] = [
    { id: 'feed', icon: <Icons.Home size={16} />, label: t('feed.title', 'Trang chủ') },
    ...(currentProject ? [
      { id: 'translation' as ViewId, icon: <Icons.RefreshCw size={16} />, label: t('sidebar.translation', 'Dịch thuật') },
    ] : []),
    { id: 'reader', icon: <Icons.Book size={16} />, label: t('sidebar.reader', 'Đọc duyệt') },
    { id: 'memory', icon: <Icons.Brain size={16} />, label: t('sidebar.memory', 'Kho tri thức') },
    { id: 'providers', icon: <Icons.Plug size={16} />, label: t('sidebar.providers', 'AI Providers') },
  ]

  const advancedItems: { id: ViewId; icon: React.ReactNode; label: string }[] = [
    ...(currentProject ? [
      { id: 'dashboard' as ViewId, icon: <Icons.FolderOpen size={16} />, label: t('sidebar.dashboard', 'Tổng quan') },
      { id: 'chapter-workspace' as ViewId, icon: <Icons.Layers size={16} />, label: t('sidebar.chapters', 'Chương') },
    ] : []),
    { id: 'usage-cost', icon: <Icons.BarChart size={16} />, label: t('usage.title', 'Chi phí & Token') },
    { id: 'prompt-maker', icon: <Icons.Sparkles size={16} />, label: t('sidebar.styleRules', 'Luật văn phong') },
    { id: 'utilities', icon: <Icons.Settings size={16} />, label: t('sidebar.utilities', 'Tiện ích') },
    { id: 'director-tasks', icon: <Icons.Brain size={16} />, label: t('sidebar.directorTasks', 'Tác vụ Director') },
    { id: 'console', icon: <Icons.MessageSquare size={16} />, label: t('sidebar.assistant', 'Trợ lý AI') },
    { id: 'learn', icon: <Icons.Book size={16} />, label: t('sidebar.learn', 'Học từ bản dịch') },
    { id: 'global-knowledge', icon: <Icons.Globe size={16} />, label: t('sidebar.globalKnowledge', 'Tri thức toàn cục') },
  ]

  const moreOpen = showMore || advancedItems.some((item) => item.id === activeView)

  const statusColor: Record<string, string> = {
    idle: 'text-muted',
    working: 'text-amber-400',
    error: 'text-red-400',
  }

  return (
    <aside className="w-58 border-r border-line px-3 py-3.5 flex flex-col gap-3 shrink-0 bg-surface/75 backdrop-blur-md overflow-y-auto">
      {/* Active Project Card */}
      {currentProject && (
        <div className="px-2.5 py-2.5 rounded-xl bg-surface-alt border border-line/80 shadow-2xs">
          <div className="text-[10px] uppercase tracking-widest text-muted/70 mb-0.5">
            {t('sidebar.activeProject', 'Active Novel')}
          </div>
          <div className="text-sm font-display font-semibold text-ink truncate" title={currentProject.name}>
            {currentProject.name}
          </div>
          <div className="mt-1.5 flex items-center justify-between text-[10px] text-muted">
            <span className="px-1.5 py-0.5 rounded bg-accent/10 text-accent font-medium">
              {(currentProject.source_lang || 'AUTO').toUpperCase()} → {(currentProject.target_lang || 'VI').toUpperCase()}
            </span>
          </div>
        </div>
      )}

      {/* Navigation: 5 clean primary items + collapsible Advanced tools */}
      <nav className="flex flex-col gap-2">
        <div className="flex flex-col gap-0.5">
          {primaryItems.map((item) => {
            const isActive = activeView === item.id
            return (
              <button
                key={item.id}
                onClick={() => onNavigate(item.id)}
                className={`relative flex items-center gap-2.5 px-2.5 py-2 rounded-lg text-[13px] transition-all text-left ${
                  isActive
                    ? 'bg-accent/12 text-accent font-medium'
                    : 'text-muted hover:text-ink hover:bg-surface-alt/80'
                }`}
              >
                {isActive && (
                  <span className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r-full bg-accent" />
                )}
                <span className={isActive ? 'text-accent' : 'text-muted/80'}>{item.icon}</span>
                <span className="truncate">{item.label}</span>
              </button>
            )
          })}
        </div>

        <div className="pt-2 border-t border-line/60">
          <button
            onClick={() => setShowMore((v) => !v)}
            className="w-full flex items-center justify-between px-2.5 py-1.5 rounded-lg text-[11px] font-semibold uppercase tracking-[0.12em] text-muted/75 hover:text-ink hover:bg-surface-alt/60 transition-colors"
          >
            <span>{t('sidebar.moreTools', 'Công cụ khác')}</span>
            <span className="text-[10px]">{moreOpen ? '▾' : '▸'}</span>
          </button>
          {moreOpen && (
            <div className="mt-1 flex flex-col gap-0.5">
              {advancedItems.map((item) => {
                const isActive = activeView === item.id
                return (
                  <button
                    key={item.id}
                    onClick={() => onNavigate(item.id)}
                    className={`relative flex items-center gap-2.5 px-2.5 py-1.5 rounded-lg text-[12px] transition-all text-left ${
                      isActive
                        ? 'bg-accent/12 text-accent font-medium'
                        : 'text-muted hover:text-ink hover:bg-surface-alt/80'
                    }`}
                  >
                    {isActive && (
                      <span className="absolute left-0 top-1.5 bottom-1.5 w-[3px] rounded-r-full bg-accent" />
                    )}
                    <span className={isActive ? 'text-accent' : 'text-muted/80'}>{item.icon}</span>
                    <span className="truncate">{item.label}</span>
                  </button>
                )
              })}
            </div>
          )}
        </div>
      </nav>

      {/* Maya-san & AI Workers Status Card */}
      <div className="mt-auto pt-3 border-t border-line">
        <div className="rounded-xl bg-surface-alt/70 border border-line/70 px-2.5 py-2 space-y-2">
          <div className="flex items-center gap-2">
            <MayaChan
              size={44}
              mood={
                backendStatus === 'disconnected'
                  ? 'offline'
                  : translatorStatus === 'error' || directorStatus === 'error'
                    ? 'error'
                    : translatorStatus === 'working' || directorStatus === 'working'
                      ? 'working'
                      : activeView === 'reader'
                        ? 'reading'
                        : currentProject
                          ? 'happy'
                          : 'idle'
              }
            />
            <div className="min-w-0">
              <div className="text-[11px] font-semibold text-ink truncate">Maya-san</div>
              <div className="text-[10px] text-muted truncate">
                {backendStatus === 'disconnected'
                  ? t('maya.offline', 'Mất kết nối rồi…')
                  : translatorStatus === 'error' || directorStatus === 'error'
                    ? t('maya.error', 'Ối, gặp lỗi rồi!')
                    : translatorStatus === 'working' || directorStatus === 'working'
                      ? t('maya.working', 'Đang dịch nghiêm túc…')
                      : activeView === 'reader'
                        ? t('maya.reading', 'Đang đọc duyệt…')
                        : currentProject
                          ? t('maya.ready', 'Sẵn sàng dịch~')
                          : t('maya.waiting', 'Chờ dự án mới~')}
              </div>
            </div>
          </div>
          <div className="flex items-center justify-between text-[11px] pt-1 border-t border-line/60">
            <div className="flex items-center gap-1.5 min-w-0">
              <DirectorAvatar size={16} status={directorStatus === 'working' ? 'working' : directorStatus === 'error' ? 'error' : 'idle'} />
              <span className="text-ink/80 truncate">{t('sidebar.director', 'Director')}</span>
            </div>
            <span className={`text-[10px] font-medium ${statusColor[directorStatus]}`}>
              {t(`sidebar.${directorStatus}`, directorStatus)}
            </span>
          </div>
          <div className="flex items-center justify-between text-[11px]">
            <div className="flex items-center gap-1.5 min-w-0">
              <TranslatorAvatar size={16} status={translatorStatus === 'working' ? 'working' : translatorStatus === 'error' ? 'error' : 'idle'} />
              <span className="text-ink/80 truncate">{t('sidebar.translator', 'Translator')}</span>
            </div>
            <span className={`text-[10px] font-medium ${statusColor[translatorStatus]}`}>
              {t(`sidebar.${translatorStatus}`, translatorStatus)}
            </span>
          </div>
        </div>
      </div>
    </aside>
  )
}

// ─── Content Area ───────────────────────────────────────────

function ContentArea({
  activeView,
  currentProject,
  onOpenProject,
  onTranslate,
  onOpenInstant,
  onOpenFast,
  onOpenSubtitleAlign,
  onOpenModelManager,
  onOpenDirectorTasks,
  onOpenImportPreset,
}: {
  activeView: ViewId
  currentProject: ProjectData | null
  onOpenProject: () => void
  onTranslate: (text: string, mode: string, sourceLang: string, targetLang: string) => void
  onOpenInstant: () => void
  onOpenFast: () => void
  onOpenSubtitleAlign: () => void
  onOpenModelManager: () => void
  onOpenDirectorTasks: () => void
  onOpenImportPreset: () => void
}) {
  const { t } = useI18n()
  const activeRuleId = useAppStore((s) => s.activeRuleId)
  const setActiveRuleId = useAppStore((s) => s.setActiveRuleId)

  // Views that work without a project
  if (activeView === 'feed') {
    return <ProjectFeed />
  }
  if (activeView === 'learn') {
    return <LearnPanel project={currentProject} />
  }
  if (activeView === 'global-knowledge') {
    return <GlobalKnowledgeManager />
  }
  if (activeView === 'console') {
    return <ConsolePanel key={currentProject?.id || 'global'} project={currentProject} />
  }
  if (activeView === 'utilities') {
    return (
      <UtilityHub
        project={currentProject}
        onOpenInstant={onOpenInstant}
        onOpenFast={onOpenFast}
        onOpenSubtitleAlign={onOpenSubtitleAlign}
        onOpenModelManager={onOpenModelManager}
        onOpenDirectorTasks={onOpenDirectorTasks}
        onOpenImportPreset={onOpenImportPreset}
        onOpenProject={onOpenProject}
        onNavigateTranslation={() => useAppStore.getState().setActiveView('translation')}
      />
    )
  }
  if (activeView === 'providers') {
    return <ProviderHub project={currentProject} />
  }
  if (activeView === 'director-tasks') {
    return (
      <DirectorTaskPanel
        project={currentProject}
        onSubtitleAlign={onOpenSubtitleAlign}
      />
    )
  }

  // All other views need a project — fall back to the project gallery (feed)
  // instead of an empty welcome screen so the user always lands somewhere useful.
  if (!currentProject) {
    return <StandaloneHomeScreen onTranslate={onTranslate} />
  }

  // Project loaded — show view-specific content
  switch (activeView) {
    case 'dashboard':
      return <ProjectDashboard project={currentProject} onNavigate={(view) => useAppStore.getState().setActiveView(view as ViewId)} />
    case 'translation':
      return <TranslationView project={currentProject} />
    case 'chapter-workspace':
      return <ChapterWorkspace project={currentProject} />
    case 'memory':
    case 'glossary':
      return <WorldBuilding project={currentProject} />
    case 'reader':
      return <ReaderView project={currentProject} />
    case 'prompt-maker':
      return (
        <PromptMaker
          projectId={currentProject!.id}
          show={true}
          inline={true}
          onClose={() => useAppStore.getState().setActiveView('dashboard')}
          onSelectRule={setActiveRuleId}
          activeRuleId={activeRuleId}
        />
      )
    case 'usage-cost':
      return <UsageCostPanel projectId={currentProject.id} />
    default:
      return <TranslationView project={currentProject} />
  }
}

// ─── Memory Content Helpers ─────────────────────────────────

function hasUsefulMemoryContent(memoryType: string, content: string): boolean {
  if (!content || content.trim().length === 0) return false
  const lines = content.split('\n').map(l => l.trim()).filter(l => l.length > 0)

  switch (memoryType) {
    case 'glossary':
      return lines.some(l => l.startsWith('- **') && l.includes('**'))
    case 'characters':
      return lines.some(l => {
        if (!l.startsWith('## ')) return false
        const title = l.slice(3).toLowerCase()
        return title !== 'characters' && title !== 'character speech profiles' && title !== 'title' && title !== 'header'
      })
    case 'relationship':
      return lines.some(l => l.startsWith('- **') && l.includes('**'))
    case 'summaries': {
      const meaningful = lines.filter(l => {
        const lower = l.toLowerCase()
        return (
          !lower.startsWith('#') &&
          !lower.includes('autogenerated') &&
          !lower.includes('generated by') &&
          !lower.includes('---') &&
          l.length > 10
        )
      })
      return meaningful.length > 0
    }
    default:
      return false
  }
}

// ─── Status Bar ─────────────────────────────────────────────

function StatusBar({ currentProject }: { currentProject: ProjectData | null }) {
  const { t } = useI18n()
  return (
    <footer className="border-t border-line bg-surface px-4 py-1 flex items-center gap-4 text-[11px] text-muted shrink-0">
      <span className="font-medium text-ink/80">Maya-san TL {t('app.version')}</span>
      <span>·</span>
      <span>Author: TChau Kien Hung</span>
      {currentProject && (
        <>
          <span>·</span>
          <span>{currentProject.name}</span>
        </>
      )}
      <span className="ml-auto">{t('app.ready')}</span>
    </footer>
  )
}

export default App


function EditQueueBanner() {
  const queue = useEditQueue()
  if (queue.status === 'saved') return null
  return <div role="status" className="flex items-center justify-between gap-3 bg-amber-900 px-4 py-2 text-sm text-white">
    <span>{queue.status === 'storage-error'
      ? 'Không thể lưu bản nháp trên thiết bị. Hãy giữ ứng dụng mở và thử lưu lại.'
      : queue.status === 'error'
        ? `Không thể lưu ${queue.count} thay đổi. Bản nháp được giữ trên thiết bị; hãy kiểm tra kết nối và thử lại.`
        : `Đang lưu ${queue.count} thay đổi…`}</span>
    {(queue.status === 'error' || queue.status === 'storage-error') && <button onClick={() => void queue.retry()} className="shrink-0 rounded border border-white/50 px-3 py-1">Thử lưu lại</button>}
  </div>
}

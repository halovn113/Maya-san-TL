import { create } from 'zustand'
import { confirmDiscardMemoryDrafts } from '../services/memoryDraftGuard'
import type { ProjectData, SourceFileInfo, ChunkData, ChunkItem } from '../services/api'
import type { ActivityEntry } from '../components/ActivityFeed'

// ─── Navigation ─────────────────────────────────────────────

export type ViewId = 'welcome' | 'feed' | 'dashboard' | 'projects' | 'translation' | 'memory' | 'glossary' | 'console' | 'learn' | 'reader' | 'global-knowledge' | 'prompt-maker' | 'chapter-workspace' | 'usage-cost' | 'utilities' | 'director-tasks' | 'providers'

// ─── Store ──────────────────────────────────────────────────

interface AppState {
  // Backend connectivity
  backendStatus: 'disconnected' | 'connecting' | 'connected'
  setBackendStatus: (status: 'disconnected' | 'connecting' | 'connected') => void

  // Navigation
  activeView: ViewId
  setActiveView: (view: ViewId) => void

  // Project
  currentProject: ProjectData | null
  setCurrentProject: (project: ProjectData | null | ((prev: ProjectData | null) => ProjectData | null)) => void
  projects: ProjectData[]
  setProjects: (projects: ProjectData[]) => void

  // UI dialogs
  showProjectDialog: boolean
  setShowProjectDialog: (show: boolean) => void

  // AI workers status
  directorStatus: 'idle' | 'working' | 'error'
  translatorStatus: 'idle' | 'working' | 'error'
  setDirectorStatus: (status: 'idle' | 'working' | 'error') => void
  setTranslatorStatus: (status: 'idle' | 'working' | 'error') => void

  // Activity feed
  activityEntries: ActivityEntry[]
  addActivityEntry: (entry: Omit<ActivityEntry, 'id' | 'timestamp'>) => void
  clearActivity: () => void

  // UI panels
  activityPanelCollapsed: boolean
  setActivityPanelCollapsed: (collapsed: boolean) => void

  // Background tasks
  activeAnalyzeTaskId: string | null
  setActiveAnalyzeTaskId: (id: string | null) => void
  activeTranslateTaskId: string | null
  setActiveTranslateTaskId: (id: string | null) => void

  // Active file (survives tab switches)
  activeFileId: string | null
  setActiveFileId: (id: string | null) => void
  selectedFileIds: string[]
  setSelectedFileIds: (ids: string[]) => void
  multiTranslateTaskId: string | null
  setMultiTranslateTaskId: (id: string | null) => void

  // Active translation rule (Prompt Maker)
  activeRuleId: string | null
  setActiveRuleId: (id: string | null) => void

  // Ephemeral session (mutually exclusive with currentProject)
  session: { session_id: string | null; has_content: boolean } | null
  setSession: (session: { session_id: string | null; has_content: boolean } | null) => void

  // Translation view state (survives tab switches)
  sourceFiles: SourceFileInfo[]
  setSourceFiles: (files: SourceFileInfo[]) => void
  chunks: ChunkData[]
  setChunks: (chunks: ChunkData[]) => void
  activeChunkIdx: number
  setActiveChunkIdx: (idx: number) => void
  directorConnected: boolean
  setDirectorConnected: (connected: boolean) => void
  analyzeComplete: boolean
  setAnalyzeComplete: (complete: boolean) => void
  // v0.2 bootstrap result stats (dictionary/character counts from Phase 0)
  bootstrapStats: { terms: number; chars: number } | null
  setBootstrapStats: (stats: { terms: number; chars: number } | null) => void
  // Current step label for the one-click translate task (bootstrap/translate/consistency)
  translateStep: string
  setTranslateStep: (step: string) => void
  // Trigger estimate refresh
  estimateRefresh: number
  triggerEstimateRefresh: () => void
}

export const useAppStore = create<AppState>((set) => ({
  backendStatus: 'disconnected',
  setBackendStatus: (status) => set({ backendStatus: status }),

  activeView: 'welcome',
  setActiveView: (view) => set(state => view !== state.activeView && !confirmDiscardMemoryDrafts() ? state : { activeView: view }),

  currentProject: null,
  setCurrentProject: (project) =>
    set((state) => {
      const next = typeof project === 'function' ? project(state.currentProject) : project
      const isNewProject = next?.id !== state.currentProject?.id
      if ((isNewProject || state.activeView !== (next ? 'dashboard' : 'welcome')) && !confirmDiscardMemoryDrafts()) return state
      const isReopenedProject =
        !!next &&
        !!state.currentProject &&
        next.id === state.currentProject.id &&
        next.updated_at !== state.currentProject.updated_at
      return {
        currentProject: next,
        activeView: next ? 'dashboard' : 'welcome',
        // Ephemeral session and project are mutually exclusive
        ...(next ? { session: null } : {}),
        // Clear all per-project translation state when switching projects
        ...((isNewProject || isReopenedProject) && {
          activeFileId: null,
          selectedFileIds: [],
          multiTranslateTaskId: null,
          sourceFiles: [],
          chunks: [],
          activeChunkIdx: 0,
          activeAnalyzeTaskId: null,
          activeTranslateTaskId: null,
          analyzeComplete: false,
          directorConnected: false,
        }),
      }
    }),

  projects: [],
  setProjects: (projects) => set({ projects }),

  showProjectDialog: false,
  setShowProjectDialog: (show) => set({ showProjectDialog: show }),

  directorStatus: 'idle',
  translatorStatus: 'idle',
  setDirectorStatus: (status) => set({ directorStatus: status }),
  setTranslatorStatus: (status) => set({ translatorStatus: status }),

  activityEntries: [],
  addActivityEntry: (entry) =>
    set((state) => ({
      activityEntries: [
        ...state.activityEntries.slice(-199), // keep last 200
        {
          ...entry,
          id: crypto.randomUUID?.() || Math.random().toString(36).slice(2),
          timestamp: new Date().toISOString(),
        },
      ],
    })),
  clearActivity: () => set({ activityEntries: [] }),

  activityPanelCollapsed: true,
  setActivityPanelCollapsed: (collapsed) => set({ activityPanelCollapsed: collapsed }),

  activeAnalyzeTaskId: null,
  setActiveAnalyzeTaskId: (id) => set({ activeAnalyzeTaskId: id }),
  activeTranslateTaskId: null,
  setActiveTranslateTaskId: (id) => set({ activeTranslateTaskId: id }),

  activeFileId: null,
  setActiveFileId: (id) => set({ activeFileId: id }),
  selectedFileIds: [],
  setSelectedFileIds: (ids) => set({ selectedFileIds: ids }),
  multiTranslateTaskId: null,
  setMultiTranslateTaskId: (id) => set({ multiTranslateTaskId: id }),

  activeRuleId: null,
  setActiveRuleId: (id) => set({ activeRuleId: id }),

  session: null,
  setSession: (session) => set({ session }),

  // Translation view state
  sourceFiles: [],
  setSourceFiles: (files) => set({ sourceFiles: files }),
  chunks: [],
  setChunks: (chunks) => set({ chunks: chunks }),
  activeChunkIdx: 0,
  setActiveChunkIdx: (idx) => set({ activeChunkIdx: idx }),
  directorConnected: false,
  setDirectorConnected: (connected) => set({ directorConnected: connected }),
  analyzeComplete: false,
  setAnalyzeComplete: (complete) => set({ analyzeComplete: complete }),
  bootstrapStats: null,
  setBootstrapStats: (stats) => set({ bootstrapStats: stats }),
  translateStep: '',
  setTranslateStep: (step) => set({ translateStep: step }),
  estimateRefresh: 0,
  triggerEstimateRefresh: () => set((s) => ({ estimateRefresh: s.estimateRefresh + 1 })),
}))

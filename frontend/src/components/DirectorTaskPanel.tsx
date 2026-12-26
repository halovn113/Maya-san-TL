/**
 * DirectorTaskPanel — exposes Director capabilities as visible task cards.
 *
 * Existing tasks call existing endpoints (bootstrap/analyze/consistency/
 * subtitle align) and show inline status. Future tasks are disabled TODO
 * cards instead of half-built buttons.
 */
import { useState } from 'react'
import { useI18n } from '../hooks/useI18n'
import {
  listSourceFiles, listSessions, startBootstrapTask, startAnalyzeTask, runConsistency,
  getTaskStatus,
  type ProjectData,
} from '../services/api'
import { useAppStore } from '../stores/app'

interface DirectorTaskCard {
  id: string
  title: string
  description: string
  requiredInput: string
  output: string
  projectRequired: boolean
  disabledReason?: string
}

interface DirectorTaskPanelProps {
  project: ProjectData | null
  onSubtitleAlign: () => void
}

type TaskStatus = 'idle' | 'running' | 'done' | 'error'

function TaskCard({
  card, onClick, disabled, status, statusText,
}: {
  card: DirectorTaskCard
  onClick?: () => void
  disabled?: boolean
  status?: TaskStatus
  statusText?: string
}) {
  const { t } = useI18n()
  const isTodo = !!card.disabledReason
  return (
    <button
      onClick={onClick}
      disabled={disabled || isTodo || status === 'running'}
      title={disabled ? t('utilities.needProject', 'Open a project first') : isTodo ? card.disabledReason : undefined}
      className={`flex flex-col items-start gap-1.5 p-4 rounded-xl border border-line bg-surface/50 text-left transition-all ${
        disabled || isTodo
          ? 'opacity-50 cursor-not-allowed'
          : 'hover:border-accent/40 hover:bg-surface hover:-translate-y-0.5 cursor-pointer'
      }`}
    >
      <span className="text-sm font-medium text-ink flex items-center gap-2">
        {card.title}
        {isTodo && (
          <span className="text-[9px] uppercase tracking-widest px-1.5 py-0.5 rounded-full bg-line text-muted">
            {t('common.comingSoon', 'Soon')}
          </span>
        )}
        {status === 'running' && <span className="text-[10px] text-amber-400 animate-pulse">Running…</span>}
        {status === 'done' && <span className="text-[10px] text-emerald-400">✓ Done</span>}
        {status === 'error' && <span className="text-[10px] text-red-400">✗ Error</span>}
      </span>
      <span className="text-[11px] text-muted leading-relaxed">{card.description}</span>
      <span className="text-[10px] text-muted/60">
        {t('directorTasks.input', 'Input')}: {card.requiredInput} · {t('directorTasks.output', 'Output')}: {card.output}
      </span>
      {statusText && <span className="text-[10px] text-muted/70 italic break-words">{statusText}</span>}
      {disabled && (
        <span className="text-[10px] text-muted/70 italic">{t('utilities.needProject', 'Open a project first')}</span>
      )}
      {isTodo && <span className="text-[10px] text-muted/70 italic">{card.disabledReason}</span>}
    </button>
  )
}

export function DirectorTaskPanel({ project, onSubtitleAlign }: DirectorTaskPanelProps) {
  const { t } = useI18n()
  const hasProject = !!project
  const projectId = project?.id ?? ''
  const [statuses, setStatuses] = useState<Record<string, TaskStatus>>({})
  const [statusTexts, setStatusTexts] = useState<Record<string, string>>({})
  const setActiveTranslateTaskId = useAppStore((s) => s.setActiveTranslateTaskId)

  const setStatus = (id: string, status: TaskStatus, text?: string) => {
    setStatuses((prev) => ({ ...prev, [id]: status }))
    if (text !== undefined) setStatusTexts((prev) => ({ ...prev, [id]: text }))
  }

  const runTask = async (id: string, fn: () => Promise<string>) => {
    setStatus(id, 'running')
    try {
      const text = await fn()
      setStatus(id, 'done', text)
    } catch (e: any) {
      setStatus(id, 'error', e.message || 'Failed')
    }
  }

  const handleExtractGlossary = () => {
    if (!hasProject) return
    void runTask('glossary', async () => {
      // Bootstrap = glossary + characters extraction from the opening text.
      const files = await listSourceFiles(projectId)
      if (files.length === 0) throw new Error('No source files. Import a file first.')
      // Build source text from the first file's chunks.
      const { getChunks } = await import('../services/api')
      const data = await getChunks(projectId, files[0].name.split('_')[0])
      const sample: string[] = []
      let total = 0
      for (const ch of (data.chunks || []).slice(0, 4)) {
        for (const it of (ch.items || [])) {
          const txt = (it as { text?: string }).text || ''
          if (txt) { sample.push(txt); total += txt.length }
          if (total >= 6000) break
        }
        if (total >= 6000) break
      }
      if (!sample.join('').trim()) throw new Error('No text to analyze. Import a file first.')
      const { task_id } = await startBootstrapTask(projectId, sample.join('\n'))
      setActiveTranslateTaskId(task_id)
      return `Bootstrap started (task ${task_id}). Check the translation view for progress.`
    })
  }

  const handleDetectCharacters = () => {
    if (!hasProject) return
    void runTask('characters', async () => {
      const files = await listSourceFiles(projectId)
      if (files.length === 0) throw new Error('No source files. Import a file first.')
      const fileId = files[0].name.split('_')[0]
      const { task_id } = await startAnalyzeTask(projectId, fileId)
      setActiveTranslateTaskId(task_id)
      return `Analysis started (task ${task_id}). Check the translation view for progress.`
    })
  }

  const handleCheckConsistency = () => {
    if (!hasProject) return
    void runTask('consistency', async () => {
      const sessions = await listSessions(projectId)
      if (sessions.length === 0) throw new Error('No translation session to check yet.')
      const session = sessions.find((s) => s.status === 'completed') || sessions[0]
      const res = await runConsistency(projectId, session.id)
      return res.count > 0 ? `${res.count} issue(s) found` : 'No issues found'
    })
  }

  const cards: DirectorTaskCard[] = [
    {
      id: 'glossary',
      title: t('directorTasks.glossaryTitle', 'Extract Glossary'),
      description: t('directorTasks.glossaryDesc', 'Extract glossary terms from the opening text.'),
      requiredInput: t('directorTasks.pastedText', 'Pasted text or project file'),
      output: t('directorTasks.glossaryOut', 'Glossary entries'),
      projectRequired: true,
    },
    {
      id: 'characters',
      title: t('directorTasks.charactersTitle', 'Detect Characters'),
      description: t('directorTasks.charactersDesc', 'Detect characters and save them to project memory.'),
      requiredInput: t('directorTasks.projectFile', 'Project file'),
      output: t('directorTasks.charactersOut', 'Character entries in memory'),
      projectRequired: true,
    },
    {
      id: 'consistency',
      title: t('directorTasks.consistencyTitle', 'Check Term Consistency'),
      description: t('directorTasks.consistencyDesc', 'Two-tier check: locked terms + AI pronoun validation.'),
      requiredInput: t('directorTasks.projectSession', 'Latest project session'),
      output: t('directorTasks.consistencyOut', 'Issue list'),
      projectRequired: true,
    },
    {
      id: 'fix-untranslated',
      title: t('directorTasks.fixUntranslatedTitle', 'Fix Untranslated Lines'),
      description: t('directorTasks.fixUntranslatedDesc', 'Find and re-translate lines left in the source language.'),
      requiredInput: t('directorTasks.projectSession', 'Latest project session'),
      output: t('directorTasks.fixUntranslatedOut', 'Corrected lines'),
      projectRequired: true,
      disabledReason: t('directorTasks.futureTask', 'Future task — not implemented yet'),
    },
    {
      id: 'subtitle-align',
      title: t('directorTasks.subtitleAlignTitle', 'Subtitle Align'),
      description: t('directorTasks.subtitleAlignDesc', 'Graft source dialogue onto reference timing.'),
      requiredInput: t('directorTasks.twoFiles', 'Source + reference subtitle files'),
      output: t('directorTasks.subtitleAlignOut', 'Aligned subtitle file'),
      projectRequired: false,
    },
    {
      id: 'game-loc',
      title: t('directorTasks.gameLocTitle', 'Prepare Game Localization'),
      description: t('directorTasks.gameLocDesc', 'Safe-mode string translation for game files.'),
      requiredInput: t('directorTasks.gameFile', 'Game JSON / spreadsheet'),
      output: t('directorTasks.gameLocOut', 'Translated strings, keys untouched'),
      projectRequired: false,
      disabledReason: t('directorTasks.futureTask', 'Future task — not implemented yet'),
    },
  ]

  return (
    <div className="flex-1 overflow-y-auto p-6">
      <div className="max-w-4xl mx-auto flex flex-col gap-6">
        <div>
          <h2 className="text-lg font-display font-semibold text-ink">{t('directorTasks.title', 'Director Tasks')}</h2>
          <p className="text-xs text-muted mt-1">
            {t('directorTasks.subtitle', 'Visible Director capabilities. Missing tasks are shown disabled.')}
          </p>
        </div>
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
          {cards.map((card) => (
            <TaskCard
              key={card.id}
              card={card}
              disabled={card.projectRequired && !hasProject}
              status={statuses[card.id]}
              statusText={statusTexts[card.id]}
              onClick={() => {
                if (card.id === 'glossary') handleExtractGlossary()
                else if (card.id === 'characters') handleDetectCharacters()
                else if (card.id === 'consistency') handleCheckConsistency()
                else if (card.id === 'subtitle-align') onSubtitleAlign()
              }}
            />
          ))}
        </div>
      </div>
    </div>
  )
}

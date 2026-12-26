/**
 * ProjectDashboard — Phase 4 redesign.
 * Bookshelf-style hero, numbered step flow (①→②→③), warm identity.
 * Now with genre badges, description, and cover image.
 */

import { useEffect, useState } from 'react'
import type { ProjectData, SourceFileInfo, UsageSummary, UsageBreakdown, ProcessingTime } from '../services/api'
import { listSourceFiles, listSessions, readMemoryFile, getDirectorStatus, getUsageSummary } from '../services/api'
import { useI18n } from '../hooks/useI18n'
import { Icons } from './Icons'
import { getDesktopAdapter } from '../adapters/desktop'
import { useToast } from './Toast'
interface ProjectDashboardProps {
  project: ProjectData
  onNavigate: (view: string) => void
}

function hashCode(str: string): number {
  let h = 0
  for (let i = 0; i < str.length; i++) {
    h = ((h << 5) - h + str.charCodeAt(i)) | 0
  }
  return Math.abs(h)
}

const WARM_GRADIENTS: [string, string][] = [
  ['#C2683D', '#A85531'],
  ['#8B6F47', '#6B5535'],
  ['#9B7653', '#7A5C3E'],
  ['#B07D56', '#8E6340'],
  ['#A67B5B', '#8B6244'],
  ['#C4956A', '#A67B52'],
]

function getGradient(name: string): [string, string] {
  return WARM_GRADIENTS[hashCode(name) % WARM_GRADIENTS.length]
}

const GENRE_COLORS: Record<string, string> = {
  palace_drama: 'bg-surface-alt border-line text-red-400',
  wuxia: 'bg-surface-alt border-line text-amber-400',
  xianxia: 'bg-surface-alt border-line text-emerald-400',
  isekai: 'bg-surface-alt border-line text-purple-400',
  romance: 'bg-surface-alt border-line text-pink-400',
  modern: 'bg-surface-alt border-line text-blue-400',
  sci_fi: 'bg-surface-alt border-line text-cyan-400',
  fantasy: 'bg-surface-alt border-line text-indigo-400',
  historical: 'bg-surface-alt border-line text-orange-400',
  slice_of_life: 'bg-surface-alt border-line text-teal-400',
  mystery: 'bg-surface-alt border-line text-muted',
  horror: 'bg-surface-alt border-line text-rose-400',
}

function getGenreColor(genre: string): string {
  return GENRE_COLORS[genre] || 'bg-surface-alt text-muted border-line'
}

const API_BASE = 'http://localhost:8000/api'

export default function ProjectDashboard({ project, onNavigate }: ProjectDashboardProps) {
  const { t } = useI18n()
  const { toast } = useToast()
  const [files, setFiles] = useState<SourceFileInfo[]>([])
  const [sessions, setSessions] = useState<any[]>([])
  const [glossaryCount, setGlossaryCount] = useState(0)
  const [charCount, setCharCount] = useState(0)
  const [aiConnected, setAiConnected] = useState(false)
  const [usage, setUsage] = useState<{ projectId: string; summary: UsageSummary } | null>(null)
  const [usageError, setUsageError] = useState(false)
  const summary = usage?.projectId === project.id ? usage.summary : null

  useEffect(() => {
    let cancelled = false
    let pending = false
    setUsage(null)
    setUsageError(false)
    const refresh = async () => {
      if (pending) return
      pending = true
      try {
        const result = await getUsageSummary(project.id)
        if (!cancelled) { setUsage({ projectId: project.id, summary: result }); setUsageError(false) }
      } catch {
        if (!cancelled) setUsageError(true)
      } finally { pending = false }
    }
    void refresh()
    const timer = window.setInterval(() => void refresh(), 10000)
    window.addEventListener('focus', refresh)
    return () => { cancelled = true; clearInterval(timer); window.removeEventListener('focus', refresh) }
  }, [project.id])

  useEffect(() => {
    listSourceFiles(project.id).then(setFiles).catch(() => {})
    listSessions(project.id).then(setSessions).catch(() => {})
    getDirectorStatus(project.id).then((s) => setAiConnected(s.connected)).catch(() => {})

    readMemoryFile(project.id, 'glossary').then((d) => {
      const count = (d.content.match(/^- \*\*/g) || []).length
      setGlossaryCount(count)
    }).catch(() => {})

    readMemoryFile(project.id, 'characters').then((d) => {
      const count = (d.content.match(/^## /g) || []).length
      setCharCount(count)
    }).catch(() => {})

  }, [project.id])

  const [gradA, gradB] = getGradient(project.name)
  const initial = project.name.charAt(0).toUpperCase()
  const hasFiles = files.length > 0
  const hasCover = project.cover && project.cover !== ''
  const coverUrl = hasCover ? `${API_BASE}/projects/${project.id}/cover` : null
  const hasDescription = project.description && project.description.trim().length > 0
  const genres = project.genre || []

  const recentSessions = sessions.slice(0, 3)

  return (
    <section className="flex-1 overflow-y-auto">
      {/* Bookshelf Hero */}
      <div
        className="relative px-8 py-10 overflow-hidden"
        style={{ background: `linear-gradient(135deg, ${gradA}18, ${gradB}08)` }}
      >
        {/* Decorative circles */}
        <div className="absolute top-6 right-12 w-40 h-40 rounded-full opacity-[0.06]"
          style={{ background: `linear-gradient(135deg, ${gradA}, ${gradB})` }} />

        <div className="relative flex items-start gap-6">
          {/* Book cover — show image if available, fallback to gradient */}
          <div className="relative shrink-0">
            {coverUrl ? (
              <img
                src={coverUrl}
                alt={project.name}
                className="w-20 h-28 rounded-lg object-cover shadow-xl"
                onError={(e) => {
                  // Fallback to gradient on load error
                  (e.target as HTMLImageElement).style.display = 'none'
                  const fallback = (e.target as HTMLImageElement).nextElementSibling
                  if (fallback) (fallback as HTMLElement).style.display = 'flex'
                }}
              />
            ) : null}
            <div
              className={`w-20 h-28 rounded-lg flex items-center justify-center text-3xl font-display font-bold text-white shadow-xl ${
                coverUrl ? 'hidden' : ''
              }`}
              style={{
                background: `linear-gradient(145deg, ${gradA}, ${gradB})`,
                boxShadow: `4px 4px 12px ${gradA}30, -1px 0 3px ${gradA}20`,
              }}
            >
              {initial}
            </div>
            {/* Spine highlight */}
            <div
              className="absolute left-0 top-0 w-1.5 h-full rounded-l-lg opacity-30"
              style={{ background: `linear-gradient(180deg, white, transparent)` }}
            />
          </div>

          <div className="flex-1 min-w-0 pt-1">
            <div className="flex items-center gap-3">
              <h1 className="text-2xl font-display font-bold text-ink tracking-tight">
                {project.name}
              </h1>
              <button
                onClick={async () => {
                  const adapter = getDesktopAdapter()
                  const ok = await adapter.openPath(project.root_path)
                  if (!ok) toast.error('Failed to open folder')
                }}
                className="p-1.5 rounded-lg bg-surface-alt hover:bg-line border border-line text-muted hover:text-ink transition-colors"
                title="Open project folder in file manager"
              >
                <Icons.FolderOpen size={14} />
              </button>
            </div>
            <p className="text-sm text-muted mt-1.5 flex items-center gap-2">
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-accent/10 text-accent text-xs font-medium">
                {project.source_lang?.toUpperCase() || '??'}
              </span>
              <Icons.ArrowRight size={12} className="text-muted/60" />
              <span className="inline-flex items-center gap-1 px-1.5 py-0.5 rounded bg-accent/10 text-accent text-xs font-medium">
                {project.target_lang?.toUpperCase() || '??'}
              </span>
              <span className="text-muted/40">·</span>
              <span className="truncate text-muted/60 text-xs">{project.root_path}</span>
            </p>

            {/* Genre badges — NEW */}
            {genres.length > 0 && (
              <div className="flex flex-wrap gap-1.5 mt-3">
                {genres.map((genre) => (
                  <span
                    key={genre}
                    className={`px-2 py-0.5 rounded-full text-[11px] font-medium border ${getGenreColor(genre)}`}
                  >
                    {t(`genre.${genre}` as any, genre.split('_').map(w => w ? w[0].toUpperCase() + w.slice(1) : '').join(' '))}
                  </span>
                ))}
              </div>
            )}

            {/* Description — NEW */}
            {hasDescription && (
              <p className="text-sm text-muted mt-2 leading-relaxed max-w-lg">
                {project.description}
              </p>
            )}
          </div>

          {/* AI status */}
          <div className={`flex items-center gap-1.5 px-2.5 py-1 rounded-full text-xs font-medium shrink-0 ${
            aiConnected
              ? 'bg-emerald-500/10 text-emerald-600 border border-emerald-500/20'
              : 'bg-muted/10 text-muted border border-line'
          }`}>
            <span className={`w-1.5 h-1.5 rounded-full ${aiConnected ? 'bg-emerald-500' : 'bg-muted'}`} />
            {aiConnected ? 'AI Online' : 'AI Offline'}
          </div>
        </div>
      </div>

      <div className="p-6 space-y-6">

        {/* Stats row */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <StatBadge icon={<Icons.FileText size={14} />} value={files.length} label={t('dashboard.files', 'files')} color="emerald" onClick={() => onNavigate('translation')} />
          <StatBadge icon={<Icons.Book size={14} />} value={glossaryCount} label={t('dashboard.terms', 'terms')} color="accent" onClick={() => onNavigate('memory')} />
          <StatBadge icon={<Icons.Users size={14} />} value={charCount} label={t('dashboard.characters', 'characters')} color="pink" onClick={() => onNavigate('memory')} />
          <StatBadge icon={<Icons.MessageSquare size={14} />} value={sessions.length} label={t('dashboard.sessions', 'sessions')} color="blue" />
        </div>

        <div className="rounded-xl border border-line bg-surface/50 p-4 space-y-2" aria-live="polite">
          <h3 className="text-sm font-medium text-ink">{t('projectUsage.title')}</h3>
          {usageError && <p role="status" className="text-xs text-muted">{t('projectUsage.error')}</p>}
          {summary ? <UsageDetails data={summary.breakdown} /> : !usageError && <p className="text-xs text-muted">{t('projectUsage.loading')}</p>}
          {summary && <ProcessingTimeDetails data={summary.timing} />}
          <p className="text-xs text-muted">{t('projectUsage.note')}</p>
          <p className="text-xs text-muted">{t('processingTime.note')}</p>
          {summary && (Object.values(summary.unassigned).some(bucket => bucket.event_count > 0) || !!summary.timing?.unassigned.run_count) && (
            <details className="text-xs text-ink">
              <summary className="cursor-pointer">{t('projectUsage.unassigned')}</summary>
              <div className="pt-2"><UsageDetails data={summary.unassigned} /><ProcessingTimeDetails data={summary.timing?.unassigned} /></div>
            </details>
          )}
          {summary && [...new Set([...Object.keys(summary.by_file), ...Object.keys(summary.timing?.by_file || {})])].filter(id => !files.some(file => file.name.startsWith(`${id}_`))).map(id => (
            <details key={id} className="text-xs text-ink">
              <summary className="cursor-pointer">{t('projectUsage.removed')}: {id}</summary>
              <UsageDetails data={summary.by_file[id]} />
              <ProcessingTimeDetails data={summary.timing?.by_file[id]} />
            </details>
          ))}
        </div>

        {/* Source Files */}
        <div>
          <div className="flex items-center justify-between mb-3">
            <h3 className="text-sm font-medium text-ink flex items-center gap-2">
              <Icons.Folder size={14} className="text-muted" />
              {t('dashboard.sourceFiles', 'Source Files')} ({files.length})
            </h3>
            <button
              onClick={() => onNavigate('translation')}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-accent hover:bg-accent-hover text-accent-text text-xs font-medium transition-colors"
            >
              <Icons.Upload size={12} />
              {t('dashboard.openWorkspace', 'Open Translation Workspace')}
            </button>
          </div>
          {files.length === 0 ? (
            <div className="flex flex-wrap items-center justify-between gap-4 p-5 bg-surface/50 rounded-xl border border-line">
              <div className="flex items-center gap-4">
                <div className="w-12 h-12 rounded-xl bg-accent/10 flex items-center justify-center shrink-0">
                  <Icons.Upload size={20} className="text-accent" />
                </div>
                <div>
                  <p className="text-sm text-ink font-medium">{t('dashboard.noFiles', 'No source files yet')}</p>
                  <p className="text-xs text-muted mt-0.5">
                    {t('dashboard.noFilesHint', 'Import EPUB, DOCX, TXT, or SRT files in the Translation Workspace to begin.')}
                  </p>
                </div>
              </div>
              <button
                onClick={() => onNavigate('translation')}
                className="px-4 py-2 rounded-lg bg-accent hover:bg-accent-hover text-accent-text text-xs font-medium transition-colors"
              >
                {t('dashboard.importNow', 'Import File / Paste Text')}
              </button>
            </div>
          ) : (
            <div className="grid grid-cols-1 sm:grid-cols-2 xl:grid-cols-3 gap-3 max-h-[32rem] overflow-y-auto p-1" role="region" aria-label={t('projectUsage.files')} tabIndex={0}>
              {files.map((f) => (
                <div
                  key={f.name}
                  className="min-w-0 flex flex-wrap items-center gap-3 p-3 bg-surface/50 border border-line rounded-xl text-sm"
                >
                  <div className="w-8 h-8 rounded-lg bg-accent/10 flex items-center justify-center shrink-0">
                    {f.format === 'epub' ? <Icons.Book size={14} className="text-accent" /> :
                     f.format === 'srt' || f.format === 'ass' || f.format === 'vtt' ? <Icons.Play size={14} className="text-accent" /> :
                     f.format === 'docx' ? <Icons.FileText size={14} className="text-accent" /> :
                     <Icons.File size={14} className="text-accent" />}
                  </div>
                  <span className="text-ink flex-1 truncate" title={f.name.replace(/^[^_]+_/, '')}>
                    {f.name.replace(/^[^_]+_/, '')}
                  </span>
                  <span className="text-muted/60 text-xs uppercase font-medium">{f.format}</span>
                  <span className="text-muted/60 text-xs">{(f.size / 1024).toFixed(1)} KB</span>
                  <div className="w-full border-t border-line pt-2">
                    {summary && <ProcessingTimeDetails data={summary.timing?.by_file[f.name.split('_')[0]]} />}
                    {summary ? <UsageDetails data={summary.by_file[f.name.split('_')[0]]} /> : <p className="text-xs text-muted">{t(usageError ? 'projectUsage.error' : 'projectUsage.loading')}</p>}
                  </div>
                </div>
              ))}
            </div>
          )}
        </div>

        {/* Recent Sessions */}
        {recentSessions.length > 0 && (
          <div>
            <h3 className="text-sm font-medium text-ink mb-3 flex items-center gap-2">
              <Icons.Clock size={14} className="text-muted" />
              {t('dashboard.recentSessions', 'Recent Sessions')}
            </h3>
            <div className="space-y-1.5">
              {recentSessions.map((s) => (
                <div
                  key={s.id}
                  className="flex items-center gap-3 px-3 py-2.5 bg-surface/50 border border-line rounded-xl text-sm"
                >
                  <span className={`w-2 h-2 rounded-full shrink-0 ${
                    s.status === 'completed' ? 'bg-emerald-400' :
                    s.status === 'in_progress' ? 'bg-blue-400' : 'bg-muted'
                  }`} />
                  <span className="text-ink/80 font-mono text-xs">{s.id.slice(0, 8)}</span>
                  <span className="text-muted/60 text-xs capitalize">{s.status.replace('_', ' ')}</span>
                  <span className="text-muted/60 text-xs ml-auto">
                    {s.created_at?.slice(0, 19).replace('T', ' ')}
                  </span>
                </div>
              ))}
            </div>
          </div>
        )}
      </div>
    </section>
  )
}

function ProcessingTimeDetails({ data }: { data?: ProcessingTime }) {
  const { t, lang } = useI18n()
  let duration = t('processingTime.untracked')
  if (data?.run_count) {
    const seconds = Math.floor(Math.max(0, data.elapsed_ms) / 1000)
    const parts: string[] = []
    for (const [value, unit] of [[Math.floor(seconds / 3600), 'hour'], [Math.floor(seconds / 60) % 60, 'minute'], [seconds % 60, 'second']] as const) {
      if (value || unit === 'second') parts.push(new Intl.NumberFormat(lang, { style: 'unit', unit, unitDisplay: 'short' }).format(value))
    }
    duration = parts.join(' ')
  }
  return <div className="text-xs text-ink tabular-nums space-y-1">
    <p>{t('processingTime.label')}: {duration}{!!data?.active_runs && <> · {t('processingTime.active')}</>}</p>
    {!!data?.interrupted_runs && <p className="text-muted">{t('processingTime.interrupted')}</p>}
  </div>
}

function UsageDetails({ data }: { data?: UsageBreakdown }) {
  const { t } = useI18n()
  if (!data || !Object.values(data).some(bucket => bucket.event_count > 0)) {
    return <p className="text-xs text-muted">{t('projectUsage.empty')}</p>
  }
  const tokens = (value: number) => value.toLocaleString()
  const money = (value: number) => `$${value.toFixed(6)}`
  return <div className="space-y-1 text-xs text-ink tabular-nums">
    {(['cloud', 'local', 'unknown'] as const).map(kind => {
      const bucket = data[kind]
      if (!bucket.event_count) return null
      const measured = bucket.input_tokens + bucket.output_tokens
      const estimated = bucket.estimated_input_tokens + bucket.estimated_output_tokens
      return <div key={kind} className="space-y-1">
        <p title={`${t('usage.in')}: ${tokens(bucket.input_tokens)} · ${t('usage.out')}: ${tokens(bucket.output_tokens)} · ${t('usage.cache')}: ${tokens(bucket.cache_tokens)}`}>
          <span className="font-medium">{kind === 'local' ? 'LOCAL' : t(`projectUsage.${kind}`)}:</span>{' '}
          {tokens(measured)} token
          {kind !== 'local' && (bucket.cost > 0 || !bucket.unpriced_count) && <> · {money(bucket.cost)}</>}
        </p>
        {estimated > 0 && <p className="text-muted">{t('projectUsage.estimated')}: {tokens(estimated)} token{kind !== 'local' && bucket.estimated_cost > 0 ? ` · ≈ ${money(bucket.estimated_cost)}` : ''}</p>}
        {bucket.unpriced_count > 0 && kind !== 'local' && <p className="text-muted">{t('projectUsage.unpriced')} ({bucket.unpriced_count})</p>}
        {bucket.approximate_count > 0 && <p className="text-muted">{t('projectUsage.approximate')}</p>}
      </div>
    })}
  </div>
}

function StatBadge({ icon, value, label, color, onClick }: {
  icon: React.ReactNode; value: number | string; label: string; color: string; onClick?: () => void
}) {
  const colorMap: Record<string, string> = {
    emerald: 'text-emerald-600', accent: 'text-accent', pink: 'text-pink-500', blue: 'text-blue-500',
  }
  return (
    <button
      onClick={onClick}
      className="flex items-center gap-2 px-3 py-2 bg-surface/50 border border-line rounded-xl text-sm hover:bg-surface transition-all hover:-translate-y-px hover:shadow-sm"
    >
      <span className={colorMap[color] || 'text-muted'}>{icon}</span>
      <span className="font-semibold text-ink">{value}</span>
      <span className="text-muted/60 text-xs">{label}</span>
    </button>
  )
}

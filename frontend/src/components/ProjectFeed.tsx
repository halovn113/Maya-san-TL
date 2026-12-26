/**
 * ProjectFeed — Gallery of all projects as cards.
 * Trang chủ / Home screen showing all projects with cover, genre, progress, stats.
 */

import { useEffect, useState, useMemo } from 'react'
import { useAppStore } from '../stores/app'
import { listProjects, fetchGenres, getProjectSummary, getCoverUrl, duplicateProject, deleteProject, type ProjectData, type ProjectSummary } from '../services/api'
import { useI18n } from '../hooks/useI18n'
import { Icons, ProgressBar, Badge } from './Icons'
import { MayaChan } from './Characters'
import { getDesktopAdapter } from '../adapters/desktop'
import { useToast } from './Toast'

// ─── Gradient helper (same as ProjectDashboard for consistency) ───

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

// ─── Genre chip colors ───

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

function formatGenreLabel(genre: string): string {
  return genre
    .split('_')
    .filter(Boolean)
    .map((w) => w.charAt(0).toUpperCase() + w.slice(1))
    .join(' ')
}

export default function ProjectFeed() {
  const { currentProject, setCurrentProject, setActiveView, setShowProjectDialog, projects, setProjects } = useAppStore()
  const { t } = useI18n()
  const { toast } = useToast()
  const [busyProject, setBusyProject] = useState<string | null>(null)
  const [deleting, setDeleting] = useState<ProjectData | null>(null)
  const [deleteError, setDeleteError] = useState<string | null>(null)

  const handleDuplicate = async (project: ProjectData) => {
    setBusyProject(project.id)
    try {
      const copy = await duplicateProject(project.id)
      setProjects([copy, ...useAppStore.getState().projects])
      getProjectSummary(copy.id).then(summary => setSummaries(prev => ({ ...prev, [copy.id]: summary }))).catch(() => {})
      toast.success(t('feed.duplicateSuccess', 'Project duplicated'), copy.root_path)
    } catch (e: any) { toast.error(t('feed.duplicateFailed', 'Could not duplicate project'), e.message) }
    finally { setBusyProject(null) }
  }
  const handleOpenFolder = async (project: ProjectData) => {
    if (!await getDesktopAdapter().openPath(project.root_path))
      toast.error(t('feed.openFolderFailed', 'Could not open project folder'), project.root_path)
  }
  const handleDelete = async (removeFolder: boolean) => {
    if (!deleting) return
    setBusyProject(deleting.id)
    setDeleteError(null)
    try {
      if (currentProject?.id === deleting.id) {
        setCurrentProject(null)
        setActiveView('feed')
      }
      if (removeFolder) {
        await getDesktopAdapter().trashProjectFolder(deleting.root_path)
      }
      await deleteProject(deleting.id)
      setProjects(useAppStore.getState().projects.filter(p => p.id !== deleting.id))
      toast.success(t('feed.deleteSuccess', 'Project removed from the list'))
      setDeleting(null)
    } catch (e: any) {
      const msg = e?.message || 'Could not remove project'
      setDeleteError(msg)
      toast.error(t('feed.deleteFailed', 'Could not remove project'), msg)
    } finally {
      setBusyProject(null)
    }
  }

  const [loading, setLoading] = useState(true)
  const [summaries, setSummaries] = useState<Record<string, ProjectSummary>>({})
  const [genreList, setGenreList] = useState<string[]>([])
  const [selectedGenres, setSelectedGenres] = useState<string[]>([])
  const [searchQuery, setSearchQuery] = useState('')
  const [sortBy, setSortBy] = useState<'updated' | 'created' | 'name'>('updated')

  // Load projects + genres
  useEffect(() => {
    setLoading(true)
    Promise.all([
      listProjects(),
      fetchGenres().catch(() => ({ genres: [] as string[] })),
    ]).then(([projectsData, genresData]) => {
      setProjects(projectsData)
      setGenreList(genresData.genres || [])
      // Load summaries for each project
      projectsData.forEach((p) => {
        getProjectSummary(p.id).then((s) => {
          setSummaries((prev) => ({ ...prev, [p.id]: s }))
        }).catch(() => {})
      })
    }).catch(() => {}).finally(() => setLoading(false))
  }, [setProjects])

  // Filter projects
  const filteredProjects = useMemo(() => {
    return projects.filter((p) => {
      // Genre filter
      if (selectedGenres.length > 0) {
        const pGenres = p.genre || []
        const hasMatch = selectedGenres.some((g) => pGenres.includes(g))
        if (!hasMatch) return false
      }
      // Search filter
      if (searchQuery.trim()) {
        const q = searchQuery.toLowerCase()
        const nameMatch = p.name.toLowerCase().includes(q)
        const descMatch = (p.description || '').toLowerCase().includes(q)
        if (!nameMatch && !descMatch) return false
      }
      return true
    }).sort((a, b) => sortBy === 'name' ? a.name.localeCompare(b.name) : (sortBy === 'created' ? b.created_at.localeCompare(a.created_at) : b.updated_at.localeCompare(a.updated_at)))
  }, [projects, selectedGenres, searchQuery, sortBy])

  const toggleGenre = (genre: string) => {
    setSelectedGenres((prev) =>
      prev.includes(genre) ? prev.filter((g) => g !== genre) : [...prev, genre],
    )
  }

  const handleOpenProject = (project: ProjectData) => {
    setCurrentProject(project)
    setActiveView('translation')
  }

  if (loading) {
    return (
      <section className="flex-1 flex items-center justify-center py-12">
        <div className="text-center space-y-3">
          <Icons.Loader size={24} className="text-muted" />
          <p className="text-sm text-muted">{t('common.loading')}</p>
        </div>
      </section>
    )
  }

  if (projects.length === 0) {
    return (
      <section className="flex-1 flex flex-col items-center justify-center text-muted py-12">
        <div className="text-center space-y-4">
          <MayaChan size={72} mood="happy" />
          <p className="text-lg font-display font-medium text-ink">{t('feed.empty')}</p>
          <button
            onClick={() => setShowProjectDialog(true)}
            className="px-5 py-2 bg-accent hover:bg-accent-hover text-accent-text rounded-lg text-sm font-medium transition-colors"
          >
            {t('feed.create')}
          </button>
        </div>
      </section>
    )
  }

  return (<>
    <section className="flex-1 overflow-y-auto">
      {/* Header + Search */}
      <div className="sticky top-0 z-10 bg-paper/90 backdrop-blur-md border-b border-line px-6 py-4 space-y-3">
        <div className="flex items-center justify-between">
          <h1 className="text-lg font-display font-bold text-ink">{t('feed.title')}</h1>
          <button
            onClick={() => setShowProjectDialog(true)}
            className="flex items-center gap-1.5 px-3 py-1.5 bg-accent hover:bg-accent-hover text-accent-text rounded-lg text-xs font-medium transition-colors"
          >
            <Icons.Plus size={12} />
            {t('feed.create')}
          </button>
        </div>

        <div className="flex flex-wrap items-center gap-3">
          {/* Search */}
          <div className="relative flex-1 min-w-[200px]">
            <Icons.Search size={14} className="absolute left-3 top-1/2 -translate-y-1/2 text-muted/60" />
            <input
              type="text"
              value={searchQuery}
              onChange={(e) => setSearchQuery(e.target.value)}
              placeholder={t('feed.search')}
              className="w-full bg-surface-alt border border-line rounded-lg pl-9 pr-3 py-2 text-sm text-ink placeholder-muted/60 focus:outline-none focus:border-accent"
            />
          </div>
          <label className="flex items-center gap-2 text-xs text-muted shrink-0">
            <span>{t('feed.sort', 'Sort')}</span>
            <select value={sortBy} onChange={e => setSortBy(e.target.value as typeof sortBy)} className="rounded-lg border border-line bg-surface-alt px-2.5 py-2 text-xs text-ink focus:outline-none focus:border-accent">
              <option value="updated">{t('feed.sortUpdated', 'Recently updated')}</option>
              <option value="created">{t('feed.sortCreated', 'Newest')}</option>
              <option value="name">{t('feed.sortName', 'Name A–Z')}</option>
            </select>
          </label>
        </div>

        {/* Genre filter chips */}
        {genreList.length > 0 && (
          <div className="flex flex-wrap gap-1.5">
            {genreList.map((genre) => (
              <button
                key={genre}
                onClick={() => toggleGenre(genre)}
                className={`px-2.5 py-1 rounded-full text-[11px] font-medium border transition-all ${
                  selectedGenres.includes(genre)
                    ? `${getGenreColor(genre)} ring-1 ring-current`
                    : 'bg-surface-alt text-muted border-line hover:text-ink hover:border-accent/30'
                }`}
              >
                {t(`genre.${genre}` as any, formatGenreLabel(genre))}
              </button>
            ))}
            {selectedGenres.length > 0 && (
              <button
                onClick={() => setSelectedGenres([])}
                className="px-2.5 py-1 rounded-full text-[11px] text-muted hover:text-ink border border-line hover:border-accent/30 transition-all"
              >
                ✕ {t('common.cancel')}
              </button>
            )}
          </div>
        )}
      </div>

      {/* Project cards grid */}
      <div className="p-6">
        {filteredProjects.length === 0 ? (
          <div className="text-center py-12 space-y-2">
            <p className="text-sm text-muted">
              {searchQuery.trim() || selectedGenres.length > 0
                ? t('feed.noSearchResults', 'No projects match your search or filters.')
                : t('feed.empty')}
            </p>
            {(searchQuery.trim() || selectedGenres.length > 0) && (
              <button
                onClick={() => { setSearchQuery(''); setSelectedGenres([]) }}
                className="text-xs text-accent hover:underline"
              >
                {t('feed.clearFilters', 'Clear filters')}
              </button>
            )}
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {filteredProjects.map((project) => (
              <ProjectCard
                key={project.id}
                project={project}
                summary={summaries[project.id]}
                onClick={() => handleOpenProject(project)}
                busy={busyProject !== null}
                onDuplicate={() => void handleDuplicate(project)}
                onOpenFolder={() => void handleOpenFolder(project)}
                onDelete={() => setDeleting(project)}
              />
            ))}
          </div>
        )}
      </div>
    </section>
      {deleting && <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 p-4" onClick={() => !busyProject && (setDeleting(null), setDeleteError(null))}>
        <div role="dialog" aria-modal="true" aria-labelledby="delete-project-title" className="w-full max-w-md rounded-xl border border-line bg-surface p-5 shadow-xl" onClick={e => e.stopPropagation()}>
          <h2 id="delete-project-title" className="text-lg font-semibold text-ink">{t('feed.deleteTitle', 'Remove project?')}</h2>
          <p className="mt-3 text-sm text-muted">{t('feed.deleteDesc', 'Remove from app list only, or also move the project folder to Trash.')}</p>
          <p className="mt-2 break-all text-sm font-medium text-ink">{deleting.name}</p>
          <p className="mt-1 break-all text-xs text-muted">{deleting.root_path}</p>
          {deleteError && (
            <div className="mt-3 rounded-lg border border-red-500/30 bg-red-500/10 px-3 py-2 text-xs text-red-400">
              {deleteError}
            </div>
          )}
          <div className="mt-5 flex justify-end gap-2">
            <button disabled={!!busyProject} onClick={() => { setDeleting(null); setDeleteError(null) }} className="rounded-lg border border-line px-3 py-2 text-sm text-ink">{t('common.cancel', 'Cancel')}</button>
            <button disabled={!!busyProject} onClick={() => void handleDelete(false)} className="rounded-lg border border-line px-3 py-2 text-sm text-ink disabled:opacity-50">{t('feed.removeFromApp', 'Remove from app')}</button>
            <button disabled={!!busyProject} onClick={() => void handleDelete(true)} className="rounded-lg bg-red-600 hover:bg-red-700 px-3 py-2 text-sm text-white disabled:opacity-50">{t('feed.deleteFolder', 'Delete folder')}</button>
          </div>
        </div>
      </div>}
    </>
  )
}

// ─── Project Card ───────────────────────────────────────────

function ProjectCard({
  project,
  summary,
  onClick, busy, onDuplicate, onOpenFolder, onDelete,
}: {
  project: ProjectData
  summary?: ProjectSummary
  onClick: () => void
  busy: boolean
  onDuplicate: () => void
  onOpenFolder: () => void
  onDelete: () => void
}) {
  const { t } = useI18n()
  const [gradA, gradB] = getGradient(project.name)
  const initial = project.name.charAt(0).toUpperCase()
  const hasCover = project.cover && project.cover !== ''
  const coverUrl = hasCover ? getCoverUrl(project.id) : null

  const totalChunks = summary?.total_chunks || 0
  const translatedChunks = summary?.translated_chunks || 0
  const progressPct = totalChunks > 0 ? (translatedChunks / totalChunks) * 100 : 0
  const desc = project.description || ''
  const descTruncated = desc.length > 80 ? desc.slice(0, 80) + '…' : desc

  return (
    <article className="text-left w-full bg-surface/50 border border-line rounded-xl overflow-hidden hover:shadow-md transition-all group">
    <button onClick={onClick} className="text-left w-full">
      {/* Cover / Gradient */}
      <div className="relative h-32 overflow-hidden">
        {coverUrl ? (
          <div
            className="w-full h-full bg-cover bg-center"
            style={{ backgroundImage: `url(${coverUrl})` }}
          />
        ) : (
          <div
            className="w-full h-full flex items-center justify-center"
            style={{
              background: `linear-gradient(135deg, ${gradA}, ${gradB})`,
            }}
          >
            <span className="text-5xl font-display font-bold text-white/80 select-none">
              {initial}
            </span>
          </div>
        )}
        {/* Genre ribbon */}
        {project.genre && project.genre.length > 0 && (
          <div className="absolute top-2 right-2 flex gap-1">
            <span className={`px-2 py-0.5 rounded-full text-[10px] font-medium border ${getGenreColor(project.genre[0])}`}>
              {t(`genre.${project.genre[0]}` as any, formatGenreLabel(project.genre[0]))}
            </span>
          </div>
        )}
        {/* Lang pair badge */}
        <div className="absolute bottom-2 left-2">
          <Badge variant="info" className="text-[10px] bg-black/40 backdrop-blur-sm border-white/10">
            {project.source_lang?.toUpperCase() || '??'} → {project.target_lang?.toUpperCase() || 'VI'}
          </Badge>
        </div>
      </div>

      {/* Info */}
      <div className="p-3.5 space-y-2.5">
        <div>
          <h3 className="text-sm font-display font-semibold text-ink truncate group-hover:text-accent transition-colors">
            {project.name}
          </h3>
          {descTruncated && (
            <p className="text-[11px] text-muted/80 mt-0.5 line-clamp-2">{descTruncated}</p>
          )}
        </div>

        {/* Genre chips */}
        {project.genre && project.genre.length > 1 && (
          <div className="flex flex-wrap gap-1">
            {project.genre.slice(1, 4).map((g) => (
              <span key={g} className={`px-1.5 py-0.5 rounded text-[10px] border ${getGenreColor(g)}`}>
                {t(`genre.${g}` as any, formatGenreLabel(g))}
              </span>
            ))}
            {project.genre.length > 4 && (
              <span className="text-[10px] text-muted/60">+{project.genre.length - 4}</span>
            )}
          </div>
        )}

        {/* Progress */}
        {totalChunks > 0 && (
          <div>
            <div className="flex justify-between text-[10px] text-muted/60 mb-1">
              <span>{t('project.summaryProgress')}</span>
              <span>{translatedChunks}/{totalChunks}</span>
            </div>
            <ProgressBar value={progressPct} size="sm" variant="success" />
          </div>
        )}

        {/* Stats row */}
        {summary && (
          <div className="flex items-center gap-3 text-[10px] text-muted/70 pt-1 border-t border-line/50">
            <span className="flex items-center gap-1">
              <Icons.File size={10} /> {summary.source_files}
            </span>
            <span className="flex items-center gap-1">
              <Icons.Book size={10} /> {summary.glossary_terms}
            </span>
            <span className="flex items-center gap-1">
              <Icons.Users size={10} /> {summary.characters}
            </span>
            <span className="ml-auto">
              {new Date(project.updated_at).toLocaleDateString()}
            </span>
          </div>
        )}
      </div>
    </button>
    <div className="flex items-center gap-1 border-t border-line px-2 py-2">
      <button type="button" disabled={busy} onClick={onDuplicate} className="flex-1 rounded-lg px-2 py-1.5 text-xs text-muted hover:bg-surface-alt hover:text-ink disabled:opacity-50">{t('feed.duplicate', 'Duplicate')}</button>
      <button type="button" disabled={busy} onClick={onOpenFolder} className="flex-1 rounded-lg px-2 py-1.5 text-xs text-muted hover:bg-surface-alt hover:text-ink disabled:opacity-50">{t('feed.openFolder', 'Open folder')}</button>
      <button type="button" disabled={busy} onClick={onDelete} className="flex-1 rounded-lg px-2 py-1.5 text-xs text-red-400 hover:bg-red-500/10 disabled:opacity-50">{t('feed.delete', 'Remove')}</button>
    </div>
    </article>
  )
}

// ─── Welcome Overlay — first visit only ─────────────────────

function WelcomeOverlay({ t, onDismiss }: { t: (key: string) => string; onDismiss: () => void }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm" onClick={onDismiss}>
      <div className="max-w-lg mx-4 bg-surface border border-line rounded-xl shadow-2xl overflow-hidden" onClick={e => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-3 border-b border-line">
          <span className="text-sm font-semibold text-ink">👋 {t('welcome.title')}</span>
          <button onClick={onDismiss} className="text-muted hover:text-ink text-lg leading-none">&times;</button>
        </div>
        <div className="px-5 py-4 text-xs text-ink/80 leading-relaxed whitespace-pre-line max-h-[60vh] overflow-y-auto">
          {t('app.intro')}
        </div>
        <div className="px-5 py-3 border-t border-line flex justify-end">
          <button onClick={onDismiss}
            className="px-4 py-1.5 bg-accent hover:bg-accent-hover text-accent-text rounded-lg text-xs font-medium transition-colors">
            {t('common.close')}
          </button>
        </div>
      </div>
    </div>
  )
}

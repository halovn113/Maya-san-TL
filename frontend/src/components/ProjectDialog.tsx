/**
 * ProjectDialog — Create new project or open existing one.
 * Uses the desktop adapter for folder selection (IPC in Electron, fallback in browser).
 * Now includes genre tags selector, description field, and cover upload.
 */

import { useState, useCallback, useEffect } from 'react'
import { useAppStore } from '../stores/app'
import { createProject, openProject, listProjects, deleteProject, fetchGenres, uploadCover, type ProjectData } from '../services/api'
import { getDesktopAdapter } from '../adapters/desktop'
import { useI18n } from '../hooks/useI18n'
import { Icons } from './Icons'
import GenreTagPicker, { type GenreCatalogItem } from './GenreTagPicker'

const PARENT_DIR_KEY = 'maya-projects-parent-dir'

function sanitizeFolderName(raw: string): string {
  return raw
    .trim()
    .replace(/[<>:"/\\|?*\x00-\x1f]/g, '_')
    .replace(/\s+/g, ' ')
    .replace(/\.+$/g, '')
    .slice(0, 64)
    .trim()
}

function joinFolderPath(parent: string, child: string): string {
  const cleanParent = parent.replace(/[\\/]+$/, '')
  const sep = cleanParent.includes('\\') ? '\\' : '/'
  return child ? `${cleanParent}${sep}${child}` : cleanParent
}

type Mode = 'create' | 'open'

function hashCode(str: string): number {
  let h = 0
  for (let i = 0; i < str.length; i++) {
    h = ((h << 5) - h + str.charCodeAt(i)) | 0
  }
  return Math.abs(h)
}

const COVER_COLORS: [string, string][] = [
  ['#C2683D', '#A85531'],
  ['#8B6F47', '#6B5535'],
  ['#9B7653', '#7A5C3E'],
  ['#B07D56', '#8E6340'],
  ['#A67B5B', '#8B6244'],
  ['#C4956A', '#A67B52'],
]

function getCoverColors(name: string): [string, string] {
  return COVER_COLORS[hashCode(name) % COVER_COLORS.length]
}

function CoverSquare({ name, size = 'md' }: { name: string; size?: 'sm' | 'md' }) {
  const [a, b] = getCoverColors(name)
  const initial = name.charAt(0).toUpperCase()
  const sizeClasses = size === 'sm' ? 'w-8 h-8 rounded-lg text-xs' : 'w-10 h-10 rounded-xl text-sm'
  return (
    <div
      className={`${sizeClasses} flex items-center justify-center font-display font-bold text-white shrink-0`}
      style={{ background: `linear-gradient(135deg, ${a}, ${b})` }}
    >
      {initial}
    </div>
  )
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

export default function ProjectDialog() {
  const {
    showProjectDialog,
    setShowProjectDialog,
    setCurrentProject,
    setProjects,
    setActiveView,
  } = useAppStore()
  const { t } = useI18n()

  const [mode, setMode] = useState<Mode>('create')
  const [name, setName] = useState('')
  const [folderPath, setFolderPath] = useState('')
  const [sourceLang, setSourceLang] = useState('zh')
  const [targetLang, setTargetLang] = useState('vi')
  const [genreTags, setGenreTags] = useState<string[]>([])
  const [description, setDescription] = useState('')
  const [coverFile, setCoverFile] = useState<{ name: string; content: string } | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')
  const [existingProjects, setExistingProjects] = useState<ProjectData[]>([])
  const [availableGenres, setAvailableGenres] = useState<string[]>([])
  const [genreCatalog, setGenreCatalog] = useState<GenreCatalogItem[]>([])
  const [parentDir, setParentDir] = useState<string>(() => {
    try { return localStorage.getItem(PARENT_DIR_KEY) || '' } catch { return '' }
  })
  const [folderManuallyEdited, setFolderManuallyEdited] = useState(false)
  const [coverData, setCoverData] = useState<string | null>(null)

  const adapter = getDesktopAdapter()

  // Fetch genres list on mount
  useEffect(() => {
    fetchGenres().then((g) => {
      setAvailableGenres(g.genres || [])
      if (g.catalog && g.catalog.length > 0) {
        setGenreCatalog(g.catalog)
      } else {
        setGenreCatalog((g.genres || []).map((id) => ({ id, group: 'novel', vi: id.replace(/_/g, ' '), en: id.replace(/_/g, ' ') })))
      }
    }).catch(() => {})
  }, [])

  useEffect(() => {
    if (showProjectDialog) {
      setLoading(false)
      setError('')
      setMode('create')
      setName('')
      setFolderManuallyEdited(false)
      let savedParent = ''
      try { savedParent = localStorage.getItem(PARENT_DIR_KEY) || '' } catch { /* ignore */ }
      setParentDir(savedParent)
      setFolderPath(savedParent)
      setSourceLang('auto')
      setTargetLang('vi')
      setGenreTags([])
      setDescription('')
      setCoverFile(null)
      setCoverData(null)
    }
  }, [showProjectDialog])

  // Keep project folder name synced with project name unless user edited path manually
  useEffect(() => {
    if (mode !== 'create' || folderManuallyEdited || !parentDir) return
    const safe = sanitizeFolderName(name)
    setFolderPath(safe ? joinFolderPath(parentDir, safe) : parentDir)
  }, [name, parentDir, folderManuallyEdited, mode])

  const pickFolder = useCallback(async () => {
    const path = await adapter.openFolderDialog()
    if (!path) return
    if (mode === 'create') {
      setParentDir(path)
      try { localStorage.setItem(PARENT_DIR_KEY, path) } catch { /* ignore */ }
      setFolderManuallyEdited(false)
      const safe = sanitizeFolderName(name)
      setFolderPath(safe ? joinFolderPath(path, safe) : path)
    } else {
      setFolderPath(path)
    }
  }, [adapter, mode, name])

  const loadExistingProjects = useCallback(async () => {
    try {
      const projects = await listProjects()
      setExistingProjects(projects)
    } catch {
      // ignore
    }
  }, [])

  const handleOpen = useCallback(() => {
    setMode('open')
    setError('')
    loadExistingProjects()
  }, [loadExistingProjects])

  const handlePickCover = useCallback(async () => {
    const file = await adapter.openFileDialog([{ name: 'Images', extensions: ['jpg', 'jpeg', 'png', 'webp', 'gif'] }])
    if (file) {
      setCoverFile(file)
      setCoverData(`data:image/png;base64,${file.content}`)
    }
  }, [adapter])

  const handleCreate = useCallback(async () => {
    if (!name.trim()) { setError('Project name is required'); return }
    if (!folderPath.trim()) { setError('Folder path is required'); return }

    setLoading(true)
    setError('')
    try {
      const project = await createProject({
        name: name.trim(),
        root_path: folderPath.trim(),
        source_lang: sourceLang,
        target_lang: targetLang,
        genre: genreTags,
        description: description.trim(),
      })
      
      // Upload cover if one was picked
      if (coverFile) {
        // Convert base64 back to blob for multipart upload
        const byteString = atob(coverFile.content)
        const ab = new ArrayBuffer(byteString.length)
        const ia = new Uint8Array(ab)
        for (let i = 0; i < byteString.length; i++) {
          ia[i] = byteString.charCodeAt(i)
        }
        const ext = coverFile.name.split('.').pop()?.toLowerCase() || 'png'
        const mimeType = ext === 'jpg' || ext === 'jpeg' ? 'image/jpeg' : ext === 'webp' ? 'image/webp' : ext === 'gif' ? 'image/gif' : 'image/png'
        const blob = new Blob([ab], { type: mimeType })
        const fileObj = new File([blob], coverFile.name, { type: mimeType })
        await uploadCover(project.id, fileObj).catch(() => {}) // non-critical
      }

      setCurrentProject(project)
      setActiveView('dashboard')
      setShowProjectDialog(false)
    } catch (e: any) {
      setError(e.message || 'Failed to create project')
    } finally {
      setLoading(false)
    }
  }, [name, folderPath, sourceLang, targetLang, genreTags, description, coverFile, setCurrentProject, setActiveView, setShowProjectDialog, setProjects])

  const handleOpenProject = useCallback(async (project: ProjectData) => {
    setLoading(true)
    setError('')
    try {
      const opened = await openProject(project.root_path)
      setProjects(await listProjects())
      setCurrentProject(opened)
      setActiveView('dashboard')
      setShowProjectDialog(false)
    } catch (e: any) {
      const detail = e.message || ''
      if (detail.includes('400') || detail.includes('404') || detail.includes('No valid project')) {
        setError(t('project.notFoundMoved'))
      } else {
        setError(detail || t('project.openFailed'))
      }
      setError(e.message || 'Failed to open project')
    } finally {
      setLoading(false)
    }
  }, [setCurrentProject, setActiveView, setShowProjectDialog])

  const handleRemove = useCallback(async (e: React.MouseEvent, project: ProjectData) => {
    e.stopPropagation()
    try {
      await deleteProject(project.id)
      setExistingProjects((prev) => prev.filter((p) => p.id !== project.id))
    } catch {
      // ignore
    }
  }, [])

  const handleOpenPath = useCallback(async () => {
    if (!folderPath.trim()) {
      setError('Please select a project folder')
      return
    }
    setLoading(true)
    setError('')
    try {
      const project = await openProject(folderPath.trim())
      setProjects(await listProjects())
      setCurrentProject(project)
      setActiveView('dashboard')
      setShowProjectDialog(false)
    } catch (e: any) {
      const detail = e.message || ''
      if (detail.includes('400') || detail.includes('404') || detail.includes('No valid project')) {
        setError(t('project.notFoundCheck'))
      } else {
        setError(detail || t('project.openFailed'))
      }
    } finally {
      setLoading(false)
    }
  }, [folderPath, setCurrentProject, setActiveView, setShowProjectDialog])

  if (!showProjectDialog) return null

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <div className="bg-surface border border-line rounded-xl w-[560px] max-h-[90vh] overflow-y-auto p-6 shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between mb-6">
          <h2 className="text-lg font-display font-semibold text-ink">
            {mode === 'create' ? t('project.create') : t('project.open')}
          </h2>
          <button
            onClick={() => setShowProjectDialog(false)}
            className="text-muted hover:text-ink text-lg leading-none w-7 h-7 flex items-center justify-center rounded-lg hover:bg-surface-alt transition-colors"
          >
            <Icons.X size={16} />
          </button>
        </div>

        {/* Mode tabs */}
        <div className="flex gap-1 mb-6 bg-surface-alt rounded-lg p-1">
          <button
            onClick={() => { setMode('create'); setError('') }}
            className={`flex-1 py-1.5 text-sm rounded-md transition-colors ${
              mode === 'create'
                ? 'bg-line text-ink font-medium'
                : 'text-muted hover:text-ink/80'
            }`}
          >
            {t('project.createNew')}
          </button>
          <button
            onClick={handleOpen}
            className={`flex-1 py-1.5 text-sm rounded-md transition-colors ${
              mode === 'open'
                ? 'bg-line text-ink font-medium'
                : 'text-muted hover:text-ink/80'
            }`}
          >
            {t('project.openExisting')}
          </button>
        </div>

        {error && (
          <div className="mb-4 p-3 bg-red-900/30 border border-red-800 rounded-lg text-sm text-red-300">
            {error}
          </div>
        )}

        {/* Create mode */}
        {mode === 'create' && (
          <div className="space-y-4">
            <div>
              <label className="block text-xs text-muted mb-1 uppercase tracking-wider">
                {t('project.name')}
              </label>
              <input
                type="text"
                value={name}
                onChange={(e) => setName(e.target.value)}
                placeholder={t('project.namePlaceholder')}
                className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink placeholder-muted focus:outline-none focus:border-accent"
              />
            </div>

            {/* Folder path */}
            <div>
              <label className="block text-xs text-muted mb-1 uppercase tracking-wider">
                {t('project.folder')}
              </label>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={folderPath}
                  onChange={(e) => { setFolderPath(e.target.value); setFolderManuallyEdited(true) }}
                  placeholder={t('project.folderPlaceholder')}
                  className="flex-1 bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink placeholder-muted focus:outline-none focus:border-accent"
                />
                <button
                  onClick={pickFolder}
                  className="px-3 py-2 bg-surface-alt border border-line rounded-lg text-sm text-muted hover:text-ink hover:border-accent/50 transition-colors"
                >
                  {t('project.browse')}
                </button>
              </div>
              <p className="text-[10px] text-muted/70 mt-1">
                {t('project.folderAutoHint', 'Tự động tạo tên thư mục con theo tên dự án (có thể sửa tay nếu muốn).')}
              </p>
            </div>

            {/* Language Pair */}
            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-xs text-muted mb-1 uppercase tracking-wider">
                  {t('project.sourceLang', 'Source Language')}
                </label>
                <select
                  value={sourceLang}
                  onChange={(e) => setSourceLang(e.target.value)}
                  className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:border-accent"
                >
                  <option value="zh">简体中文 (ZH)</option>
                  <option value="zh-tw">繁體中文 (ZH-TW)</option>
                  <option value="en">English (EN)</option>
                  <option value="ja">日本語 (JA)</option>
                  <option value="ko">한국어 (KO)</option>
                  <option value="auto">Auto-detect</option>
                </select>
              </div>
              <div>
                <label className="block text-xs text-muted mb-1 uppercase tracking-wider">
                  {t('project.targetLang', 'Target Language')}
                </label>
                <select
                  value={targetLang}
                  onChange={(e) => setTargetLang(e.target.value)}
                  className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:border-accent"
                >
                  <option value="vi">Tiếng Việt (VI)</option>
                  <option value="en">English (EN)</option>
                  <option value="zh">简体中文 (ZH)</option>
                  <option value="ja">日本語 (JA)</option>
                  <option value="ko">한국어 (KO)</option>
                </select>
              </div>
            </div>

            {/* Genre chips — scrollable searchable picker */}
            <div>
              <label className="block text-xs text-muted mb-1.5 uppercase tracking-wider">
                {t('project.genre')} ({genreTags.length})
              </label>
              <GenreTagPicker
                selected={genreTags}
                onChange={setGenreTags}
                catalog={genreCatalog.length > 0 ? genreCatalog : availableGenres.map((id) => ({ id, group: 'novel', vi: id, en: id }))}
                showUntaggedWarning={true}
              />
            </div>

            {/* Description */}
            <div>
              <label className="block text-xs text-muted mb-1 uppercase tracking-wider">
                {t('project.description')}
              </label>
              <textarea
                value={description}
                onChange={(e) => setDescription(e.target.value)}
                placeholder={t('project.descriptionPlaceholder')}
                rows={2}
                className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink placeholder-muted focus:outline-none focus:border-accent resize-none"
              />
            </div>

            {/* Cover upload */}
            <div>
              <label className="block text-xs text-muted mb-1 uppercase tracking-wider">
                {t('project.cover')}
              </label>
              <div className="flex items-center gap-3">
                {coverData ? (
                  <div className="w-14 h-20 rounded-lg overflow-hidden border border-line shrink-0">
                    <img
                      src={coverData}
                      alt="Cover preview"
                      className="w-full h-full object-cover"
                    />
                  </div>
                ) : name ? (
                  <CoverSquare name={name} size="md" />
                ) : (
                  <div className="w-10 h-10 rounded-xl bg-surface-alt border border-line flex items-center justify-center text-muted">
                    <Icons.Image size={16} />
                  </div>
                )}
                <div className="flex-1">
                  <button
                    type="button"
                    onClick={handlePickCover}
                    className="px-3 py-1.5 bg-surface-alt border border-line rounded-lg text-xs text-muted hover:text-ink hover:border-accent/50 transition-colors"
                  >
                    {t('project.uploadCover')}
                  </button>
                  <p className="text-[10px] text-muted/60 mt-1">{t('project.coverHint')}</p>
                </div>
              </div>
            </div>

            <button
              onClick={handleCreate}
              disabled={loading}
              className="w-full py-2.5 bg-accent hover:bg-accent-hover disabled:bg-accent/50 disabled:cursor-not-allowed text-accent-text rounded-lg text-sm font-medium transition-colors"
            >
              {loading ? t('project.creating') : t('project.createBtn')}
            </button>
          </div>
        )}

        {/* Open mode — unchanged */}
        {mode === 'open' && (
          <div className="space-y-4">
            {existingProjects.length > 0 && (
              <div>
                <label className="block text-xs text-muted mb-2 uppercase tracking-wider">
                  {t('project.recentProjects')}
                </label>
                <div className="space-y-1.5 max-h-48 overflow-y-auto">
                  {existingProjects.map((p) => {
                    const broken = p.path_exists === false
                    return (
                      <div key={p.id} className="flex items-stretch gap-1.5">
                        <button
                          onClick={() => !broken && handleOpenProject(p)}
                          disabled={broken}
                          className={`flex-1 flex items-center gap-3 text-left px-3 py-2.5 border rounded-xl text-sm transition-colors ${
                            broken
                              ? 'bg-surface-alt/50 border-line/50 text-muted/60 cursor-not-allowed'
                              : 'bg-surface-alt hover:bg-line border-line text-ink hover:text-ink'
                          }`}
                        >
                          <CoverSquare name={p.name} size="sm" />
                          <div className="flex-1 min-w-0">
                            <div className="flex items-center gap-1.5">
                              {broken && <span className="text-amber-500 text-[10px]">✕</span>}
                              <span className={`font-medium truncate ${broken ? 'line-through text-muted/60' : ''}`}>{p.name}</span>
                            </div>
                            <div className="text-xs text-muted truncate">{p.root_path}</div>
                          </div>
                        </button>
                        <button
                          onClick={(e) => handleRemove(e, p)}
                          title={t('common.close')}
                          className="px-2 bg-surface-alt hover:bg-red-900/40 border border-line rounded-xl text-muted/60 hover:text-red-400 transition-colors text-xs"
                        >
                          ×
                        </button>
                      </div>
                    )
                  })}
                </div>
              </div>
            )}

            <div>
              <label className="block text-xs text-muted mb-1 uppercase tracking-wider">
                {t('project.orBrowse')} — config.json
              </label>
              <div className="flex gap-2">
                <input
                  type="text"
                  value={folderPath}
                  onChange={(e) => { setFolderPath(e.target.value); setFolderManuallyEdited(true) }}
                  placeholder={t('project.folderPlaceholder')}
                  className="flex-1 bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink placeholder-muted focus:outline-none focus:border-accent"
                />
                <button
                  onClick={pickFolder}
                  className="px-3 py-2 bg-surface-alt border border-line rounded-lg text-sm text-muted hover:text-ink hover:border-accent/50 transition-colors"
                >
                  {t('project.browse')}
                </button>
              </div>
              <p className="text-[10px] text-muted/70 mt-1">
                {t('project.folderAutoHint', 'Tự động tạo tên thư mục con theo tên dự án (có thể sửa tay nếu muốn).')}
              </p>
            </div>

            <p className="text-xs text-muted">Select the project folder copied from another machine (containing config.json). In browser mode, enter its full path on the backend machine.</p>
            <button
              onClick={handleOpenPath}
              disabled={loading || !folderPath.trim()}
              className="w-full py-2.5 bg-accent hover:bg-accent-hover disabled:bg-accent/50 disabled:cursor-not-allowed text-accent-text rounded-lg text-sm font-medium transition-colors"
            >
              {loading ? t('project.opening') : t('project.openBtn')}
            </button>
          </div>
        )}
      </div>
    </div>
  )
}

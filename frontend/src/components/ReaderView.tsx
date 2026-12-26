/**
 * ReaderView — Phase 4 enhanced.
 * Drop-cap, paper texture, TOC sidebar, book-like immersion.
 */

import { useEffect, useState, useMemo, useRef } from 'react'
import type { ProjectData, ChunkItem } from '../services/api'
import { listSourceFiles, getTranslatedOutput, runHumanize } from '../services/api'
import { Icons } from './Icons'
import { useI18n } from '../hooks/useI18n'

function fileIdFromName(name: string): string {
  const idx = name.indexOf('_')
  return idx > 0 ? name.slice(0, idx) : name.replace(/\.[^.]+$/, '')
}

type ReaderTheme = 'light' | 'sepia' | 'dark'

interface ReaderViewProps {
  project: ProjectData
}

interface TranslatedChunk {
  chunk_index: number
  items: ChunkItem[]
}

interface ChapterGroup {
  title: string
  items: ChunkItem[]
}

function groupByChapter(chunks: TranslatedChunk[]): ChapterGroup[] {
  const allItems: ChunkItem[] = []
  for (const chunk of chunks) {
    for (const item of chunk.items) {
      if (item.translation) allItems.push(item)
    }
  }
  if (allItems.length === 0) return []

  const groups: ChapterGroup[] = []
  let current: ChapterGroup = { title: '', items: [] }

  for (const item of allItems) {
    const ch = item.chapter || ''
    if (ch && ch !== current.title) {
      if (current.items.length > 0) groups.push(current)
      current = { title: ch, items: [item] }
    } else {
      current.items.push(item)
    }
  }
  if (current.items.length > 0) groups.push(current)
  if (groups.length === 0 && allItems.length > 0) {
    groups.push({ title: '', items: allItems })
  }
  return groups
}

const THEME_CONFIG: Record<ReaderTheme, { i18nKey: string; fallback: string; icon: React.ReactNode }> = {
  light: { i18nKey: 'reader.themeLight', fallback: 'Light', icon: <Icons.Sun size={14} /> },
  sepia: { i18nKey: 'reader.themeSepia', fallback: 'Sepia', icon: <Icons.Book size={14} /> },
  dark: { i18nKey: 'reader.themeDark', fallback: 'Dark', icon: <Icons.Moon size={14} /> },
}

export default function ReaderView({ project }: ReaderViewProps) {
  const { t } = useI18n()
  const [files, setFiles] = useState<{ name: string; path: string }[]>([])
  const [activeFileId, setActiveFileId] = useState<string>('')
  const [translatedChunks, setTranslatedChunks] = useState<TranslatedChunk[]>([])
  const [loading, setLoading] = useState(false)
  const [theme, setTheme] = useState<ReaderTheme>(() => {
    return (localStorage.getItem('reader-theme') as ReaderTheme) || 'light'
  })
  const [showToc, setShowToc] = useState(true)
  const [humanizing, setHumanizing] = useState(false)
  const [selectivePolish, setSelectivePolish] = useState(true)
  const [humanizeToast, setHumanizeToast] = useState<string | null>(null)
  const containerRef = useRef<HTMLDivElement>(null)

  useEffect(() => {
    listSourceFiles(project.id).then(f => {
      setFiles(f)
      if (f.length > 0 && !activeFileId) setActiveFileId(fileIdFromName(f[0].name))
    }).catch(() => {})
  }, [project.id])

  useEffect(() => {
    if (!activeFileId) return
    setLoading(true)
    getTranslatedOutput(project.id, activeFileId)
      .then(output => {
        const chunks: TranslatedChunk[] = output
          .filter((c: any) => c.translated && c.items)
          .map((c: any) => ({ chunk_index: c.chunk_index, items: c.items }))
        chunks.sort((a, b) => a.chunk_index - b.chunk_index)
        setTranslatedChunks(chunks)
      })
      .catch(() => setTranslatedChunks([]))
      .finally(() => setLoading(false))
  }, [project.id, activeFileId])

  useEffect(() => { localStorage.setItem('reader-theme', theme) }, [theme])

  const chapters = useMemo(() => groupByChapter(translatedChunks), [translatedChunks])
  const totalParagraphs = useMemo(
    () => chapters.reduce((sum, ch) => sum + ch.items.length, 0),
    [chapters]
  )

  const cycleTheme = () => {
    const order: ReaderTheme[] = ['light', 'sepia', 'dark']
    setTheme(order[(order.indexOf(theme) + 1) % order.length])
  }

  const scrollToChapter = (index: number) => {
    const el = document.getElementById(`chapter-${index}`)
    el?.scrollIntoView({ behavior: 'smooth', block: 'start' })
  }

  const handleHumanize = async () => {
    if (!activeFileId || humanizing) return
    setHumanizing(true)
    setHumanizeToast(null)
    try {
      const result = await runHumanize(project.id, activeFileId, { selective: selectivePolish })
      if (result.ok) {
        setHumanizeToast(`Da tinh chinh: ${result.chunks} chunks, ${result.items} items`)
        // Reload translated output
        const output = await getTranslatedOutput(project.id, activeFileId)
        const chunks: TranslatedChunk[] = output
          .filter((c: any) => c.translated && c.items)
          .map((c: any) => ({ chunk_index: c.chunk_index, items: c.items }))
        chunks.sort((a, b) => a.chunk_index - b.chunk_index)
        setTranslatedChunks(chunks)
      } else {
        setHumanizeToast(`Loi: ${result.error || 'Unknown error'}`)
      }
    } catch (e: any) {
      setHumanizeToast(`Loi: ${e.message || 'Failed'}`)
    } finally {
      setHumanizing(false)
      setTimeout(() => setHumanizeToast(null), 4000)
    }
  }

  return (
    <div className="flex-1 flex overflow-hidden">
      {/* TOC Sidebar */}
      {showToc && chapters.length > 1 && (
        <aside className="w-52 shrink-0 border-r border-line bg-surface/30 overflow-y-auto py-4 px-3">
          <div className="text-[10px] uppercase tracking-widest text-muted/60 mb-3 px-2">
            Mục lục
          </div>
          <nav className="space-y-0.5">
            {chapters.map((ch, i) => (
              <button
                key={i}
                onClick={() => scrollToChapter(i)}
                className="w-full text-left px-2 py-1.5 rounded-lg text-xs text-muted hover:text-ink hover:bg-surface-alt/60 transition-colors truncate"
              >
                {ch.title || `Chương ${i + 1}`}
              </button>
            ))}
          </nav>
        </aside>
      )}

      <div className="flex-1 flex flex-col overflow-hidden">
        {/* Top bar */}
        <div className="flex items-center justify-between px-4 py-2 border-b border-line bg-surface/50 shrink-0">
          <div className="flex items-center gap-3">
            {/* TOC toggle */}
            {chapters.length > 1 && (
              <button
                onClick={() => setShowToc(!showToc)}
                className={`p-1.5 rounded-lg transition-colors ${showToc ? 'bg-accent/10 text-accent' : 'text-muted hover:text-ink hover:bg-surface-alt'}`}
                title="Mục lục"
              >
                <Icons.Layers size={14} />
              </button>
            )}

            {files.length > 0 && (
              <select
                value={activeFileId}
                onChange={e => setActiveFileId(e.target.value)}
                className="bg-surface-alt border border-line rounded-lg px-2 py-1 text-sm text-ink focus:outline-none focus:border-accent cursor-pointer"
              >
                {files.map(f => (
                  <option key={f.name} value={fileIdFromName(f.name)}>{f.name.replace(/^[^_]+_/, '')}</option>
                ))}
              </select>
            )}
            {loading && (
              <span className="text-xs text-muted flex items-center gap-1.5">
                <Icons.Loader size={12} animate /> {t('common.loading', 'Loading...')}
              </span>
            )}
            {!loading && translatedChunks.length > 0 && (
              <span className="text-xs text-muted">
                {chapters.length > 1 ? `${chapters.length} ${t('reader.chapters', 'chapters')} · ` : ''}{totalParagraphs} {t('reader.paragraphs', 'paragraphs')}
              </span>
            )}
          </div>

          <div className="flex items-center gap-2">
          <button
            onClick={cycleTheme}
            className="flex items-center gap-1.5 px-2.5 py-1 rounded-lg text-xs text-muted hover:text-ink hover:bg-surface-alt transition-colors"
          >
            {THEME_CONFIG[theme].icon}
            <span>{t(THEME_CONFIG[theme].i18nKey, THEME_CONFIG[theme].fallback)}</span>
          </button>

          {/* Humanize button + Selective toggle */}
          {translatedChunks.length > 0 && (
            <div className="flex items-center gap-2">
              <label
                className="flex items-center gap-1 text-[11px] text-muted cursor-pointer select-none"
                title={t('reader.smartPolishHint', 'Only polish dialogue, complex prose, and stiff phrasing (~50% fewer tokens)')}
              >
                <input
                  type="checkbox"
                  checked={selectivePolish}
                  onChange={(e) => setSelectivePolish(e.target.checked)}
                  style={{ accentColor: 'var(--color-accent)' }}
                />
                <span>{t('reader.smartPolish', 'Smart')}</span>
              </label>
              <button
                onClick={handleHumanize}
                disabled={humanizing}
                className="flex items-center gap-1.5 px-3 py-1 rounded-lg text-xs bg-accent/10 text-accent hover:bg-accent/20 disabled:opacity-50 disabled:cursor-not-allowed transition-colors"
                title={t('reader.polish', 'Polish prose')}
              >
                {humanizing ? <Icons.Loader size={12} animate /> : <Icons.Sparkles size={12} />}
                <span>{humanizing ? t('reader.polishing', 'Polishing...') : t('reader.polish', 'Polish prose')}</span>
              </button>
            </div>
          )}
          </div>

          {/* Humanize toast */}
          {humanizeToast && (
            <span className="text-xs text-muted">
              {humanizeToast}
            </span>
          )}
        </div>

        {/* Reading area */}
        <div
          ref={containerRef}
          className={`flex-1 overflow-y-auto reader-${theme}`}
          style={{ backgroundColor: 'var(--reader-bg)', color: 'var(--reader-text)' }}
        >
          {translatedChunks.length === 0 && !loading ? (
            <div className="flex flex-col items-center justify-center h-full text-center px-4">
              <div className="w-16 h-16 rounded-2xl flex items-center justify-center mb-4"
                style={{ backgroundColor: 'var(--reader-border)' }}>
                <Icons.Book size={28} style={{ color: 'var(--reader-muted)' }} />
              </div>
              <p className="text-lg font-display font-semibold" style={{ color: 'var(--reader-text)' }}>
                {t('reader.emptyTitle', 'No translation yet')}
              </p>
              <p className="text-sm mt-1 max-w-xs" style={{ color: 'var(--reader-muted)' }}>
                {t('reader.emptyDesc', 'Translate this file first, then return here to read.')}
              </p>
            </div>
          ) : (
            <div className="mx-auto py-12 px-8" style={{ maxWidth: '65ch' }}>
              {/* Title */}
              <h1 className="text-3xl font-display font-bold mb-2" style={{ color: 'var(--reader-text)' }}>
                {project.name}
              </h1>
              <div className="flex items-center gap-2 text-sm mb-10" style={{ color: 'var(--reader-muted)' }}>
                <span>{project.source_lang?.toUpperCase()}</span>
                <Icons.ArrowRight size={12} />
                <span>{project.target_lang?.toUpperCase()}</span>
              </div>

              <div style={{ borderTop: '1px solid var(--reader-border)' }} className="pt-6">
                {chapters.map((chapter, ci) => (
                  <div key={ci} id={`chapter-${ci}`} className="mb-12 scroll-mt-12">
                    {chapter.title && (
                      <h2
                        className="text-xl font-display font-semibold mb-6 pb-2"
                        style={{ color: 'var(--reader-text)', borderBottom: '1px solid var(--reader-border)' }}
                      >
                        {chapter.title}
                      </h2>
                    )}

                    {chapter.items.map((item, ii) => {
                      const isFirst = ci === 0 && ii === 0
                      const text = item.translation || ''
                      const firstChar = text.charAt(0)
                      const rest = text.slice(1)

                      return (
                        <p key={ii} className="mb-4" style={{
                          fontFamily: '"Newsreader", Georgia, serif',
                          fontSize: '1.125rem',
                          lineHeight: '1.85',
                          color: 'var(--reader-text)',
                        }}>
                          {/* Drop-cap on first paragraph */}
                          {isFirst && firstChar && (
                            <span style={{
                              float: 'left',
                              fontFamily: '"Fraunces", Georgia, serif',
                              fontSize: '3.5em',
                              lineHeight: '0.8',
                              paddingTop: '0.1em',
                              paddingRight: '0.08em',
                              color: 'var(--reader-text)',
                              fontWeight: 700,
                            }}>
                              {firstChar}
                            </span>
                          )}
                          {isFirst ? rest : text}
                        </p>
                      )
                    })}
                  </div>
                ))}
              </div>
            </div>
          )}
        </div>
      </div>
    </div>
  )
}

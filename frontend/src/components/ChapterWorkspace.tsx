/**
 * ChapterWorkspace — tab "Chương": chapter list, detail editing, find-replace, consistency.
 *
 * Layout:
 *   1. File selector + action bar (Quét nhất quán, Find & Replace)
 *   2. Chapter list (search, status filter, range filter)
 *   3. Chapter detail (side-by-side source + target, inline editing)
 */

import { useState, useEffect, useCallback } from 'react'
import {
  getChapters, getChunks, getTranslatedOutput, replaceInTranslation, runConsistency, listSessions,
  listSourceFiles, getCostEstimate,
  type ProjectData, type ChunkItem, type ChapterInfo, type CostEstimate,
} from '../services/api'
import { useI18n } from '../hooks/useI18n'
import { useToast } from './Toast'
import ChunkPageEditor from './ChunkPageEditor'
import { useEditQueue } from '../hooks/useEditQueue'


interface Props { project: ProjectData }

function EditableField({ value, onChange, className = '', placeholder = '' }: {
  value: string; onChange: (v: string) => void; className?: string; placeholder?: string
}) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(value)
  useEffect(() => { setDraft(value) }, [value])

  if (editing) {
    return (
      <textarea value={draft} onChange={e => setDraft(e.target.value)}
        onBlur={() => { onChange(draft); setEditing(false) }}
        onKeyDown={e => { if (e.key === 'Escape') { setDraft(value); setEditing(false) } }}
        autoFocus
        className={`bg-surface border border-accent/60 rounded px-2 py-1 text-xs w-full resize-none focus:outline-none ${className}`}
        rows={3} />
    )
  }
  return (
    <div onDoubleClick={() => setEditing(true)}
      className={`cursor-text hover:bg-surface-alt/40 rounded px-1 -mx-1 whitespace-pre-wrap ${className || ''}`}>
      {value || <span className="text-muted/40 italic">{placeholder}</span>}
    </div>
  )
}

export default function ChapterWorkspace({ project }: Props) {
  const { t } = useI18n()
  const { toast } = useToast()
  const [error, setError] = useState('')

  // Files
  const [files, setFiles] = useState<Array<{ id: string; name: string }>>([])
  const [activeFileId, setActiveFileId] = useState('')
  const [estimate, setEstimate] = useState<CostEstimate | null>(null)

  // Chapters
  const [chapters, setChapters] = useState<ChapterInfo[]>([])
  const [searchQuery, setSearchQuery] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [rangeFilter, setRangeFilter] = useState('')
  const [selectedChapter, setSelectedChapter] = useState<ChapterInfo | null>(null)
  const [loading, setLoading] = useState(false)

  // Detail
  const [chunkItems, setChunkItems] = useState<ChunkItem[]>([])
  const editQueue = useEditQueue()

  const [itemCoords, setItemCoords] = useState<{ chunk_index: number; item_index: number }[]>([])

  // Find & Replace
  const [showReplace, setShowReplace] = useState(false)
  const [findText, setFindText] = useState('')
  const [replaceText, setReplaceText] = useState('')
  const [replaceScope, setReplaceScope] = useState<'source' | 'target' | 'both'>('target')
  const [replacing, setReplacing] = useState(false)

  // Consistency
  const [checkingConsistency, setCheckingConsistency] = useState(false)
  const [consistencyIssues, setConsistencyIssues] = useState<import('../services/api').ConsistencyIssue[]>([])

  // Load files on mount
  useEffect(() => {
    listSourceFiles(project.id).then(f => {
      const flist = Array.isArray(f) ? f : []
      setFiles(flist.map((fi: any) => ({
        id: fi.name.split('_')[0],
        name: fi.name.replace(/^[^_]+_/, ''),
      })))
      if (flist.length > 0 && !activeFileId) {
        setActiveFileId(flist[0].name.split('_')[0])
      }
    }).catch(() => {})
  }, [project.id])

  // Load chapters when file changes
  const loadChapters = useCallback(async (fileId: string) => {
    if (!fileId) return
    setLoading(true); setError('')
    try {
      const res = await getChapters(project.id, fileId)
      setChapters(res.chapters || [])
    } catch (e: any) { setError(e.message) }
    finally { setLoading(false) }
  }, [project.id])

  useEffect(() => {
    if (activeFileId) loadChapters(activeFileId)
  }, [activeFileId, loadChapters])

  // Load estimate when file changes
  useEffect(() => {
    if (!activeFileId) { setEstimate(null); return }
    getCostEstimate(project.id, activeFileId).then(setEstimate).catch(() => setEstimate(null))
  }, [activeFileId, project.id])

  // Load chunk items for selected chapter
  const loadChapterDetail = useCallback(async (chapter: ChapterInfo) => {
    setSelectedChapter(chapter)
    try {
      const res = await getChunks(project.id, activeFileId)
      const allChunks: Array<{ chunk_index: number; items: ChunkItem[] }> = res.chunks || []
      const items: ChunkItem[] = []
      const coords: { chunk_index: number; item_index: number }[] = []
      for (const chunkIdx of chapter.chunk_indices) {
        const chunk = allChunks.find(c => c.chunk_index === chunkIdx)
        if (chunk) {
          for (let ii = 0; ii < chunk.items.length; ii++) {
            items.push(chunk.items[ii])
            coords.push({ chunk_index: chunk.chunk_index, item_index: ii })
          }
        }
      }
      try {
        const tData = await getTranslatedOutput(project.id, activeFileId)
        const transMap = new Map(tData.map(ch => [ch.chunk_index, ch.items]))
        let offset = 0
        for (const chunkIdx of chapter.chunk_indices) {
          const tItems = transMap.get(chunkIdx)
          const srcLen = allChunks.find(c => c.chunk_index === chunkIdx)?.items.length || 0
          tItems?.forEach((item: ChunkItem, i: number) => {
            if (i < srcLen && item.translation) items[offset + i] = { ...items[offset + i], translation: item.translation }
          })
          offset += srcLen
        }
      } catch (e: any) { setError(e.message || 'Could not load translations') }
      setChunkItems(items)
      setItemCoords(coords)
    } catch (e: any) { setError(e.message) }
  }, [project.id, activeFileId])

  // Inline edit
  const handleEdit = (itemIndex: number, value: string) => {
    const coord = itemCoords[itemIndex]
    if (!coord) return
    setChunkItems(prev => prev.map((item, i) => i === itemIndex ? { ...item, translation: value } : item))
    editQueue.enqueue(project.id, activeFileId, { ...coord, translation: value })
  }

  // Find & Replace
  const handleReplace = async () => {
    if (!findText) return
    setReplacing(true)
    try {
      const res = await replaceInTranslation(project.id, {
        file_id: activeFileId,
        find: findText,
        replace: replaceText,
        scope: replaceScope,
      })
      toast.info(`${res.count} occurrence(s) replaced`)
      if (selectedChapter) loadChapterDetail(selectedChapter)
      loadChapters(activeFileId)
    } catch (e: any) {
      setError(e.message)
    }
    finally { setReplacing(false) }
  }

  // Consistency
  const handleConsistency = async () => {
    setCheckingConsistency(true)
    try {
      const sessions = await listSessions(project.id)
      const fileSessions = sessions.filter((s: any) => s.file_id === activeFileId)
      fileSessions.sort((a: any, b: any) => (b.created_at || '').localeCompare(a.created_at || ''))
      if (fileSessions.length === 0) {
        toast.warning('No translation session found. Translate first.')
        return
      }
      const sessionId = fileSessions[0].id
      const result = await runConsistency(project.id, sessionId, false)
      setConsistencyIssues(result.issues || [])
      toast.info(`${result.count} consistency issue(s) found`)
    } catch (e: any) {
      setError(e.message)
    }
    finally { setCheckingConsistency(false) }
  }

  // Filters
  const filteredChapters = chapters.filter(ch => {
    if (statusFilter && ch.status !== statusFilter) return false
    if (searchQuery && !ch.name.toLowerCase().includes(searchQuery.toLowerCase())) return false
    if (rangeFilter) {
      const parts = rangeFilter.split('-')
      const from = parseInt(parts[0], 10)
      const to = parts[1] ? parseInt(parts[1], 10) : Infinity
      const idx = ch.index + 1 // 1-based for display
      if (idx < from) return false
      if (idx > to) return false
    }
    return true
  })

  return (
    <div className="flex flex-col h-full">
      {/* File selector + action bar */}
      <div className="border-b border-line px-4 py-2 shrink-0 space-y-2">
        <div className="flex items-center gap-2">
          <select value={activeFileId} onChange={e => { setActiveFileId(e.target.value); setSelectedChapter(null) }}
            className="flex-1 bg-surface-alt border border-line rounded-lg px-3 py-1.5 text-xs text-ink focus:outline-none focus:border-accent">
            <option value="">{t('chapter.selectFile')}</option>
            {files.map(f => <option key={f.id} value={f.id}>{f.name}</option>)}
          </select>
          {estimate && estimate.num_chunks > 0 && (
            <div className="text-[11px] text-muted flex items-center gap-1.5 shrink-0" title={t('estimate.note')}>
              <svg width="12" height="12" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="inline-block">
                <line x1="12" y1="20" x2="12" y2="10" /><line x1="18" y1="20" x2="18" y2="4" /><line x1="6" y1="20" x2="6" y2="16" />
              </svg>
              {!estimate.has_model
                ? t('estimate.unknownModel')
                : estimate.cost_high === 0
                ? t('estimate.free')
                : `≈ $${estimate.cost_low}–$${estimate.cost_high}`}
              {estimate.has_model && (
                <span className="text-muted/50">· {(estimate.source_tokens / 1000).toFixed(1)}k tok · {estimate.num_chunks} {t('estimate.chunks')}</span>
              )}
            </div>
          )}
          <div className="flex gap-1">
            <button onClick={handleConsistency} disabled={checkingConsistency || !activeFileId}
              className="px-3 py-1.5 text-xs bg-surface-alt border border-line hover:border-accent/40 rounded-lg transition-colors disabled:opacity-40">
              {checkingConsistency ? '...' : t('chapter.consistency')}
            </button>
            <button onClick={() => setShowReplace(!showReplace)} disabled={!activeFileId}
              className="px-3 py-1.5 text-xs bg-surface-alt border border-line hover:border-accent/40 rounded-lg transition-colors disabled:opacity-40">
              {t('chapter.findReplace')}
            </button>
          </div>
        </div>

        {/* Find & Replace panel */}
        {showReplace && (
          <div className="border border-accent/30 rounded-xl p-3 bg-surface-alt space-y-2">
            <div className="flex gap-2">
              <input value={findText} onChange={e => setFindText(e.target.value)} placeholder={t('chapter.find')}
                className="flex-1 bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
              <input value={replaceText} onChange={e => setReplaceText(e.target.value)} placeholder={t('chapter.replace')}
                className="flex-1 bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
            </div>
            <div className="flex items-center gap-2">
              <span className="text-[10px] text-muted">{t('chapter.scope')}:</span>
              {(['target', 'source', 'both'] as const).map(s => (
                <button key={s} onClick={() => setReplaceScope(s)}
                  className={`px-2 py-0.5 text-[10px] rounded ${replaceScope === s ? 'bg-accent text-white' : 'bg-surface border border-line text-muted'}`}>
                  {s === 'target' ? t('chapter.scopeTarget') : s === 'source' ? t('chapter.scopeSource') : t('chapter.scopeBoth')}
                </button>
              ))}
              <div className="flex-1" />
              <button onClick={handleReplace} disabled={replacing || !findText}
                className="px-3 py-1 text-[11px] bg-amber-500 hover:bg-amber-600 text-white rounded-lg font-medium disabled:opacity-40">
                {replacing ? '...' : t('chapter.replaceBtn')}
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Error */}
      {error && <div className="mx-4 mt-2 p-2 bg-red-900/20 border border-red-800 rounded text-xs text-red-300">{error}
        <button onClick={() => setError('')} className="float-right text-red-400 hover:text-red-200">&times;</button>
      </div>}

      {/* Consistency issues */}
      {consistencyIssues.length > 0 && (
        <div className="mx-4 mt-2 border border-amber-600/40 rounded-xl bg-amber-900/10 overflow-hidden">
          <div className="flex items-center justify-between px-3 py-2 border-b border-amber-600/20">
            <span className="text-xs font-medium text-amber-300">{consistencyIssues.length} consistency issue(s)</span>
            <button onClick={() => setConsistencyIssues([])} className="text-amber-400 hover:text-amber-200 text-sm leading-none">&times;</button>
          </div>
          <div className="max-h-48 overflow-y-auto p-2 space-y-1">
            {consistencyIssues.map((issue, i) => (
              <div key={i} className="flex items-start gap-2 text-[10px] p-1.5 rounded hover:bg-amber-900/10">
                <span className={`shrink-0 mt-0.5 w-1.5 h-1.5 rounded-full ${issue.severity === 'error' ? 'bg-red-400' : 'bg-amber-400'}`} />
                <div className="flex-1 min-w-0">
                  <span className="text-ink/80 font-medium">{issue.issue_type}</span>
                  {issue.original && <span className="text-muted">: &ldquo;{issue.original}&rdquo;</span>}
                  {issue.expected && issue.actual && (
                    <span className="text-muted"> &rarr; expected &ldquo;{issue.expected}&rdquo; got &ldquo;{issue.actual}&rdquo;</span>
                  )}
                  {issue.suggested_fix && (
                    <div className="text-amber-300/70 mt-0.5">fix: {issue.suggested_fix}</div>
                  )}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Loading */}
      {loading && <div className="flex-1 flex items-center justify-center"><p className="text-xs text-muted animate-pulse">Loading...</p></div>}

      {/* Chapter list (when no chapter selected) */}
      {!loading && !selectedChapter && activeFileId && (
        <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3">
          <div className="flex items-center gap-2">
            <input value={searchQuery} onChange={e => setSearchQuery(e.target.value)}
              placeholder={t('chapter.search')}
              className="flex-1 bg-surface-alt border border-line rounded-lg px-3 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
            <select value={statusFilter} onChange={e => setStatusFilter(e.target.value)}
              className="bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink focus:outline-none">
              <option value="">{t('chapter.filterAll')}</option>
              <option value="pending">{t('chapter.pending')}</option>
              <option value="in_progress">{t('chapter.inProgress')}</option>
              <option value="done">{t('chapter.done')}</option>
            </select>
            <input value={rangeFilter} onChange={e => setRangeFilter(e.target.value)}
              placeholder={t('chapter.range')}
              className="w-28 bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
          </div>

          <div className="border border-line rounded-xl overflow-hidden">
            <table className="w-full text-xs">
              <thead>
                <tr className="bg-surface-alt border-b border-line">
                  <th className="text-left px-3 py-2 text-muted font-medium">{t('chapter.name')}</th>
                  <th className="text-left px-3 py-2 text-muted font-medium">{t('chapter.progress')}</th>
                  <th className="text-left px-3 py-2 text-muted font-medium w-28">{t('chapter.status')}</th>
                </tr>
              </thead>
              <tbody>
                {filteredChapters.map(ch => (
                  <tr key={ch.index} onClick={() => loadChapterDetail(ch)}
                    className="border-b border-line/50 hover:bg-surface-alt/30 cursor-pointer transition-colors">
                    <td className="px-3 py-2.5 text-ink font-medium">{ch.name}</td>
                    <td className="px-3 py-2.5">
                      <div className="flex items-center gap-2">
                        <div className="flex-1 h-2 bg-surface-alt rounded-full overflow-hidden">
                          <div className="h-full bg-accent rounded-full transition-all duration-300"
                            style={{ width: `${ch.total_items > 0 ? (ch.done_items / ch.total_items) * 100 : 0}%` }} />
                        </div>
                        <span className="text-[10px] text-muted whitespace-nowrap">{ch.done_items}/{ch.total_items}</span>
                      </div>
                    </td>
                    <td className="px-3 py-2.5">
                      <span className={`inline-block px-2 py-0.5 text-[10px] rounded-full font-medium ${
                        ch.status === 'done' ? 'bg-emerald-900/30 text-emerald-300' :
                        ch.status === 'in_progress' ? 'bg-amber-900/30 text-amber-300' :
                        'bg-surface-alt text-muted'
                      }`}>
                        {ch.status === 'done' ? t('chapter.done') :
                         ch.status === 'in_progress' ? t('chapter.inProgress') :
                         t('chapter.pending')}
                      </span>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {filteredChapters.length === 0 && (
              <p className="text-xs text-muted text-center py-8">{t('chapter.noChapters')}</p>
            )}
          </div>
        </div>
      )}

      {/* Chapter detail (side-by-side) */}
      {!loading && selectedChapter && (
        <div className="flex-1 flex flex-col min-h-0">
          {/* Back button + chapter name */}
          <div className="flex items-center gap-2 px-4 py-2 border-b border-line shrink-0">
            <button onClick={() => setSelectedChapter(null)}
              className="text-muted hover:text-ink text-xs">&larr; Back</button>
            <span className="text-sm font-semibold text-ink">{selectedChapter.name}</span>
            {editQueue.status !== 'saved' && <span role="status" className="text-xs text-amber-400">{editQueue.status === 'error' ? <button onClick={() => void editQueue.retry()}>Save failed — retry</button> : 'Saving…'}</span>}
            <span className="text-[10px] text-muted">({chunkItems.filter(i => i.translation).length}/{chunkItems.length})</span>
          </div>

          {/* Source + Target panes */}
          <div className="flex-1 flex min-h-0">
            {/* Source — read-only ChunkPageEditor */}
            <div className="flex-1 overflow-y-auto border-r border-line">
              <div className="p-3">
                <p className="text-[10px] text-muted font-medium uppercase tracking-wider mb-2 px-2">{t('chapter.source')}</p>
                <ChunkPageEditor items={chunkItems} chunkIndex={0} readOnly onEdit={() => {}} />
              </div>
            </div>
            {/* Target — editable ChunkPageEditor */}
            <div className="flex-1 overflow-y-auto">
              <div className="p-3">
                <p className="text-[10px] text-muted font-medium uppercase tracking-wider mb-2 px-2">{t('chapter.translation')}</p>
                <ChunkPageEditor
                  items={chunkItems.map(it => ({ text: it.text, translation: it.translation }))}
                  chunkIndex={0}
                  translated
                  onEdit={(_chunkIdx, itemIndex, value) => handleEdit(itemIndex, value)}
                />
              </div>
            </div>
          </div>
        </div>
      )}

      {/* No file selected */}
      {!loading && !activeFileId && (
        <div className="flex-1 flex items-center justify-center">
          <p className="text-xs text-muted">Import a file first, then manage chapters here.</p>
        </div>
      )}
    </div>
  )
}

/**
 * GlobalKnowledgeManager — manages globally learned knowledge.
 *
 * Knowledge learned from past translation projects via the Learning module.
 * Scoped by language pair + genre for reuse across projects.
 *
 * Does NOT require a project — it's app-level knowledge.
 */

import { useState, useEffect, useCallback } from 'react'
import {
  getGlobalLearning, getGlobalLearningStats, getRelevantLearning,
  addGlobalLearningTerm, editGlobalLearningTerm, deleteGlobalLearningTerm,
  addGlobalLearningPattern, editGlobalLearningPattern, deleteGlobalLearningPattern,
  addGlobalLearningStyle, editGlobalLearningStyle, deleteGlobalLearningStyle,
  listGlobalLearningSessions, deleteGlobalLearningSession,
  listKbFiles, getKbFile, updateKbFile,
  listWorksDb, getWork,
  getVietPhraseStatus, importVietPhraseDict,
  type GlobalLearningData, type GlobalLearningEntry,
  type GlobalLearningStats, type GlobalLearningSession,
  type KbFileInfo, type WorkInfo,
} from '../services/api'
import { useToast } from './Toast'
import { useI18n } from '../hooks/useI18n'

type Tab = 'terms' | 'patterns' | 'styles' | 'sessions' | 'kb' | 'worksdb'

const SCOPE_LANG_OPTIONS = ['', 'zh→vi', 'zh→en', 'en→vi', 'ja→vi', 'ko→vi', 'en→ko']
const SCOPE_GENRE_OPTIONS = ['', 'wuxia', 'xianxia', 'palace_drama', 'isekai', 'romance', 'modern', 'sci_fi', 'fantasy', 'historical', 'mystery', 'horror']
const formatGenre = (g: string) => g === 'sci_fi' ? 'Sci-Fi' : g.split('_').filter(Boolean).map(w => w[0].toUpperCase() + w.slice(1)).join(' ')

const inputClass = 'bg-surface-alt border border-line rounded-lg px-3 py-2 text-ink text-sm w-full'
const selectClass = 'bg-surface-alt border border-line rounded-lg px-3 py-2 text-ink text-sm w-full'
const btnClass = 'px-3 py-1.5 text-xs rounded-lg bg-accent hover:bg-accent/80 text-white transition-colors disabled:bg-line disabled:text-muted'
const btnDangerClass = 'px-3 py-1.5 text-xs rounded-lg bg-red-900/30 hover:bg-red-900/50 border border-line text-red-400 transition-colors'

export default function GlobalKnowledgeManager() {
  const { t } = useI18n()
  const { toast } = useToast()

  const [tab, setTab] = useState<Tab>('terms')
  const [loading, setLoading] = useState(false)
  const [vpEntries, setVpEntries] = useState<number | null>(null)
  const [vpImporting, setVpImporting] = useState(false)
  const [data, setData] = useState<GlobalLearningData>({ terms: [], patterns: [], styles: [] })
  const [sessions, setSessions] = useState<GlobalLearningSession[]>([])
  const [stats, setStats] = useState<GlobalLearningStats | null>(null)
  const [kbFiles, setKbFiles] = useState<KbFileInfo[]>([])
  const [works, setWorks] = useState<WorkInfo[]>([])
  const [selectedKb, setSelectedKb] = useState<string | null>(null)
  const [kbContent, setKbContent] = useState<Record<string, unknown> | null>(null)
  const [selectedWork, setSelectedWork] = useState<string | null>(null)
  const [workDetail, setWorkDetail] = useState<Record<string, unknown> | null>(null)

  // Filters
  const [filterLang, setFilterLang] = useState('')
  const [filterGenre, setFilterGenre] = useState('')

  // Add/edit form state
  const [showAddForm, setShowAddForm] = useState(false)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [editForm, setEditForm] = useState<Record<string, string>>({})

  const load = useCallback(async () => {
    setLoading(true)
    try {
      const [glData, glStats, glSessions] = await Promise.all([
        getGlobalLearning(filterLang || undefined, filterGenre || undefined),
        getGlobalLearningStats(),
        listGlobalLearningSessions(),
      ])
      setData(glData)
      setStats(glStats)
      setSessions(glSessions.sessions)
    } catch (e: any) {
      toast.error(e.message || 'Failed to load global learning data')
    } finally {
      setLoading(false)
    }
  }, [filterLang, filterGenre, toast])

  useEffect(() => { load() }, [load])
  useEffect(() => {
    getVietPhraseStatus().then(s => setVpEntries(s.entry_count)).catch(() => setVpEntries(0))
  }, [])

  const loadKb = useCallback(async () => {
    try {
      const res = await listKbFiles()
      setKbFiles(res.files)
    } catch { /* silent */ }
  }, [])

  const loadWorks = useCallback(async () => {
    try {
      const res = await listWorksDb()
      setWorks(res.works)
    } catch { /* silent */ }
  }, [])

  useEffect(() => {
    if (tab === 'kb') loadKb()
    if (tab === 'worksdb') loadWorks()
  }, [tab, loadKb, loadWorks])

  const handleSelectKb = async (name: string) => {
    setSelectedKb(name)
    try {
      const res = await getKbFile(name)
      setKbContent(res)
    } catch { setKbContent(null) }
  }

  const handleSelectWork = async (id: string) => {
    setSelectedWork(id)
    try {
      const res = await getWork(id)
      setWorkDetail(res)
    } catch { setWorkDetail(null) }
  }

  const tabClass = (t2: Tab) =>
    `px-3 py-1.5 text-xs rounded-lg transition-colors ${tab === t2 ? 'bg-accent text-white' : 'bg-surface-alt text-muted hover:text-ink'}`

  const handleAdd = async (entryType: 'term' | 'pattern' | 'style') => {
    try {
      const entry: Record<string, string> = { ...editForm }
      if (!entry.scope_lang) entry.scope_lang = 'global'
      if (!entry.scope_genre) entry.scope_genre = 'all'

      if (entryType === 'term') {
        await addGlobalLearningTerm(entry)
      } else if (entryType === 'pattern') {
        await addGlobalLearningPattern(entry)
      } else {
        await addGlobalLearningStyle(entry)
      }
      toast.success('Entry added to global knowledge')
      setShowAddForm(false)
      setEditForm({})
      load()
    } catch (e: any) {
      toast.error(e.message || 'Failed to add entry')
    }
  }

  const handleEdit = async (entryType: 'term' | 'pattern' | 'style', entryId: string) => {
    try {
      if (entryType === 'term') {
        await editGlobalLearningTerm(entryId, editForm)
      } else if (entryType === 'pattern') {
        await editGlobalLearningPattern(entryId, editForm)
      } else {
        await editGlobalLearningStyle(entryId, editForm)
      }
      toast.success('Entry updated')
      setEditingId(null)
      setEditForm({})
      load()
    } catch (e: any) {
      toast.error(e.message || 'Failed to update entry')
    }
  }

  const handleDelete = async (entryType: 'term' | 'pattern' | 'style', entryId: string) => {
    if (!confirm('Delete this entry from global knowledge?')) return
    try {
      if (entryType === 'term') {
        await deleteGlobalLearningTerm(entryId)
      } else if (entryType === 'pattern') {
        await deleteGlobalLearningPattern(entryId)
      } else {
        await deleteGlobalLearningStyle(entryId)
      }
      toast.success('Entry deleted')
      load()
    } catch (e: any) {
      toast.error(e.message || 'Failed to delete entry')
    }
  }

  const handleDeleteSession = async (sessionId: string) => {
    if (!confirm(`Delete this session and all its entries?`)) return
    try {
      const result = await deleteGlobalLearningSession(sessionId)
      toast.success(`Deleted session: ${result.removed} entries removed`)
      load()
    } catch (e: any) {
      toast.error(e.message || 'Failed to delete session')
    }
  }

  const openEditForm = (entry: GlobalLearningEntry) => {
    setEditingId(entry.id)
    setEditForm({
      source: entry.source || '',
      target: entry.target || '',
      category: entry.category || '',
      scope_lang: entry.scope_lang || '',
      scope_genre: entry.scope_genre || '',
      source_pattern: entry.source_pattern || '',
      target_pattern: entry.target_pattern || '',
      note: entry.note || '',
      aspect: entry.aspect || '',
      content: entry.content || '',
      confidence: entry.confidence || 'medium',
    })
  }

  // ─── Render helpers ───────────────────────────────────

  const renderFilterBar = () => (
    <div className="space-y-3 mb-3">
      {/* VietPhrase Local Dictionary Bar */}
      <div className="flex flex-wrap items-center justify-between gap-2 px-3 py-2 rounded-lg bg-surface-alt border border-line text-xs">
        <div className="flex items-center gap-2 text-ink">
          <span className="font-medium">VietPhrase Dictionary</span>
          <span className="text-muted">
            {vpEntries === null ? '…' : `${vpEntries.toLocaleString()} entries loaded`}
          </span>
        </div>
        <label className="cursor-pointer px-2.5 py-1 rounded-md bg-accent/10 hover:bg-accent/20 text-accent font-medium transition-colors">
          {vpImporting ? 'Importing…' : 'Import VietPhrase.txt / Names.txt'}
          <input
            type="file"
            accept=".txt"
            className="hidden"
            disabled={vpImporting}
            onChange={async (e) => {
              const file = e.target.files?.[0]
              e.target.value = ''
              if (!file) return
              setVpImporting(true)
              try {
                const res = await importVietPhraseDict(file)
                setVpEntries(res.entries)
                toast.success(`Imported ${res.filename}`, `${res.entries.toLocaleString()} entries active`)
              } catch (err: any) {
                toast.error('VietPhrase import failed', err?.message || '')
              } finally {
                setVpImporting(false)
              }
            }}
          />
        </label>
      </div>
    <div className="flex gap-3 items-center">
      <select value={filterLang} onChange={e => setFilterLang(e.target.value)} className={selectClass + ' max-w-[160px]'}>
        <option value="">All languages</option>
        {SCOPE_LANG_OPTIONS.filter(Boolean).map(o => (
          <option key={o} value={o}>{o}</option>
        ))}
      </select>
      <select value={filterGenre} onChange={e => setFilterGenre(e.target.value)} className={selectClass + ' max-w-[160px]'}>
        <option value="">All genres</option>
        {SCOPE_GENRE_OPTIONS.filter(Boolean).map(o => (
          <option key={o} value={o}>{formatGenre(o)}</option>
        ))}
      </select>
      <button onClick={load} disabled={loading} className={btnClass}>
        {loading ? '…' : '↻ Refresh'}
      </button>
      {stats && (
        <span className="text-[11px] text-muted ml-auto">
          {stats.total_terms} terms · {stats.total_patterns} patterns · {stats.total_styles} styles
        </span>
      )}
    </div>
    </div>
  )

  const renderAddForm = (entryType: 'term' | 'pattern' | 'style') => {
    if (!showAddForm) return null
    return (
      <div className="border border-line rounded-xl p-4 mb-3 bg-surface/50 space-y-3">
        <h3 className="text-xs font-medium text-ink">Add New {entryType === 'term' ? 'Term' : entryType === 'pattern' ? 'Pattern' : 'Style Observation'}</h3>
        {entryType === 'term' && (
          <div className="grid grid-cols-2 gap-3">
            <div>
              <label className="block text-[11px] text-muted mb-1">Source term</label>
              <input type="text" value={editForm.source || ''} onChange={e => setEditForm(f => ({ ...f, source: e.target.value }))} className={inputClass} placeholder="e.g. 内力" />
            </div>
            <div>
              <label className="block text-[11px] text-muted mb-1">Target term</label>
              <input type="text" value={editForm.target || ''} onChange={e => setEditForm(f => ({ ...f, target: e.target.value }))} className={inputClass} placeholder="e.g. nội lực" />
            </div>
            <div>
              <label className="block text-[11px] text-muted mb-1">Category</label>
              <input type="text" value={editForm.category || ''} onChange={e => setEditForm(f => ({ ...f, category: e.target.value }))} className={inputClass} placeholder="technique / title / name" />
            </div>
            <div>
              <label className="block text-[11px] text-muted mb-1">Confidence</label>
              <select value={editForm.confidence || 'medium'} onChange={e => setEditForm(f => ({ ...f, confidence: e.target.value }))} className={selectClass}>
                <option value="high">High</option>
                <option value="medium">Medium</option>
                <option value="low">Low</option>
              </select>
            </div>
          </div>
        )}
        {entryType === 'pattern' && (
          <>
            <div>
              <label className="block text-[11px] text-muted mb-1">Source pattern</label>
              <input type="text" value={editForm.source_pattern || ''} onChange={e => setEditForm(f => ({ ...f, source_pattern: e.target.value }))} className={inputClass} placeholder="e.g. 被 + verb passive construction" />
            </div>
            <div>
              <label className="block text-[11px] text-muted mb-1">Target pattern</label>
              <input type="text" value={editForm.target_pattern || ''} onChange={e => setEditForm(f => ({ ...f, target_pattern: e.target.value }))} className={inputClass} placeholder="e.g. bị/được + verb active" />
            </div>
            <div>
              <label className="block text-[11px] text-muted mb-1">Note</label>
              <input type="text" value={editForm.note || ''} onChange={e => setEditForm(f => ({ ...f, note: e.target.value }))} className={inputClass} placeholder="Context about when to apply" />
            </div>
          </>
        )}
        {entryType === 'style' && (
          <>
            <div>
              <label className="block text-[11px] text-muted mb-1">Aspect</label>
              <input type="text" value={editForm.aspect || ''} onChange={e => setEditForm(f => ({ ...f, aspect: e.target.value }))} className={inputClass} placeholder="e.g. narration_style / dialogue / honorific" />
            </div>
            <div>
              <label className="block text-[11px] text-muted mb-1">Content</label>
              <textarea value={editForm.content || ''} onChange={e => setEditForm(f => ({ ...f, content: e.target.value }))} className={inputClass + ' resize-y'} rows={2} placeholder="Description of the style observation" />
            </div>
          </>
        )}
        {/* Scope fields for all types */}
        <div className="grid grid-cols-2 gap-3">
          <div>
            <label className="block text-[11px] text-muted mb-1">Scope: Language pair</label>
            <select value={editForm.scope_lang || ''} onChange={e => setEditForm(f => ({ ...f, scope_lang: e.target.value }))} className={selectClass}>
              <option value="">Global (all languages)</option>
              {SCOPE_LANG_OPTIONS.filter(Boolean).map(o => (
                <option key={o} value={o}>{o}</option>
              ))}
            </select>
          </div>
          <div>
            <label className="block text-[11px] text-muted mb-1">Scope: Genre</label>
            <select value={editForm.scope_genre || ''} onChange={e => setEditForm(f => ({ ...f, scope_genre: e.target.value }))} className={selectClass}>
              <option value="">All genres</option>
              {SCOPE_GENRE_OPTIONS.filter(Boolean).map(o => (
                <option key={o} value={o}>{o}</option>
              ))}
            </select>
          </div>
        </div>
        <div className="flex gap-2">
          <button onClick={() => handleAdd(entryType)} className={btnClass}>Add to Global Knowledge</button>
          <button onClick={() => { setShowAddForm(false); setEditForm({}) }} className="px-3 py-1.5 text-xs rounded-lg bg-surface-alt border border-line text-muted">Cancel</button>
        </div>
      </div>
    )
  }

  const renderEditForm = (entry: GlobalLearningEntry, entryType: 'term' | 'pattern' | 'style') => {
    if (editingId !== entry.id) return null
    return (
      <div className="border border-line rounded-lg p-3 bg-surface/50 mb-2 space-y-2">
        {entryType === 'term' && (
          <div className="grid grid-cols-2 gap-2">
            <input type="text" value={editForm.source || ''} onChange={e => setEditForm(f => ({ ...f, source: e.target.value }))} className={inputClass} placeholder="Source" />
            <input type="text" value={editForm.target || ''} onChange={e => setEditForm(f => ({ ...f, target: e.target.value }))} className={inputClass} placeholder="Target" />
          </div>
        )}
        {entryType === 'pattern' && (
          <>
            <input type="text" value={editForm.source_pattern || ''} onChange={e => setEditForm(f => ({ ...f, source_pattern: e.target.value }))} className={inputClass} placeholder="Source pattern" />
            <input type="text" value={editForm.target_pattern || ''} onChange={e => setEditForm(f => ({ ...f, target_pattern: e.target.value }))} className={inputClass} placeholder="Target pattern" />
          </>
        )}
        {entryType === 'style' && (
          <>
            <input type="text" value={editForm.aspect || ''} onChange={e => setEditForm(f => ({ ...f, aspect: e.target.value }))} className={inputClass} placeholder="Aspect" />
            <textarea value={editForm.content || ''} onChange={e => setEditForm(f => ({ ...f, content: e.target.value }))} className={inputClass + ' resize-y'} rows={2} />
          </>
        )}
        <div className="flex gap-2">
          <button onClick={() => handleEdit(entryType, entry.id)} className={btnClass}>Save</button>
          <button onClick={() => { setEditingId(null); setEditForm({}) }} className="px-3 py-1.5 text-xs rounded-lg bg-surface-alt border border-line text-muted">Cancel</button>
        </div>
      </div>
    )
  }

  const renderTable = (entries: GlobalLearningEntry[], entryType: 'term' | 'pattern' | 'style') => (
    <div className="space-y-1">
      {entries.length === 0 ? (
        <div className="p-6 text-center text-sm text-muted italic">
          No {entryType === 'term' ? 'terms' : entryType === 'pattern' ? 'patterns' : 'styles'} learned yet.
          Use the Learning module to extract knowledge from translated works.
        </div>
      ) : (
        entries.map((entry) => (
          <div key={entry.id}>
            {editingId === entry.id ? renderEditForm(entry, entryType) : (
              <div className="flex items-center gap-3 p-2 rounded-lg hover:bg-surface-alt/60 transition-colors group">
                {/* Main content */}
                <div className="flex-1 min-w-0">
                  {entryType === 'term' && (
                    <span className="text-sm text-ink">
                      <span className="font-medium">{entry.source}</span>
                      <span className="text-muted mx-1">→</span>
                      <span className="text-emerald-400">{entry.target}</span>
                      {entry.category && <span className="text-[10px] text-muted/60 ml-2">[{entry.category}]</span>}
                      {entry.confidence && <span className="text-[10px] text-muted/60 ml-1">({entry.confidence})</span>}
                    </span>
                  )}
                  {entryType === 'pattern' && (
                    <span className="text-sm text-ink">
                      {entry.source_pattern && <span className="text-muted">{entry.source_pattern}</span>}
                      {entry.target_pattern && <><span className="text-muted mx-1">→</span><span>{entry.target_pattern}</span></>}
                      {entry.note && <span className="text-[11px] text-muted/80 ml-2">— {entry.note}</span>}
                    </span>
                  )}
                  {entryType === 'style' && (
                    <span className="text-sm text-ink">
                      {entry.aspect && <span className="text-accent text-[11px] mr-1">[{entry.aspect}]</span>}
                      <span>{entry.content}</span>
                    </span>
                  )}
                </div>
                {/* Scope badges */}
                <div className="flex gap-1 shrink-0">
                  {entry.scope_lang && entry.scope_lang !== 'global' && (
                    <span className="px-1.5 py-0.5 text-[10px] bg-accent/10 text-accent rounded">{entry.scope_lang}</span>
                  )}
                  {entry.scope_genre && entry.scope_genre !== 'all' && (
                    <span className="px-1.5 py-0.5 text-[10px] bg-surface-alt text-muted rounded">{entry.scope_genre}</span>
                  )}
                </div>
                {/* Usage count */}
                {entry.usage_count !== undefined && entry.usage_count > 0 && (
                  <span className="text-[10px] text-muted/60 shrink-0">{entry.usage_count}x</span>
                )}
                {/* Actions */}
                <div className="flex gap-1 opacity-0 group-hover:opacity-100 transition-opacity shrink-0">
                  <button onClick={() => openEditForm(entry)} className="px-2 py-1 text-[10px] bg-surface-alt hover:bg-line rounded text-muted">Edit</button>
                  <button onClick={() => handleDelete(entryType, entry.id)} className="px-2 py-1 text-[10px] bg-red-900/30 hover:bg-red-900/50 rounded text-red-400">Del</button>
                </div>
              </div>
            )}
          </div>
        ))
      )}
    </div>
  )

  const renderSessions = () => (
    <div className="space-y-1">
      {sessions.length === 0 ? (
        <div className="p-6 text-center text-sm text-muted italic">
          No learning sessions yet. Upload a translated work in the Learning tab.
        </div>
      ) : (
        <table className="w-full text-xs">
          <thead className="text-muted sticky top-0 bg-surface">
            <tr>
              <th className="text-left p-2">Source Project</th>
              <th className="text-left p-2">Genre</th>
              <th className="text-left p-2">Lang</th>
              <th className="text-center p-2">Terms</th>
              <th className="text-center p-2">Patterns</th>
              <th className="text-center p-2">Styles</th>
              <th className="text-left p-2">Applied</th>
              <th className="p-2"></th>
            </tr>
          </thead>
          <tbody>
            {sessions.map((s) => (
              <tr key={s.id} className="border-t border-line">
                <td className="p-2 text-ink">{s.source_project}</td>
                <td className="p-2 text-muted">{s.genre}</td>
                <td className="p-2 text-accent">{s.source_lang}→{s.target_lang}</td>
                <td className="p-2 text-center text-ink">{s.terms_applied}</td>
                <td className="p-2 text-center text-ink">{s.patterns_applied}</td>
                <td className="p-2 text-center text-ink">{s.styles_applied}</td>
                <td className="p-2 text-muted/60 text-[10px]">{s.applied_at?.slice(0, 10)}</td>
                <td className="p-2">
                  <button onClick={() => handleDeleteSession(s.id)} className={btnDangerClass + ' text-[10px] px-1.5 py-0.5'}>Delete</button>
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </div>
  )

  return (
    <section className="flex-1 flex flex-col p-4 overflow-hidden">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-semibold text-ink">
          📚 Global Knowledge — Learned from Past Projects
        </h2>
      </div>

      {/* Tabs */}
      <div className="flex gap-1.5 mb-3 flex-wrap">
        <button onClick={() => setTab('terms')} className={tabClass('terms')}>
          Terms ({data.terms.length})
        </button>
        <button onClick={() => setTab('patterns')} className={tabClass('patterns')}>
          Patterns ({data.patterns.length})
        </button>
        <button onClick={() => setTab('styles')} className={tabClass('styles')}>
          Styles ({data.styles.length})
        </button>
        <button onClick={() => setTab('sessions')} className={tabClass('sessions')}>
          Sessions ({sessions.length})
        </button>
        <button onClick={() => setTab('kb')} className={tabClass('kb')}>
          KB Files ({kbFiles.length})
        </button>
        <button onClick={() => setTab('worksdb')} className={tabClass('worksdb')}>
          Works DB ({works.length})
        </button>
      </div>

      <div className="flex-1 overflow-y-auto">
        {tab !== 'sessions' && (
          <>
            {renderFilterBar()}
            <div className="mb-2">
              {!showAddForm && (
                <button
                  onClick={() => { setShowAddForm(true); setEditForm({}) }}
                  className="px-3 py-1.5 text-xs rounded-lg bg-accent/10 hover:bg-accent/20 text-accent border border-accent/30 transition-colors"
                >
                  + Add New {tab === 'terms' ? 'Term' : tab === 'patterns' ? 'Pattern' : 'Style Observation'}
                </button>
              )}
            </div>
            {showAddForm && renderAddForm(tab === 'terms' ? 'term' : tab === 'patterns' ? 'pattern' : 'style')}
            <div className="border border-line rounded-xl bg-surface/30 p-2">
              {tab === 'terms' && renderTable(data.terms, 'term')}
              {tab === 'patterns' && renderTable(data.patterns, 'pattern')}
              {tab === 'styles' && renderTable(data.styles, 'style')}
            </div>
          </>
        )}

        {tab === 'sessions' && (
          <div className="border border-line rounded-xl bg-surface/30 p-2">
            {renderSessions()}
          </div>
        )}

        {tab === 'kb' && (
          <div className="border border-line rounded-xl bg-surface/30 p-2">
            {kbFiles.length === 0 ? (
              <div className="p-6 text-center text-sm text-muted italic">No KB convention files found.</div>
            ) : (
              <div className="flex gap-4">
                <div className="w-1/3 shrink-0 space-y-1">
                  {kbFiles.map(f => (
                    <button key={f.name} onClick={() => handleSelectKb(f.name)}
                      className={`w-full text-left p-2 rounded text-xs transition-colors ${
                        selectedKb === f.name ? 'bg-accent/10 text-accent' : 'hover:bg-surface-alt text-ink'
                      }`}>
                      <div className="font-medium">{f.label || f.name}</div>
                      <div className="text-muted/60 text-[10px]">{f.genre_match.join(', ')} · {f.keywords_count} keywords</div>
                    </button>
                  ))}
                </div>
                <div className="flex-1 min-w-0">
                  {selectedKb && kbContent ? (
                    <pre className="text-xs text-ink whitespace-pre-wrap font-mono bg-surface p-3 rounded max-h-[60vh] overflow-y-auto">
                      {JSON.stringify(kbContent, null, 2)}
                    </pre>
                  ) : selectedKb ? (
                    <div className="p-6 text-center text-sm text-muted italic">Loading…</div>
                  ) : (
                    <div className="p-6 text-center text-sm text-muted italic">Select a KB file to view.</div>
                  )}
                </div>
              </div>
            )}
          </div>
        )}

        {tab === 'worksdb' && (
          <div className="border border-line rounded-xl bg-surface/30 p-2">
            {works.length === 0 ? (
              <div className="p-6 text-center text-sm text-muted italic">No works in the database.</div>
            ) : (
              <div className="flex gap-4">
                <div className="w-1/3 shrink-0 space-y-1">
                  {works.map(w => (
                    <button key={w.id} onClick={() => handleSelectWork(w.id)}
                      className={`w-full text-left p-2 rounded text-xs transition-colors ${
                        selectedWork === w.id ? 'bg-accent/10 text-accent' : 'hover:bg-surface-alt text-ink'
                      }`}>
                      <div className="font-medium">{w.titles[0] || w.id}</div>
                      <div className="text-muted/60 text-[10px]">{w.author} · {w.genre} · {w.origin}</div>
                      <div className="text-muted/60 text-[10px]">{w.characters_count} chars · {w.glossary_count} glossary</div>
                    </button>
                  ))}
                </div>
                <div className="flex-1 min-w-0">
                  {selectedWork && workDetail ? (
                    <pre className="text-xs text-ink whitespace-pre-wrap font-mono bg-surface p-3 rounded max-h-[60vh] overflow-y-auto">
                      {JSON.stringify(workDetail, null, 2)}
                    </pre>
                  ) : selectedWork ? (
                    <div className="p-6 text-center text-sm text-muted italic">Loading…</div>
                  ) : (
                    <div className="p-6 text-center text-sm text-muted italic">Select a work to view its details.</div>
                  )}
                </div>
              </div>
            )}
          </div>
        )}
      </div>
    </section>
  )
}

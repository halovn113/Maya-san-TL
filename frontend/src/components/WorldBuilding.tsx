/**
 * WorldBuilding — 4-subtab workspace for Characters, Terms, Relationships, World Notes.
 *
 * Replaces the read-only KnowledgePanel with full CRUD.
 */

import { useState, useEffect, useCallback, useRef } from 'react'
import { confirmDiscardMemoryDrafts, registerMemoryDraft } from '../services/memoryDraftGuard'
import {
  getDictionary, getWiki, getStyle, updateStyle, listSourceFiles, updateTermTranslation, undoTermTranslation, getStorySummaries, saveStorySummary, readMemoryFile, updateMemoryFile,
  type StorySummary,
  updateWikiEntry, addWikiEntry, deleteWikiEntry, addWikiRelationship,
  deleteWikiRelationship,
  addDictionaryEntry, updateDictionaryEntry, deleteDictionaryEntry, lockDictionaryEntry,
  exportGlossary, importGlossary,
  getWorldNotes, updateWorldNotes,
  getTimeline, addTimelineEvent, updateTimelineEvent, deleteTimelineEvent,
  getResearch, addResearchFact, updateResearchFact, deleteResearchFact,
  getWorldEntries, addWorldEntry, updateWorldEntry, deleteWorldEntry,
  type ProjectData, type DictionaryEntry, type WikiEntry,
  type TimelineEvent, type ResearchFact, type WorldEntry,
} from '../services/api'
import { useI18n } from '../hooks/useI18n'
import MarkdownViewer from './MarkdownViewer'

interface Props { project: ProjectData }

type SubTab = 'characters' | 'terms' | 'relationships' | 'world-notes' | 'timeline' | 'research' | 'world-rules' | 'summaries' | 'style'

const CATEGORIES = ['character', 'location', 'faction']
const WORLD_CATEGORIES = ['magic_system', 'geography', 'law', 'lore']
const RESEARCH_CATEGORIES = ['historical', 'scientific', 'cultural', 'general']

const GRADIENTS = [
  'from-rose-400 to-pink-500',
  'from-sky-400 to-blue-500',
  'from-emerald-400 to-teal-500',
  'from-amber-400 to-orange-500',
  'from-purple-400 to-violet-500',
  'from-cyan-400 to-sky-500',
]

function hashGradient(name: string): string {
  let h = 0; for (const c of name) h = (h * 31 + c.charCodeAt(0)) | 0
  return GRADIENTS[Math.abs(h) % GRADIENTS.length]
}

function useMemoryDraft(dirty: boolean) {
  const key = useRef(Symbol('memory-draft'))
  useEffect(() => { registerMemoryDraft(key.current, dirty); return () => registerMemoryDraft(key.current, false) }, [dirty])
}

// ─── Inline Editable Field ─────────────────────────────────

function EditableField({ value, onChange, className = '', placeholder = '' }: {
  value: string; onChange: (v: string) => void | Promise<void>; className?: string; placeholder?: string
}) {
  const [editing, setEditing] = useState(false)
  const [draft, setDraft] = useState(value)
  const originalValue = useRef(value)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  useMemoryDraft(editing && (draft !== value || saving))
  useEffect(() => { if (!editing) setDraft(value) }, [value, editing])
  const save = async () => {
    if (saving) return
    if (value !== originalValue.current) { setError('Dữ liệu đã thay đổi. Hãy sao chép bản sửa và tải lại trước khi lưu.'); return }
    setSaving(true); setError('')
    try { await onChange(draft); setEditing(false) }
    catch (e: any) { setError(e.message || 'Không thể lưu. Hãy thử lại.') }
    finally { setSaving(false) }
  }
  if (editing) return <span className="inline-flex flex-col gap-1 min-w-[10rem] max-w-full">
    <textarea value={draft} onChange={e => setDraft(e.target.value)} autoFocus rows={Math.max(2, Math.min(6, draft.split('\n').length))}
      onKeyDown={e => { if (e.key === 'Escape' && !saving) { setEditing(false); setDraft(value) } }}
      className={`bg-surface-alt border border-accent/40 rounded px-2 py-1 text-xs w-full focus:outline-none ${className}`} />
    {error && <span role="alert" className="text-red-400 text-xs">{error}</span>}
    <span className="flex gap-2"><button type="button" disabled={saving} onClick={() => void save()} className="text-accent text-xs">{saving ? 'Đang lưu…' : 'Lưu'}</button>
      <button type="button" disabled={saving} onClick={() => { setDraft(value); setEditing(false) }} className="text-muted text-xs">Hủy</button></span>
  </span>
  return <button type="button" onClick={() => { originalValue.current = value; setDraft(value); setError(''); setEditing(true) }}
    className={`text-left whitespace-pre-wrap break-words hover:bg-surface-alt/50 rounded px-1 -mx-1 ${className}`}
    title="Nhấn để sửa">{value || <span className="text-muted/60 italic">{placeholder || '—'}</span>} <span aria-hidden="true" className="text-muted/50">✎</span></button>
}

// ─── Component ──────────────────────────────────────────────

export default function WorldBuilding({ project }: Props) {
  const { t } = useI18n()
  const [subTab, setSubTab] = useState<SubTab>('characters')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState('')

  // Characters
  const [characters, setCharacters] = useState<WikiEntry[]>([])
  const [charFilter, setCharFilter] = useState('')
  const [charRoleFilter, setCharRoleFilter] = useState('')
  const [showAddChar, setShowAddChar] = useState(false)
  const [newChar, setNewChar] = useState<Record<string, string>>({})

  // Terms
  const [terms, setTerms] = useState<DictionaryEntry[]>([])
  const [termFilter, setTermFilter] = useState('')
  const [termFiles, setTermFiles] = useState<{ name: string }[]>([])
  const [termFileId, setTermFileId] = useState('')
  const [oldTargets, setOldTargets] = useState<Record<string, string>>({})
  const [undoTermId, setUndoTermId] = useState<string | null>(() => localStorage.getItem(`term-undo-${project.id}`))
  const [termBusy, setTermBusy] = useState(false)
  useEffect(() => { listSourceFiles(project.id).then(files => { setTermFiles(files); if (files[0]) setTermFileId(files[0].name.split('_')[0]) }).catch(e => setError(e.message)) }, [project.id])
  const [termCatFilter, setTermCatFilter] = useState('')
  const [showAddTerm, setShowAddTerm] = useState(false)
  const [newTerm, setNewTerm] = useState<Record<string, string>>({})

  // Relationships
  const [relChar, setRelChar] = useState('')
  const [showAddRel, setShowAddRel] = useState(false)
  const [newRel, setNewRel] = useState<Record<string, string>>({})

  // World Notes
  const [worldNotes, setWorldNotes] = useState('')
  const [notesDirty, setNotesDirty] = useState(false)
  const notesDirtyRef = useRef(false)
  notesDirtyRef.current = notesDirty
  const [notesOriginal, setNotesOriginal] = useState('')
  const [savingNotes, setSavingNotes] = useState(false)
  const [legacyRelationships, setLegacyRelationships] = useState('')

  // Timeline
  const [timeline, setTimeline] = useState<TimelineEvent[]>([])
  const [showAddTimeline, setShowAddTimeline] = useState(false)
  const [newTimelineEvent, setNewTimelineEvent] = useState<Record<string, string>>({})

  // Research
  const [research, setResearch] = useState<ResearchFact[]>([])
  const [researchFilter, setResearchFilter] = useState('')
  const [researchCatFilter, setResearchCatFilter] = useState('')
  const [showAddResearch, setShowAddResearch] = useState(false)
  const [newResearchFact, setNewResearchFact] = useState<Record<string, string>>({})

  // World Rules (structured)
  const [worldEntries, setWorldEntries] = useState<WorldEntry[]>([])
  const [worldRuleCatFilter, setWorldRuleCatFilter] = useState('magic_system')
  const [showAddWorldRule, setShowAddWorldRule] = useState(false)
  const [newWorldRule, setNewWorldRule] = useState<Record<string, string>>({})

  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const failures: string[] = []
      const [charData, dictData, notesData, locData, factionData, timelineData, researchData, worldRuleData, relData] = await Promise.all([
        getWiki(project.id, 'character'),
        getDictionary(project.id),
        getWorldNotes(project.id).catch(() => { failures.push('world notes'); return { content: '' } }),
        getWiki(project.id, 'location').catch(() => ({ entries: [] })),
        getWiki(project.id, 'faction').catch(() => ({ entries: [] })),
        getTimeline(project.id).catch(() => { failures.push('timeline'); return { events: [] } }),
        getResearch(project.id).catch(() => ({ facts: [] })),
        Promise.all(WORLD_CATEGORIES.map(cat => getWorldEntries(project.id, cat).catch(() => { failures.push(cat); return { category: cat, entries: [] } }))),
        readMemoryFile(project.id, 'relationship').catch(() => { failures.push('relationship memory'); return { content: '' } }),
      ])
      setCharacters(charData.entries || [])
      // Combine dictionary + location/faction entries for Terms tab
      const dictTerms = Object.values(dictData.entries || {})
      const locTerms = (locData.entries || []).map((e: WikiEntry) => ({
        id: `loc_${e.id}`,
        source: e.name,
        target: '',
        category: 'place',
        context: e.description || '',
        locked: false,
        origin: 'wiki',
      }))
      const factionTerms = (factionData.entries || []).map((e: WikiEntry) => ({
        id: `faction_${e.id}`,
        source: e.name,
        target: '',
        category: 'faction',
        context: e.description || '',
        locked: false,
        origin: 'wiki',
      }))
      setTerms([...dictTerms, ...locTerms, ...factionTerms] as any)
      if (!notesDirtyRef.current) { setWorldNotes(notesData.content || ''); setNotesOriginal(notesData.content || '') }
      setLegacyRelationships(relData.content || '')
      if (failures.length) setError(`${t('memory.loadPartialError', 'Could not load')}: ${failures.join(', ')}`)
      setTimeline(timelineData.events || [])
      setResearch(researchData.facts || [])
      setWorldEntries(worldRuleData.flatMap(d => d.entries || []))
    } catch (e: any) { setError(e.message) }
    finally { setLoading(false) }
  }, [project.id])

  useEffect(() => { load() }, [load])

  useMemoryDraft(notesDirty || savingNotes || Object.values(newChar).some(Boolean) || Object.values(newTerm).some(Boolean) || Object.values(newRel).some(Boolean) || Object.values(newTimelineEvent).some(Boolean) || Object.values(newResearchFact).some(Boolean) || Object.values(newWorldRule).some(Boolean))

  // ─── Character CRUD ──────────────────────────────────────

  const handleAddChar = async () => {
    if (!newChar.name?.trim()) return
    try {
      await addWikiEntry(project.id, 'character', newChar)
      setNewChar({}); setShowAddChar(false); load()
    } catch (e: any) { setError(e.message) }
  }

  const handleUpdateChar = async (entryId: string, field: string, value: any) => {
    try {
      const current = characters.find(c => c.id === entryId)
      const result = await updateWikiEntry(project.id, 'character', entryId, { [field]: value, expected_updated_at: current?.updated_at ?? null })
      setCharacters(prev => prev.map(c => c.id === entryId ? result.entry : c))
    } catch (e: any) { setError(e.message); throw e }
  }

  const handleDeleteChar = async (entryId: string) => {
    if (!window.confirm('Xóa nhân vật này?')) return
    try {
      await deleteWikiEntry(project.id, 'character', entryId)
      load()
    } catch (e: any) { setError(e.message) }
  }

  // ─── Term CRUD ───────────────────────────────────────────

  const handleAddTerm = async () => {
    if (!newTerm.source?.trim() || !newTerm.target?.trim()) return
    try {
      await addDictionaryEntry(project.id, {
        source: newTerm.source,
        target: newTerm.target,
        category: newTerm.category || 'general',
        context: newTerm.context,
      })
      setNewTerm({}); setShowAddTerm(false); load()
    } catch (e: any) { setError(e.message) }
  }

  const handleUpdateTerm = async (entryId: string, updates: Record<string, unknown>) => {
    try {
      const current = terms.find(term => term.id === entryId)
      const result = await updateDictionaryEntry(project.id, entryId, { ...updates, expected_updated_at: current?.updated_at ?? null })
      if (typeof updates.target === 'string' && current && updates.target !== current.target) setOldTargets(prev => ({ ...prev, [entryId]: prev[entryId] ?? current.target }))
      setTerms(prev => prev.map(t => t.id === entryId ? result.entry : t))
    } catch (e: any) { setError(e.message); throw e }
  }

  const handleDeleteTerm = async (entryId: string) => {
    if (!window.confirm('Xóa term này?')) return
    try {
      await deleteDictionaryEntry(project.id, entryId)
      load()
    } catch (e: any) { setError(e.message) }
  }

  const handleLockTerm = async (entryId: string, locked: boolean) => {
    try {
      const result = await lockDictionaryEntry(project.id, entryId, locked, terms.find(term => term.id === entryId)?.updated_at ?? null)
      setTerms(prev => prev.map(t => t.id === entryId ? result.entry : t))
    } catch (e: any) { setError(e.message) }
  }

  // ─── Relationship CRUD ───────────────────────────────────

  const handleAddRel = async () => {
    if (!relChar || !newRel.with_entity?.trim()) return
    try {
      const result = await addWikiRelationship(project.id, 'character', relChar, {
        with_entity: newRel.with_entity,
        rel_type: newRel.rel_type || 'related',
        note: newRel.note,
        expected_updated_at: characters.find(c => c.id === relChar)?.updated_at ?? null,
      })
      setCharacters(prev => prev.map(c => c.id === relChar ? result.entry : c))
      setNewRel({}); setShowAddRel(false)
    } catch (e: any) { setError(e.message) }
  }

  const handleDeleteRel = async (withEntity: string) => {
    if (!relChar || !window.confirm('Xóa quan hệ này?')) return
    try {
      const result = await deleteWikiRelationship(project.id, 'character', relChar, withEntity, characters.find(c => c.id === relChar)?.updated_at)
      setCharacters(prev => prev.map(c => c.id === relChar ? result.entry : c))
    } catch (e: any) { setError(e.message) }
  }

  // ─── World Notes ─────────────────────────────────────────

  const handleSaveNotes = async () => {
    setSavingNotes(true)
    try {
      await updateWorldNotes(project.id, worldNotes, notesOriginal)
      setNotesOriginal(worldNotes)
      setNotesDirty(false)
    } catch (e: any) { setError(e.message) }
    finally { setSavingNotes(false) }
  }

  // ─── Timeline CRUD ────────────────────────────────────────

  const handleAddTimelineEvent = async () => {
    if (!newTimelineEvent.title?.trim()) return
    try {
      await addTimelineEvent(project.id, {
        title: newTimelineEvent.title,
        description: newTimelineEvent.description,
        chapter: Number(newTimelineEvent.chapter) || 0,
        order: Number(newTimelineEvent.order) || 0,
      })
      setNewTimelineEvent({}); setShowAddTimeline(false); load()
    } catch (e: any) { setError(e.message) }
  }

  const handleUpdateTimelineField = async (eventId: string, field: string, value: any) => {
    try {
      const current = timeline.find(event => event.id === eventId)
      const result = await updateTimelineEvent(project.id, eventId, { [field]: value, expected_updated_at: current?.updated_at ?? null })
      setTimeline(prev => prev.map(ev => ev.id === eventId ? result.event : ev))
    } catch (e: any) { setError(e.message); throw e }
  }

  const handleDeleteTimelineEvent = async (eventId: string) => {
    if (!window.confirm('Xóa sự kiện này?')) return
    try {
      await deleteTimelineEvent(project.id, eventId)
      load()
    } catch (e: any) { setError(e.message) }
  }

  // ─── Research CRUD ────────────────────────────────────────

  const handleAddResearchFact = async () => {
    if (!newResearchFact.topic?.trim()) return
    try {
      await addResearchFact(project.id, {
        topic: newResearchFact.topic,
        note: newResearchFact.note,
        category: newResearchFact.category || 'general',
        keywords: newResearchFact.keywords ? newResearchFact.keywords.split(',').map(s => s.trim()).filter(Boolean) : undefined,
      })
      setNewResearchFact({}); setShowAddResearch(false); load()
    } catch (e: any) { setError(e.message) }
  }

  const handleUpdateResearchField = async (factId: string, field: string, value: any) => {
    try {
      const current = research.find(fact => fact.id === factId)
      const result = await updateResearchFact(project.id, factId, { [field]: value, expected_updated_at: current?.updated_at ?? null })
      setResearch(prev => prev.map(f => f.id === factId ? result.fact : f))
    } catch (e: any) { setError(e.message); throw e }
  }

  const handleDeleteResearchFact = async (factId: string) => {
    if (!window.confirm('Xóa fact này?')) return
    try {
      await deleteResearchFact(project.id, factId)
      load()
    } catch (e: any) { setError(e.message) }
  }

  // ─── World Rules CRUD ─────────────────────────────────────

  const handleAddWorldRule = async () => {
    if (!newWorldRule.name?.trim()) return
    try {
      await addWorldEntry(project.id, worldRuleCatFilter, {
        name: newWorldRule.name,
        description: newWorldRule.description,
        rules: newWorldRule.rules ? newWorldRule.rules.split('\n').map(s => s.trim()).filter(Boolean) : undefined,
        keywords: newWorldRule.keywords ? newWorldRule.keywords.split(',').map(s => s.trim()).filter(Boolean) : undefined,
      })
      setNewWorldRule({}); setShowAddWorldRule(false); load()
    } catch (e: any) { setError(e.message) }
  }

  const handleUpdateWorldRuleField = async (entryId: string, category: string, field: string, value: any) => {
    try {
      const current = worldEntries.find(entry => entry.id === entryId && entry.category === category)
      const result = await updateWorldEntry(project.id, category, entryId, { [field]: value, expected_updated_at: current?.updated_at ?? null })
      setWorldEntries(prev => prev.map(e => e.id === entryId && e.category === category ? result.entry : e))
    } catch (e: any) { setError(e.message); throw e }
  }

  const handleDeleteWorldRule = async (entryId: string, category: string) => {
    if (!window.confirm('Xóa mục này?')) return
    try {
      await deleteWorldEntry(project.id, category, entryId)
      load()
    } catch (e: any) { setError(e.message) }
  }

  // ─── Filtered data ───────────────────────────────────────

  const filteredChars = characters.filter(c => {
    if (charRoleFilter && c.role !== charRoleFilter) return false
    if (charFilter && !c.name.toLowerCase().includes(charFilter.toLowerCase())) return false
    return true
  })

  const filteredTerms = terms.filter(t => {
    if (termCatFilter && (t.category || 'general') !== termCatFilter) return false
    if (termFilter) {
      const q = termFilter.toLowerCase()
      return t.source.toLowerCase().includes(q) || t.target.toLowerCase().includes(q)
    }
    return true
  })

  const selectedCharRel = relChar ? characters.find(c => c.id === relChar) : null

  const filteredResearch = research.filter(f => {
    if (researchCatFilter && f.category !== researchCatFilter) return false
    if (researchFilter && !f.topic.toLowerCase().includes(researchFilter.toLowerCase())) return false
    return true
  })

  const filteredWorldEntries = worldEntries.filter(e => e.category === worldRuleCatFilter)

  // ─── Render ───────────────────────────────────────────────

  return (
    <div className="flex flex-col h-full min-w-0">
      <p className="px-4 pt-2 text-xs text-muted">{t('memory.editHint', 'Select a field to edit it; use the add and delete buttons to manage entries.')}</p>
      {/* Sub-tab bar */}
      <div className="flex flex-wrap border-b border-line px-4 shrink-0">
        {([
          ['style', '✍ Cách dịch'],
          ['characters', '👤 Nhân vật'],
          ['terms', '📖 Thuật ngữ'],
          ['relationships', '🔗 ' + t('memory.tabRelationships', 'Relationships')],
          ['world-notes', '📓 ' + t('memory.tabWorldNotes', 'World notes')],
          ['timeline', '🕐 ' + t('memory.tabTimeline', 'Timeline')],
          ['summaries', '📝 ' + t('memory.tabSummaries', 'Story summaries')],
          ['research', '🔬 Research'],
          ['world-rules', '🌍 Luật thế giới'],
        ] as [SubTab, string][]).map(([id, label]) => (
          <button key={id} onClick={() => { if (id === subTab || confirmDiscardMemoryDrafts()) setSubTab(id) }}
            className={`px-4 py-2 text-xs font-medium border-b-2 transition-colors ${
              subTab === id ? 'border-accent text-accent' : 'border-transparent text-muted hover:text-ink'
            }`}>{label}</button>
        ))}
      </div>

      {/* Error */}
      {error && <div className="mx-4 mt-2 p-2 bg-red-900/20 border border-red-800 rounded text-xs text-red-300">{error}
        <button onClick={() => setError('')} className="float-right text-red-400 hover:text-red-200">✕</button>
      </div>}

      {/* Loading */}
      {loading && <div className="flex-1 flex items-center justify-center"><p className="text-xs text-muted animate-pulse">Đang tải...</p></div>}

      {!loading && subTab === 'characters' && (
        <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3">
          <div className="flex items-center gap-2">
            <input value={charFilter} onChange={e => setCharFilter(e.target.value)}
              placeholder="Tìm kiếm..." className="flex-1 bg-surface-alt border border-line rounded-lg px-3 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
            <select value={charRoleFilter} onChange={e => setCharRoleFilter(e.target.value)}
              className="bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink focus:outline-none">
              <option value="">All roles</option>
              <option value="protagonist">Protagonist</option>
              <option value="antagonist">Antagonist</option>
              <option value="supporting">Supporting</option>
              <option value="minor">Minor</option>
            </select>
            <button onClick={() => setShowAddChar(true)}
              className="px-3 py-1.5 text-xs bg-accent hover:bg-accent-hover text-white rounded-lg font-medium transition-colors">+ Thêm</button>
          </div>

          {/* Add Character Dialog */}
          {showAddChar && (
            <div className="border border-accent/40 rounded-xl p-4 bg-surface-alt space-y-2">
              <p className="text-xs font-semibold text-ink mb-2">Thêm nhân vật</p>
              <input value={newChar.name || ''} onChange={e => setNewChar(p => ({ ...p, name: e.target.value }))}
                placeholder="Tên *" className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
              <div className="flex gap-2">
                <select value={newChar.gender || ''} onChange={e => setNewChar(p => ({ ...p, gender: e.target.value }))}
                  className="flex-1 bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink">
                  <option value="">Giới</option><option value="male">Male</option><option value="female">Female</option><option value="other">Other</option>
                </select>
                <select value={newChar.role || ''} onChange={e => setNewChar(p => ({ ...p, role: e.target.value }))}
                  className="flex-1 bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink">
                  <option value="">Vai trò</option><option value="protagonist">Protagonist</option><option value="antagonist">Antagonist</option>
                  <option value="supporting">Supporting</option><option value="minor">Minor</option>
                </select>
              </div>
              <textarea value={newChar.description || ''} onChange={e => setNewChar(p => ({ ...p, description: e.target.value }))}
                placeholder="Mô tả" rows={3} className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent resize-none" />
              <div className="flex gap-2">
                <button onClick={handleAddChar} className="flex-1 py-1.5 text-xs bg-accent hover:bg-accent-hover text-white rounded-lg font-medium">Lưu</button>
                <button onClick={() => { setShowAddChar(false); setNewChar({}) }} className="px-3 py-1.5 text-xs text-muted hover:text-ink">Hủy</button>
              </div>
            </div>
          )}

          {/* Character cards */}
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {filteredChars.map(c => (
              <div key={c.id} className="border border-line rounded-xl p-3 hover:border-accent/40 transition-colors">
                <div className="flex items-start gap-3">
                  <div className={`w-10 h-10 rounded-full bg-gradient-to-br ${hashGradient(c.name)} flex items-center justify-center text-sm font-bold text-white shrink-0`}>
                    {(c.name || '?')[0].toUpperCase()}
                  </div>
                  <div className="flex-1 min-w-0">
                    <div className="flex items-center gap-2 mb-1">
                      <EditableField value={c.name} onChange={v => handleUpdateChar(c.id, 'name', v)} className="text-sm font-semibold text-ink" placeholder="Tên" />
                      <EditableField value={c.role || ''} onChange={v => handleUpdateChar(c.id, 'role', v)} className="text-[10px] text-muted" placeholder="Vai trò" />
                    </div>
                    <div className="space-y-1 text-[11px]">
                      <div className="flex items-center gap-2">
                        <span className="text-muted w-14">Giọng:</span>
                        <EditableField value={c.voice_profile || ''} onChange={v => handleUpdateChar(c.id, 'voice_profile', v)} className="text-ink" placeholder="vd: lạnh lùng" />
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="text-muted w-14">Tự xưng:</span>
                        <EditableField value={c.self_term || ''} onChange={v => handleUpdateChar(c.id, 'self_term', v)} className="text-ink" placeholder="ta" />
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="text-muted w-14">Gọi:</span>
                        <EditableField value={c.address_default || ''} onChange={v => handleUpdateChar(c.id, 'address_default', v)} className="text-ink" placeholder="ngươi" />
                      </div>
                      <div className="flex items-center gap-2">
                        <span className="text-muted w-14">Name var:</span>
                        <EditableField value={c.name_variants?.join(', ') || ''} onChange={v => handleUpdateChar(c.id, 'name_variants', v.split(',').map((s: string) => s.trim()).filter(Boolean))} className="text-ink" placeholder="a, b" />
                      </div>
                    </div>
                    {/* Description */}
                    <div className="mt-2 text-[11px] text-muted/70"><EditableField value={c.description || ''} onChange={v => handleUpdateChar(c.id, 'description', v)} placeholder="Mô tả" /></div>
                  </div>
                  <button onClick={() => handleDeleteChar(c.id)} className="text-muted/40 hover:text-red-400 text-xs shrink-0">✕</button>
                </div>
              </div>
            ))}
            {filteredChars.length === 0 && <p className="text-xs text-muted col-span-2 text-center py-8">Chưa có nhân vật. Thêm nhân vật để quản lý xưng hô...</p>}
          </div>
        </div>
      )}

      {!loading && subTab === 'terms' && (
        <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3">
          <div className="flex flex-wrap gap-2 items-center text-xs text-muted"><span>File cập nhật thuật ngữ:</span><select value={termFileId} onChange={e => setTermFileId(e.target.value)} className="rounded border border-line bg-surface-alt p-1 text-ink">{termFiles.map(file => <option key={file.name} value={file.name.split('_')[0]}>{file.name.replace(/^[^_]+_/, '')}</option>)}</select>
            {undoTermId && <button disabled={termBusy} onClick={async () => { setTermBusy(true); try { await undoTermTranslation(project.id, undoTermId); setUndoTermId(null); localStorage.removeItem(`term-undo-${project.id}`); setError('Đã hoàn tác thay đổi trong file dịch.'); } catch (e: any) { setError(e.message) } finally { setTermBusy(false) } }} className="rounded border border-line px-2 py-1 text-ink">Discard: hoàn tác lần cập nhật</button>}
          </div>
          <div className="flex items-center gap-2">
            <input value={termFilter} onChange={e => setTermFilter(e.target.value)}
              placeholder="Tìm kiếm..." className="flex-1 bg-surface-alt border border-line rounded-lg px-3 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
            <select value={termCatFilter} onChange={e => setTermCatFilter(e.target.value)}
              className="bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink focus:outline-none">
              <option value="">All</option>
              <option value="character">Character</option>
              <option value="monster">Monster</option>
              <option value="place">Place</option>
              <option value="technique">Technique</option>
              <option value="faction">Faction</option>
              <option value="title">Title</option>
              <option value="general">General</option>
            </select>
            <label className="cursor-pointer px-2.5 py-1.5 text-xs bg-surface-alt hover:bg-line border border-line text-ink rounded-lg font-medium transition-colors whitespace-nowrap">
              Nhập CSV/JSON
              <input
                type="file"
                accept=".csv,.tsv,.json"
                className="hidden"
                onChange={async (ev) => {
                  const file = ev.target.files?.[0]
                  if (!file) return
                  try {
                    const content = await file.text()
                    const res = await importGlossary(project.id, { content, format: 'auto', lock_imported: true })
                    setError(`Đã nhập thuật ngữ: +${res.added} mới, ${res.updated} cập nhật`)
                    void load()
                  } catch (err: any) {
                    setError(err?.message || 'Nhập thuật ngữ thất bại')
                  } finally {
                    ev.target.value = ''
                  }
                }}
              />
            </label>
            {(['csv', 'json'] as const).map((fmt) => (
              <button
                key={fmt}
                disabled={terms.length === 0}
                onClick={async () => {
                  try {
                    const res = await exportGlossary(project.id, fmt)
                    const blob = new Blob([res.content], { type: fmt === 'json' ? 'application/json' : 'text/csv;charset=utf-8' })
                    const url = URL.createObjectURL(blob)
                    const a = document.createElement('a')
                    a.href = url
                    a.download = `${project.name.replace(/[^\w-]+/g, '_')}_glossary.${fmt}`
                    a.click()
                    URL.revokeObjectURL(url)
                  } catch (err: any) {
                    setError(err?.message || 'Xuất thuật ngữ thất bại')
                  }
                }}
                className="px-2.5 py-1.5 text-xs bg-surface-alt hover:bg-line border border-line text-muted hover:text-ink rounded-lg disabled:opacity-40 transition-colors whitespace-nowrap"
              >
                Xuất {fmt.toUpperCase()}
              </button>
            ))}
            <button onClick={() => setShowAddTerm(true)}
              className="px-3 py-1.5 text-xs bg-accent hover:bg-accent-hover text-white rounded-lg font-medium whitespace-nowrap">+ Thêm</button>
          </div>

          {showAddTerm && (
            <div className="border border-accent/40 rounded-xl p-4 bg-surface-alt space-y-2">
              <p className="text-xs font-semibold text-ink mb-2">Thêm thuật ngữ</p>
              <div className="flex gap-2">
                <input value={newTerm.source || ''} onChange={e => setNewTerm(p => ({ ...p, source: e.target.value }))} placeholder="Source *"
                  className="flex-1 bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
                <input value={newTerm.target || ''} onChange={e => setNewTerm(p => ({ ...p, target: e.target.value }))} placeholder="Target *"
                  className="flex-1 bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
              </div>
              <div className="flex gap-2">
                <select value={newTerm.category || 'general'} onChange={e => setNewTerm(p => ({ ...p, category: e.target.value }))}
                  className="bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink flex-1">
                  <option value="character">Character</option><option value="monster">Monster</option><option value="place">Place</option>
                  <option value="technique">Technique</option><option value="faction">Faction</option><option value="title">Title</option><option value="general">General</option>
                </select>
              </div>
              <input value={newTerm.context || ''} onChange={e => setNewTerm(p => ({ ...p, context: e.target.value }))} placeholder="Context (optional)"
                className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
              <div className="flex gap-2">
                <button onClick={handleAddTerm} className="flex-1 py-1.5 text-xs bg-accent hover:bg-accent-hover text-white rounded-lg font-medium">Lưu</button>
                <button onClick={() => { setShowAddTerm(false); setNewTerm({}) }} className="px-3 py-1.5 text-xs text-muted hover:text-ink">Hủy</button>
              </div>
            </div>
          )}

          <div className="border border-line rounded-xl overflow-hidden">
            <table className="w-full text-xs">
              <thead>
                <tr className="bg-surface-alt border-b border-line">
                  <th className="text-left px-3 py-2 text-muted font-medium">Source</th>
                  <th className="text-left px-3 py-2 text-muted font-medium">Target</th>
                  <th className="text-left px-3 py-2 text-muted font-medium hidden sm:table-cell">Category</th>
                  <th className="text-left px-3 py-2 text-muted font-medium hidden md:table-cell">Context</th>
                  <th className="text-center px-3 py-2 text-muted font-medium w-16">Lock</th>
                  <th className="text-right px-3 py-2 text-muted font-medium w-12"></th>
                </tr>
              </thead>
              <tbody>
                {filteredTerms.map(t => {
                  const isWiki = t.origin === 'wiki'
                  return (
                    <tr key={t.id} className="border-b border-line/50 hover:bg-surface-alt/30">
                      <td className="px-3 py-2 text-ink">{t.source}</td>
                      <td className="px-3 py-2 text-ink">{isWiki ? t.target || <span className="text-muted/40 italic">—</span> : <EditableField value={t.target} onChange={v => handleUpdateTerm(t.id, { target: v })} />}</td>
                      <td className="px-3 py-2 text-muted hidden sm:table-cell">{isWiki ? t.category : <EditableField value={t.category || ''} onChange={v => handleUpdateTerm(t.id, { category: v })} />}</td>
                      <td className="px-3 py-2 text-muted/60 hidden md:table-cell max-w-[200px]">{isWiki ? t.context : <EditableField value={t.context || ''} onChange={v => handleUpdateTerm(t.id, { context: v })} />}</td>
                      <td className="px-3 py-2 text-center">
                        {isWiki ? (
                          <span className="text-[10px] text-muted/60">wiki</span>
                        ) : (
                          <button onClick={() => handleLockTerm(t.id, !t.locked)}
                            className={`text-xs ${t.locked ? 'text-amber-400' : 'text-muted/40 hover:text-muted'}`}>
                            {t.locked ? '🔒' : '🔓'}
                          </button>
                        )}
                      </td>
                      <td className="px-3 py-2 text-right">
                        {isWiki ? null : (<div className="flex gap-1 justify-end">
                          {oldTargets[t.id] !== undefined && <><button disabled={termBusy || !termFileId || !oldTargets[t.id]} onClick={async () => {
                            if (!window.confirm(`Thay tất cả “${oldTargets[t.id]}” bằng “${t.target}” trong file đã chọn?`)) return
                            setTermBusy(true); try { const result = await updateTermTranslation(project.id, termFileId, oldTargets[t.id], t.target); if (result.undo_id) { setUndoTermId(result.undo_id); localStorage.setItem(`term-undo-${project.id}`, result.undo_id) } setError(`Đã thay ${result.count} lần trong file dịch.`); if (result.count) setOldTargets(prev => { const next = { ...prev }; delete next[t.id]; return next }) } catch (e: any) { setError(e.message) } finally { setTermBusy(false) }
                          }} className="text-accent">Update</button><button disabled={termBusy} onClick={async () => { try { await handleUpdateTerm(t.id, { target: oldTargets[t.id] }); setOldTargets(prev => { const next = { ...prev }; delete next[t.id]; return next }) } catch {} }} className="text-muted">Discard</button></>}
                          <button onClick={() => handleDeleteTerm(t.id)} className="text-muted/40 hover:text-red-400 text-xs">✕</button></div>
                        )}
                      </td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
            {filteredTerms.length === 0 && <p className="text-xs text-muted text-center py-8">Chưa có thuật ngữ.</p>}
          </div>
        </div>
      )}

      {!loading && subTab === 'relationships' && (
        <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3">
          <div className="flex items-center gap-2">
            <select value={relChar} onChange={e => { if (confirmDiscardMemoryDrafts()) { setRelChar(e.target.value); setShowAddRel(false) } }}
              className="flex-1 bg-surface-alt border border-line rounded-lg px-3 py-1.5 text-xs text-ink focus:outline-none">
              <option value="">Chọn nhân vật...</option>
              {characters.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
            </select>
            {selectedCharRel && (
              <button onClick={() => setShowAddRel(true)}
                className="px-3 py-1.5 text-xs bg-accent hover:bg-accent-hover text-white rounded-lg font-medium">+ Thêm</button>
            )}
          </div>

          {showAddRel && selectedCharRel && (
            <div className="border border-accent/40 rounded-xl p-4 bg-surface-alt space-y-2">
              <p className="text-xs font-semibold text-ink mb-2">Thêm quan hệ cho {selectedCharRel.name}</p>
              <select value={newRel.with_entity || ''} onChange={e => setNewRel(p => ({ ...p, with_entity: e.target.value }))}
                className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink">
                <option value="">Chọn nhân vật...</option>
                {characters.filter(c => c.id !== relChar).map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
              <input value={newRel.rel_type || ''} onChange={e => setNewRel(p => ({ ...p, rel_type: e.target.value }))}
                placeholder="Kiểu (vd: romantic, sibling, rival)" className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink" />
              <input value={newRel.note || ''} onChange={e => setNewRel(p => ({ ...p, note: e.target.value }))}
                placeholder="Ghi chú" className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink" />
              <div className="flex gap-2">
                <button onClick={handleAddRel} className="flex-1 py-1.5 text-xs bg-accent hover:bg-accent-hover text-white rounded-lg font-medium">Lưu</button>
                <button onClick={() => { setShowAddRel(false); setNewRel({}) }} className="px-3 py-1.5 text-xs text-muted hover:text-ink">Hủy</button>
              </div>
            </div>
          )}

          {!selectedCharRel && characters.some(c => (c.relationships || []).length > 0) && <div className="rounded-lg border border-line p-3 text-xs text-muted">
            {t('memory.relationshipOverview', 'Select a character to view, add or remove their relationships.')} · {characters.reduce((count, c) => count + (c.relationships || []).length, 0)}
          </div>}
          {selectedCharRel ? (
            <div className="space-y-2">
              {(selectedCharRel.relationships || []).length === 0 && (
                <p className="text-xs text-muted text-center py-8">Chưa có quan hệ.</p>
              )}
              {(selectedCharRel.relationships || []).map((r: any, i: number) => {
                const target = characters.find(c => c.id === r.with)
                return (
                  <div key={i} className="border border-line rounded-lg p-3 flex items-center gap-2 text-xs">
                    <span className="font-medium text-ink">{selectedCharRel.name}</span>
                    <span className="text-muted">— <EditableField value={r.type || ''} placeholder="related" onChange={v => handleUpdateChar(selectedCharRel.id, 'relationships', selectedCharRel.relationships.map((rel, index) => index === i ? { ...rel, type: v } : rel))} /> →</span>
                    <span className="font-medium text-ink">{target?.name || r.with}</span>
                    <EditableField value={r.note || ''} placeholder="Ghi chú" className="text-muted/60 ml-1" onChange={v => handleUpdateChar(selectedCharRel.id, 'relationships', selectedCharRel.relationships.map((rel, index) => index === i ? { ...rel, note: v } : rel))} />
                    <button onClick={() => handleDeleteRel(r.with)} className="ml-auto text-muted/40 hover:text-red-400 shrink-0">✕</button>
                  </div>
                )
              })}
            </div>
          ) : (
            <p className="text-xs text-muted text-center py-8">Chọn nhân vật để xem quan hệ.</p>
          )}
          {legacyRelationships.trim() && <details className="rounded-xl border border-line p-3 text-sm text-muted">
            <summary className="cursor-pointer">{t('memory.legacyRelationships', 'Director relationship notes')}</summary>
            <div className="mt-3"><MarkdownViewer content={legacyRelationships} /></div>
          </details>}
        </div>
      )}

      {!loading && subTab === 'style' && <TranslationStyle project={project} />}

      {!loading && subTab === 'summaries' && <StorySummaries project={project} />}

      {!loading && subTab === 'world-notes' && (
        <div className="flex-1 flex flex-col px-4 py-3">
          <div className="flex items-center justify-between mb-2">
            <p className="text-xs text-muted">Ghi chú tự do về thế giới / bối cảnh — được inject vào context dịch (nếu ngắn).</p>
            <button onClick={handleSaveNotes} disabled={!notesDirty || savingNotes}
              className="px-3 py-1.5 text-xs bg-accent hover:bg-accent-hover disabled:opacity-40 text-white rounded-lg font-medium transition-colors">
              {savingNotes ? 'Đang lưu...' : 'Lưu'}
            </button>
          </div>
          <textarea value={worldNotes} onChange={e => { setWorldNotes(e.target.value); setNotesDirty(true) }}
            placeholder="Ghi chú về thế giới, bối cảnh, lịch sử..."
            className="flex-1 bg-surface-alt border border-line rounded-xl px-4 py-3 text-xs text-ink focus:outline-none focus:border-accent resize-none leading-relaxed" />
        </div>
      )}

      {!loading && subTab === 'timeline' && (
        <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3">
          <div className="flex items-center justify-end gap-2">
            <button onClick={() => setShowAddTimeline(true)}
              className="px-3 py-1.5 text-xs bg-accent hover:bg-accent-hover text-white rounded-lg font-medium">+ Thêm</button>
          </div>

          {showAddTimeline && (
            <div className="border border-accent/40 rounded-xl p-4 bg-surface-alt space-y-2">
              <p className="text-xs font-semibold text-ink mb-2">Thêm sự kiện</p>
              <input value={newTimelineEvent.title || ''} onChange={e => setNewTimelineEvent(p => ({ ...p, title: e.target.value }))} placeholder="Tiêu đề *"
                className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
              <input value={newTimelineEvent.description || ''} onChange={e => setNewTimelineEvent(p => ({ ...p, description: e.target.value }))} placeholder="Mô tả"
                className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
              <div className="flex gap-2">
                <input value={newTimelineEvent.chapter || ''} onChange={e => setNewTimelineEvent(p => ({ ...p, chapter: e.target.value }))} placeholder="Chương" type="number"
                  className="flex-1 bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
                <input value={newTimelineEvent.order || ''} onChange={e => setNewTimelineEvent(p => ({ ...p, order: e.target.value }))} placeholder="Thứ tự" type="number"
                  className="flex-1 bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
              </div>
              <div className="flex gap-2">
                <button onClick={handleAddTimelineEvent} className="flex-1 py-1.5 text-xs bg-accent hover:bg-accent-hover text-white rounded-lg font-medium">Lưu</button>
                <button onClick={() => { setShowAddTimeline(false); setNewTimelineEvent({}) }} className="px-3 py-1.5 text-xs text-muted hover:text-ink">Hủy</button>
              </div>
            </div>
          )}

          <div className="border border-line rounded-xl overflow-hidden">
            <table className="w-full text-xs">
              <thead>
                <tr className="bg-surface-alt border-b border-line">
                  <th className="text-left px-3 py-2 text-muted font-medium w-16">Ch.</th>
                  <th className="text-left px-3 py-2 text-muted font-medium">Tiêu đề</th>
                  <th className="text-left px-3 py-2 text-muted font-medium hidden md:table-cell">Mô tả</th>
                  <th className="text-right px-3 py-2 text-muted font-medium w-12"></th>
                </tr>
              </thead>
              <tbody>
                {[...timeline].sort((a, b) => a.chapter - b.chapter || a.order - b.order).map(ev => (
                  <tr key={ev.id} className="border-b border-line/50 hover:bg-surface-alt/30">
                    <td className="px-3 py-2 text-muted"><EditableField value={String(ev.chapter)} onChange={v => { const n = Number(v); if (!Number.isInteger(n) || n < 0 || !v.trim()) throw new Error('Chương phải là số nguyên không âm'); return handleUpdateTimelineField(ev.id, 'chapter', n) }} /></td>
                    <td className="px-3 py-2 text-ink"><EditableField value={ev.title} onChange={v => handleUpdateTimelineField(ev.id, 'title', v)} /></td>
                    <td className="px-3 py-2 text-muted/60 hidden md:table-cell max-w-[300px] truncate">
                      <EditableField value={ev.description} onChange={v => handleUpdateTimelineField(ev.id, 'description', v)} placeholder="—" />
                    </td>
                    <td className="px-3 py-2 text-right">
                      <button onClick={() => handleDeleteTimelineEvent(ev.id)} className="text-muted/40 hover:text-red-400 text-xs">✕</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {timeline.length === 0 && <p className="text-xs text-muted text-center py-8">Chưa có sự kiện nào.</p>}
          </div>
        </div>
      )}

      {!loading && subTab === 'research' && (
        <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3">
          <div className="flex items-center gap-2">
            <input value={researchFilter} onChange={e => setResearchFilter(e.target.value)}
              placeholder="Tìm kiếm..." className="flex-1 bg-surface-alt border border-line rounded-lg px-3 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
            <select value={researchCatFilter} onChange={e => setResearchCatFilter(e.target.value)}
              className="bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink focus:outline-none">
              <option value="">All</option>
              {RESEARCH_CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
            </select>
            <button onClick={() => setShowAddResearch(true)}
              className="px-3 py-1.5 text-xs bg-accent hover:bg-accent-hover text-white rounded-lg font-medium">+ Thêm</button>
          </div>

          {showAddResearch && (
            <div className="border border-accent/40 rounded-xl p-4 bg-surface-alt space-y-2">
              <p className="text-xs font-semibold text-ink mb-2">Thêm research fact</p>
              <input value={newResearchFact.topic || ''} onChange={e => setNewResearchFact(p => ({ ...p, topic: e.target.value }))} placeholder="Chủ đề *"
                className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
              <input value={newResearchFact.note || ''} onChange={e => setNewResearchFact(p => ({ ...p, note: e.target.value }))} placeholder="Ghi chú"
                className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
              <div className="flex gap-2">
                <select value={newResearchFact.category || 'general'} onChange={e => setNewResearchFact(p => ({ ...p, category: e.target.value }))}
                  className="bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink flex-1">
                  {RESEARCH_CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
                </select>
              </div>
              <input value={newResearchFact.keywords || ''} onChange={e => setNewResearchFact(p => ({ ...p, keywords: e.target.value }))} placeholder="Keywords (phân cách bởi dấu phẩy)"
                className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
              <div className="flex gap-2">
                <button onClick={handleAddResearchFact} className="flex-1 py-1.5 text-xs bg-accent hover:bg-accent-hover text-white rounded-lg font-medium">Lưu</button>
                <button onClick={() => { setShowAddResearch(false); setNewResearchFact({}) }} className="px-3 py-1.5 text-xs text-muted hover:text-ink">Hủy</button>
              </div>
            </div>
          )}

          <div className="border border-line rounded-xl overflow-hidden">
            <table className="w-full text-xs">
              <thead>
                <tr className="bg-surface-alt border-b border-line">
                  <th className="text-left px-3 py-2 text-muted font-medium">Chủ đề</th>
                  <th className="text-left px-3 py-2 text-muted font-medium hidden md:table-cell">Ghi chú</th>
                  <th className="text-left px-3 py-2 text-muted font-medium hidden sm:table-cell">Loại</th>
                  <th className="text-right px-3 py-2 text-muted font-medium w-12"></th>
                </tr>
              </thead>
              <tbody>
                {filteredResearch.map(f => (
                  <tr key={f.id} className="border-b border-line/50 hover:bg-surface-alt/30">
                    <td className="px-3 py-2 text-ink"><EditableField value={f.topic} onChange={v => handleUpdateResearchField(f.id, 'topic', v)} /></td>
                    <td className="px-3 py-2 text-muted/60 hidden md:table-cell max-w-[300px] truncate">
                      <EditableField value={f.note} onChange={v => handleUpdateResearchField(f.id, 'note', v)} placeholder="—" />
                    </td>
                    <td className="px-3 py-2 text-muted hidden sm:table-cell">{f.category}<div>Từ khóa: <EditableField value={(f.keywords || []).join(', ')} placeholder="Thêm từ khóa" onChange={v => handleUpdateResearchField(f.id, 'keywords', v.split(',').map(x => x.trim()).filter(Boolean))} /></div></td>
                    <td className="px-3 py-2 text-right">
                      <button onClick={() => handleDeleteResearchFact(f.id)} className="text-muted/40 hover:text-red-400 text-xs">✕</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {filteredResearch.length === 0 && <p className="text-xs text-muted text-center py-8">Chưa có research fact nào.</p>}
          </div>
        </div>
      )}

      {!loading && subTab === 'world-rules' && (
        <div className="flex-1 overflow-y-auto px-4 py-3 space-y-3">
          <div className="flex items-center gap-2">
            <select value={worldRuleCatFilter} onChange={e => { if (confirmDiscardMemoryDrafts()) setWorldRuleCatFilter(e.target.value) }}
              className="bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink focus:outline-none">
              {WORLD_CATEGORIES.map(c => <option key={c} value={c}>{c}</option>)}
            </select>
            <div className="flex-1" />
            <button onClick={() => setShowAddWorldRule(true)}
              className="px-3 py-1.5 text-xs bg-accent hover:bg-accent-hover text-white rounded-lg font-medium">+ Thêm</button>
          </div>

          {showAddWorldRule && (
            <div className="border border-accent/40 rounded-xl p-4 bg-surface-alt space-y-2">
              <p className="text-xs font-semibold text-ink mb-2">Thêm mục ({worldRuleCatFilter})</p>
              <input value={newWorldRule.name || ''} onChange={e => setNewWorldRule(p => ({ ...p, name: e.target.value }))} placeholder="Tên *"
                className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
              <input value={newWorldRule.description || ''} onChange={e => setNewWorldRule(p => ({ ...p, description: e.target.value }))} placeholder="Mô tả"
                className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
              <textarea value={newWorldRule.rules || ''} onChange={e => setNewWorldRule(p => ({ ...p, rules: e.target.value }))} placeholder="Luật (mỗi dòng một luật)"
                rows={3} className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent resize-none" />
              <input value={newWorldRule.keywords || ''} onChange={e => setNewWorldRule(p => ({ ...p, keywords: e.target.value }))} placeholder="Keywords (phân cách bởi dấu phẩy)"
                className="w-full bg-surface border border-line rounded px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent" />
              <div className="flex gap-2">
                <button onClick={handleAddWorldRule} className="flex-1 py-1.5 text-xs bg-accent hover:bg-accent-hover text-white rounded-lg font-medium">Lưu</button>
                <button onClick={() => { setShowAddWorldRule(false); setNewWorldRule({}) }} className="px-3 py-1.5 text-xs text-muted hover:text-ink">Hủy</button>
              </div>
            </div>
          )}

          <div className="border border-line rounded-xl overflow-hidden">
            <table className="w-full text-xs">
              <thead>
                <tr className="bg-surface-alt border-b border-line">
                  <th className="text-left px-3 py-2 text-muted font-medium">Tên</th>
                  <th className="text-left px-3 py-2 text-muted font-medium hidden md:table-cell">Mô tả</th>
                  <th className="text-left px-3 py-2 text-muted font-medium hidden sm:table-cell">Luật</th>
                  <th className="text-right px-3 py-2 text-muted font-medium w-12"></th>
                </tr>
              </thead>
              <tbody>
                {filteredWorldEntries.map(e => (
                  <tr key={e.id} className="border-b border-line/50 hover:bg-surface-alt/30">
                    <td className="px-3 py-2 text-ink"><EditableField value={e.name} onChange={v => handleUpdateWorldRuleField(e.id, e.category, 'name', v)} /></td>
                    <td className="px-3 py-2 text-muted/60 hidden md:table-cell max-w-[250px] truncate">
                      <EditableField value={e.description} onChange={v => handleUpdateWorldRuleField(e.id, e.category, 'description', v)} placeholder="—" />
                    </td>
                    <td className="px-3 py-2 text-muted/60 hidden sm:table-cell max-w-[250px]"><EditableField value={(e.rules || []).join('\n')} placeholder="Thêm luật, mỗi dòng một mục" onChange={v => handleUpdateWorldRuleField(e.id, e.category, 'rules', v.split('\n').map(x => x.trim()).filter(Boolean))} /><div className="mt-2">Từ khóa: <EditableField value={(e.keywords || []).join(', ')} placeholder="Thêm từ khóa" onChange={v => handleUpdateWorldRuleField(e.id, e.category, 'keywords', v.split(',').map(x => x.trim()).filter(Boolean))} /></div></td>
                    <td className="px-3 py-2 text-right">
                      <button onClick={() => handleDeleteWorldRule(e.id, e.category)} className="text-muted/40 hover:text-red-400 text-xs">✕</button>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
            {filteredWorldEntries.length === 0 && <p className="text-xs text-muted text-center py-8">Chưa có mục nào trong danh mục này.</p>}
          </div>
        </div>
      )}
    </div>
  )
}

function StorySummaries({ project }: Props) {
  const { t } = useI18n()
  const [data, setData] = useState<Record<'chapter' | 'scene' | 'volume', StorySummary[]> | null>(null)
  const [legacy, setLegacy] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(true)
  const [editor, setEditor] = useState<{ level: 'chapter' | 'scene' | 'volume'; id: string; text: string; isNew: boolean; original: string | null } | null>(null)
  const [saving, setSaving] = useState(false)
  const [legacyEditing, setLegacyEditing] = useState(false)
  const [legacyDraft, setLegacyDraft] = useState('')
  useMemoryDraft(!!editor || legacyEditing || saving)
  const load = useCallback(async () => {
    setLoading(true); setError('')
    try {
      const [structured, old] = await Promise.all([getStorySummaries(project.id), readMemoryFile(project.id, 'summaries')])
      setData(structured); setLegacy(old.content)
    } catch (e: any) { setError(e.message || 'Failed to load summaries') }
    finally { setLoading(false) }
  }, [project.id])
  useEffect(() => { void load() }, [load])
  const save = async () => {
    if (!editor || !editor.id.trim()) return
    if (editor.isNew && data?.[editor.level].some(item => (item.chapter_id || item.scene_id || item.volume_id) === editor.id.trim())) {
      setError(t('memory.summaryExists', 'A summary with this name already exists. Edit the existing summary instead.'))
      return
    }
    setSaving(true); setError('')
    try {
      await saveStorySummary(project.id, editor.level, editor.id.trim(), editor.text, editor.original)
      setEditor(null)
      await load()
    } catch (e: any) { setError(e.message || 'Failed to save') }
    finally { setSaving(false) }
  }
  const saveLegacy = async () => {
    setSaving(true); setError('')
    try {
      await updateMemoryFile(project.id, 'summaries', legacyDraft, legacy)
      setLegacy(legacyDraft); setLegacyEditing(false)
    } catch (e: any) { setError(e.message || 'Failed to save') }
    finally { setSaving(false) }
  }
  const levels = [
    ['chapter', t('memory.summaryChapter', 'Chapters')],
    ['scene', t('memory.summaryScene', 'Scenes')],
    ['volume', t('memory.summaryVolume', 'Volumes')],
  ] as const
  return <div className="flex-1 min-h-0 overflow-y-auto px-4 py-4 space-y-4">
    <div className="flex items-start justify-between gap-3">
      <p className="text-xs text-muted">{t('memory.summaryHint', 'Director summaries saved during analysis or translation. Availability depends on the translation mode and Director settings.')}</p>
      <button onClick={() => { if (confirmDiscardMemoryDrafts()) void load() }} disabled={loading || saving} className="shrink-0 rounded-lg border border-line px-3 py-1.5 text-xs text-ink disabled:opacity-50">{t('memory.refresh', 'Refresh')}</button>
    </div>
    {loading && <p className="text-sm text-muted">{t('common.loading', 'Loading...')}</p>}
    {error && <p role="alert" className="rounded-lg border border-red-700 bg-red-900/20 p-3 text-sm text-red-300">{error}</p>}
    {!loading && data && <>
      {editor && <div className="rounded-xl border border-accent/50 bg-surface p-4 space-y-3">
        <h3 className="text-sm font-medium text-ink">{editor.isNew ? t('memory.addSummary', 'Add summary') : t('memory.editSummary', 'Edit summary')}</h3>
        <input aria-label={t('memory.summaryId', 'Chapter, scene or volume')} value={editor.id} disabled={!editor.isNew} onChange={e => setEditor({ ...editor, id: e.target.value })} placeholder={t('memory.summaryId', 'Chapter, scene or volume')} className="w-full rounded-lg border border-line bg-surface-alt px-3 py-2 text-sm text-ink disabled:opacity-60" />
        <textarea aria-label={t('memory.summaryText', 'Summary content')} value={editor.text} onChange={e => setEditor({ ...editor, text: e.target.value })} rows={6} className="w-full rounded-lg border border-line bg-surface-alt px-3 py-2 text-sm text-ink" />
        <div className="flex gap-2"><button disabled={saving || !editor.id.trim()} onClick={() => void save()} className="rounded-lg bg-accent px-3 py-2 text-xs text-white disabled:opacity-50">{t('memory.save', 'Save')}</button><button disabled={saving} onClick={() => setEditor(null)} className="rounded-lg border border-line px-3 py-2 text-xs text-ink">{t('common.cancel', 'Cancel')}</button></div>
      </div>}
      {levels.map(([level, label]) => <section key={level} className="rounded-xl border border-line bg-surface/40 p-4">
        <div className="flex items-center justify-between"><h3 className="text-sm font-semibold text-ink">{label} <span className="font-normal text-muted">({data[level].length})</span></h3>
          <button onClick={() => { if (confirmDiscardMemoryDrafts()) setEditor({ level, id: '', text: '', isNew: true, original: null }) }} className="rounded-lg border border-line px-2 py-1 text-xs text-ink">+ {t('memory.addSummary', 'Add summary')}</button></div>
        {data[level].length === 0 ? <p className="mt-2 text-xs text-muted">{t('memory.summaryEmpty', 'No summaries yet.')}</p> :
          <div className="mt-3 space-y-3">{data[level].map((item, index) => <article key={index} className="rounded-lg bg-surface-alt/60 p-3">
            <div className="flex items-center justify-between gap-2"><h4 className="mb-1 break-all text-xs font-medium text-accent">{item.chapter_id || item.scene_id || item.volume_id || `${label} ${index + 1}`}</h4>
              <button onClick={() => { if (confirmDiscardMemoryDrafts()) setEditor({ level, id: item.chapter_id || item.scene_id || item.volume_id || '', text: item.summary_text || '', isNew: false, original: item.summary_text || '' }) }} className="shrink-0 rounded border border-line px-2 py-1 text-xs text-ink">{t('memory.edit', 'Edit')}</button></div>
            <p className="whitespace-pre-wrap break-words text-sm leading-relaxed text-ink">{item.summary_text}</p>
          </article>)}</div>}
      </section>)}
      <details className="rounded-xl border border-line p-4 text-sm text-muted"><summary className="cursor-pointer">{t('memory.legacySummaries', 'Director analysis summary (legacy)')}</summary>
        <div className="mt-3 space-y-2">{legacyEditing ? <><textarea value={legacyDraft} onChange={e => setLegacyDraft(e.target.value)} rows={8} className="w-full rounded-lg border border-line bg-surface-alt p-3 text-ink" /><div className="flex gap-2"><button disabled={saving} onClick={() => void saveLegacy()} className="rounded-lg bg-accent px-3 py-2 text-xs text-white">{t('memory.save', 'Save')}</button><button onClick={() => setLegacyEditing(false)} className="px-3 py-2 text-xs">{t('common.cancel', 'Cancel')}</button></div></> : <><MarkdownViewer content={legacy} /><button onClick={() => { setLegacyDraft(legacy); setLegacyEditing(true) }} className="rounded-lg border border-line px-3 py-2 text-xs text-ink">{t('memory.edit', 'Edit')}</button></>}</div>
      </details>
    </>}
  </div>
}

function TranslationStyle({ project }: Props) {
  const [values, setValues] = useState<Record<string, string>>({})
  const [original, setOriginal] = useState<Record<string, string>>({})
  const [version, setVersion] = useState(0)
  const [error, setError] = useState('')
  const [saving, setSaving] = useState(false)
  const [loaded, setLoaded] = useState(false)
  const fields = [['translation_style', 'Phong cách dịch'], ['description_style', 'Miêu tả'], ['word_choice', 'Cách dùng từ'], ['dialogue_style', 'Hội thoại và xưng hô'], ['setting_notes', 'Bối cảnh'], ['tone', 'Giọng điệu']]
  const dirty = JSON.stringify(values) !== JSON.stringify(original)
  useMemoryDraft(dirty || saving)
  useEffect(() => { let active = true; getStyle(project.id).then(result => {
    if (!active) return
    const next: Record<string, string> = {}; for (const [key] of fields) next[key] = typeof result.style[key] === 'string' ? result.style[key] as string : ''
    setValues(next); setOriginal(next); setVersion(result.version); setLoaded(true)
  }).catch(e => { if (active) setError(e.message) }); return () => { active = false } }, [project.id])
  const save = async () => { setSaving(true); setError(''); try {
    const result = await updateStyle(project.id, { ...values, expected_version: version })
    setOriginal({ ...values }); setVersion(result.version)
  } catch (e: any) { setError(e.message || 'Không thể lưu') } finally { setSaving(false) } }
  return <div className="flex-1 min-h-0 overflow-y-auto p-4 space-y-3">
    <p className="text-xs text-muted">Các hướng dẫn này được đưa vào ngữ cảnh khi dịch.</p>
    {error && <p role="alert" className="text-red-400 text-sm">{error}</p>}
    {!loaded && !error && <p>Đang tải…</p>}
    {loaded && <>{fields.map(([key, label]) => <label key={key} className="block text-sm text-ink">{label}<textarea value={values[key] || ''} onChange={e => setValues(prev => ({ ...prev, [key]: e.target.value }))} rows={2} className="mt-1 block w-full rounded-lg border border-line bg-surface-alt p-2 text-sm" /></label>)}
      <div className="flex gap-2"><button onClick={() => void save()} disabled={!dirty || saving} className="rounded-lg bg-accent px-4 py-2 text-sm text-white disabled:opacity-50">Lưu</button><button onClick={() => setValues(original)} disabled={!dirty || saving} className="rounded-lg border border-line px-4 py-2 text-sm disabled:opacity-50">Hủy thay đổi</button></div></>}
  </div>
}

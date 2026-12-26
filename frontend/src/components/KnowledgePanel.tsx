/**
 * KnowledgePanel — v0.2 knowledge workspace.
 * Reads the project's knowledge/ store (dictionary, wiki, style) that Bootstrap
 * and the Director Delta loop populate. User-editable style guide + character entries.
 */

import { useState, useEffect, useCallback } from 'react'
import {
  getDictionary, getWiki, getStyle, getKnowledgeVersions,
  updateStyle, updateWikiEntry, clearTranslationCache, getCacheStats,
  exportGlossary, importGlossary,
  type ProjectData, type DictionaryEntry, type WikiEntry,
} from '../services/api'
import { useToast } from './Toast'
import { useI18n } from '../hooks/useI18n'

interface Props { project: ProjectData }

type Tab = 'general' | 'dictionary' | 'character' | 'location' | 'faction'

const WIKI_TABS: Tab[] = ['character', 'location', 'faction']

// Genre options for dropdown
const GENRE_OPTIONS = [
  'unknown',
  'palace_drama',
  'wuxia',
  'xianxia',
  'isekai',
  'romance',
  'modern',
  'sci_fi',
  'fantasy',
  'historical',
  'slice_of_life',
  'mystery',
  'horror',
]
const TONE_OPTIONS = [
  'neutral',
  'adventure',
  'dramatic',
  'comedic',
  'romantic',
  'dark',
  'lyrical',
]

const HONIFIC_OPTIONS = [
  'preserve',
  'none',
  'chinese_palace',
  'chinese_wuxia',
  'japanese',
  'korean',
  'western',
]

export default function KnowledgePanel({ project }: Props) {
  const { t } = useI18n()
  const { toast: toastApi } = useToast()
  const [tab, setTab] = useState<Tab>('general')
  const [dictionary, setDictionary] = useState<DictionaryEntry[]>([])
  const [wiki, setWiki] = useState<Record<string, WikiEntry[]>>({})
  const [style, setStyle] = useState<Record<string, unknown> | null>(null)
  const [versions, setVersions] = useState<Record<string, number>>({})
  const [loading, setLoading] = useState(false)
  const [saving, setSaving] = useState(false)
  const [error, setError] = useState('')
  const [cacheStats, setCacheStats] = useState<{ total_entries: number, total_size_kb: number } | null>(null)

  // Editable style fields
  const [editGenre, setEditGenre] = useState('')
  const [editTone, setEditTone] = useState('')
  const [editSubgenre, setEditSubgenre] = useState('')
  const [editSummary, setEditSummary] = useState('')
  const [editHonorific, setEditHonorific] = useState('preserve')
  const [editVoice, setEditVoice] = useState('third_person')
  const [editRegister, setEditRegister] = useState('mixed')
  const [editSourceLang, setEditSourceLang] = useState('')
  const [editTargetLang, setEditTargetLang] = useState('vi')
  const [editTags, setEditTags] = useState<string[]>([])
  const [tagInput, setTagInput] = useState('')

  // Character editing state
  const [editingEntryId, setEditingEntryId] = useState<string | null>(null)
  const [editForm, setEditForm] = useState<Record<string, any>>({})

  const load = useCallback(async () => {
    setLoading(true)
    setError('')
    try {
      const [dict, ver] = await Promise.all([
        getDictionary(project.id),
        getKnowledgeVersions(project.id).catch(() => ({ versions: {} as Record<string, number> })),
      ])
      setDictionary(Object.values(dict.entries || {}))
      setVersions((ver as any).versions || {})

      const wikiData: Record<string, WikiEntry[]> = {}
      for (const cat of WIKI_TABS) {
        try {
          const w = await getWiki(project.id, cat)
          const e: any = w.entries
          wikiData[cat] = Array.isArray(e) ? e : Object.values(e || {})
        } catch { wikiData[cat] = [] }
      }
      setWiki(wikiData)

      try {
        const s = await getStyle(project.id)
        const st = s.style || {}
        setStyle(st)
        setEditGenre((st.genre as string) || 'unknown')
        setEditTone((st.tone as string) || 'neutral')
        setEditSubgenre((st.subgenre as string) || '')
        setEditSummary((st.summary as string) || '')
        setEditHonorific((st.honorific_system as string) || 'preserve')
        setEditVoice((st.narrative_voice as string) || 'third_person')
        setEditRegister((st.pronoun_register as string) || 'mixed')
        setEditSourceLang((st.source_language as string) || '')
        setEditTags(Array.isArray(st.tags) ? [...(st.tags as string[])] : [])
        setEditTargetLang((st.target_language as string) || 'vi')
      } catch {
        setStyle({})
        setEditGenre('unknown')
        setEditTone('neutral')
      }

      // Load cache stats
      try {
        const stats = await getCacheStats(project.id)
        setCacheStats(stats)
      } catch { setCacheStats(null) }
    } catch (e: any) {
      setError(e.message || 'Failed to load knowledge')
    } finally {
      setLoading(false)
    }
  }, [project.id])

  useEffect(() => { load() }, [load])

  const handleSaveStyle = async () => {
    setSaving(true)
    try {
      await updateStyle(project.id, {
        genre: editGenre,
        tone: editTone,
        subgenre: editSubgenre,
        summary: editSummary,
        honorific_system: editHonorific,
        narrative_voice: editVoice,
        pronoun_register: editRegister,
        source_language: editSourceLang,
        target_language: editTargetLang,
        tags: editTags,
      })
      toastApi.success(t('knowledge.styleSaved'))
      load()
    } catch (e: any) {
      toastApi.error(e.message || t('knowledge.saveFailed'))
    } finally {
      setSaving(false)
    }
  }

  const handleClearCache = async () => {
    if (!confirm(t('knowledge.clearCacheConfirm'))) return
    try {
      const result = await clearTranslationCache(project.id)
      setCacheStats(null)
      toastApi.success(t('knowledge.cacheCleared').replace('{n}', String(result.cleared)))
    } catch (e: any) {
      toastApi.error(e.message || t('knowledge.clearCacheFailed'))
    }
  }

  const startEdit = (entry: WikiEntry) => {
    setEditingEntryId(entry.id)
    setEditForm({
      name: entry.name,
      role: entry.role,
      description: entry.description,
      speech_pattern: entry.speech_pattern,
      voice_profile: entry.voice_profile || '',
      self_term: entry.self_term || '',
      address_default: entry.address_default || '',
    })
  }

  const cancelEdit = () => {
    setEditingEntryId(null)
    setEditForm({})
  }

  const handleSaveEntry = async (entry: WikiEntry) => {
    try {
      await updateWikiEntry(project.id, tab, entry.id, editForm)
      toastApi.success('Character updated')
      cancelEdit()
      load()
    } catch (e: any) {
      toastApi.error(e.message || 'Failed to save')
    }
  }

  const tabClass = (t2: Tab) =>
    `px-3 py-1.5 text-xs rounded-lg transition-colors ${tab === t2 ? 'bg-accent text-white' : 'bg-surface-alt text-muted hover:text-ink'
    }`

  const selectClass = 'bg-surface-alt border border-line rounded-lg px-3 py-2 text-ink text-sm w-full'
  const inputClass = 'bg-surface-alt border border-line rounded-lg px-3 py-2 text-ink text-sm w-full'

  return (
    <section className="flex-1 flex flex-col p-4 overflow-hidden">
      <div className="flex items-center justify-between mb-3">
        <h2 className="text-sm font-semibold text-ink">
          {t('knowledge.title')} — {project.name}
        </h2>
        <div className="flex gap-2">
          <button
            onClick={handleClearCache}
            className="px-2 py-1 text-xs bg-surface-alt hover:bg-red-900/30 border border-line rounded text-muted hover:text-red-400"
            title={t('knowledge.clearCacheTitle')}
          >
            🗑️ {t('knowledge.clearCache')}
          </button>
          <button
            onClick={load}
            disabled={loading}
            className="px-2 py-1 text-xs bg-surface-alt hover:bg-line border border-line rounded text-muted"
          >
            {loading ? '…' : '↻'}
          </button>
        </div>
      </div>

      {/* Tabs */}
      <div className="flex gap-1.5 mb-3 flex-wrap">
        <button onClick={() => setTab('general')} className={tabClass('general')}>
          {t('knowledge.general')}
        </button>
        <button onClick={() => setTab('dictionary')} className={tabClass('dictionary')}>
          Dictionary ({dictionary.length})
        </button>
        {WIKI_TABS.map((cat) => (
          <button key={cat} onClick={() => setTab(cat)} className={tabClass(cat)}>
            {cat.charAt(0).toUpperCase() + cat.slice(1)} ({(wiki[cat] || []).length})
          </button>
        ))}
      </div>

      {error && <p className="text-xs text-red-400 mb-2">{error}</p>}

      <div className="flex-1 overflow-y-auto border border-line rounded-xl bg-surface/30">
        {/* ═══ GENERAL TAB (Style Guide + Tags + Summary) ═══ */}
        {tab === 'general' && (
          <div className="p-4 space-y-5">
            {/* Genre & Tone */}
            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium text-muted mb-1">
                  {t('knowledge.genre')}
                </label>
                <select value={editGenre} onChange={e => setEditGenre(e.target.value)} className={selectClass}>
                  {GENRE_OPTIONS.map(o => (
                    <option key={o} value={o}>{t('genre.' + o)}</option>
                  ))}
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-muted mb-1">
                  {t('knowledge.tone')}
                </label>
                <select value={editTone} onChange={e => setEditTone(e.target.value)} className={selectClass}>
                  {TONE_OPTIONS.map(o => (
                    <option key={o} value={o}>{t('tone.' + o)}</option>
                  ))}
                </select>
              </div>
            </div>

            {/* Subgenre & Narrative Voice */}
            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium text-muted mb-1">
                  {t('knowledge.subgenre')}
                </label>
                <input
                  type="text"
                  value={editSubgenre}
                  onChange={e => setEditSubgenre(e.target.value)}
                  placeholder={t('knowledge.subgenrePlaceholder')}
                  className={inputClass}
                />
              </div>
              <div>
                <label className="block text-xs font-medium text-muted mb-1">
                  {t('knowledge.narrativeVoice')}
                </label>
                <select value={editVoice} onChange={e => setEditVoice(e.target.value)} className={selectClass}>
                  <option value="first_person">{t('knowledge.firstPerson')}</option>
                  <option value="third_person">{t('knowledge.thirdPerson')}</option>
                  <option value="third_person_limited">{t('knowledge.thirdPersonLimited')}</option>
                  <option value="omniscient">{t('knowledge.omniscient')}</option>
                </select>
              </div>
            </div>

            {/* Language Pair */}
            <div className="grid grid-cols-2 gap-4">
              <div>
                <label className="block text-xs font-medium text-muted mb-1">
                  {t('knowledge.sourceLanguage')}
                </label>
                <select value={editSourceLang} onChange={e => setEditSourceLang(e.target.value)} className={selectClass}>
                  <option value="">{t('knowledge.autoDetect')}</option>
                  <option value="zh">Chinese (中文)</option>
                  <option value="en">English</option>
                  <option value="ja">Japanese (日本語)</option>
                  <option value="ko">Korean (한국어)</option>
                  <option value="fr">French</option>
                  <option value="de">German</option>
                </select>
              </div>
              <div>
                <label className="block text-xs font-medium text-muted mb-1">
                  {t('knowledge.targetLanguage')}
                </label>
                <select value={editTargetLang} onChange={e => setEditTargetLang(e.target.value)} className={selectClass}>
                  <option value="vi">Tiếng Việt</option>
                  <option value="en">English</option>
                  <option value="zh">中文</option>
                  <option value="ja">日本語</option>
                  <option value="ko">한국어</option>
                </select>
              </div>
            </div>

            {/* Honorific System */}
            <div>
              <label className="block text-xs font-medium text-muted mb-1">
                {t('knowledge.honorificSystem')}
                <span className="text-muted/60 ml-1">({t('knowledge.honorificAffects')})</span>
              </label>
              <select value={editHonorific} onChange={e => setEditHonorific(e.target.value)} className={selectClass}>
                {HONIFIC_OPTIONS.map(o => (
                  <option key={o} value={o}>{t('honorific.' + o)}</option>
                ))}
              </select>
            </div>

            {/* Pronoun Register */}
            <div>
              <label className="block text-xs font-medium text-muted mb-1">
                {t('knowledge.pronounRegister')}
              </label>
              <select value={editRegister} onChange={e => setEditRegister(e.target.value)} className={selectClass}>
                <option value="formal">{t('knowledge.formal')}</option>
                <option value="casual">{t('knowledge.casual')}</option>
                <option value="mixed">{t('knowledge.mixed')}</option>
              </select>
            </div>
            {/* Tags — chip-based additive UX */}
            <div>
              <label className="block text-xs font-medium text-muted mb-1">
                {t('knowledge.tags')}
                <span className="text-muted/60 ml-1">({t('knowledge.tagsHint')})</span>
              </label>
              {/* Tag chips */}
              <div className="flex flex-wrap gap-1.5 mb-2 min-h-[28px] p-2 border border-line rounded-lg bg-surface/30">
                {editTags.length > 0 ? (
                  editTags.map((tag, i) => (
                    <span key={i} className="inline-flex items-center gap-1 px-2.5 py-1 text-xs bg-accent/10 text-accent rounded-full group">
                      {tag}
                      <button
                        onClick={() => setEditTags(editTags.filter((_, j) => j !== i))}
                        className="text-muted hover:text-red-400 transition-colors"
                      >
                        ×
                      </button>
                    </span>
                  ))
                ) : (
                  <span className="text-[11px] text-muted/60 italic">{t('knowledge.noTags')}</span>
                )}
              </div>
              {/* Add new tag */}
              <div className="flex gap-2">
                <input
                  type="text"
                  value={tagInput}
                  onChange={e => setTagInput(e.target.value)}
                  onKeyDown={e => {
                    if ((e.key === 'Enter' || e.key === ',') && tagInput.trim()) {
                      e.preventDefault()
                      const newTag = tagInput.trim()
                      if (!editTags.includes(newTag)) {
                        setEditTags([...editTags, newTag])
                      }
                      setTagInput('')
                    }
                  }}
                  placeholder={t('knowledge.typeTagEnter')}
                  className={inputClass}
                />
              </div>
              {/* Suggestions — always shown */}
              <div className="mt-2">
                <span className="text-[10px] text-muted/60">{t('knowledge.suggestions')}</span>
                <div className="flex flex-wrap gap-1 mt-1">
                  {['cung đình', 'võ hiệp', 'isekai', 'tình cảm', 'kinh dị', 'phiêu lưu', 'trinh thám', 'hậu cung', 'âm mưu'].map(suggestion => (
                    <button
                      key={suggestion}
                      onClick={() => {
                        if (!editTags.includes(suggestion)) {
                          setEditTags([...editTags, suggestion])
                        }
                      }}
                      className={`px-2 py-0.5 text-[10px] border rounded-full transition-colors ${
                        editTags.includes(suggestion)
                          ? 'border-accent/30 bg-accent/10 text-accent'
                          : 'border-line text-muted hover:border-accent hover:text-accent'
                      }`}
                    >
                      {editTags.includes(suggestion) ? '✓ ' : '+ '}{suggestion}
                    </button>
                  ))}
                </div>
              </div>
            </div>

            {/* Summary */}
            <div>
              <label className="block text-xs font-medium text-muted mb-1">
                {t('knowledge.workSummary')}
                <span className="text-muted/60 ml-1">({t('knowledge.workSummaryHint')})</span>
              </label>
              <textarea
                value={editSummary}
                onChange={e => setEditSummary(e.target.value)}
                rows={4}
                placeholder={t('knowledge.workSummaryPlaceholder')}
                className={inputClass + ' resize-y'}
              />
            </div>

            {/* Cache Stats */}
            <div className="border border-line rounded-lg p-3 bg-surface/50">
              <div className="flex items-center justify-between mb-2">
                <span className="text-xs font-medium text-muted">
                  {t('knowledge.translationCache')}
                </span>
                {cacheStats && (
                  <span className="text-[10px] text-muted">
                    {cacheStats.total_entries} entries · {cacheStats.total_size_kb} KB
                  </span>
                )}
              </div>
              <p className="text-[11px] text-muted/60">
                {t('knowledge.cacheDescription')}
              </p>
            </div>

            {/* Save Button */}
            <div className="flex gap-3 pt-2">
              <button
                onClick={handleSaveStyle}
                disabled={saving}
                className="flex-1 py-2.5 rounded-lg bg-accent hover:bg-accent disabled:bg-line disabled:text-muted text-white font-medium transition-colors"
              >
                {saving ? t('knowledge.saving') : t('knowledge.saveStyleGuide')}
              </button>
            </div>

            {/* Learned Lessons (read-only) */}
            {style && Array.isArray((style as any).learned_lessons) && (style as any).learned_lessons.length > 0 && (
              <div className="border border-line rounded-lg p-3 bg-surface/50">
                <h4 className="text-xs font-medium text-muted mb-2">
                  {t('knowledge.learnedLessons')} ({(style as any).learned_lessons.length})
                </h4>
                <div className="space-y-1 max-h-40 overflow-y-auto">
                  {(style as any).learned_lessons.slice(-10).reverse().map((lesson: any, i: number) => (
                    <div key={i} className="flex items-start gap-2 text-[11px]">
                      <span className="text-accent shrink-0">•</span>
                      <div className="flex-1">
                        <span className="text-ink/80">{lesson.content}</span>
                        {(lesson.scope_lang || lesson.scope_genre) && (
                          <span className="text-muted/60 ml-1">
                            ({lesson.scope_lang}{lesson.scope_genre ? `/${lesson.scope_genre}` : ''})
                          </span>
                        )}
                      </div>
                      <span className="text-muted/60 shrink-0">[{lesson.category}]</span>
                    </div>
                  ))}
                </div>
              </div>
            )}

            {/* Version info */}
            <p className="text-[10px] text-muted/60">
              {t('knowledge.versionInfo').replace('{dict}', String(versions.dictionary ?? 0)).replace('{wiki}', String(versions.wiki ?? 0)).replace('{style}', String(versions.style ?? 0))}
            </p>
          </div>
        )}

        {/* ═══ DICTIONARY TAB ═══ */}
        {tab === 'dictionary' && (
          <div className="space-y-3">
            <div className="flex items-center justify-between gap-2 flex-wrap">
              <span className="text-xs text-muted">
                {dictionary.length} thuật ngữ ({dictionary.filter(d => d.locked).length} đã khóa)
              </span>
              <div className="flex items-center gap-1.5">
                <label className="cursor-pointer px-2.5 py-1 rounded-lg bg-surface-alt hover:bg-line border border-line text-xs text-ink transition-colors">
                  Nhập CSV / JSON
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
                        toastApi.success('Đã nhập thuật ngữ', `+${res.added} mới, ${res.updated} cập nhật`)
                        void load()
                      } catch (err: any) {
                        toastApi.error('Nhập thuật ngữ thất bại', err?.message || '')
                      } finally {
                        ev.target.value = ''
                      }
                    }}
                  />
                </label>
                {(['csv', 'json'] as const).map((fmt) => (
                  <button
                    key={fmt}
                    disabled={dictionary.length === 0}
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
                        toastApi.success(`Đã xuất ${res.count} thuật ngữ (.${fmt})`)
                      } catch (err: any) {
                        toastApi.error('Xuất thuật ngữ thất bại', err?.message || '')
                      }
                    }}
                    className="px-2.5 py-1 rounded-lg bg-surface-alt hover:bg-line border border-line text-xs text-muted hover:text-ink disabled:opacity-40 transition-colors"
                  >
                    Xuất {fmt.toUpperCase()}
                  </button>
                ))}
              </div>
            </div>
            {dictionary.length === 0 ? (
              <Empty label={t('knowledge.noDictionary')} />
            ) : (
              <table className="w-full text-xs">
                <thead className="text-muted sticky top-0 bg-surface">
                  <tr>
                    <th className="text-left p-2">Source</th>
                    <th className="text-left p-2">Target</th>
                    <th className="text-left p-2">Category</th>
                    <th className="text-left p-2">Origin</th>
                    <th className="p-2">🔒</th>
                  </tr>
                </thead>
                <tbody>
                  {dictionary.map((e) => (
                    <tr key={e.id} className="border-t border-line">
                      <td className="p-2 text-ink">{e.source}</td>
                      <td className="p-2 text-emerald-400">{e.target}</td>
                      <td className="p-2 text-muted">{e.category}</td>
                      <td className="p-2 text-muted/60">{e.origin || 'user'}</td>
                      <td className="p-2 text-center">{e.locked ? '🔒' : ''}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}

        {/* ═══ WIKI TABS ═══ */}
        {WIKI_TABS.includes(tab) && (
          (wiki[tab] || []).length === 0 ? (
            <Empty label={t('knowledge.noWikiEntry').replace('{type}', tab)} />
          ) : (
            <div className="divide-y divide-line">
              {(wiki[tab] || []).map((e) => (
                <div key={e.id} className="p-3">
                  {editingEntryId === e.id ? (
                    /* ═══ EDIT MODE ═══ */
                    <div className="space-y-2">
                      <div className="grid grid-cols-[100px_1fr] gap-2 items-center">
                        <span className="text-[11px] text-muted">Role</span>
                        <input
                          value={editForm.role || ''}
                          onChange={v => setEditForm({...editForm, role: v.target.value})}
                          className={inputClass}
                        />
                      </div>
                      <div className="grid grid-cols-[100px_1fr] gap-2 items-center">
                        <span className="text-[11px] text-muted">Speech</span>
                        <input
                          value={editForm.speech_pattern || ''}
                          onChange={v => setEditForm({...editForm, speech_pattern: v.target.value})}
                          className={inputClass}
                        />
                      </div>
                      <div className="grid grid-cols-[100px_1fr] gap-2 items-center">
                        <span className="text-[11px] text-muted">Voice Profile</span>
                        <input
                          value={editForm.voice_profile || ''}
                          onChange={v => setEditForm({...editForm, voice_profile: v.target.value})}
                          className={inputClass}
                          placeholder="lạnh lùng, nói trống không..."
                        />
                      </div>
                      <div className="grid grid-cols-[100px_1fr] gap-2 items-center">
                        <span className="text-[11px] text-muted">Self-term</span>
                        <input
                          value={editForm.self_term || ''}
                          onChange={v => setEditForm({...editForm, self_term: v.target.value})}
                          className={inputClass}
                          placeholder="ta, tôi, bổn cung..."
                        />
                      </div>
                      <div className="grid grid-cols-[100px_1fr] gap-2 items-center">
                        <span className="text-[11px] text-muted">Address</span>
                        <input
                          value={editForm.address_default || ''}
                          onChange={v => setEditForm({...editForm, address_default: v.target.value})}
                          className={inputClass}
                          placeholder="ngươi, khanh, cậu..."
                        />
                      </div>
                      <div className="grid grid-cols-[100px_1fr] gap-2 items-start">
                        <span className="text-[11px] text-muted mt-2">Description</span>
                        <textarea
                          value={editForm.description || ''}
                          onChange={v => setEditForm({...editForm, description: v.target.value})}
                          rows={2}
                          className={inputClass + ' resize-y'}
                        />
                      </div>
                      <div className="flex gap-2 pt-1">
                        <button
                          onClick={() => handleSaveEntry(e)}
                          className="px-3 py-1 text-xs bg-accent text-white rounded-lg"
                        >
                          Save
                        </button>
                        <button
                          onClick={cancelEdit}
                          className="px-3 py-1 text-xs bg-surface-alt border border-line rounded-lg text-muted"
                        >
                          Cancel
                        </button>
                      </div>
                    </div>
                  ) : (
                    /* ═══ VIEW MODE ═══ */
                    <div>
                      <div className="flex items-center gap-2">
                        <span className="text-sm text-ink font-medium">{e.name}</span>
                        {e.role && <span className="text-[10px] text-accent">{e.role}</span>}
                        {e.gender && <span className="text-[10px] text-muted">{e.gender}</span>}
                        <button
                          onClick={() => startEdit(e)}
                          className="ml-auto text-[10px] text-muted hover:text-accent px-2 py-0.5 border border-line rounded"
                        >
                          Edit
                        </button>
                      </div>
                      {e.description && <p className="text-xs text-muted mt-1">{e.description}</p>}
                      {e.speech_pattern && <p className="text-[11px] text-muted mt-0.5 italic">Speech: {e.speech_pattern}</p>}
                      {e.voice_profile && <p className="text-[11px] text-muted mt-0.5">Voice: {e.voice_profile}</p>}
                      {(e.self_term || e.address_default) && (
                        <p className="text-[11px] text-muted/60 mt-0.5">
                          {e.self_term && `Tự xưng "${e.self_term}"`}
                          {e.self_term && e.address_default && ' · '}
                          {e.address_default && `Gọi người khác "${e.address_default}"`}
                        </p>
                      )}
                    </div>
                  )}
                </div>
              ))}
            </div>
          )
        )}
      </div>
    </section>
  )
}

function Empty({ label }: { label: string }) {
  return <div className="p-6 text-center text-sm text-muted italic">{label}</div>
}

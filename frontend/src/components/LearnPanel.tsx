/**
 * LearnPanel — "Học" tab for learning translation knowledge from translated works.
 *
 * Flow:
 *   Upload file(s) → Parse → AI Extract → Review → Apply to Knowledge
 *
 * Supports: SRT, TXT, MD, EPUB, DOCX, PDF, VTT, ASS
 */

import { useState, useCallback } from 'react'
import { useAppStore } from '../stores/app'
import {
  uploadLearningFiles, parseLearningFiles, extractKnowledge, reviewKnowledge, applyKnowledge, listLearningSessions,
  globalUploadLearningFile, globalParseLearningFiles, globalExtractKnowledge, globalReviewKnowledge, globalApplyKnowledge,
  type LearnSession, type LearnStaging,
} from '../services/api'
import { Icons } from './Icons'
import { useI18n } from '../hooks/useI18n'

// ─── Types ──────────────────────────────────────────────────

type StepId = 'upload' | 'parse' | 'extract' | 'review' | 'apply'

const STEPS: StepId[] = ['upload', 'parse', 'extract', 'review', 'apply']

const SUPPORTED_EXTS = '.srt,.txt,.md,.epub,.docx,.pdf,.vtt,.ass'

// ─── Component ─────────────────────────────────────────────

export default function LearnPanel({ project }: { project: { id: string; name: string } | null }) {
  const { t } = useI18n()
  const isGlobal = !project
  const [currentStep, setCurrentStep] = useState<StepId>('upload')
  const [sessionId, setSessionId] = useState<string | null>(null)
  const [mode, setMode] = useState<'monolingual' | 'bilingual'>('monolingual')
  const [targetLang, setTargetLang] = useState('vi')
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [sessions, setSessions] = useState<LearnSession[]>([])
  const [staging, setStaging] = useState<LearnStaging | null>(null)
  const [stats, setStats] = useState<Record<string, unknown>>({})
  const [sourceFile, setSourceFile] = useState<File | null>(null)
  const [sourceLang, setSourceLang] = useState('auto')
  const [targetFile, setTargetFile] = useState<File | null>(null)
  const [selections, setSelections] = useState<Record<string, number[] | 'all'>>({
    terms: 'all',
    patterns: 'all',
    style: 'all',
  })

  const refreshSessions = useCallback(async () => {
    try {
      if (isGlobal) return
      const res = await listLearningSessions(project.id)
      setSessions(res.sessions || [])
    } catch (e) {
      console.error('Failed to list sessions:', e)
    }
  }, [isGlobal, project?.id])

  // ─── Step 1: Upload ────────────────────────────────────────

  const handleUpload = async () => {
    if (!targetFile) {
      setError(t('learn.selectFile'))
      return
    }

    setLoading(true)
    setError(null)
    try {
      const files = mode === 'bilingual' && sourceFile
        ? [sourceFile, targetFile]
        : [targetFile]

      const result = isGlobal
        ? await globalUploadLearningFile(targetFile, sourceLang === 'auto' ? undefined : sourceLang, targetLang)
        : await uploadLearningFiles(project.id, files, mode, targetLang, sourceLang === 'auto' ? undefined : sourceLang)

      setSessionId(result.session_id)
      setStats((result as any).stats || {})
      setCurrentStep('parse')
      refreshSessions()
    } catch (e: any) {
      setError(e.message || t('learn.uploadFailed'))
    } finally {
      setLoading(false)
    }
  }

  // ─── Step 2: Parse ─────────────────────────────────────────

  const handleParse = async () => {
    if (!sessionId) return
    setLoading(true)
    setError(null)
    try {
      const fn: any = isGlobal ? globalParseLearningFiles : (sid: string) => parseLearningFiles(project!.id, sid)
      const result: any = await fn(sessionId)
      setStats(result.stats || {})
      if (result.stats?.target_segments > 0) {
        setCurrentStep('extract')
      } else {
        setError(t('learn.noSegments'))
      }
    } catch (e: any) {
      setError(e.message || t('learn.parseFailed'))
    } finally {
      setLoading(false)
    }
  }

  // ─── Step 3: Extract ───────────────────────────────────────

  const handleExtract = async () => {
    if (!sessionId) return
    setLoading(true)
    setError(null)
    setCurrentStep('extract')  // show the "AI analyzing…" spinner while the call runs
    try {
      const extractFn: any = isGlobal ? globalExtractKnowledge : (sid: string) => extractKnowledge(project!.id, sid)
      const result: any = await extractFn(sessionId)
      setStats(result.stats || {})
      // Extraction alone does NOT populate the review UI — pull the staged
      // knowledge so the review step has something to show.
      const reviewFn: any = isGlobal ? globalReviewKnowledge : (sid: string) => reviewKnowledge(project!.id, sid)
      const review: any = await reviewFn(sessionId)
      setStaging(review.staging ?? review)
      setCurrentStep('review')
    } catch (e: any) {
      setError(e.message || t('learn.extractionFailed'))
      setCurrentStep('parse')  // back to parse so the user can retry
    } finally {
      setLoading(false)
    }
  }

  // ─── Step 4: Review ────────────────────────────────────────

  const handleReview = async () => {
    if (!sessionId) return
    setLoading(true)
    setError(null)
    try {
      const fn: any = isGlobal ? globalReviewKnowledge : (sid: string) => reviewKnowledge(project!.id, sid)
      const result: any = await fn(sessionId)
      setStaging(result.staging ?? result)
      setCurrentStep('review')
    } catch (e: any) {
      setError(e.message || t('learn.reviewFailed'))
    } finally {
      setLoading(false)
    }
  }

  // ─── Step 5: Apply ──────────────────────────────────────────

  const handleApply = async () => {
    if (!sessionId) return
    setLoading(true)
    setError(null)
    try {
      const fn: any = isGlobal ? globalApplyKnowledge : (sid: string, sel: any) => applyKnowledge(project!.id, sid, sel, 'medium')
      await fn(sessionId, { terms: selections.terms, patterns: selections.patterns, style: selections.style })
      setCurrentStep('apply')
    } catch (e: any) {
      setError(e.message || t('learn.applyFailed'))
    } finally {
      setLoading(false)
    }
  }

  // ─── Render ────────────────────────────────────────────────

  const stepIndex = STEPS.indexOf(currentStep)

  return (
    <div className="flex flex-col h-full overflow-y-auto p-6 gap-6">
      {/* Header */}
      <div className="flex items-center gap-3">
        <Icons.Book className="w-6 h-6 text-accent" />
        <h2 className="text-xl font-bold text-ink">
          {t('learn.title')}
        </h2>
        <span className="text-sm text-muted/60">
          {t('learn.subtitle')}
        </span>
      </div>

      {/* Progress Steps */}
      <div className="flex items-center gap-2 text-sm">
        {STEPS.map((stepId, i) => (
          <div key={stepId} className="flex items-center gap-1">
            <button
              onClick={() => i <= stepIndex && setCurrentStep(stepId)}
              className={`px-3 py-1 rounded-full transition-colors ${
                i === stepIndex
                  ? 'bg-accent text-white'
                  : i < stepIndex
                  ? 'bg-accent/10 text-accent cursor-pointer hover:bg-accent/15'
                  : 'bg-surface-alt text-muted/60'
              }`}
            >
              {t('learn.step.' + stepId)}
            </button>
            {i < STEPS.length - 1 && (
              <Icons.ChevronRight className="w-4 h-4 text-muted/40" />
            )}
          </div>
        ))}
      </div>

      {/* Error */}
      {error && (
        <div className="bg-red-900/30 border border-red-800/50 rounded-lg p-3 text-red-300 text-sm">
          ⚠️ {error}
        </div>
      )}

      {/* Step Content */}
      <div className="flex-1">
        {/* ─── Upload Step ─── */}
        {currentStep === 'upload' && (
          <div className="space-y-6 max-w-2xl">
            {/* Mode Selection */}
            <div className="space-y-2">
              <label className="text-sm font-medium text-ink/80">
                {t('learn.mode')}
              </label>
              <div className="flex gap-3">
                <button
                  onClick={() => setMode('monolingual')}
                  className={`px-4 py-2 rounded-lg border transition-colors ${
                    mode === 'monolingual'
                      ? 'border-accent bg-accent/10 text-accent'
                      : 'border-line bg-surface/50 text-muted hover:border-muted/40'
                  }`}
                >
                  {t('learn.monolingual')}
                </button>
                <button
                  onClick={() => setMode('bilingual')}
                  className={`px-4 py-2 rounded-lg border transition-colors ${
                    mode === 'bilingual'
                      ? 'border-accent bg-accent/10 text-accent'
                      : 'border-line bg-surface/50 text-muted hover:border-muted/40'
                  }`}
                >
                  {t('learn.bilingual')}
                </button>
              </div>
              <p className="text-xs text-muted/60">
                {mode === 'monolingual'
                  ? t('learn.monolingualDesc')
                  : t('learn.bilingualDesc')
                }
              </p>
            </div>

            {/* Source File (bilingual only) */}
            {mode === 'bilingual' && (
              <div className="space-y-2">
                <label className="text-sm font-medium text-ink/80">
                  {t('learn.sourceFile')}
                </label>
                <label className="block cursor-pointer border-2 border-dashed border-line rounded-lg p-6 text-center hover:border-accent/50 transition-colors">
                  <input
                    type="file"
                    accept={SUPPORTED_EXTS}
                    className="hidden"
                    onChange={e => setSourceFile(e.target.files?.[0] || null)}
                  />
                  <Icons.Upload className="w-8 h-8 mx-auto text-muted/60 mb-2" />
                  <p className="text-muted">{sourceFile?.name || t('learn.chooseSourceFile')}</p>
                  <p className="text-xs text-muted/40 mt-1">{SUPPORTED_EXTS}</p>
                </label>
              </div>
            )}

            {/* Target File (always) */}
            <div className="space-y-2">
              <label className="text-sm font-medium text-ink/80">
                {t('learn.translatedFile')}
              </label>
              <label className="block cursor-pointer border-2 border-dashed border-line rounded-lg p-6 text-center hover:border-accent/50 transition-colors">
                <input
                  type="file"
                  accept={SUPPORTED_EXTS}
                  className="hidden"
                  onChange={e => setTargetFile(e.target.files?.[0] || null)}
                />
                <Icons.Upload className="w-8 h-8 mx-auto text-muted/60 mb-2" />
                <p className="text-muted">{targetFile?.name || t('learn.chooseTranslatedFile')}</p>
                <p className="text-xs text-muted/40 mt-1">{SUPPORTED_EXTS}</p>
              </label>
            </div>

            {/* Target Language */}
            <div className="space-y-2">
              <label className="text-sm font-medium text-ink/80">
                {t('learn.targetLanguage')}
              </label>
              <select
                value={targetLang}
                onChange={e => setTargetLang(e.target.value)}
                className="bg-surface-alt border border-line rounded-lg px-3 py-2 text-ink"
              >
                <option value="vi">Tiếng Việt</option>
                <option value="en">English</option>
                <option value="zh">中文</option>
                <option value="ja">日本語</option>
                <option value="ko">한국어</option>
              </select>
            </div>

            {/* Source Language */}
            <div className="space-y-2">
              <label className="text-sm font-medium text-ink/80">
                {t('learn.sourceLanguage')}
                <span className="text-xs text-muted/60 ml-2">
                  {t('learn.sourceLangHint')}
                </span>
              </label>
              <select
                value={sourceLang}
                onChange={e => setSourceLang(e.target.value)}
                className="bg-surface-alt border border-line rounded-lg px-3 py-2 text-ink"
              >
                <option value="auto">Auto-detect</option>
                <option value="zh">Chinese (中文)</option>
                <option value="en">English</option>
                <option value="ja">Japanese (日本語)</option>
                <option value="ko">Korean (한국어)</option>
                <option value="fr">French</option>
                <option value="de">German</option>
                <option value="es">Spanish</option>
                <option value="ru">Russian</option>
              </select>
            </div>

            {/* Upload Button */}
            <button
              onClick={handleUpload}
              disabled={loading || !targetFile}
              className="w-full py-3 rounded-lg bg-accent hover:bg-accent disabled:bg-line disabled:text-muted/60 text-white font-medium transition-colors"
            >
              {loading ? t('learn.uploading') : t('learn.uploadParse')}
            </button>
          </div>
        )}

        {/* ─── Parse Step ─── */}
        {currentStep === 'parse' && (
          <div className="space-y-4 max-w-2xl">
            <div className="bg-surface/50 rounded-lg p-4 space-y-2 border border-line">
              <h3 className="text-sm font-medium text-ink/80">
                {t('learn.parseResults')}
              </h3>
              <div className="grid grid-cols-2 gap-3 text-sm">
                {(stats as any).source_segments > 0 && (
                  <div className="bg-surface/80 rounded p-2">
                    <div className="text-muted/60">{t('learn.sourceSegments')}</div>
                    <div className="text-lg font-bold text-blue-400">{(stats as any).source_segments}</div>
                  </div>
                )}
                <div className="bg-surface/80 rounded p-2">
                  <div className="text-muted/60">{t('learn.targetSegments')}</div>
                  <div className="text-lg font-bold text-emerald-400">{(stats as any).target_segments || 0}</div>
                </div>
                {(stats as any).target_format && (
                  <div className="bg-surface/80 rounded p-2">
                    <div className="text-muted/60">{t('learn.format')}</div>
                    <div className="text-lg font-bold text-accent">{(stats as any).target_format}</div>
                  </div>
                )}
              </div>
            </div>

            <button
              onClick={handleExtract}
              disabled={loading}
              className="w-full py-3 rounded-lg bg-accent hover:bg-accent disabled:bg-line text-white font-medium transition-colors"
            >
              {loading ? t('learn.extracting') : t('learn.extractKnowledge')}
            </button>
          </div>
        )}

        {/* ─── Extract Step (auto-proceeds) ─── */}
        {currentStep === 'extract' && (
          <div className="flex flex-col items-center justify-center py-12 gap-4">
            <div className="animate-spin rounded-full h-12 w-12 border-4 border-accent border-t-transparent" />
            <p className="text-muted">
              {t('learn.aiAnalyzing')}
            </p>
            <p className="text-xs text-muted/60">
              {t('learn.aiAnalyzingTime')}
            </p>
          </div>
        )}

        {/* ─── Review Step ─── */}
        {currentStep === 'review' && staging && (
          <div className="space-y-4 max-w-3xl">
            <div className="flex items-center justify-between">
              <h3 className="text-lg font-medium text-ink">
                {t('learn.reviewTitle')}
              </h3>
              <button
                onClick={handleReview}
                className="text-xs text-accent hover:text-accent"
              >
                {t('learn.reload')}
              </button>
            </div>

            {/* Terms */}
            {staging.staging?.terms && (staging.staging.terms as any[]).length > 0 && (
              <LearnSection
                title={t('learn.termsSection')}
                items={staging.staging.terms as any[]}
                selection={selections.terms}
                onToggle={(idx) => {
                  const current = selections.terms as number[] | 'all'
                  if (current === 'all') {
                    const allIndices = (staging.staging!.terms as any[]).map((_: any, i: number) => i)
                    setSelections({ ...selections, terms: allIndices.filter(i => i !== idx) })
                  } else {
                    const arr = current as number[]
                    setSelections({
                      ...selections,
                      terms: arr.includes(idx) ? arr.filter(i => i !== idx) : [...arr, idx],
                    })
                  }
                }}
                onToggleAll={() => {
                  setSelections({
                    ...selections,
                    terms: selections.terms === 'all' ? [] : 'all',
                  })
                }}
                renderFn={(term: any) => (
                  <div className="flex gap-3 text-sm flex-1">
                    <span className="text-yellow-300 font-mono">{term.source || term.original_form}</span>
                    <span className="text-muted/60">→</span>
                    <span className="text-emerald-300">{term.target || term.vi_form}</span>
                    <span className="text-muted/40">({term.category || 'general'})</span>
                    {term.confidence && (
                      <span className={`text-xs px-1 rounded ${
                        term.confidence === 'high' ? 'bg-emerald-900/50 text-emerald-400' :
                        term.confidence === 'medium' ? 'bg-yellow-900/50 text-yellow-400' :
                        'bg-red-900/50 text-red-400'
                      }`}>{term.confidence}</span>
                    )}
                  </div>
                )}
              />
            )}

            {/* Patterns */}
            {staging.staging?.translation_patterns && (staging.staging.translation_patterns as any[]).length > 0 && (
              <LearnSection
                title={t('learn.patternsSection')}
                items={staging.staging.translation_patterns as any[]}
                selection={selections.patterns}
                onToggle={(idx) => {
                  const current = selections.patterns as number[] | 'all'
                  if (current === 'all') {
                    const allIndices = (staging.staging!.translation_patterns as any[]).map((_: any, i: number) => i)
                    setSelections({ ...selections, patterns: allIndices.filter(i => i !== idx) })
                  } else {
                    const arr = current as number[]
                    setSelections({
                      ...selections,
                      patterns: arr.includes(idx) ? arr.filter(i => i !== idx) : [...arr, idx],
                    })
                  }
                }}
                onToggleAll={() => {
                  setSelections({
                    ...selections,
                    patterns: selections.patterns === 'all' ? [] : 'all',
                  })
                }}
                renderFn={(pattern: any) => (
                  <div className="text-sm flex-1">
                    <div className="text-blue-300">{pattern.source_pattern || pattern.pattern}</div>
                    {pattern.target_pattern && (
                      <div className="text-emerald-300 text-xs">→ {pattern.target_pattern}</div>
                    )}
                    {pattern.note && <div className="text-muted/60 text-xs">{pattern.note}</div>}
                  </div>
                )}
              />
            )}

            {/* Style observations */}
            {staging.staging?.style_observations && (staging.staging.style_observations as any[]).length > 0 && (
              <LearnSection
                title={t('learn.styleSection')}
                items={staging.staging.style_observations as any[]}
                selection={selections.style}
                onToggle={(idx) => {
                  const current = selections.style as number[] | 'all'
                  if (current === 'all') {
                    const allIndices = (staging.staging!.style_observations as any[]).map((_: any, i: number) => i)
                    setSelections({ ...selections, style: allIndices.filter(i => i !== idx) })
                  } else {
                    const arr = current as number[]
                    setSelections({
                      ...selections,
                      style: arr.includes(idx) ? arr.filter(i => i !== idx) : [...arr, idx],
                    })
                  }
                }}
                onToggleAll={() => {
                  setSelections({
                    ...selections,
                    style: selections.style === 'all' ? [] : 'all',
                  })
                }}
                renderFn={(obs: any) => (
                  <div className="text-sm flex-1">
                    <span className="text-accent text-xs font-mono">[{obs.aspect}]</span>
                    <span className="text-ink/80 ml-2">{obs.description}</span>
                  </div>
                )}
              />
            )}

            {/* No data found */}
            {(!staging.staging?.terms || staging.staging.terms.length === 0) &&
             (!staging.staging?.translation_patterns || staging.staging.translation_patterns.length === 0) &&
             (!staging.staging?.style_observations || staging.staging.style_observations.length === 0) && (
              <div className="bg-surface/50 rounded-lg p-6 text-center border border-line">
                <p className="text-muted">{t('learn.noKnowledge')}</p>
                <p className="text-xs text-muted/60 mt-1">
                  {t('learn.tryAnother')}
                </p>
              </div>
            )}

            {/* Apply Button */}
            <button
              onClick={handleApply}
              disabled={loading}
              className="w-full py-3 rounded-lg bg-emerald-600 hover:bg-emerald-500 disabled:bg-line text-white font-medium transition-colors"
            >
              {loading
                ? t('learn.applying')
                : t('learn.applySelected')
              }
            </button>
          </div>
        )}

        {/* ─── Apply Step (success) ─── */}
        {currentStep === 'apply' && (
          <div className="flex flex-col items-center justify-center py-12 gap-4">
            <div className="text-6xl">🎉</div>
            <h3 className="text-xl font-bold text-emerald-400">
              {t('learn.appliedSuccess')}
            </h3>
            <p className="text-muted">
              {t('learn.appliedDesc')}
            </p>
            <div className="flex gap-3 mt-4">
              <button
                onClick={() => {
                  setCurrentStep('upload')
                  setSessionId(null)
                  setStaging(null)
                  setStats({})
                  setSourceFile(null)
                  setTargetFile(null)
                }}
                className="px-4 py-2 rounded-lg bg-accent hover:bg-accent text-white"
              >
                {t('learn.learnMore')}
              </button>
              <button
                onClick={refreshSessions}
                className="px-4 py-2 rounded-lg bg-surface-alt hover:bg-line text-muted"
              >
                {t('learn.history')}
              </button>
            </div>
          </div>
        )}
      </div>

      {/* Previous Sessions */}
      {sessions.length > 0 && (
        <div className="mt-6 border-t border-line pt-4">
          <h3 className="text-sm font-medium text-muted/60 mb-2">
            {t('learn.previousSessions')}
          </h3>
          <div className="space-y-2 max-h-40 overflow-y-auto">
            {sessions.map(s => (
              <div key={s.id} className="flex items-center gap-3 text-xs bg-surface/50 rounded p-2">
                <span className={`w-2 h-2 rounded-full ${
                  s.status === 'applied' ? 'bg-emerald-400' :
                  s.status === 'error' ? 'bg-red-400' :
                  'bg-yellow-400'
                }`} />
                <span className="text-ink/80">{s.id}</span>
                <span className="text-muted/60">{s.mode}</span>
                <span className="text-muted/60">
                  {(s.stats as any)?.terms_found || 0} terms
                </span>
              </div>
            ))}
          </div>
        </div>
      )}
    </div>
  )
}

// ─── Helper: Collapsible Section ────────────────────────────

function LearnSection<T>({
  title,
  items,
  selection,
  onToggle,
  onToggleAll,
  renderFn,
}: {
  title: string
  items: T[]
  selection: number[] | 'all'
  onToggle: (idx: number) => void
  onToggleAll: () => void
  renderFn: (item: T) => React.ReactNode
}) {
  const [open, setOpen] = useState(true)

  return (
    <div className="bg-surface/50 rounded-lg border border-line">
      <button
        onClick={() => setOpen(!open)}
        className="w-full flex items-center justify-between p-3 text-sm font-medium text-ink hover:bg-surface/80"
      >
        <span>{title} ({items.length})</span>
        <div className="flex items-center gap-2">
          <span
            onClick={(e) => { e.stopPropagation(); onToggleAll() }}
            className="text-xs text-accent hover:text-accent cursor-pointer"
          >
            {selection === 'all' ? '✗ Deselect' : '✓ Select All'}
          </span>
          <span className="text-muted/40">{open ? '▼' : '▶'}</span>
        </div>
      </button>
      {open && (
        <div className="px-3 pb-3 space-y-1">
          {items.map((item, idx) => {
            const checked = selection === 'all' || (Array.isArray(selection) && selection.includes(idx))
            return (
              <label key={idx} className={`flex items-center gap-2 p-2 rounded cursor-pointer transition-colors ${
                checked ? 'bg-accent/10' : 'hover:bg-surface/80'
              }`}>
                <input
                  type="checkbox"
                  checked={checked}
                  onChange={() => onToggle(idx)}
                  style={{ accentColor: "var(--color-accent)" }}
                />
                {renderFn(item)}
              </label>
            )
          })}
        </div>
      )}
    </div>
  )
}

import { useEffect, useRef, useState } from 'react'
import { useI18n } from '../hooks/useI18n'
import { getTranslationActions, getTranslationRevisions, restoreTranslationRevision, getOradoPreset, applyOradoPreset, previewReviewSelection, type ReviewSelection, type DomainPreset, type TranslationActionOptions, type TranslationPreflight, type TranslationRevision } from '../services/api'

interface Props {
  projectId: string
  fileId: string
  aiMode: boolean
  targetLang: string
  chapterIndices?: number[]
  ruleId?: string
  retryRunId?: string
  onClose: () => void
  onStart: (options: TranslationActionOptions) => Promise<void>
  onRestored: () => Promise<void>
  onStoryKnowledge?: () => void
}

export default function TranslationActionDialog({ projectId, fileId, aiMode, targetLang, chapterIndices, ruleId, retryRunId, onClose, onStart, onRestored, onStoryKnowledge }: Props) {
  const { t } = useI18n()
  const box = useRef<HTMLDivElement>(null)
  const [info, setInfo] = useState<TranslationPreflight | null>(null)
  const [revisions, setRevisions] = useState<TranslationRevision[]>([])
  const [step, setStep] = useState<'choose' | 'improve' | 'retranslate' | 'history'>(retryRunId ? 'improve' : 'choose')
  const [busy, setBusy] = useState(false)
  const [error, setError] = useState('')
  const [reviewScope, setReviewScope] = useState<TranslationActionOptions['review_scope']>(retryRunId ? 'retry' : 'detected')
  const [priorRun, setPriorRun] = useState(retryRunId || '')
  const [selection, setSelection] = useState<ReviewSelection | null>(null)
  const [evidenceIds, setEvidenceIds] = useState<string[]>([])
  const [selectionConfirmed, setSelectionConfirmed] = useState(false)
  const [presetStatus, setPresetStatus] = useState('')
  const [fresh, setFresh] = useState(false)
  const [preset, setPreset] = useState<DomainPreset | null>(null)
  const [presetRule, setPresetRule] = useState<string | undefined>()
  useEffect(() => {
    let cancelled = false
    const previous = document.activeElement as HTMLElement | null
    box.current?.querySelector<HTMLElement>('button')?.focus()
    Promise.all([getTranslationActions(projectId, fileId), getTranslationRevisions(projectId, fileId)])
      .then(([preflight, history]) => { if (!cancelled) { setInfo(preflight); setRevisions(history.revisions) } })
      .catch(e => { if (!cancelled) setError(e.message) })
    return () => { cancelled = true; previous?.focus() }
  }, [projectId, fileId])
  const reviewOptions: TranslationActionOptions = { action: 'improve', memory_policy: 'keep', review_scope: reviewScope, expected_output_hash: info?.output_hash, prior_review_run_id: ['retry', 'style'].includes(reviewScope) ? priorRun || undefined : undefined, retry_failed_review: reviewScope === 'style' && !!priorRun, rule_id: presetRule || ruleId, ...(['retrospective', 'style'].includes(reviewScope) ? { evidence_ids: evidenceIds, knowledge_snapshot: selection?.knowledge_snapshot } : {}) }
  return <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
    <div ref={box} role="dialog" aria-modal="true" aria-labelledby="translation-actions-title" className="w-full max-w-2xl max-h-[90vh] overflow-y-auto rounded-xl bg-surface border border-line p-5 space-y-4 text-ink" onKeyDown={event => {
      if (event.key === 'Escape' && !busy) onClose()
      if (event.key === 'Tab') {
        const controls = Array.from(box.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), select:not(:disabled), textarea:not(:disabled), [tabindex="0"]') || [])
        const first = controls[0], last = controls[controls.length - 1]
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus() }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
      }
    }}>
      <h2 id="translation-actions-title" className="font-medium">{t('translation.actions.title')}</h2>
      <p className="text-xs text-muted">{t('translation.actions.safety')}</p>
      {info?.warning_code === 'legacy_docx_mapping' && <p className="text-xs text-muted">{t('docxReview.legacy')}</p>}
      {error && <p role="alert" className="text-sm text-red-500">{error}</p>}
      {info?.content_type === 'novel' && onStoryKnowledge && <button disabled={busy} className="px-3 py-2 border border-line rounded" onClick={onStoryKnowledge}>{t('story.title')}</button>}
      {!info && !error && <p role="status">{t('common.loading', 'Loading…')}</p>}
      {info && step === 'choose' && <div className="grid gap-2">
        <button disabled={busy || !aiMode || !info.can_improve} className="p-3 border border-line rounded-lg text-left disabled:opacity-50" onClick={() => setStep('improve')}>{t('translation.actions.improve')}</button>
        {info.resumable_style?.target_lang === targetLang && <button disabled={busy || !aiMode} className="p-3 border border-line rounded-lg text-left" onClick={async () => {
          const saved = info.resumable_style!
          setBusy(true); setError('')
          try { await onStart({ action: 'improve', memory_policy: 'keep', review_scope: 'style', prior_review_run_id: saved.run_id, knowledge_snapshot: saved.knowledge_snapshot, expected_output_hash: info.output_hash, chapter_indices: saved.chapter_indices, rule_id: saved.rule_id, tier: saved.tier }); onClose() }
          catch (error) { setError(error instanceof Error ? error.message : String(error)) }
          finally { setBusy(false) }
        }}>{t('selectiveStyle.resume')} ({info.resumable_style.reviewed}/{info.resumable_style.total})</button>}
        {!info.can_improve && <p className="text-xs text-muted">{info.reason}</p>}
        <button disabled={busy} className="p-3 border border-line rounded-lg text-left" onClick={() => setStep('retranslate')}>{t('translation.actions.retranslate')}</button>
        <button disabled={busy} className="p-3 border border-line rounded-lg text-left" onClick={() => setStep('history')}>{t('translation.actions.history')} ({revisions.length})</button>
      </div>}
      {info && step === 'improve' && <div className="space-y-3 text-sm">
        <label className="flex gap-2"><input type="radio" disabled={busy} checked={reviewScope === 'detected'} onChange={() => { setReviewScope('detected'); setSelection(null) }} />{t('translation.actions.detected')}</label>
        <label className="flex gap-2"><input type="radio" disabled={busy} checked={reviewScope === 'full'} onChange={() => { setReviewScope('full'); setSelection(null) }} />{t('translation.actions.full')}</label>
        {info.source_format === 'docx' && <label className="flex gap-2"><input type="radio" disabled={busy} checked={reviewScope === 'retry'} onChange={() => { setReviewScope('retry'); setSelection(null) }} />{t('docxReview.retry')}</label>}
        {info.content_type === 'novel' && <label className="flex gap-2"><input type="radio" disabled={busy} checked={reviewScope === 'retrospective'} onChange={() => { setReviewScope('retrospective'); setSelection(null); setEvidenceIds([]); setSelectionConfirmed(false) }} />{t('retrospective.title')}</label>}
        {info.content_type === 'novel' && <label className="flex gap-2"><input type="radio" disabled={busy} checked={reviewScope === 'style'} onChange={() => { setReviewScope('style'); setSelection(null); setSelectionConfirmed(false) }} />{t('selectiveStyle.title')}</label>}
        {reviewScope === 'style' && <p className="text-xs text-muted">{t('selectiveStyle.note')}</p>}
        {reviewScope === 'retrospective' && <p className="text-xs text-muted">{t('retrospective.note')}</p>}
        {['retry', 'style'].includes(reviewScope) && <select aria-label={t('docxReview.priorReport')} disabled={busy} value={priorRun} className="w-full bg-surface border border-line rounded p-2" onChange={event => { setPriorRun(event.target.value); setSelection(null); setSelectionConfirmed(false) }}>
          <option value="">{t('docxReview.currentIssues')}</option>
          {info.previous_reviews?.filter(report => report.target_lang === targetLang && (reviewScope !== 'style' || (report.kind === 'style_polish' && report.failed_count > 0))).map(report => <option key={report.run_id} value={report.run_id}>{report.run_id} · {t('docxReview.failed')}: {report.failed_count}</option>)}
        </select>}
        {reviewScope === 'full' && <p className="text-xs text-muted">{t('translation.actions.reviewCost')} ({info.eligible_items})</p>}
        {(info.source_format === 'docx' || ['retrospective', 'style'].includes(reviewScope)) && <button disabled={busy} className="underline text-xs" onClick={async () => {
          setBusy(true); setError('')
          try { setSelection(await previewReviewSelection(projectId, fileId, { ...reviewOptions, target_lang: targetLang, chapter_indices: chapterIndices })); setSelectionConfirmed(true) }
          catch (error) { setError(error instanceof Error ? error.message : String(error)); if (['retrospective', 'style'].includes(reviewScope)) { setSelection(null); setEvidenceIds([]); setSelectionConfirmed(false) } }
          finally { setBusy(false) }
        }}>{t('docxReview.previewSelection')}</button>}
        {selection && <p role="status" className="text-xs">{t('docxReview.selected')}: {selection.selected} · AI: {selection.ai_paragraphs} {selection.batch_count !== undefined ? `(${selection.batch_count} batches)` : ''} · {t('docxReview.proposals')}: {selection.deterministic_proposals}<br />{Object.entries(selection.reasons).map(([reason, count]) => `${t(`docxReview.reason.${reason}`, reason)}: ${count}`).join(' · ')}</p>}
        {reviewScope === 'retrospective' && selection?.evidence && <section className="max-h-72 overflow-y-auto border border-line rounded p-2 space-y-3">
          <p className="text-xs text-muted">{t('retrospective.evidence')} · {t('retrospective.skipped')}: {selection.skipped_evidence ?? 0}</p>
          {selection.evidence.map(fact => <label key={fact.id} className="block text-xs space-y-1">
            <span className="flex gap-2"><input type="checkbox" disabled={busy} checked={evidenceIds.includes(fact.id)} onChange={event => { setEvidenceIds(previous => event.target.checked ? [...previous, fact.id] : previous.filter(id => id !== fact.id)); setSelectionConfirmed(false) }} /><span>{fact.keywords.join(' / ')} · {fact.origin}{fact.locked ? ' · locked' : ''} · Chunk {fact.chunk_index + 1}, {fact.item_index + 1}</span></span>
            <span className="block whitespace-pre-wrap break-words">{fact.quote}</span>
            <span className="block whitespace-pre-wrap break-words text-muted">{JSON.stringify(fact.knowledge)}</span>
          </label>)}
        </section>}
        {presetStatus && <p role="status" className="text-xs">{presetStatus}</p>}
        {targetLang === 'vi' && !['retrospective', 'style'].includes(reviewScope) && <button disabled={busy} className="underline text-xs" onClick={async () => { try { setPreset(await getOradoPreset(projectId)) } catch (error) { setError(error instanceof Error ? error.message : String(error)) } }}>{t('docxReview.preset')}</button>}
        {preset && <div className="max-h-64 overflow-y-auto border border-line rounded p-2 space-y-2">
          <p className="text-xs text-muted">{t('docxReview.presetNote')}</p>
          {preset.terms.map((term, index) => <div key={term.source} className="flex flex-wrap gap-2 text-xs items-center">
            <span className="flex-1 min-w-32">{term.source}{term.existing ? ` (${term.existing.target}; ${term.existing.locked ? 'locked' : 'unlocked'}; ${term.existing.origin || ''})` : ''}</span>
            <select aria-label={`${term.source}: ${t('docxReview.conflictAction')}`} disabled={busy} className="border border-line rounded p-1 bg-surface" value={term.action || (term.existing ? 'keep' : 'add')} onChange={event => { const action = event.target.value as 'keep' | 'replace' | 'add'; setPreset(previous => previous ? { ...previous, terms: previous.terms.map((value, pos) => pos === index ? { ...value, action } : value) } : null) }}>
              <option value="keep">{t('docxReview.keepTerm')}</option>
              <option value={term.existing ? 'replace' : 'add'}>{t(term.existing ? 'docxReview.replaceTerm' : 'docxReview.addTerm')}</option>
            </select>
            <input aria-label={term.source} disabled={busy || (term.action || (term.existing ? 'keep' : 'add')) === 'keep'} className="border border-line rounded p-1 w-40 bg-surface" value={term.target} onChange={event => setPreset(previous => previous ? { ...previous, terms: previous.terms.map((value, pos) => pos === index ? { ...value, target: event.target.value } : value) } : null)} />
          </div>)}
          <label className="block text-xs">{t('docxReview.contextRule')}<textarea disabled={busy} className="mt-1 w-full bg-surface border border-line rounded p-2" rows={5} value={preset.context_rule} onChange={event => setPreset({ ...preset, context_rule: event.target.value })} /></label>
          <button disabled={busy} className="border border-line px-2 py-1 rounded" onClick={async () => {
            if (!window.confirm(t('docxReview.confirmPreset'))) return
            setBusy(true); setError('')
            try { const result = await applyOradoPreset(projectId, preset); setPresetRule(result.rule_id); setSelection(null); setPresetStatus(`${t('docxReview.addTerm')}: ${result.added} · ${t('docxReview.replaceTerm')}: ${result.replaced} · ${t('docxReview.keepTerm')}: ${result.preserved}`); setPreset(null) }
            catch (error) { setError(error instanceof Error ? error.message : String(error)) }
            finally { setBusy(false) }
          }}>{t('docxReview.applyPreset')}</button>
        </div>}
      </div>}
      {info && step === 'retranslate' && <div className="space-y-3 text-sm">
        <label className="flex gap-2"><input type="radio" checked={!fresh} onChange={() => setFresh(false)} />{t('translation.actions.keep')}</label>
        <label className="flex gap-2"><input type="radio" checked={fresh} onChange={() => setFresh(true)} />{t('translation.actions.fresh')}</label>
        <p className="text-xs text-muted">{t('translation.actions.freshNote')}</p>
      </div>}
      {info && step === 'history' && <div className="max-h-64 overflow-y-auto space-y-2">
        {!revisions.length && <p className="text-sm text-muted">{t('translation.actions.noHistory')}</p>}
        {revisions.map(revision => <div key={revision.id} className="flex gap-2 items-center text-xs border border-line p-2 rounded">
          <span className="flex-1">{new Date(revision.created_at).toLocaleString()} · {revision.action} · {revision.target_lang}</span>
          <button disabled={busy} className="underline" onClick={async () => {
            if (!window.confirm(t('translation.actions.restoreConfirm'))) return
            setBusy(true); setError('')
            try {
              await restoreTranslationRevision(projectId, fileId, revision.id, info.output_hash)
              await onRestored(); onClose()
            } catch (error) { setError(error instanceof Error ? error.message : String(error)) }
            finally { setBusy(false) }
          }}>{t('translation.actions.restore')}</button>
        </div>)}
      </div>}
      <div className="flex justify-end gap-2">
        {step !== 'choose' && <button disabled={busy} onClick={() => setStep('choose')} className="px-3 py-2 border border-line rounded">{t('translation.actions.back')}</button>}
        <button disabled={busy} onClick={onClose} className="px-3 py-2 border border-line rounded">{t('common.cancel', 'Cancel')}</button>
        {info && (step === 'improve' || step === 'retranslate') && <button disabled={busy || (step === 'improve' && ['retrospective', 'style'].includes(reviewScope) && (!selectionConfirmed || !selection?.selected || (reviewScope === 'retrospective' && !evidenceIds.length)))} className="px-3 py-2 rounded bg-accent text-accent-text disabled:opacity-50" onClick={async () => {
          setBusy(true); setError('')
          try {
            await onStart(step === 'improve' ? reviewOptions : { action: 'retranslate', memory_policy: fresh ? 'fresh' : 'keep', review_scope: 'detected', expected_output_hash: info.output_hash, rule_id: presetRule || ruleId })
            onClose()
          } catch (error) { setError(error instanceof Error ? error.message : String(error)) }
          finally { setBusy(false) }
        }}>{busy ? t('common.loading', 'Loading…') : t('translation.actions.start')}</button>}
      </div>
    </div>
  </div>
}

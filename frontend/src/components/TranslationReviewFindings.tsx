import { useEffect, useRef, useState } from 'react'
import { useI18n } from '../hooks/useI18n'
import { getTranslationFindings, applyTranslationFindings, type ParagraphReviewReport, type TranslationActionOptions } from '../services/api'

export default function TranslationReviewFindings({ projectId, fileId, runId, onClose, onApplied, onRetry, onResumeStyle }: {
  projectId: string; fileId: string; runId: string; onClose: () => void; onApplied: () => Promise<void>; onRetry: () => void; onResumeStyle: (options: TranslationActionOptions) => Promise<void>
}) {
  const { t } = useI18n()
  const [report, setReport] = useState<ParagraphReviewReport | null>(null)
  const [selected, setSelected] = useState<Set<string>>(new Set())
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [page, setPage] = useState(0)
  const box = useRef<HTMLDivElement>(null)
  useEffect(() => {
    let cancelled = false
    const previous = document.activeElement as HTMLElement | null
    box.current?.querySelector<HTMLElement>('button')?.focus()
    getTranslationFindings(projectId, fileId, runId).then(result => { if (!cancelled) setReport(result) }).catch(error => { if (!cancelled) setError(error.message) })
    return () => { cancelled = true; previous?.focus() }
  }, [projectId, fileId, runId])
  const apply = async (ids: string[]) => {
    setBusy(true); setError('')
    try { await applyTranslationFindings(projectId, fileId, runId, ids); await onApplied(); onClose() }
    catch (error) { setError(error instanceof Error ? error.message : String(error)) }
    finally { setBusy(false) }
  }
  return <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 p-4">
    <div ref={box} role="dialog" aria-modal="true" aria-labelledby="paragraph-findings-title" className="w-full max-w-5xl max-h-[90vh] flex flex-col rounded-xl bg-surface border border-line text-ink" onKeyDown={event => {
      if (event.key === 'Escape' && !busy) onClose()
      if (event.key === 'Tab') {
        const controls = Array.from(box.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled)') || [])
        const first = controls[0], last = controls[controls.length - 1]
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus() }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
      }
    }}>
      <div className="p-4 border-b border-line flex gap-3 justify-between"><h2 id="paragraph-findings-title">{t('docxReview.title')}</h2><button disabled={busy} onClick={onClose}>{t('common.close', 'Close')}</button></div>
      <div className="p-4 overflow-y-auto space-y-4">
        <p className="text-xs text-muted">{t('docxReview.note')}</p>
        {error && <p role="alert" className="text-sm text-red-500">{error}</p>}
        {!report && !error && <p role="status">{t('common.loading', 'Loading…')}</p>}
        {report && <p className="text-xs text-muted">{t('docxReview.reviewed')}: {report.reviewed ?? '—'} · {t('docxReview.proposals')}: {report.findings.length} · {t('docxReview.unchanged')}: {report.unchanged ?? '—'} · {t('docxReview.skipped')}: {report.skipped_complex}</p>}
        {!!report?.failed_paragraphs?.length && <section className="border border-line rounded-lg p-3 space-y-2" role="status">
          <h3 className="text-sm font-medium">{t('docxReview.failed')}: {report.failed_paragraphs.length}</h3>
          {report.failed_paragraphs.slice(page * 20, (page + 1) * 20).map(paragraph => <details key={paragraph.paragraph_id} className="text-xs">
            <summary className="cursor-pointer">{paragraph.paragraph_id} · {t(`review.failure.${paragraph.failure_code || 'legacy'}`, paragraph.failure_code || '')} · {paragraph.reason}</summary>
            {paragraph.rejected_candidate !== undefined && <pre className="whitespace-pre-wrap break-words mt-2">{t('review.rejectedCandidate')}: {JSON.stringify(paragraph.rejected_candidate, null, 2)}</pre>}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-3 mt-2">
              <p className="whitespace-pre-wrap break-words">{paragraph.source}</p>
              <p className="whitespace-pre-wrap break-words">{paragraph.draft}</p>
            </div>
          </details>)}
        </section>}
        {report?.findings.slice(page * 20, (page + 1) * 20).map(finding => <section key={finding.id} className="border border-line rounded-lg p-3 space-y-2">
          <label className="flex gap-2 text-sm items-start"><input type="checkbox" disabled={busy} checked={selected.has(finding.id)} onChange={event => setSelected(previous => { const next = new Set(previous); if (event.target.checked) next.add(finding.id); else next.delete(finding.id); return next })} /><span>{report.kind === 'style_polish' ? t('selectiveStyle.title') : finding.issue_type}: {finding.reason}</span></label>
          {!!finding.evidence_ids?.length && <details className="text-xs"><summary>{t('retrospective.evidence')}</summary>{report.evidence?.filter(fact => finding.evidence_ids?.includes(fact.id)).map(fact => <div key={fact.id} className="mt-2 whitespace-pre-wrap break-words"><p>{fact.keywords.join(' / ')} · Chunk {fact.chunk_index + 1}, {fact.item_index + 1}</p><p>{fact.quote}</p><p className="text-muted">{JSON.stringify(fact.knowledge)}</p></div>)}</details>}
          {finding.style_warning && <p className="text-xs text-muted">{t('docxReview.styleWarning')}</p>}
          <div className="grid grid-cols-1 md:grid-cols-3 gap-3 text-sm">
            {(['source', 'draft', 'proposed'] as const).map(field => <div key={field} className="min-w-0"><h3 className="text-xs font-medium mb-1">{t(`docxReview.${field}`)}</h3><p className="whitespace-pre-wrap break-words" style={{ tabSize: 4 }}>{finding[field]}</p></div>)}
          </div>
        </section>)}
      </div>
      <div className="p-4 border-t border-line flex flex-wrap justify-end gap-3">
        {report && <>
          <button className="border border-line bg-surface-alt hover:bg-line disabled:opacity-40 rounded px-3 py-2" disabled={busy || !report.findings.length} onClick={() => setSelected(selected.size === report.findings.length ? new Set() : new Set(report.findings.map(f => f.id)))}>{t(selected.size === report.findings.length && selected.size > 0 ? 'review.clearAll' : 'review.selectAll')} ({report.findings.length})</button>
          <button aria-label={t('review.previousPage')} className="border border-line rounded px-3 py-2 hover:bg-line disabled:opacity-40" disabled={busy || page === 0} onClick={() => setPage(value => value - 1)}>‹</button>
          <span>{page + 1}/{Math.max(1, Math.ceil(Math.max(report.findings.length, report.failed_paragraphs?.length || 0) / 20))}</span>
          <button aria-label={t('review.nextPage')} className="border border-line rounded px-3 py-2 hover:bg-line disabled:opacity-40" disabled={busy || (page + 1) * 20 >= Math.max(report.findings.length, report.failed_paragraphs?.length || 0)} onClick={() => setPage(value => value + 1)}>›</button>
        </>}
        {report?.kind === 'style_polish' && ['awaiting_approval', 'applied'].includes(report.status) && !!report.failed_paragraphs?.length && <button disabled={busy} className="border border-line rounded px-3 py-2" onClick={async () => {
          setBusy(true); setError('')
          try { await onResumeStyle({ action: 'improve', memory_policy: 'keep', review_scope: 'style', prior_review_run_id: runId, retry_failed_review: true, knowledge_snapshot: report.knowledge_snapshot, chapter_indices: report.chapter_indices, rule_id: report.rule_id, tier: report.tier }); onClose() }
          catch (error) { setError(error instanceof Error ? error.message : String(error)) }
          finally { setBusy(false) }
        }}>{t('selectiveStyle.retryFailed')}</button>}
        {!!report?.failed_paragraphs?.length && !['retrospective', 'style_polish'].includes(report.kind || '') && <button disabled={busy} onClick={onRetry} className="border border-line rounded px-3 py-2">{t('docxReview.retry')}</button>}
        <button disabled={busy || !report} onClick={() => void apply([])} className="border border-line rounded px-3 py-2">{t('docxReview.reject')}</button>
        <button disabled={busy || !selected.size} onClick={() => void apply([...selected])} className="bg-accent text-accent-text rounded px-3 py-2">{t('docxReview.apply')} ({selected.size})</button>
      </div>
    </div>
  </div>
}

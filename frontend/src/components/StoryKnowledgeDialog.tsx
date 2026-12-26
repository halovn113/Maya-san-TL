import { useEffect, useRef, useState } from 'react'
import { useI18n } from '../hooks/useI18n'
import { getStoryKnowledge, startStoryKnowledge, pauseStoryKnowledge, confirmStoryKnowledge, type StoryPreview, type StoryClaim } from '../services/api'

export default function StoryKnowledgeDialog({ projectId, fileId, onClose }: { projectId: string; fileId: string; onClose: () => void }) {
  const { t } = useI18n()
  const [info, setInfo] = useState<StoryPreview | null>(null)
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)
  const [page, setPage] = useState(0)
  const [selected, setSelected] = useState<string[]>([])
  const [edits, setEdits] = useState<Record<string, { value: string; keywords: string[]; from_chunk: number | null; to_chunk: number | null }>>({})
  const [reviewMemory, setReviewMemory] = useState('')
  const box = useRef<HTMLDivElement>(null)
  const alive = useRef(true)
  useEffect(() => {
    alive.current = true
    const previous = document.activeElement as HTMLElement | null
    box.current?.querySelector<HTMLElement>('button')?.focus()
    let loading = false
    const refresh = async () => {
      if (loading) return
      loading = true
      try { const next = await getStoryKnowledge(projectId, fileId); if (alive.current) setInfo(next) }
      catch (error) { if (alive.current) setError(error instanceof Error ? error.message : String(error)) }
      finally { loading = false }
    }
    void refresh()
    const interval = setInterval(() => void refresh(), 5000)
    return () => { alive.current = false; clearInterval(interval); previous?.focus() }
  }, [projectId, fileId])
  useEffect(() => { setSelected([]); setEdits({}); setReviewMemory(''); setPage(0) }, [info?.run_id])
  const run = async (retry = false) => {
    if (!info) return
    setBusy(true); setError('')
    try {
      const estimate = await getStoryKnowledge(projectId, fileId, retry)
      if (!alive.current) return
      setInfo(estimate)
      const price = estimate.is_local ? 'LOCAL' : estimate.estimated_cost_upper_usd === null ? t('story.unknownCost') : `~$${estimate.estimated_cost_upper_usd.toFixed(4)}`
      if (!window.confirm(`${t('story.confirmCost')}\n${t('story.estimate')}: ${estimate.estimated_input_tokens.toLocaleString()} input / ${estimate.output_token_budget.toLocaleString()} output · ${price}`)) return
      await startStoryKnowledge(projectId, fileId, estimate.preview_token, retry)
      if (alive.current) { setSelected([]); setEdits({}); setReviewMemory(''); setInfo(await getStoryKnowledge(projectId, fileId)) }
    }
    catch (error) { if (alive.current) setError(error instanceof Error ? error.message : String(error)) }
    finally { if (alive.current) setBusy(false) }
  }
  const change = (claim: StoryClaim, field: 'value' | 'keywords' | 'from_chunk' | 'to_chunk', value: string | string[] | number | null) => {
    if (!reviewMemory && info) setReviewMemory(info.memory_snapshot)
    setEdits(previous => ({ ...previous, [claim.id]: { ...(previous[claim.id] || { value: claim.value, keywords: claim.keywords, from_chunk: claim.from_chunk, to_chunk: claim.to_chunk }), [field]: value } }))
  }
  const claims = info?.report?.claims || []
  return <div className="fixed inset-0 z-50 bg-black/50 p-4 flex items-center justify-center">
    <div ref={box} role="dialog" aria-modal="true" aria-labelledby="story-title" className="w-full max-w-4xl max-h-[90vh] flex flex-col rounded-xl bg-surface text-ink border border-line" onKeyDown={event => {
      if (event.key === 'Escape' && !busy) onClose()
      if (event.key === 'Tab') {
        const controls = Array.from(box.current?.querySelectorAll<HTMLElement>('button:not(:disabled), input:not(:disabled), textarea:not(:disabled)') || [])
        const first = controls[0], last = controls[controls.length - 1]
        if (event.shiftKey && document.activeElement === first) { event.preventDefault(); last?.focus() }
        else if (!event.shiftKey && document.activeElement === last) { event.preventDefault(); first?.focus() }
      }
    }}>
      <div className="p-4 border-b border-line flex justify-between gap-3"><h2 id="story-title">{t('story.title')}</h2><button disabled={busy} onClick={onClose}>{t('common.close', 'Close')}</button></div>
      <div className="p-4 overflow-y-auto space-y-3 text-sm">
        <p className="text-xs text-muted">{t('story.note')}</p>
        {error && <p role="alert" className="text-red-500">{error}</p>}
        {info && <>
          <p>{info.is_local ? 'LOCAL' : 'API'} · {info.provider} · {info.model}</p>
          <p>{t('story.estimate')}: {info.estimated_input_tokens.toLocaleString()} input · {info.output_token_budget.toLocaleString()} output budget · {info.is_local ? 'LOCAL' : info.estimated_cost_upper_usd === null ? t('story.unknownCost') : `~$${info.estimated_cost_upper_usd.toFixed(4)} (${info.pricing_status})`}</p>
          <p className="text-xs text-muted">{t('story.estimateNote')} ({info.estimated_requests} requests)</p>
          <p role="status">{info.report?.status || 'ready'} · {info.completed_batches}/{info.total_batches} batches · {t('story.claims')}: {claims.length} · {t('story.failures')}: {info.report?.failures.length || 0}</p>
          <p className="text-xs text-muted">{t('story.existing')}: {info.existing.dictionary_count} terms / {info.existing.character_count} characters</p>
          {!!info.existing.locked_terms.length && <details><summary>{t('story.locked')}</summary>{info.existing.locked_terms.map(term => <p key={term.source}>{term.source} → {term.target}</p>)}</details>}
          {!!info.existing.confirmed_claims.length && <details><summary>{t('story.confirmed')} ({info.existing.confirmed_claims.length})</summary>{info.existing.confirmed_claims.map(claim => <p key={claim.id} className="whitespace-pre-wrap text-xs py-1">{claim.subject}{claim.listener ? ` / ${claim.listener}` : ''} · Chunk {(claim.from_chunk ?? 0) + 1}–{(claim.to_chunk ?? 0) + 1}: {claim.value}</p>)}</details>}
          {claims.slice(page * 15, (page + 1) * 15).map(claim => {
            const edit = edits[claim.id] || claim
            return <section key={claim.id} className="border border-line rounded p-3 space-y-2">
              <label className="flex gap-2"><input type="checkbox" disabled={busy || info.active || claim.status === 'rejected'} checked={selected.includes(claim.id)} onChange={event => { if (!reviewMemory) setReviewMemory(info.memory_snapshot); setSelected(previous => event.target.checked ? [...previous, claim.id] : previous.filter(id => id !== claim.id)) }} /><span>{claim.kind}: {claim.subject}{claim.listener ? ` / ${claim.listener}` : ''} · {claim.status}</span></label>
              <textarea aria-label={t('story.value')} disabled={busy || info.active} maxLength={800} rows={2} className="w-full bg-surface border border-line rounded p-2" value={edit.value} onChange={event => change(claim, 'value', event.target.value)} />
              <label className="block">{t('story.keywords')}<input disabled={busy || info.active} maxLength={1608} className="w-full bg-surface border border-line rounded p-2" value={edit.keywords.join(';')} onChange={event => change(claim, 'keywords', event.target.value.split(';'))} /></label>
              <div className="flex flex-wrap gap-3">
                {(['from_chunk', 'to_chunk'] as const).map(field => <label key={field}>{t(field === 'from_chunk' ? 'story.from' : 'story.to')}<input type="number" min={1} max={info.total_chunks} disabled={busy || info.active} value={edit[field] === null ? '' : (edit[field] as number) + 1} className="ml-2 w-24 bg-surface border border-line rounded p-1" onChange={event => change(claim, field, event.target.value === '' ? null : Number(event.target.value) - 1)} /></label>)}
              </div>
              {claim.evidence.map((evidence, index) => <details key={index}><summary>{t('story.evidence')} · Chunk {evidence.chunk + 1} · {evidence.ref}</summary><blockquote className="whitespace-pre-wrap text-xs mt-2">{evidence.quote}</blockquote><p className="whitespace-pre-wrap text-xs text-muted mt-2">{evidence.passage}</p></details>)}
            </section>
          })}
        </>}
      </div>
      <div className="p-4 border-t border-line flex flex-wrap justify-end items-center gap-2">
        <button className="border border-line rounded px-3 py-2 disabled:opacity-40" disabled={page === 0} onClick={() => setPage(value => value - 1)}>‹</button><span>{page + 1}/{Math.max(1, Math.ceil(claims.length / 15))}</span><button className="border border-line rounded px-3 py-2 disabled:opacity-40" disabled={(page + 1) * 15 >= claims.length} onClick={() => setPage(value => value + 1)}>›</button>
        {info?.active ? <button disabled={busy} className="border border-line rounded px-3 py-2" onClick={async () => { setBusy(true); try { await pauseStoryKnowledge(projectId, fileId); if (alive.current) setInfo(await getStoryKnowledge(projectId, fileId)) } catch (error) { if (alive.current) setError(String(error)) } finally { if (alive.current) setBusy(false) } }}>{t('story.pause')}</button> : <button disabled={busy || !info} className="border border-line rounded px-3 py-2" onClick={() => void run()}>{t('story.start')}</button>}
        {!!info?.report?.failures.length && !info.active && <button disabled={busy} className="border border-line rounded px-3 py-2" onClick={() => void run(true)}>{t('story.retry')}</button>}
        <button disabled={busy || !info || info.active || info.report?.status !== 'completed' || !selected.length || selected.length > 200} className="border border-line rounded px-3 py-2 disabled:opacity-40" onClick={async () => {
          if (!info || !window.confirm(t('story.rejectConfirm'))) return
          setBusy(true); setError('')
          try {
            await confirmStoryKnowledge(projectId, fileId, { run_id: info.run_id, memory_snapshot: reviewMemory || info.memory_snapshot, selections: selected.map(id => ({ id, action: 'reject' })) })
            if (alive.current) { setSelected([]); setEdits({}); setReviewMemory(''); setInfo(await getStoryKnowledge(projectId, fileId)) }
          } catch (error) { if (alive.current) setError(error instanceof Error ? error.message : String(error)) }
          finally { if (alive.current) setBusy(false) }
        }}>{t('story.reject')}</button>
        <button disabled={busy || !info || info.active || info.report?.status !== 'completed' || !selected.length || selected.length > 200} className="bg-accent text-accent-text rounded px-3 py-2 disabled:opacity-40" onClick={async () => {
          if (!info?.report || !window.confirm(t('story.confirmKnowledge'))) return
          setBusy(true); setError('')
          try {
            await confirmStoryKnowledge(projectId, fileId, { run_id: info.run_id, memory_snapshot: reviewMemory || info.memory_snapshot, selections: selected.map(id => { const claim = claims.find(value => value.id === id)!; return { id, ...(edits[id] || { value: claim.value, keywords: claim.keywords, from_chunk: claim.from_chunk, to_chunk: claim.to_chunk }) } }) })
            if (alive.current) { setSelected([]); setEdits({}); setReviewMemory(''); setInfo(await getStoryKnowledge(projectId, fileId)) }
          } catch (error) { if (alive.current) setError(error instanceof Error ? error.message : String(error)) }
          finally { if (alive.current) setBusy(false) }
        }}>{t('story.apply')} ({selected.length})</button>
      </div>
    </div>
  </div>
}

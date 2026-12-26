import { useEffect, useState } from 'react'
import { useI18n } from '../hooks/useI18n'
import { getDocxParagraphPreview } from '../services/api'

export default function DocxParagraphPreview({ projectId, fileId }: { projectId: string; fileId: string }) {
  const { t } = useI18n()
  const [open, setOpen] = useState(false)
  const [paragraphs, setParagraphs] = useState<{ paragraph_id: string; source: string; draft: string; protected: boolean }[] | null>(null)
  const [error, setError] = useState('')
  useEffect(() => {
    let cancelled = false
    setParagraphs(null); setError('')
    if (open) getDocxParagraphPreview(projectId, fileId).then(result => { if (!cancelled) setParagraphs(result.paragraphs) }).catch(error => { if (!cancelled) setError(error.message) })
    return () => { cancelled = true }
  }, [open, projectId, fileId])
  return <details className="border border-line rounded-lg p-3 m-3 text-ink" onToggle={event => setOpen(event.currentTarget.open)}>
    <summary className="cursor-pointer text-sm">{t('docxReview.preview')}</summary>
    {error && <p role="alert" className="text-xs text-red-500">{error}</p>}
    {open && !paragraphs && !error && <p role="status">{t('common.loading', 'Loading…')}</p>}
    <div className="max-h-96 overflow-y-auto space-y-3 mt-3">
      {paragraphs?.map(paragraph => <div key={paragraph.paragraph_id} className="grid grid-cols-1 md:grid-cols-2 gap-3 border-b border-line pb-2">
        <p className="whitespace-pre-wrap break-words text-sm" style={{ tabSize: 4 }}>{paragraph.source}</p>
        <p className="whitespace-pre-wrap break-words text-sm" style={{ tabSize: 4 }}>{paragraph.draft}</p>
      </div>)}
    </div>
  </details>
}

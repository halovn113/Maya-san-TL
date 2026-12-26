/**
 * WebImportDialog — wizard 4 bước: URL → Preview Selector → Config → Run
 *
 * Allows users to import novel chapters directly from web URLs.
 * Uses backend httpx crawl (no AI), imports through the paste pipeline.
 */

import { useState, useEffect } from 'react'
import { crawlPreview, startCrawl, getCrawlStatus, type CrawlPreviewResult } from '../services/api'

interface Props {
  projectId: string
  show: boolean
  onClose: () => void
  onImported?: (fileId: string) => void
}

type Step = 'url' | 'preview' | 'config' | 'running'
const STEPS: Step[] = ['url', 'preview', 'config', 'running']

export default function WebImportDialog({ projectId, show, onClose, onImported }: Props) {
  const [step, setStep] = useState<Step>('url')
  const [url, setUrl] = useState('')
  const [contentSelector, setContentSelector] = useState('')
  const [nextSelector, setNextSelector] = useState('')
  const [count, setCount] = useState(10)
  const [delay, setDelay] = useState(1.5)
  const [preview, setPreview] = useState<CrawlPreviewResult | null>(null)
  const [previewLoading, setPreviewLoading] = useState(false)
  const [previewError, setPreviewError] = useState('')
  const [taskId, setTaskId] = useState('')
  const [progress, setProgress] = useState(0)
  const [total, setTotal] = useState(0)
  const [stepLabel, setStepLabel] = useState('')
  const [error, setError] = useState('')

  // Reset on open
  useEffect(() => {
    if (show) {
      setStep('url')
      setUrl('')
      setContentSelector('')
      setNextSelector('')
      setCount(10)
      setDelay(1.5)
      setPreview(null)
      setPreviewError('')
      setTaskId('')
      setError('')
    }
  }, [show])

  // Poll crawl progress
  useEffect(() => {
    if (!taskId || !show) return
    const interval = setInterval(async () => {
      try {
        const status = await getCrawlStatus(projectId, taskId)
        setProgress(status.progress || 0)
        setTotal(status.total || 0)
        setStepLabel(status.step || '')
        if (status.status === 'completed' && status.result?.file_id) {
          clearInterval(interval)
          setStep('url') // reset for next use
          onImported?.(status.result.file_id)
          onClose()
        } else if (status.status === 'failed') {
          clearInterval(interval)
          setError(status.error || 'Crawl failed')
          setStep('config') // go back to config to retry
        }
      } catch { /* ignore polling errors */ }
    }, 1000)
    return () => clearInterval(interval)
  }, [taskId, show, projectId, onImported, onClose])

  const handlePreview = async () => {
    if (!url.trim()) return
    setPreviewLoading(true)
    setPreviewError('')
    try {
      const result = await crawlPreview(projectId, {
        url: url.trim(),
        content_selector: contentSelector || undefined,
        next_selector: nextSelector || undefined,
      })
      setPreview(result)
      if (result.guessed?.content_selector && !contentSelector) {
        setContentSelector(result.guessed.content_selector)
      }
      if (result.guessed?.next_selector && !nextSelector) {
        setNextSelector(result.guessed.next_selector)
      }
      setStep('preview')
    } catch (e: any) {
      setPreviewError(e.message || 'Preview failed')
    } finally {
      setPreviewLoading(false)
    }
  }

  const handleRun = async () => {
    setError('')
    setStep('running')
    try {
      const result = await startCrawl(projectId, {
        url: url.trim(),
        content_selector: contentSelector || undefined,
        next_selector: nextSelector || undefined,
        count,
        delay,
      })
      setTaskId(result.task_id)
    } catch (e: any) {
      setError(e.message || 'Failed to start crawl')
      setStep('config')
    }
  }

  // ⚠️ Disclaimer: only for legally owned content
  const disclaimer = (
    <p className="text-[10px] text-muted/60 mt-1">
      Only use for content you have the right to read/translate personally.
    </p>
  )

  if (!show) return null

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <div className="bg-surface border border-line rounded-xl w-[560px] max-h-[85vh] overflow-y-auto p-6 shadow-2xl">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-lg font-semibold text-ink">Import from Web</h2>
          <button onClick={onClose} className="text-muted hover:text-ink/80 text-xl">&times;</button>
        </div>

        {/* ── Step indicator ── */}
        <div className="flex gap-1 mb-4">
          {['url', 'preview', 'config', 'running'].map((s, i) => (
            <div key={s}
              className={`flex-1 h-1 rounded transition-colors ${
                STEPS.indexOf(s as Step) <= STEPS.indexOf(step) ? 'bg-accent' : 'bg-line'
              }`}
            />
          ))}
        </div>

        {/* ── Step 1: URL ── */}
        {step === 'url' && (
          <div className="space-y-3">
            <div>
              <label className="block text-[10px] text-muted uppercase tracking-wider mb-1">Chapter URL</label>
              <input type="url" value={url} onChange={e => setUrl(e.target.value)}
                placeholder="https://example.com/novel/chapter-1"
                className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:border-accent"
                onKeyDown={e => e.key === 'Enter' && handlePreview()} />
            </div>

            <div className="text-xs text-muted space-y-1">
              <label className="flex items-center gap-2">
                <input type="checkbox" className="accent-accent" />
                Crawl Multiple Chapters
              </label>
            </div>

            {disclaimer}

            <div className="flex gap-2 pt-2">
              <button onClick={onClose} className="px-3 py-2 text-sm bg-surface-alt hover:bg-line border border-line rounded text-ink/80">
                Cancel
              </button>
              <button onClick={handlePreview} disabled={!url.trim() || previewLoading}
                className="flex-1 py-2 text-sm bg-accent hover:bg-accent disabled:opacity-50 text-white rounded font-medium">
                {previewLoading ? 'Loading...' : 'Detect Selectors'}
              </button>
            </div>
          </div>
        )}

        {/* ── Step 2: Preview + Selectors ── */}
        {step === 'preview' && (
          <div className="space-y-3">
            <div>
              <label className="block text-[10px] text-muted uppercase tracking-wider mb-1">Content Selector</label>
              <input type="text" value={contentSelector} onChange={e => setContentSelector(e.target.value)}
                placeholder="e.g. div.chapter-content"
                className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink font-mono focus:outline-none focus:border-accent" />
            </div>

            <div>
              <label className="block text-[10px] text-muted uppercase tracking-wider mb-1">Next Chapter Selector</label>
              <input type="text" value={nextSelector} onChange={e => setNextSelector(e.target.value)}
                placeholder="e.g. a.next-chapter"
                className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink font-mono focus:outline-none focus:border-accent" />
            </div>

            {preview && (
              <>
                <div className="p-3 bg-surface-alt border border-line rounded-lg">
                  <p className="text-xs font-medium text-ink mb-1">{preview.title || '(no title)'}</p>
                  <p className="text-[10px] text-muted mb-1">{preview.char_count} chars · {preview.next_url ? 'has next' : 'no next'}</p>
                  <pre className="text-[10px] text-ink/70 leading-relaxed whitespace-pre-wrap max-h-40 overflow-y-auto">
                    {preview.text_preview}
                  </pre>
                </div>
                {preview.next_url && <p className="text-[10px] text-emerald-400">Next chapter: {preview.next_url.slice(0, 80)}...</p>}
              </>
            )}

            {previewError && <p className="text-[10px] text-red-400">{previewError}</p>}

            <div className="flex gap-2 pt-2">
              <button onClick={() => setStep('url')} className="px-3 py-2 text-sm bg-surface-alt hover:bg-line border border-line rounded text-ink/80">
                Back
              </button>
              <button onClick={() => setStep('config')}
                className="flex-1 py-2 text-sm bg-accent hover:bg-accent text-white rounded font-medium">
                Continue to Config
              </button>
            </div>
          </div>
        )}

        {/* ── Step 3: Config ── */}
        {step === 'config' && (
          <div className="space-y-3">
            <div className="text-sm text-ink/80 mb-2">
              Crawling: <span className="text-ink font-medium">{url.slice(0, 60)}...</span>
            </div>

            <div className="grid grid-cols-2 gap-3">
              <div>
                <label className="block text-[10px] text-muted mb-1">Chapters to crawl</label>
                <input type="number" value={count} onChange={e => setCount(Number(e.target.value) || 1)}
                  min={1} max={200}
                  className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-sm text-ink focus:outline-none focus:border-accent" />
              </div>
              <div>
                <label className="block text-[10px] text-muted mb-1">Delay (seconds)</label>
                <input type="number" value={delay} onChange={e => setDelay(Number(e.target.value) || 1.5)}
                  min={0.5} max={30} step={0.5}
                  className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-sm text-ink focus:outline-none focus:border-accent" />
              </div>
            </div>

            <div>
              <label className="block text-[10px] text-muted mb-1">Import as</label>
              <select className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-sm text-ink">
                <option value="source">Source Content (to translate)</option>
                <option value="translated" disabled>Translated Content (coming soon)</option>
              </select>
            </div>

            {error && <p className="text-[10px] text-red-400">{error}</p>}

            <div className="flex gap-2 pt-2">
              <button onClick={() => setStep('preview')} className="px-3 py-2 text-sm bg-surface-alt hover:bg-line border border-line rounded text-ink/80">
                Back
              </button>
              <button onClick={handleRun}
                className="flex-1 py-2 text-sm bg-accent hover:bg-accent text-white rounded font-medium">
                Start Importing
              </button>
            </div>
          </div>
        )}

        {/* ── Step 4: Running ── */}
        {step === 'running' && (
          <div className="space-y-4 py-4">
            <p className="text-sm text-ink/80 text-center">Importing chapters...</p>

            <div className="w-full bg-surface-alt rounded-full h-2">
              <div className="bg-accent h-2 rounded-full transition-all duration-500"
                style={{ width: total > 0 ? `${Math.min(100, (progress / total) * 100)}%` : '5%' }} />
            </div>

            <p className="text-xs text-muted text-center">{stepLabel || 'Working...'}</p>
            {total > 0 && <p className="text-[10px] text-muted text-center">{progress}/{total} chapters</p>}

            {error && <p className="text-[10px] text-red-400 text-center">{error}</p>}
          </div>
        )}
      </div>
    </div>
  )
}

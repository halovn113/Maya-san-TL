/**
 * FastTranslatePanel — floating panel for bare AI translations.
 * No Director, no memory injection, no humanizer.
 * Warning banner always visible — user must know this is draft-quality.
 */

import { useState, useEffect, useRef } from 'react'
import { useI18n } from '../hooks/useI18n'
import { Icons } from './Icons'
import { fastTranslate } from '../services/api'

interface FastTranslatePanelProps {
  onClose: () => void
}

const SOURCE_LANGUAGES: { code: string; labelKey?: string; label?: string }[] = [
  { code: 'auto', labelKey: 'instantTranslate.auto' },
  { code: 'en', label: 'English' },
  { code: 'zh', label: '中文' },
  { code: 'ja', label: '日本語' },
  { code: 'ko', label: '한국어' },
]

const TARGET_LANGUAGES: { code: string; label: string }[] = [
  { code: 'vi', label: 'Tiếng Việt' },
  { code: 'en', label: 'English' },
  { code: 'zh', label: '中文' },
  { code: 'ja', label: '日本語' },
  { code: 'ko', label: '한국어' },
]

export function FastTranslatePanel({ onClose }: FastTranslatePanelProps) {
  const { t } = useI18n()
  const [sourceText, setSourceText] = useState('')
  const [result, setResult] = useState<{ translation: string; chunks_processed: number; latency_ms: number; provider: string } | null>(null)
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)
  const [sourceLang, setSourceLang] = useState('auto')
  const [targetLang, setTargetLang] = useState('vi')
  const fileInputRef = useRef<HTMLInputElement>(null)

  // Auto-translate on input (500ms debounce — slower than Instant since AI calls cost more)
  useEffect(() => {
    if (!sourceText.trim()) return
    const t = setTimeout(() => {
      if (!loading) doTranslate()
    }, 500)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sourceText, sourceLang, targetLang])

  const doTranslate = async () => {
    if (!sourceText.trim()) return
    setLoading(true)
    setError('')
    try {
      const res = await fastTranslate({
        text: sourceText,
        source_lang: sourceLang === 'auto' ? undefined : sourceLang,
        target_lang: targetLang,
      })
      setResult(res)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Translation failed')
    } finally {
      setLoading(false)
    }
  }

  const handleCopy = async () => {
    if (result?.translation) {
      try {
        await navigator.clipboard.writeText(result.translation)
      } catch { /* clipboard not available */ }
    }
  }

  const handleFileImport = () => {
    fileInputRef.current?.click()
  }

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return

    try {
      const text = await file.text()
      setSourceText(text)
    } catch (err) {
      setError(err instanceof Error ? err.message : 'Failed to read file')
    }
    // Reset so same file can be re-imported
    e.target.value = ''
  }

  return (

    <div className="fixed top-16 right-4 z-50 w-96 max-w-[calc(100vw-2rem)] bg-surface border border-line rounded-xl shadow-2xl flex flex-col overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-line">
        <div className="flex items-center gap-2 text-ink font-medium text-sm">
          <Icons.Zap size={16} className="text-blue-400" />
          <span>{t('fastTranslate.title', 'Fast Translate')}</span>
        </div>
        <button
          onClick={onClose}
          className="p-1 rounded-md text-muted hover:text-ink hover:bg-surface-alt transition-colors"
          title={t('common.close', 'Close')}
          aria-label={t('common.close', 'Close')}
        >
          <Icons.X size={14} />
        </button>
      </div>

      {/* Warning banner — always visible, not dismissible */}
      <div className="mx-4 mt-3 px-3 py-2 text-xs text-ink bg-surface-alt border border-line rounded-lg">
        <div className="flex items-start gap-1.5">
          <Icons.AlertTriangle size={14} className="mt-0.5 shrink-0 text-amber-400" />
          <span>{t('fastTranslate.warning', 'AI quick translation — no memory or quality editing. Results are acceptable for draft purposes.')}</span>
        </div>
      </div>

      {/* Language selectors */}
      <div className="px-4 pt-3 pb-2 flex items-center gap-2 text-xs">
        {/* Source language */}
        <div className="relative flex-1">
          <select
            value={sourceLang}
            onChange={(e) => setSourceLang(e.target.value)}
            className="w-full appearance-none bg-surface-alt border border-line rounded-lg px-2.5 py-1.5 pr-7 text-ink text-xs focus:outline-none focus:border-accent cursor-pointer"
          >
            {SOURCE_LANGUAGES.map((lang) => (
              <option key={lang.code} value={lang.code}>
                {lang.labelKey ? t(lang.labelKey) : lang.label}
              </option>
            ))}
          </select>
          <span className="absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none text-muted">
            <Icons.ChevronDown size={12} />
          </span>
        </div>

        <span className="text-muted shrink-0">→</span>

        {/* Target language */}
        <div className="relative flex-1">
          <select
            value={targetLang}
            onChange={(e) => setTargetLang(e.target.value)}
            className="w-full appearance-none bg-surface-alt border border-line rounded-lg px-2.5 py-1.5 pr-7 text-accent font-medium text-xs focus:outline-none focus:border-accent cursor-pointer"
          >
            {TARGET_LANGUAGES.map((lang) => (
              <option key={lang.code} value={lang.code}>
                {lang.label}
              </option>
            ))}
          </select>
          <span className="absolute right-2 top-1/2 -translate-y-1/2 pointer-events-none text-muted">
            <Icons.ChevronDown size={12} />
          </span>
        </div>
      </div>

      {/* Source text area */}
      <div className="px-4 pb-2">
        <textarea
          value={sourceText}
          onChange={(e) => setSourceText(e.target.value)}
          placeholder={t('fastTranslate.placeholder', 'Paste text or import a file...')}
          rows={4}
          className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink placeholder:text-muted/60 focus:outline-none focus:border-accent resize-none"
        />
      </div>

      {/* Import file + Translate button */}
      <div className="px-4 pb-3 flex items-center gap-2">
        <button
          onClick={handleFileImport}
          className="flex items-center gap-1.5 px-3 py-1.5 text-xs text-muted bg-surface-alt border border-line rounded-lg hover:text-ink hover:border-muted/50 transition-colors"
        >
          <Icons.Upload size={14} />
          <span>{t('fastTranslate.importFile', 'Import File')}</span>
        </button>
        <input
          ref={fileInputRef}
          type="file"
          accept=".txt,.md,.srt,.vtt"
          onChange={handleFileChange}
          className="hidden"
        />

        <button
          onClick={doTranslate}
          disabled={loading || !sourceText.trim()}
          className="flex items-center gap-1.5 px-4 py-1.5 text-xs font-medium bg-blue-500 text-white rounded-lg hover:bg-blue-600 disabled:opacity-40 disabled:cursor-not-allowed transition-colors ml-auto"
        >
          {loading ? (
            <Icons.Loader size={14} />
          ) : (
            <Icons.Zap size={14} />
          )}
          <span>{t('fastTranslate.translate', 'Fast Translate')}</span>
        </button>
      </div>

      {/* Result */}
      {result && (
        <div className="mx-4 mb-3 rounded-lg border border-line bg-surface-alt/50">
          <div className="px-3 py-2 text-sm text-ink whitespace-pre-wrap break-words min-h-[2rem] max-h-48 overflow-y-auto">
            {result.translation}
          </div>
          <div className="flex items-center justify-between px-3 py-1.5 border-t border-line">
            <button
              onClick={handleCopy}
              className="flex items-center gap-1 text-[11px] text-muted hover:text-ink transition-colors"
              title={t('instantTranslate.copy', 'Copy')}
            >
              <Icons.Copy size={12} />
              <span>{t('instantTranslate.copy', 'Copy')}</span>
            </button>
            <span className="text-[11px] text-muted/70">
              {result.provider}
              {' · '}
              {result.latency_ms}ms
              {' · '}
              {result.chunks_processed} chunk{result.chunks_processed !== 1 ? 's' : ''}
            </span>
          </div>
        </div>
      )}

      {/* Error */}
      {error && (
        <div className="mx-4 mb-3 px-3 py-2 text-xs text-red-400 bg-surface-alt border border-line rounded-lg">
          {error}
        </div>
      )}
    </div>
  )
}

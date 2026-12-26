/**
 * InstantTranslatePanel — floating always-on panel for quick inline translations.
 * Pure MT only — no AI. User pastes text, picks source language, and translates.
 */

import { useState, useEffect } from 'react'
import { useI18n } from '../hooks/useI18n'
import { Icons } from './Icons'
import { instantTranslate } from '../services/api'

interface InstantTranslatePanelProps {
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

const BACKEND_LABELS: Record<string, string> = {
  nllb: 'instantTranslate.backend.nllb',
  google: 'instantTranslate.backend.google',
  vietphrase: 'instantTranslate.backend.vietphrase',
  ai: 'instantTranslate.backend.ai',
}

export function InstantTranslatePanel({ onClose }: InstantTranslatePanelProps) {
  const { t } = useI18n()
  const [sourceText, setSourceText] = useState('')
  const [result, setResult] = useState<{ translation: string; backend: string; latency_ms: number } | null>(null)
  const [error, setError] = useState('')
  const [sourceLang, setSourceLang] = useState('auto')
  const [targetLang, setTargetLang] = useState('vi')
  const [loading, setLoading] = useState(false)

  // Auto-translate on input (300ms debounce)
  useEffect(() => {
    if (!sourceText.trim()) return
    const t = setTimeout(() => {
      if (!loading) doTranslate()
    }, 300)
    return () => clearTimeout(t)
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sourceText, sourceLang, targetLang])

  const doTranslate = async () => {
    if (!sourceText.trim()) return
    setLoading(true)
    setError('')
    try {
      const res = await instantTranslate({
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

  return (
    <div className="fixed top-16 right-4 z-50 w-96 max-w-[calc(100vw-2rem)] bg-surface border border-line rounded-xl shadow-2xl flex flex-col overflow-hidden">
      {/* Header */}
      <div className="flex items-center justify-between px-4 py-3 border-b border-line">
        <div className="flex items-center gap-2 text-ink font-medium text-sm">
          <Icons.Zap size={16} className="text-amber-400" />
          <span>{t('instantTranslate.title', 'Instant Translate')}</span>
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
            className="w-full appearance-none bg-surface-alt border border-line rounded-lg px-2.5 py-1.5 pr-7 text-ink text-xs focus:outline-none focus:border-accent cursor-pointer"
          >
            {TARGET_LANGUAGES.map((lang) => (
              <option key={lang.code} value={lang.code}>{lang.label}</option>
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
          placeholder={t('instantTranslate.placeholder', 'Paste or type text...')}
          rows={4}
          className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink placeholder:text-muted/60 focus:outline-none focus:border-accent resize-none"
        />
      </div>

      {/* Translate button + Quality toggle */}
      <div className="px-4 pb-3 flex items-center gap-3">
        <button
          onClick={doTranslate}
          disabled={loading || !sourceText.trim()}
          className="flex items-center gap-1.5 px-4 py-1.5 text-xs font-medium bg-accent text-white rounded-lg hover:bg-accent/90 disabled:opacity-40 disabled:cursor-not-allowed transition-colors"
        >
          {loading ? (
            <Icons.Loader size={14} />
          ) : (
            <Icons.Zap size={14} />
          )}
          <span>{t('instantTranslate.translate', 'Translate')}</span>
        </button>

        <div className="text-[10px] text-muted/70">
          {t('instantTranslate.pureMtNotice', 'Instant uses MT only. For AI draft, use Fast Translate.')}
        </div>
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
              {t(BACKEND_LABELS[result.backend] || result.backend, result.backend)}
              {' · '}
              {result.latency_ms}ms
            </span>
          </div>
        </div>
      )}

      {error && (
        <div className="mx-4 mb-3 px-3 py-2 text-xs text-red-400 bg-surface-alt border border-line rounded-lg">
          {error}
        </div>
      )}
    </div>
  )
}

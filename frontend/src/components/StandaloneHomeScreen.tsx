/**
 * StandaloneHomeScreen — Landing screen for quick translation + project gallery.
 *
 * Wired directly to /api/instant-translate (Instant) and /api/fast-translate (Fast / AI),
 * with file import (.txt/.md/.srt) and live output preview.
 */

import { useRef, useState } from 'react'
import { useI18n } from '../hooks/useI18n'
import { useAppStore } from '../stores/app'
import { getDesktopAdapter } from '../adapters/desktop'
import { Icons } from './Icons'
import { MayaChan, type MayaMood } from './Characters'
import { Button, Card } from './ui'
import ProjectFeed from './ProjectFeed'
import { instantTranslate, fastTranslate, ocrImage } from '../services/api'

interface StandaloneHomeScreenProps {
  onTranslate: (text: string, mode: string, sourceLang: string, targetLang: string) => void
}

const SOURCE_LANGUAGES: { code: string; label: string }[] = [
  { code: 'auto', label: 'Auto-detect' },
  { code: 'zh', label: '简体中文' },
  { code: 'en', label: 'English' },
  { code: 'ja', label: '日本語' },
  { code: 'ko', label: '한국어' },
]

const TARGET_LANGUAGES: { code: string; label: string }[] = [
  { code: 'vi', label: 'Tiếng Việt' },
  { code: 'en', label: 'English' },
  { code: 'zh', label: '简体中文' },
  { code: 'ja', label: '日本語' },
  { code: 'ko', label: '한국어' },
]

const MODES: {
  id: 'instant' | 'fast' | 'ai'
  i18nKey: string
  fallback: string
  descKey: string
  descFallback: string
  Icon: (props?: Record<string, unknown>) => React.ReactNode
  iconClass: string
}[] = [
  { id: 'instant', i18nKey: 'session.instantTab', fallback: 'Instant (0đ)', descKey: 'session.instantDesc', descFallback: 'Offline MT', Icon: Icons.Zap, iconClass: 'text-amber-500' },
  { id: 'fast', i18nKey: 'session.fastTab', fallback: 'Quick AI', descKey: 'session.fastDesc', descFallback: 'Fast 1-pass LLM', Icon: Icons.Sparkles, iconClass: 'text-blue-500' },
  { id: 'ai', i18nKey: 'session.aiTab', fallback: 'Story AI', descKey: 'session.aiDesc', descFallback: 'Context-aware prose', Icon: Icons.Brain, iconClass: 'text-accent' },
]

export function StandaloneHomeScreen({ onTranslate }: StandaloneHomeScreenProps) {
  const { t } = useI18n()
  const backendStatus = useAppStore((s) => s.backendStatus)
  const setActiveView = useAppStore((s) => s.setActiveView)
  const [mode, setMode] = useState<'instant' | 'fast' | 'ai'>('instant')
  const [sourceLang, setSourceLang] = useState('auto')
  const [targetLang, setTargetLang] = useState('vi')
  const [text, setText] = useState('')
  const [output, setOutput] = useState('')
  const [meta, setMeta] = useState<{ provider: string; latencyMs: number } | null>(null)
  const [loading, setLoading] = useState(false)
  const [ocrLoading, setOcrLoading] = useState(false)
  const [ocrPreview, setOcrPreview] = useState<{ dataUrl: string; engine: string; chars: number; latencyMs: number } | null>(null)
  const [dragActive, setDragActive] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [copied, setCopied] = useState(false)
  const fileInputRef = useRef<HTMLInputElement>(null)
  const imageInputRef = useRef<HTMLInputElement>(null)

  const isMissingApiError = Boolean(
    error && /api.?key|401|403|unauthorized|not configured|no provider|invalid_api_key/i.test(error)
  )

  const mayaMood: MayaMood =
    backendStatus === 'disconnected'
      ? 'offline'
      : isMissingApiError
        ? 'scold'
        : error
          ? 'error'
          : ocrLoading
            ? 'reading'
            : loading
              ? 'working'
              : output && (output.length >= 600 || ocrPreview !== null)
                ? 'celebrate'
                : output
                  ? 'happy'
                  : 'idle'

  const mayaQuote =
    mayaMood === 'offline'
      ? t('maya.homeOffline', '“Mất kết nối backend rồi… kiểm tra lại server giúp senpai nha~”')
      : mayaMood === 'scold'
        ? t('maya.homeScold', '“Ơ kìa, chưa nhập API key hay cấu hình AI sai rồi kìa! Mở AI Providers chỉnh lại nhé~”')
        : mayaMood === 'error'
          ? t('maya.homeError', '“Ối, gặp trục trặc rồi! Thử lại hoặc chuyển sang Instant (0đ) xem sao~”')
          : mayaMood === 'reading'
            ? t('maya.homeReading', '“Đang đọc chữ trong ảnh chụp… đợi senpai một giây nhé~”')
            : mayaMood === 'working'
              ? t('maya.homeWorking', '“Đang dịch nghiêm túc, đừng làm phiền senpai nha~”')
              : mayaMood === 'celebrate'
                ? t('maya.homeCelebrate', '“Xong xuôi mượt mà! Senpai đỉnh chưa nào~”')
                : mayaMood === 'happy'
                  ? t('maya.homeHappy', '“Dịch xong rồi đây, kiểm tra thử xem nhé~”')
                  : t('home.heroSubtitle', '“Nào, có truyện, sub, game hay ảnh chụp (Ctrl+V) muốn dịch thì đưa đây cho senpai xử lý gọn gàng cho~”')

  const runTranslate = async (sourceText: string) => {
    const trimmed = sourceText.trim()
    if (!trimmed || loading) return
    setLoading(true)
    setError(null)
    setCopied(false)
    try {
      onTranslate(trimmed, mode, sourceLang, targetLang)
      if (mode === 'instant') {
        const res = await instantTranslate({
          text: trimmed,
          source_lang: sourceLang === 'auto' ? undefined : sourceLang,
          target_lang: targetLang,
        })
        setOutput(res.translation || '')
        setMeta({ provider: res.backend || 'instant-mt', latencyMs: res.latency_ms ?? 0 })
      } else {
        const res = await fastTranslate({
          text: trimmed,
          source_lang: sourceLang === 'auto' ? undefined : sourceLang,
          target_lang: targetLang,
        })
        setOutput(res.translation || '')
        setMeta({ provider: res.provider || 'ai', latencyMs: res.latency_ms ?? 0 })
      }
    } catch (e: any) {
      const raw = e?.message || 'Translation failed'
      try {
        const parsed = JSON.parse(raw)
        setError(parsed.detail || raw)
      } catch {
        setError(raw)
      }
    } finally {
      setLoading(false)
    }
  }

  const handleTranslate = () => runTranslate(text)

  const processImageFile = (file: File) => {
    if (!file.type.startsWith('image/')) return
    setError(null)
    setOcrLoading(true)
    const reader = new FileReader()
    reader.onload = async () => {
      const dataUrl = String(reader.result || '')
      if (!dataUrl) {
        setOcrLoading(false)
        setError('Could not read image data')
        return
      }
      try {
        const res = await ocrImage(dataUrl, file.name || 'clipboard.png')
        setOcrPreview({
          dataUrl,
          engine: res.engine,
          chars: res.char_count,
          latencyMs: res.latency_ms,
        })
        if (!res.text) {
          setError(
            res.engine === 'none'
              ? 'No OCR engine available on this system.'
              : `No readable text detected in the image (${res.engine}).`
          )
          return
        }
        setText(res.text)
        void runTranslate(res.text)
      } catch (err: any) {
        setError(err?.message || 'OCR failed')
      } finally {
        setOcrLoading(false)
      }
    }
    reader.onerror = () => {
      setOcrLoading(false)
      setError('Could not read image file')
    }
    reader.readAsDataURL(file)
  }

  const handlePaste = (e: React.ClipboardEvent) => {
    const items = e.clipboardData?.items
    if (!items) return
    for (let i = 0; i < items.length; i++) {
      const item = items[i]
      if (item.type.startsWith('image/')) {
        const file = item.getAsFile()
        if (file) {
          e.preventDefault()
          processImageFile(file)
          return
        }
      }
    }
  }

  const handleDrop = (e: React.DragEvent) => {
    e.preventDefault()
    setDragActive(false)
    const file = e.dataTransfer?.files?.[0]
    if (!file) return
    if (file.type.startsWith('image/')) {
      processImageFile(file)
      return
    }
    file.text().then((content) => {
      setText(content.slice(0, 50000))
      setOcrPreview(null)
      setError(null)
    }).catch((err) => setError(err?.message || 'Could not read file'))
  }

  const handleFileChange = async (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0]
    if (!file) return
    try {
      if (file.type.startsWith('image/')) {
        processImageFile(file)
      } else {
        const content = await file.text()
        setText(content.slice(0, 50000))
        setOcrPreview(null)
        setError(null)
      }
    } catch (err: any) {
      setError(err?.message || 'Could not read file')
    } finally {
      e.target.value = ''
    }
  }

  const handleCopy = () => {
    if (!output) return
    navigator.clipboard?.writeText(output).then(() => {
      setCopied(true)
      setTimeout(() => setCopied(false), 1800)
    }).catch(() => {})
  }

  return (
    <div className="flex-1 overflow-y-auto">
    <div className="flex flex-col gap-8 p-6 md:p-8 max-w-6xl mx-auto w-full">
      {/* Editorial Hero Banner + Quick Translate Studio */}
      <div className="space-y-4">
        <div className="relative overflow-hidden rounded-2xl border border-line bg-surface px-6 py-6 md:px-8 md:py-7 shadow-2xs">
          <img
            src="/assets/studio-hero.svg"
            alt=""
            aria-hidden="true"
            className="pointer-events-none select-none absolute inset-0 w-full h-full object-cover object-right opacity-90 dark:opacity-40"
            onError={(e) => { (e.currentTarget as HTMLImageElement).style.display = 'none' }}
          />
          <div className="pointer-events-none absolute inset-0 bg-gradient-to-r from-paper via-paper/85 to-transparent" />
          <div className="relative z-10 flex items-center justify-between gap-6">
            <div className="max-w-xl space-y-1.5">
              <p className="text-[11px] uppercase tracking-[0.18em] text-accent font-semibold">
                {t('home.studioTag', 'Maya-san TL · Translation Studio')}
              </p>
              <h2 className="text-2xl md:text-3xl font-display font-semibold text-ink tracking-tight">
                {t('home.heroTitle', 'Quick Translate & Project Library')}
              </h2>
              <p className="text-xs md:text-sm text-muted leading-relaxed">
                {mayaQuote}
              </p>
            </div>
            <div className="hidden sm:flex flex-col items-center shrink-0">
              <MayaChan size={112} mood={mayaMood} />
            </div>
          </div>
        </div>

        <Card className="overflow-hidden shadow-sm">
          {/* Mode Selector + Language Pair */}
          <div className="flex flex-wrap items-center justify-between gap-3 border-b border-line px-4 bg-surface/50">
            <div className="flex">
              {MODES.map((m) => {
                const Icon = m.Icon
                const active = mode === m.id
                return (
                  <button
                    key={m.id}
                    onClick={() => setMode(m.id)}
                    className={`flex items-center gap-2 px-4 py-3 text-xs font-medium transition-colors border-b-2 -mb-px ${
                      active
                        ? 'border-accent text-ink bg-surface-alt/70'
                        : 'border-transparent text-muted hover:text-ink'
                    }`}
                  >
                    <Icon size={14} className={m.iconClass} />
                    <span>{t(m.i18nKey, m.fallback)}</span>
                  </button>
                )
              })}
            </div>

            <div className="flex items-center gap-2 py-2">
              <select
                value={sourceLang}
                onChange={(e) => setSourceLang(e.target.value)}
                aria-label="Source language"
                className="px-2.5 py-1 rounded-lg bg-surface-alt border border-line text-xs text-ink outline-none focus:border-accent transition-colors"
              >
                {SOURCE_LANGUAGES.map((l) => (
                  <option key={l.code} value={l.code}>
                    {l.label}
                  </option>
                ))}
              </select>

              <Icons.ArrowRight size={13} className="text-muted shrink-0" />

              <select
                value={targetLang}
                onChange={(e) => setTargetLang(e.target.value)}
                aria-label="Target language"
                className="px-2.5 py-1 rounded-lg bg-surface-alt border border-line text-xs text-accent font-medium outline-none focus:border-accent transition-colors"
              >
                {TARGET_LANGUAGES.map((l) => (
                  <option key={l.code} value={l.code}>
                    {l.label}
                  </option>
                ))}
              </select>
            </div>
          </div>

          {/* Dual Pane Source / Output */}
          <div className="grid grid-cols-1 lg:grid-cols-2 divide-y lg:divide-y-0 lg:divide-x divide-line">
            <div
              className={`p-4 flex flex-col gap-2 transition-colors ${dragActive ? 'bg-accent/5 ring-2 ring-inset ring-accent/40' : ''}`}
              onPaste={handlePaste}
              onDragOver={(e) => { e.preventDefault(); setDragActive(true) }}
              onDragLeave={() => setDragActive(false)}
              onDrop={handleDrop}
            >
              {ocrPreview && (
                <div className="flex items-center gap-2.5 p-2 rounded-lg bg-surface-alt/80 border border-line/80">
                  <img
                    src={ocrPreview.dataUrl}
                    alt="OCR screenshot preview"
                    className="w-12 h-12 rounded object-cover border border-line shrink-0"
                  />
                  <div className="min-w-0 flex-1 text-[11px]">
                    <div className="font-medium text-ink truncate">
                      {t('session.ocrExtracted', 'OCR extracted from image')}
                    </div>
                    <div className="text-muted">
                      {ocrPreview.engine} · {ocrPreview.chars} {t('common.chars', 'chars')} · {ocrPreview.latencyMs}ms
                    </div>
                  </div>
                  <button
                    onClick={() => setOcrPreview(null)}
                    className="p-1 text-muted hover:text-ink rounded"
                    title={t('common.clear', 'Clear')}
                  >
                    <Icons.X size={13} />
                  </button>
                </div>
              )}

              <textarea
                value={text}
                onChange={(e) => setText(e.target.value)}
                onKeyDown={(e) => {
                  if ((e.ctrlKey || e.metaKey) && e.key === 'Enter') {
                    e.preventDefault()
                    void handleTranslate()
                  }
                }}
                placeholder={
                  ocrLoading
                    ? t('session.ocrRunning', 'Reading text from image (OCR)...')
                    : t('session.pastePlaceholder', 'Paste text or Ctrl+V a screenshot to OCR & translate... (Ctrl+Enter to translate)')
                }
                rows={5}
                className="w-full min-h-[140px] bg-transparent text-sm leading-relaxed placeholder:text-muted/50 text-ink outline-none resize-none"
              />
              <div className="flex flex-wrap items-center justify-between gap-2 pt-2 border-t border-line/60">
                <div className="flex items-center gap-2">
                  <input
                    ref={fileInputRef}
                    type="file"
                    accept=".txt,.md,.srt,.vtt,.ass"
                    onChange={handleFileChange}
                    className="hidden"
                  />
                  <input
                    ref={imageInputRef}
                    type="file"
                    accept="image/png,image/jpeg,image/webp,image/bmp"
                    onChange={handleFileChange}
                    className="hidden"
                  />
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => fileInputRef.current?.click()}
                  >
                    <Icons.Upload size={14} />
                    {t('session.importFile', 'Import file')}
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={() => imageInputRef.current?.click()}
                    disabled={ocrLoading}
                    title={t('session.ocrImageHint', 'Pick an image or press Ctrl+V anywhere here to OCR & translate')}
                  >
                    {ocrLoading ? <Icons.Loader size={14} /> : <Icons.File size={14} />}
                    {ocrLoading ? t('session.ocrBusy', 'OCR...') : t('session.ocrImage', 'OCR Image')}
                  </Button>
                  <Button
                    variant="secondary"
                    size="sm"
                    onClick={async () => {
                      const ok = await getDesktopAdapter().openLiveOverlay()
                      if (!ok) {
                        setError('Live Overlay OCR requires the Desktop app (Electron / Tauri). In browser mode, press Ctrl+V to paste a screenshot instead!')
                      }
                    }}
                    title={t('session.liveOverlayHint', 'Open translucent always-on-top Live Screen OCR Overlay for games & apps')}
                  >
                    <Icons.Layers size={14} />
                    {t('session.liveOverlay', 'Live Overlay')}
                  </Button>
                  {(text || ocrPreview) && (
                    <button
                      onClick={() => { setText(''); setOutput(''); setOcrPreview(null); setError(null); setMeta(null) }}
                      className="text-xs text-muted hover:text-ink px-2 py-1 rounded transition-colors"
                    >
                      {t('common.clear', 'Clear')}
                    </button>
                  )}
                </div>

                <Button
                  variant="primary"
                  size="sm"
                  onClick={() => void handleTranslate()}
                  disabled={!text.trim() || loading || ocrLoading}
                >
                  {loading ? <Icons.Loader size={14} /> : <Icons.Sparkles size={14} />}
                  {loading ? t('common.translating', 'Translating...') : t('session.translate', 'Translate')}
                </Button>
              </div>
            </div>

            <div className="p-4 flex flex-col justify-between bg-surface/35 min-h-[180px]">
              {error ? (
                <div className="rounded-lg border border-red-500/30 bg-red-500/10 p-3 flex items-start gap-3 text-xs text-red-400 leading-relaxed">
                  <MayaChan size={44} mood={isMissingApiError ? 'scold' : 'error'} />
                  <div className="space-y-1.5 min-w-0 flex-1">
                    <div>{error}</div>
                    {isMissingApiError && (
                      <button
                        onClick={() => setActiveView('providers')}
                        className="inline-flex items-center gap-1 px-2.5 py-1 rounded-md bg-accent text-white text-[11px] font-medium hover:bg-accent-hover transition-colors"
                      >
                        <Icons.Plug size={12} />
                        {t('sidebar.providers', 'AI Providers')}
                      </button>
                    )}
                  </div>
                </div>
              ) : output ? (
                <div className="text-sm leading-relaxed text-ink whitespace-pre-wrap font-serif">
                  {output}
                </div>
              ) : (
                <div className="flex-1 flex flex-col items-center justify-center text-center text-muted/60 py-6">
                  <Icons.Sparkles size={20} className="mb-2 opacity-50" />
                  <p className="text-xs">{t('session.outputPlaceholder', 'Translation output will appear here')}</p>
                </div>
              )}

              <div className="flex items-center justify-between pt-2 mt-2 border-t border-line/60 text-[11px] text-muted">
                <span>
                  {meta ? `${meta.provider} · ${meta.latencyMs}ms` : `${text.length} ${t('common.chars', 'chars')}`}
                </span>
                {output && (
                  <button
                    onClick={handleCopy}
                    className="flex items-center gap-1 text-xs text-accent hover:underline"
                  >
                    {copied ? <Icons.Check size={12} /> : <Icons.Copy size={12} />}
                    {copied ? t('common.copied', 'Copied') : t('common.copy', 'Copy')}
                  </button>
                )}
              </div>
            </div>
          </div>
        </Card>
      </div>

      {/* Project Feed */}
      <ProjectFeed />
    </div>
    </div>
  )
}

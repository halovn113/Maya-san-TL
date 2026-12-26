/**
 * SubtitleAlignDialog — Graft Source Dialogue onto Reference Timing.
 *
 * Two file dropzones (source + reference), strategy selector,
 * auto-align on both files selected, preview table, download result.
 */
import { useState, useEffect, useCallback } from 'react'
import { useI18n } from '../hooks/useI18n'
import { Icons } from './Icons'
import { subtitleAlign } from '../services/api'

interface AlignEntry {
  index: number
  start: string
  end: string
  text: string
}

interface AlignResult {
  entries: AlignEntry[]
  warnings: string[]
  strategy: string
  source_count: number
  ref_count: number
  count_matched: boolean
  output_content: string
  output_filename: string
}

const ALLOWED_EXTS = ['.srt', '.ass', '.ssa', '.vtt']

function extOk(name: string): boolean {
  const ext = name.slice(name.lastIndexOf('.')).toLowerCase()
  return ALLOWED_EXTS.includes(ext)
}

function formatExts(): string {
  return ALLOWED_EXTS.join(', ')
}

export function SubtitleAlignDialog({ onClose }: { onClose: () => void }) {
  const { t } = useI18n()

  const [sourceFile, setSourceFile] = useState<File | null>(null)
  const [refFile, setRefFile] = useState<File | null>(null)
  const [strategy, setStrategy] = useState<'sequential' | 'ai'>('sequential')
  const [result, setResult] = useState<AlignResult | null>(null)
  const [loading, setLoading] = useState(false)
  const [error, setError] = useState<string | null>(null)
  const [crossLanguages, setCrossLanguages] = useState(false)
  const [showCostWarning, setShowCostWarning] = useState(false)

  const canAlign = sourceFile && refFile && !loading

  // Auto-align with sequential when both files are first selected
  useEffect(() => {
    if (sourceFile && refFile && !result && !loading) {
      doAlign('sequential')
    }
    // Only auto-align on file selection changes
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [sourceFile, refFile])

  // Auto-align when both files are selected
  const doAlign = useCallback(async (strat: 'sequential' | 'ai') => {
    if (!sourceFile || !refFile) return
    setLoading(true)
    setError(null)
    setResult(null)
    setShowCostWarning(false)
    try {
      const res = await subtitleAlign({
        sourceFile,
        refFile,
        strategy: strat,
        cross_languages: crossLanguages,
      })
      setResult(res)
    } catch (e: any) {
      setError(e.message || 'Alignment failed')
    } finally {
      setLoading(false)
    }
  }, [sourceFile, refFile, crossLanguages])

  // Auto-align on both files selected (sequential only)
  // AI mode requires explicit confirmation after cost warning
  const triggerAlign = (strat: 'sequential' | 'ai') => {
    if (strat === 'ai') {
      // Show cost estimate warning first
      const estTokens = ((sourceFile ? 25 : 0) + (refFile ? 25 : 0)) * 500  // rough for 500-line avg
      setShowCostWarning(true)
      return
    }
    doAlign(strat)
  }

  const handleConfirmAi = () => {
    setShowCostWarning(false)
    doAlign('ai')
  }

  const handleStrategyChange = (newStrat: 'sequential' | 'ai') => {
    setStrategy(newStrat)
    if (result) {
      // Re-run with new strategy
      setResult(null)
      triggerAlign(newStrat)
    }
  }

  const handleSourceDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    const f = e.dataTransfer.files[0]
    if (f && extOk(f.name)) {
      setSourceFile(f)
      setResult(null)
    }
  }, [])

  const handleRefDrop = useCallback((e: React.DragEvent) => {
    e.preventDefault()
    const f = e.dataTransfer.files[0]
    if (f && extOk(f.name)) {
      setRefFile(f)
      setResult(null)
    }
  }, [])

  const handleSourceBrowse = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (f) {
      if (!extOk(f.name)) {
        setError(`Unsupported format. Accepted: ${formatExts()}`)
        return
      }
      setSourceFile(f)
      setResult(null)
      setError(null)
    }
  }

  const handleRefBrowse = (e: React.ChangeEvent<HTMLInputElement>) => {
    const f = e.target.files?.[0]
    if (f) {
      if (!extOk(f.name)) {
        setError(`Unsupported format. Accepted: ${formatExts()}`)
        return
      }
      setRefFile(f)
      setResult(null)
      setError(null)
    }
  }

  const handleDownload = () => {
    if (!result) return
    const blob = new Blob([result.output_content], { type: 'text/plain;charset=utf-8' })
    const url = URL.createObjectURL(blob)
    const a = document.createElement('a')
    a.href = url
    a.download = result.output_filename
    a.click()
    URL.revokeObjectURL(url)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50" onClick={onClose}>
      <div className="bg-surface border border-line rounded-xl shadow-2xl w-[640px] max-w-[calc(100vw-2rem)] max-h-[85vh] overflow-hidden flex flex-col"
        onClick={e => e.stopPropagation()}
      >
        {/* Header */}
        <div className="flex items-center justify-between px-4 py-3 border-b border-line">
          <h2 className="text-sm font-semibold text-ink flex items-center gap-2">
            <Icons.Columns size={16} />
            {t('subtitleAlign.title', 'Căn chỉnh phụ đề')}
          </h2>
          <button onClick={onClose} className="p-1 rounded hover:bg-surface-alt text-muted hover:text-ink/80 transition-colors">
            <Icons.X size={16} />
          </button>
        </div>

        {/* Body */}
        <div className="flex-1 overflow-y-auto p-4 space-y-4">
          {/* Source file zone */}
          <div
            className="border-2 border-dashed border-line rounded-lg p-4 text-center cursor-pointer hover:border-accent/50 transition-colors"
            onDrop={handleSourceDrop}
            onDragOver={e => e.preventDefault()}
            onClick={() => document.getElementById('sub-src-input')?.click()}
          >
            <input id="sub-src-input" type="file" accept=".srt,.ass,.ssa,.vtt" className="hidden" onChange={handleSourceBrowse} />
            <Icons.FileText size={20} className="mx-auto text-muted mb-1" />
            <p className="text-xs text-muted">
              {sourceFile ? `${sourceFile.name} (${sourceFile.size > 1024 ? Math.round(sourceFile.size / 1024) + 'KB' : sourceFile.size + 'B'})` : t('subtitleAlign.sourceLabel', 'Sub nguồn (thoại đúng, timing sai)')}
            </p>
            <p className="text-[10px] text-muted/60 mt-1">{t('subtitleAlign.dropHere', 'Kéo file vào đây hoặc nhấn để chọn')}</p>
          </div>

          {/* Reference file zone */}
          <div
            className="border-2 border-dashed border-line rounded-lg p-4 text-center cursor-pointer hover:border-accent/50 transition-colors"
            onDrop={handleRefDrop}
            onDragOver={e => e.preventDefault()}
            onClick={() => document.getElementById('sub-ref-input')?.click()}
          >
            <input id="sub-ref-input" type="file" accept=".srt,.ass,.ssa,.vtt" className="hidden" onChange={handleRefBrowse} />
            <Icons.FileText size={20} className="mx-auto text-muted mb-1" />
            <p className="text-xs text-muted">
              {refFile ? `${refFile.name} (${refFile.size > 1024 ? Math.round(refFile.size / 1024) + 'KB' : refFile.size + 'B'})` : t('subtitleAlign.refLabel', 'Sub tham chiếu (timing đúng)')}
            </p>
            <p className="text-[10px] text-muted/60 mt-1">{t('subtitleAlign.dropHere', 'Kéo file vào đây hoặc nhấn để chọn')}</p>
          </div>

          {/* Strategy selector */}
          <div className="flex items-center gap-3">
            <span className="text-xs text-ink/60">{t('subtitleAlign.strategy', 'Chiến lược')}:</span>
            <div className="flex gap-2">
              <button
                onClick={() => handleStrategyChange('sequential')}
                className={`px-3 py-1 text-xs rounded-full border transition-colors ${
                  strategy === 'sequential'
                    ? 'bg-accent/20 border-accent text-accent'
                    : 'border-line text-muted hover:border-ink/30'
                }`}
              >
                {t('subtitleAlign.sequential', 'Sequential')}
              </button>
              <button
                onClick={() => handleStrategyChange('ai')}
                className={`px-3 py-1 text-xs rounded-full border transition-colors ${
                  strategy === 'ai'
                    ? 'bg-amber-500/20 border-amber-500 text-amber-400'
                    : 'border-line text-muted hover:border-ink/30'
                }`}
              >
                {t('subtitleAlign.ai', 'AI (tốn credit)')}
              </button>
            </div>
          </div>

          {/* Cross-language toggle (AI only) */}
          {strategy === 'ai' && (
            <label className="flex items-center gap-2 cursor-pointer">
              <input
                type="checkbox"
                checked={crossLanguages}
                onChange={e => setCrossLanguages(e.target.checked)}
                className="rounded border-line text-accent focus:ring-accent/30"
              />
              <span className="text-xs text-ink/70">{t('subtitleAlign.crossLanguages', 'Sub nguồn và sub tham chiếu khác ngôn ngữ')}</span>
            </label>
          )}

          {/* Auto-align trigger when both files selected */}
          {canAlign && !result && !loading && (
            <button
              onClick={() => triggerAlign(strategy)}
              className="w-full py-2 text-xs font-medium bg-accent hover:bg-accent/90 text-white rounded-lg transition-colors disabled:opacity-50"
            >
              {t('subtitleAlign.align', 'Căn chỉnh')}
            </button>
          )}

          {/* AI cost warning */}
          {showCostWarning && (
            <div className="bg-amber-500/10 border border-amber-500/30 rounded-lg p-3">
              <p className="text-xs text-amber-300 flex items-center gap-1">
                <Icons.AlertTriangle size={14} />
                {t('subtitleAlign.aiCostWarning', 'AI alignment sẽ tốn credit. Tiếp tục?')}
              </p>
              <div className="flex gap-2 mt-2">
                <button onClick={() => setShowCostWarning(false)} className="px-3 py-1 text-xs border border-line rounded hover:bg-surface-alt">
                  {t('common.cancel', 'Hủy')}
                </button>
                <button onClick={handleConfirmAi} className="px-3 py-1 text-xs bg-amber-600 hover:bg-amber-500 text-white rounded">
                  {t('subtitleAlign.confirmAi', 'Căn chỉnh với AI')}
                </button>
              </div>
            </div>
          )}

          {/* Loading */}
          {loading && (
            <div className="flex items-center justify-center py-4">
              <Icons.Loader size={20} className="text-accent" />
              <span className="ml-2 text-xs text-muted">{t('subtitleAlign.processing', 'Đang căn chỉnh...')}</span>
            </div>
          )}

          {/* Error */}
          {error && (
            <div className="bg-red-500/10 border border-red-500/30 rounded-lg p-2">
              <p className="text-xs text-red-400">{error}</p>
            </div>
          )}

          {/* Warnings */}
          {result && result.warnings.length > 0 && (
            <div className="space-y-1">
              {result.warnings.map((w, i) => (
                <div key={i} className="flex items-start gap-1.5 bg-amber-500/10 border border-amber-500/20 rounded px-2 py-1">
                  <Icons.AlertTriangle size={12} className="text-amber-400 mt-0.5 shrink-0" />
                  <span className="text-[11px] text-amber-300">{w}</span>
                </div>
              ))}
            </div>
          )}

          {/* Preview */}
          {result && result.entries.length > 0 && (
            <div>
              <p className="text-xs text-ink/60 mb-1">
                {result.source_count} source → {result.ref_count} ref ({result.strategy})
              </p>
              <div className="max-h-48 overflow-y-auto border border-line rounded-lg">
                <table className="w-full text-[11px]">
                  <thead className="bg-surface-alt text-muted sticky top-0">
                    <tr>
                      <th className="px-2 py-1 text-left w-8">{t('subtitleAlign.colIndex', '#')}</th>
                      <th className="px-2 py-1 text-left">{t('subtitleAlign.colTiming', 'Timing (ref)')}</th>
                      <th className="px-2 py-1 text-left">{t('subtitleAlign.colText', 'Thoại (source)')}</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-line">
                    {result.entries.slice(0, 20).map(e => (
                      <tr key={e.index} className="hover:bg-surface-alt/50">
                        <td className="px-2 py-1 text-muted">{e.index}</td>
                        <td className="px-2 py-1 text-muted/80 font-mono">{e.start} → {e.end}</td>
                        <td className="px-2 py-1 text-ink/90 truncate max-w-[250px]">{e.text.replace(/\n/g, ' ↵ ')}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                {result.entries.length > 20 && (
                  <p className="text-[10px] text-muted/60 text-center py-1 border-t border-line">
                    ... {result.entries.length - 20} more entries
                  </p>
                )}
              </div>
            </div>
          )}

          {/* Action buttons */}
          <div className="flex justify-end gap-2 pt-2 border-t border-line">
            <button onClick={onClose} className="px-3 py-1.5 text-xs border border-line rounded-lg hover:bg-surface-alt transition-colors">
              {t('common.cancel', 'Hủy')}
            </button>
            <button
              onClick={handleDownload}
              disabled={!result}
              className="px-4 py-1.5 text-xs font-medium bg-accent hover:bg-accent/90 text-white rounded-lg transition-colors disabled:opacity-50 disabled:cursor-not-allowed"
            >
              <Icons.Download size={14} className="inline mr-1" />
              {t('subtitleAlign.confirm', 'Căn chỉnh & Tải xuống')}
            </button>
          </div>
        </div>
      </div>
    </div>
  )
}

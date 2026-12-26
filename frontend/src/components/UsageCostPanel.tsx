/**
 * UsageCostPanel — Usage & Cost tracking UI.
 *
 * Two modes:
 *   1. Widget (compact) — shows in TranslationView header: "~$0.42 · 1.6M in / 0.5M out"
 *   2. Tab (full) — history table + by-model breakdown + pricing editor
 */

import { useState, useEffect, useCallback } from 'react'
import {
  getUsageSummary, getUsageHistory, getPricing, updatePricing, resetUsage,
  type UsageSummary, type UsageEvent, type PricingData,
} from '../services/api'
import { useI18n } from '../hooks/useI18n'

interface Props {
  projectId?: string
  compact?: boolean  // widget mode (header)
  onClose?: () => void
}

function fmtCost(c: number): string {
  if (c >= 1) return `$${c.toFixed(2)}`
  if (c >= 0.01) return `$${c.toFixed(4)}`
  return `$${c.toFixed(6)}`
}

function fmtTokens(n: number): string {
  if (n >= 1_000_000) return `${(n / 1_000_000).toFixed(1)}M`
  if (n >= 1_000) return `${(n / 1_000).toFixed(1)}k`
  return String(n)
}

function fmtTime(ts: string): string {
  try {
    const d = new Date(ts)
    return d.toLocaleTimeString(undefined, { hour: '2-digit', minute: '2-digit' })
  } catch { return ts }
}

export default function UsageCostPanel({ projectId, compact, onClose }: Props) {
  const { t } = useI18n()
  const [summary, setSummary] = useState<UsageSummary | null>(null)
  const [events, setEvents] = useState<UsageEvent[]>([])
  const [pricing, setPricing] = useState<PricingData | null>(null)
  const [editOverrides, setEditOverrides] = useState<Record<string, { in: number; out: number; cache: number }>>({})
  const [editingModel, setEditingModel] = useState('')
  const [loading, setLoading] = useState(false)
  const [tab, setTab] = useState<'history' | 'breakdown' | 'models'>('history')
  const [pendingOverride, setPendingOverride] = useState<{ in: string; out: string; cache: string }>({ in: '', out: '', cache: '' })

  const loadData = useCallback(async () => {
    setLoading(true)
    try {
      const [s, h, p] = await Promise.all([
        getUsageSummary(projectId),
        getUsageHistory(50, projectId),
        getPricing(),
      ])
      setSummary(s)
      setEvents(h.events)
      setPricing(p)
      setEditOverrides(p.overrides)
    } catch {}
    finally { setLoading(false) }
  }, [projectId])

  useEffect(() => { loadData() }, [loadData])

  // Recorded provider identity, never today's config or a model-name guess.
  const isLocal = summary?.is_local === true

  // Compact widget mode
  if (compact) {
    if (!summary || summary.event_count === 0) return null
    return (
      <span className="text-[10px] text-muted cursor-default" title={t('usage.title')}>
        {isLocal ? (
          <span>{t('usage.localFree')}</span>
        ) : (
          <span className="tabular-nums">
            ~{fmtCost(summary.total_cost)} &middot; {fmtTokens(summary.total_input_tokens)}in / {fmtTokens(summary.total_output_tokens)}out
          </span>
        )}
      </span>
    )
  }

  // Full tab view
  return (
    <div className="flex flex-col h-full">
      {/* Header */}
      <div className="border-b border-line px-4 py-3 shrink-0">
        <div className="flex items-center justify-between mb-2">
          <h2 className="text-sm font-semibold text-ink">{t('usage.title')}</h2>
          <div className="flex items-center gap-2">
            <button onClick={loadData} disabled={loading}
              className="text-[10px] text-muted hover:text-ink px-2 py-1 rounded hover:bg-surface-alt transition-colors">
              Refresh
            </button>
            {onClose && (
              <button onClick={onClose} className="text-muted hover:text-ink text-sm leading-none">&times;</button>
            )}
          </div>
        </div>
        {summary && summary.event_count > 0 ? (
          <div className="flex items-center gap-4 text-[11px]">
            {isLocal ? (
              <span className="text-emerald-400 font-medium">{t('usage.localFree')}</span>
            ) : (
              <>
                <span className="text-ink font-medium tabular-nums">{t('usage.cost')}: ~{fmtCost(summary.total_cost)}</span>
                <span className="text-muted tabular-nums">{t('usage.in')}: {fmtTokens(summary.total_input_tokens)}</span>
                <span className="text-muted tabular-nums">{t('usage.out')}: {fmtTokens(summary.total_output_tokens)}</span>
                {summary.total_cache_tokens > 0 && (
                  <span className="text-muted tabular-nums">{t('usage.cache')}: {fmtTokens(summary.total_cache_tokens)}</span>
                )}
              </>
            )}
            <span className="text-muted/60">({summary.event_count} calls)</span>
          </div>
        ) : (
          <p className="text-[11px] text-muted/60">{t('usage.noData')}</p>
        )}
      </div>

      {/* Tab bar */}
      <div className="flex items-center gap-1 px-4 pt-3 shrink-0">
        <button onClick={() => setTab('history')}
          className={`px-3 py-1 text-[10px] rounded-lg ${tab === 'history' ? 'bg-accent/10 text-accent font-medium' : 'text-muted hover:text-ink'}`}>
          {t('usage.history')}
        </button>
        <button onClick={() => setTab('breakdown')}
          className={`px-3 py-1 text-[10px] rounded-lg ${tab === 'breakdown' ? 'bg-accent/10 text-accent font-medium' : 'text-muted hover:text-ink'}`}>
          {projectId ? t('usage.byFile', 'Theo tệp') : t('usage.byProjectFile', 'Theo dự án / tệp')}
        </button>
        <button onClick={() => setTab('models')}
          className={`px-3 py-1 text-[10px] rounded-lg ${tab === 'models' ? 'bg-accent/10 text-accent font-medium' : 'text-muted hover:text-ink'}`}>
          {t('usage.byModel')}
        </button>
        <div className="flex-1" />
        <button onClick={() => { if (confirm('Reset usage data?')) resetUsage(projectId).then(loadData) }}
          className="text-[10px] text-red-400/60 hover:text-red-400 px-2 py-1">
          {t('usage.reset')}
        </button>
      </div>

      {/* Loading */}
      {loading && <div className="flex-1 flex items-center justify-center"><p className="text-xs text-muted animate-pulse">Loading...</p></div>}

      {/* History tab */}
      {!loading && tab === 'history' && (
        <div className="flex-1 overflow-y-auto px-4 py-2">
          {events.length === 0 ? (
            <p className="text-xs text-muted/60 text-center py-12">{t('usage.noData')}</p>
          ) : (
            <table className="w-full text-[10px]">
              <thead>
                <tr className="text-muted border-b border-line">
                  <th className="text-left px-2 py-1.5 font-medium">{t('usage.time')}</th>
                  <th className="text-left px-2 py-1.5 font-medium">{t('usage.projectFile', 'Dự án / Tệp')}</th>
                  <th className="text-left px-2 py-1.5 font-medium">{t('usage.model')}</th>
                  <th className="text-left px-2 py-1.5 font-medium">{t('usage.role')}</th>
                  <th className="text-right px-2 py-1.5 font-medium">{t('usage.in')}</th>
                  <th className="text-right px-2 py-1.5 font-medium">{t('usage.out')}</th>
                  <th className="text-right px-2 py-1.5 font-medium">{t('usage.cache')}</th>
                  <th className="text-right px-2 py-1.5 font-medium">{t('usage.cost')}</th>
                </tr>
              </thead>
              <tbody>
                {events.map((e, i) => {
                  const sourceLabel = [e.project_name, e.file_name].filter(Boolean).join(' · ')
                  return (
                    <tr key={i} className="border-b border-line/30 hover:bg-surface-alt/30">
                      <td className="px-2 py-1.5 text-muted tabular-nums" title={e.estimated ? 'estimated' : ''}>{fmtTime(e.ts)}{e.estimated ? <span className="ml-1 text-amber-400/80">~</span> : null}</td>
                      <td className="px-2 py-1.5 text-ink max-w-[180px] truncate" title={sourceLabel || 'Dịch nhanh (không thuộc dự án)'}>
                        {sourceLabel || <span className="text-muted/60 italic">Dịch nhanh</span>}
                      </td>
                      <td className="px-2 py-1.5 text-ink">{e.model.split('/').pop()}</td>
                      <td className="px-2 py-1.5 text-muted">{e.role || '—'}</td>
                      <td className="px-2 py-1.5 text-right text-ink tabular-nums">{e.input_tokens.toLocaleString()}</td>
                      <td className="px-2 py-1.5 text-right text-ink tabular-nums">{e.output_tokens.toLocaleString()}</td>
                      <td className="px-2 py-1.5 text-right text-muted tabular-nums">{e.cache_tokens > 0 ? e.cache_tokens.toLocaleString() : '—'}</td>
                      <td className="px-2 py-1.5 text-right text-ink tabular-nums" title={e.estimated ? 'estimated' : ''}>{e.estimated ? <span className="text-amber-400/80">~</span> : null}{fmtCost(e.cost)}</td>
                    </tr>
                  )
                })}
              </tbody>
            </table>
          )}
        </div>
      )}

      {/* By-project & By-file breakdown tab */}
      {!loading && tab === 'breakdown' && summary && (
        <div className="flex-1 overflow-y-auto px-4 py-2 space-y-4">
          {!projectId && summary.by_project && Object.keys(summary.by_project).length > 0 && (
            <div>
              <h3 className="text-[11px] font-semibold text-ink mb-1.5">{t('usage.byProjectTitle', 'Tổng hợp theo Dự án')}</h3>
              <table className="w-full text-[10px]">
                <thead>
                  <tr className="text-muted border-b border-line">
                    <th className="text-left px-2 py-1.5 font-medium">{t('usage.project', 'Dự án')}</th>
                    <th className="text-right px-2 py-1.5 font-medium">{t('usage.in')}</th>
                    <th className="text-right px-2 py-1.5 font-medium">{t('usage.out')}</th>
                    <th className="text-right px-2 py-1.5 font-medium">{t('usage.cache')}</th>
                    <th className="text-right px-2 py-1.5 font-medium">Calls</th>
                    <th className="text-right px-2 py-1.5 font-medium">{t('usage.cost')}</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(summary.by_project)
                    .sort(([, a], [, b]) => b.cost - a.cost)
                    .map(([pid, data]) => {
                      const label = pid === '_standalone' ? 'Dịch nhanh (không thuộc dự án)' : (summary.project_names?.[pid] || pid)
                      const cachePct = data.input_tokens > 0 ? Math.round((data.cache_tokens / data.input_tokens) * 100) : 0
                      return (
                        <tr key={pid} className="border-b border-line/30 hover:bg-surface-alt/30">
                          <td className="px-2 py-1.5 text-ink font-medium max-w-[200px] truncate" title={label}>{label}</td>
                          <td className="px-2 py-1.5 text-right text-ink tabular-nums">{fmtTokens(data.input_tokens)}</td>
                          <td className="px-2 py-1.5 text-right text-ink tabular-nums">{fmtTokens(data.output_tokens)}</td>
                          <td className="px-2 py-1.5 text-right text-muted tabular-nums">{data.cache_tokens > 0 ? `${fmtTokens(data.cache_tokens)} (${cachePct}%)` : '—'}</td>
                          <td className="px-2 py-1.5 text-right text-muted tabular-nums">{data.count}</td>
                          <td className="px-2 py-1.5 text-right text-ink font-medium tabular-nums">{fmtCost(data.cost)}</td>
                        </tr>
                      )
                    })}
                </tbody>
              </table>
            </div>
          )}

          {summary.by_file && Object.keys(summary.by_file).length > 0 ? (
            <div>
              <h3 className="text-[11px] font-semibold text-ink mb-1.5">{t('usage.byFileTitle', 'Chi tiết theo Tệp')}</h3>
              <table className="w-full text-[10px]">
                <thead>
                  <tr className="text-muted border-b border-line">
                    <th className="text-left px-2 py-1.5 font-medium">{t('usage.file', 'Tệp')}</th>
                    <th className="text-right px-2 py-1.5 font-medium">{t('usage.in')}</th>
                    <th className="text-right px-2 py-1.5 font-medium">{t('usage.out')}</th>
                    <th className="text-right px-2 py-1.5 font-medium">{t('usage.cache')}</th>
                    <th className="text-right px-2 py-1.5 font-medium">Calls</th>
                    <th className="text-right px-2 py-1.5 font-medium">{t('usage.cost')}</th>
                  </tr>
                </thead>
                <tbody>
                  {Object.entries(summary.by_file).map(([fid, bk]) => {
                    const inTok = (bk.cloud?.input_tokens || 0) + (bk.local?.input_tokens || 0) + (bk.unknown?.input_tokens || 0)
                    const outTok = (bk.cloud?.output_tokens || 0) + (bk.local?.output_tokens || 0) + (bk.unknown?.output_tokens || 0)
                    const cacheTok = (bk.cloud?.cache_tokens || 0) + (bk.local?.cache_tokens || 0) + (bk.unknown?.cache_tokens || 0)
                    const calls = (bk.cloud?.event_count || 0) + (bk.local?.event_count || 0) + (bk.unknown?.event_count || 0)
                    const cost = (bk.cloud?.cost || 0) + (bk.unknown?.cost || 0)
                    const fname = summary.file_names?.[fid] || fid
                    return (
                      <tr key={fid} className="border-b border-line/30 hover:bg-surface-alt/30">
                        <td className="px-2 py-1.5 text-ink max-w-[200px] truncate" title={fname}>{fname}</td>
                        <td className="px-2 py-1.5 text-right text-ink tabular-nums">{fmtTokens(inTok)}</td>
                        <td className="px-2 py-1.5 text-right text-ink tabular-nums">{fmtTokens(outTok)}</td>
                        <td className="px-2 py-1.5 text-right text-muted tabular-nums">{cacheTok > 0 ? fmtTokens(cacheTok) : '—'}</td>
                        <td className="px-2 py-1.5 text-right text-muted tabular-nums">{calls}</td>
                        <td className="px-2 py-1.5 text-right text-ink font-medium tabular-nums">{fmtCost(cost)}</td>
                      </tr>
                    )
                  })}
                </tbody>
              </table>
            </div>
          ) : (
            <p className="text-xs text-muted/60 text-center py-8">{t('usage.noFileData', 'Chưa có dữ liệu chi tiết theo tệp.')}</p>
          )}
        </div>
      )}

      {/* By-model tab */}
      {!loading && tab === 'models' && pricing && (
        <div className="flex-1 overflow-y-auto px-4 py-2 space-y-4">
          {/* By-model breakdown */}
          {summary && Object.keys(summary.by_model).length > 0 && (
            <table className="w-full text-[10px]">
              <thead>
                <tr className="text-muted border-b border-line">
                  <th className="text-left px-2 py-1.5 font-medium">{t('usage.model')}</th>
                  <th className="text-right px-2 py-1.5 font-medium">{t('usage.in')}</th>
                  <th className="text-right px-2 py-1.5 font-medium">{t('usage.out')}</th>
                  <th className="text-right px-2 py-1.5 font-medium">{t('usage.cache')}</th>
                  <th className="text-right px-2 py-1.5 font-medium">{t('usage.cost')}</th>
                  <th className="text-right px-2 py-1.5 font-medium">Calls</th>
                </tr>
              </thead>
              <tbody>
                {Object.entries(summary.by_model).map(([model, data]) => (
                  <tr key={model} className="border-b border-line/30 hover:bg-surface-alt/30">
                    <td className="px-2 py-1.5 text-ink">{model}</td>
                    <td className="px-2 py-1.5 text-right text-ink tabular-nums">{fmtTokens(data.input_tokens)}</td>
                    <td className="px-2 py-1.5 text-right text-ink tabular-nums">{fmtTokens(data.output_tokens)}</td>
                    <td className="px-2 py-1.5 text-right text-muted tabular-nums">{data.cache_tokens > 0 ? fmtTokens(data.cache_tokens) : '—'}</td>
                    <td className="px-2 py-1.5 text-right text-ink tabular-nums">{fmtCost(data.cost)}</td>
                    <td className="px-2 py-1.5 text-right text-muted tabular-nums">{data.count}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}

          {/* Pricing editor */}
          <div className="border border-line rounded-xl p-3">
            <p className="text-[10px] font-medium text-ink mb-2">{t('usage.editRate')} <span className="text-muted/60">({t('usage.estimated')})</span></p>
            <div className="space-y-1">
              {Object.entries(pricing.effective).map(([model, rates]) => (
                <div key={model} className="flex items-center gap-2 text-[10px]">
                  <span className="w-32 text-ink truncate" title={model}>{model}</span>
                  <span className="text-muted w-16">in: {rates.in}</span>
                  <span className="text-muted w-16">out: {rates.out}</span>
                  <span className="text-muted w-16">cache: {rates.cache}</span>
                  <button onClick={() => {
                    setEditingModel(model)
                    setPendingOverride({ in: String(rates.in), out: String(rates.out), cache: String(rates.cache) })
                  }}
                    className="text-accent hover:text-accent/70 ml-1">edit</button>
                </div>
              ))}
            </div>
            {editingModel && (
              <div className="mt-3 flex items-center gap-2 text-[10px]">
                <span className="text-ink">{editingModel}</span>
                <input value={pendingOverride.in} onChange={e => setPendingOverride(p => ({ ...p, in: e.target.value }))}
                  className="w-16 bg-surface-alt border border-line rounded px-1.5 py-1 text-ink text-[10px]" placeholder="in" />
                <input value={pendingOverride.out} onChange={e => setPendingOverride(p => ({ ...p, out: e.target.value }))}
                  className="w-16 bg-surface-alt border border-line rounded px-1.5 py-1 text-ink text-[10px]" placeholder="out" />
                <input value={pendingOverride.cache} onChange={e => setPendingOverride(p => ({ ...p, cache: e.target.value }))}
                  className="w-16 bg-surface-alt border border-line rounded px-1.5 py-1 text-ink text-[10px]" placeholder="cache" />
                <button onClick={async () => {
                  const newOverrides = { ...editOverrides, [editingModel]: {
                    in: parseFloat(pendingOverride.in) || 0,
                    out: parseFloat(pendingOverride.out) || 0,
                    cache: parseFloat(pendingOverride.cache) || 0,
                  }}
                  await updatePricing(newOverrides)
                  setEditOverrides(newOverrides)
                  setEditingModel('')
                  loadData()
                }}
                  className="px-2 py-1 bg-accent text-white rounded text-[10px]">Save</button>
                <button onClick={() => setEditingModel('')}
                  className="px-2 py-1 text-muted hover:text-ink">Cancel</button>
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  )
}

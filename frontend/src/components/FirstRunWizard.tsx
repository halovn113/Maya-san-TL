/**
 * FirstRunWizard — 3-tier onboarding (Cloud API / Local GGUF / Advanced).
 *
 * Shows on first launch. User picks one card, configures inline, saves.
 */

import { useState, useEffect, useCallback } from 'react'
import {
  listProviders, testAiConfig, updateGlobalAiConfig,
  getLlamaCppStatus, installLlamaCpp,
  listDownloadableModels, listDownloadedModels, downloadModel,
  type LlamaCppStatus, type ProviderInfo, type DownloadedModel,
} from '../services/api'
import { MayaChan } from './Characters'

// ─── Types ──────────────────────────────────────────────────

interface PresetModel {
  name: string
  size_mb: number
  description: string
}

interface Props {
  onComplete: () => void
}

// ─── Component ──────────────────────────────────────────────

export default function FirstRunWizard({ onComplete }: Props) {
  const [activeCard, setActiveCard] = useState<'cloud' | 'local' | 'advanced' | null>(null)

  // ── Cloud card state ──
  const [providers, setProviders] = useState<ProviderInfo[]>([])
  const [cloudProvider, setCloudProvider] = useState('')
  const [apiKey, setApiKey] = useState('')
  const [cloudModel, setCloudModel] = useState('')
  const [baseUrl, setBaseUrl] = useState('')
  const [testing, setTesting] = useState(false)
  const [cloudStatus, setCloudStatus] = useState<'idle' | 'ok' | 'error'>('idle')
  const [cloudError, setCloudError] = useState('')

  // ── Local card state ──
  const [llamaStatus, setLlamaStatus] = useState<LlamaCppStatus | null>(null)
  const [presetModels, setPresetModels] = useState<Record<string, PresetModel>>({})
  const [downloadedModels, setDownloadedModels] = useState<DownloadedModel[]>([])
  const [selectedLocalModel, setSelectedLocalModel] = useState('')
  const [installing, setInstalling] = useState(false)
  const [downloading, setDownloading] = useState<string | null>(null)
  const [localError, setLocalError] = useState('')

  // ── Advanced card state ──
  const [advProvider, setAdvProvider] = useState('ollama')
  const [advBaseUrl, setAdvBaseUrl] = useState('http://localhost:11434')
  const [advModel, setAdvModel] = useState('')
  const [advTesting, setAdvTesting] = useState(false)
  const [advStatus, setAdvStatus] = useState<'idle' | 'ok' | 'error'>('idle')
  const [advError, setAdvError] = useState('')
  const [advInstalling, setAdvInstalling] = useState(false)

  // ── Saving state ──
  const [savingCard, setSavingCard] = useState<'cloud' | 'local' | 'advanced' | null>(null)

  // Load providers & llamacpp status on mount
  useEffect(() => {
    listProviders().then(p => {
      setProviders(p.filter(pr => pr.type === 'cloud'))
      if (p.length > 0) {
        const first = p[0]
        setCloudProvider(first.id)
        setCloudModel(first.default_model || '')
        setBaseUrl(first.base_url || '')
      }
    }).catch(() => {})
    getLlamaCppStatus().then(setLlamaStatus).catch(() => {})
    listDownloadableModels().then(setPresetModels).catch(() => {})
    listDownloadedModels().then(dl => {
      setDownloadedModels(dl)
      if (dl.length > 0) setSelectedLocalModel(dl[0].path)
    }).catch(() => {})
  }, [])

  // ─── Cloud: Provider change ─────────────────────────────

  const handleProviderChange = useCallback((id: string) => {
    setCloudProvider(id)
    const pr = providers.find(p => p.id === id)
    if (pr) {
      setCloudModel(pr.default_model || '')
      setBaseUrl(pr.base_url || '')
    }
    setCloudStatus('idle')
    setCloudError('')
  }, [providers])

  // ─── Cloud: Test Connection ─────────────────────────────

  const handleTestCloud = async () => {
    setTesting(true)
    setCloudStatus('idle')
    setCloudError('')
    try {
      const r = await testAiConfig({
        mode: 'shared',
        provider: cloudProvider,
        model: cloudModel,
        api_key: apiKey || undefined,
        base_url: baseUrl || undefined,
        temperature: 0.3,
        max_tokens: 4096,
      })

      const ok = r.connected === true
      setCloudStatus(ok ? 'ok' : 'error')
      if (!ok) {
        setCloudError(r.status || 'Connection failed')
      }
    } catch (e: unknown) {
      setCloudStatus('error')
      setCloudError(e instanceof Error ? e.message : String(e))
    } finally {
      setTesting(false)
    }
  }

  // ─── Cloud: Save ────────────────────────────────────────

  const handleSaveCloud = async () => {
    setSavingCard('cloud')
    try {
      await updateGlobalAiConfig({
        mode: 'shared',
        provider: cloudProvider,
        model: cloudModel,
        api_key: apiKey || undefined,
        base_url: baseUrl || undefined,
        temperature: 0.3,
        max_tokens: 4096,
      })
      onComplete()
    } catch (e: unknown) {
      setCloudStatus('error')
      setCloudError(e instanceof Error ? e.message : String(e))
    } finally {
      setSavingCard(null)
    }
  }

  // ─── Local: Install ─────────────────────────────────────

  const handleInstall = async (variant: string = 'cpu') => {
    setInstalling(true)
    setLocalError('')
    try {
      const r = await installLlamaCpp(variant)
      if (r.success) {
        setLlamaStatus(prev => prev ? { ...prev, installed: true } : { installed: true, version: r.message, variants: {} })
      } else {
        setLocalError(r.message)
      }
    } catch (e: unknown) {
      setLocalError(e instanceof Error ? e.message : String(e))
    } finally {
      setInstalling(false)
    }
  }

  // ─── Local: Download ────────────────────────────────────

  const handleDownload = async (modelId: string) => {
    setDownloading(modelId)
    setLocalError('')
    try {
      const r = await downloadModel(modelId)
      if (r.success) {
        // Refresh downloaded list
        const dl = await listDownloadedModels()
        setDownloadedModels(dl)
        if (dl.length > 0) setSelectedLocalModel(dl[0].path)
      } else {
        setLocalError(r.message)
      }
    } catch (e: unknown) {
      setLocalError(e instanceof Error ? e.message : String(e))
    } finally {
      setDownloading(null)
    }
  }

  const handleSaveLocal = async () => {
    setSavingCard('local')
    try {
      const ggufPath = selectedLocalModel || downloadedModels[0]?.path || ''
      if (!ggufPath) {
        setLocalError('Download or select a GGUF model first')
        setSavingCard(null)
        return
      }
      const modelName = downloadedModels.find(d => d.path === selectedLocalModel)?.name || 'qwen2.5-0.5b'
      await updateGlobalAiConfig({
        mode: 'shared',
        provider: 'llamacpp',
        model: modelName,
        gguf_path: ggufPath,
        temperature: 0.3,
        max_tokens: 2048,
      })
      onComplete()
    } catch (e: unknown) {
      setLocalError(e instanceof Error ? e.message : String(e))
    } finally {
      setSavingCard(null)
    }
  }

  // ─── Advanced: CUDA install ─────────────────────────────

  const handleAdvInstall = async (variant: string) => {
    setAdvInstalling(true)
    setAdvError('')
    try {
      const r = await installLlamaCpp(variant)
      if (r.success) {
        setLlamaStatus(prev => prev ? { ...prev, installed: true } : { installed: true, version: r.message, variants: {} })
      } else {
        setAdvError(r.message)
      }
    } catch (e: unknown) {
      setAdvError(e instanceof Error ? e.message : String(e))
    } finally {
      setAdvInstalling(false)
    }
  }

  // ─── Advanced: Test Ollama/LM Studio ────────────────────

  const handleAdvTest = async () => {
    setAdvTesting(true)
    setAdvStatus('idle')
    setAdvError('')
    try {
      const r = await testAiConfig({
        mode: 'shared',
        provider: advProvider,
        model: advModel || undefined,
        base_url: advBaseUrl || undefined,
        temperature: 0.3,
        max_tokens: 4096,
      })
      const advOk = r.connected === true
      setAdvStatus(advOk ? 'ok' : 'error')
      if (!advOk) {
        setAdvError(r.status || 'Connection failed')
      }
    } catch (e: unknown) {
      setAdvStatus('error')
      setAdvError(e instanceof Error ? e.message : String(e))
    } finally {
      setAdvTesting(false)
    }
  }

  // ─── Advanced: Save ─────────────────────────────────────

  const handleSaveAdvanced = async () => {
    setSavingCard('advanced')
    try {
      await updateGlobalAiConfig({
        mode: 'shared',
        provider: advProvider,
        model: advModel || '',
        base_url: advBaseUrl || undefined,
        temperature: 0.3,
        max_tokens: 4096,
      })
      onComplete()
    } catch (e: unknown) {
      setAdvStatus('error')
      setAdvError(e instanceof Error ? e.message : String(e))
    } finally {
      setSavingCard(null)
    }
  }

  // ─── Skip ───────────────────────────────────────────────

  const handleSkip = () => { onComplete() }

  // ─── Toggle card expand ─────────────────────────────────

  const toggleCard = (card: 'cloud' | 'local' | 'advanced') => {
    setActiveCard(prev => prev === card ? null : card)
  }

  // ─── Render ─────────────────────────────────────────────

  const selProvider = providers.find(p => p.id === cloudProvider)
  const isSaving = savingCard !== null

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60 backdrop-blur-sm">
      <div className="bg-surface border border-line rounded-xl max-w-lg w-full mx-4 shadow-2xl p-6 max-h-[90vh] overflow-y-auto">

        {/* ── Header ── */}
        <div className="text-center space-y-2 mb-6">
          <MayaChan size={64} mood="happy" />
          <h2 className="text-lg font-semibold text-ink">Chào mừng đến với Maya-san TL</h2>
          <p className="text-sm text-muted leading-relaxed">
            Chọn cách chạy AI — có thể đổi sau qua biểu tượng <strong>⚙</strong> trên thanh header.
          </p>
        </div>

        {/* ── Card 1: Cloud API ── */}
        <div className={`border rounded-lg mb-3 transition-colors cursor-pointer ${activeCard === 'cloud' ? 'border-accent ring-1 ring-accent/30' : 'border-line hover:border-accent/50'}`}
          onClick={() => toggleCard('cloud')}
        >
          <div className="p-4">
            <div className="flex items-center justify-between">
              <div className="flex items-center gap-2">
                <span className="text-sm font-semibold text-ink">☁️ API (Cloud)</span>
                <span className="text-[10px] bg-accent/15 text-accent px-2 py-0.5 rounded-full font-medium">Khuyến nghị</span>
              </div>
              <span className="text-xs text-muted">{activeCard === 'cloud' ? '▲' : '▼'}</span>
            </div>
            <p className="text-xs text-muted mt-1">Nhanh, chất lượng cao, ~vài cent cho cả cuốn tiểu thuyết.</p>

            {activeCard === 'cloud' && (
              <div className="mt-4 space-y-3 border-t border-line pt-4" onClick={e => e.stopPropagation()}>
                <div>
                  <label className="text-xs text-muted mb-1 block">Provider</label>
                  <select value={cloudProvider} onChange={e => handleProviderChange(e.target.value)}
                    className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:border-accent"
                  >
                    {providers.map(p => <option key={p.id} value={p.id}>{p.label}</option>)}
                  </select>
                </div>
                {selProvider?.requires_key !== false && (
                  <div>
                    <label className="text-xs text-muted mb-1 block">API Key</label>
                    <input type="password" value={apiKey} onChange={e => { setApiKey(e.target.value); setCloudStatus('idle') }}
                      placeholder="sk-..." className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:border-accent" />
                  </div>
                )}
                <div>
                  <label className="text-xs text-muted mb-1 block">Model</label>
                  <input type="text" value={cloudModel} onChange={e => { setCloudModel(e.target.value); setCloudStatus('idle') }}
                    placeholder={selProvider?.default_model || 'gpt-4o-mini'}
                    className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:border-accent" />
                </div>
                <div>
                  <label className="text-xs text-muted mb-1 block">Base URL <span className="text-muted/60">(tùy chọn)</span></label>
                  <input type="text" value={baseUrl} onChange={e => { setBaseUrl(e.target.value); setCloudStatus('idle') }}
                    placeholder={selProvider?.base_url || 'https://api.openai.com/v1'}
                    className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:border-accent" />
                </div>
                {cloudError && <p className="text-xs text-red-400">{cloudError}</p>}
                {cloudStatus === 'ok' && <p className="text-xs text-emerald-400">✓ Kết nối thành công</p>}
                <div className="flex gap-2">
                  <button onClick={handleTestCloud} disabled={testing}
                    className="px-3 py-2 text-xs border border-line rounded-lg hover:border-accent text-muted hover:text-ink disabled:opacity-40 transition-colors">
                    {testing ? 'Đang kiểm tra...' : 'Kiểm tra'}
                  </button>
                  <button onClick={handleSaveCloud} disabled={isSaving}
                    className="flex-1 py-2 text-sm bg-accent hover:bg-accent-hover disabled:opacity-40 text-white rounded-lg font-medium transition-colors">
                    {savingCard === 'cloud' ? 'Đang lưu...' : 'Dùng Cloud AI'}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* ── Card 2: Local GGUF ── */}
        <div className={`border rounded-lg mb-3 transition-colors cursor-pointer ${activeCard === 'local' ? 'border-accent ring-1 ring-accent/30' : 'border-line hover:border-accent/50'}`}
          onClick={() => toggleCard('local')}
        >
          <div className="p-4">
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold text-ink">🖥️ Local (Built-in GGUF)</span>
              <span className="text-xs text-muted">{activeCard === 'local' ? '▲' : '▼'}</span>
            </div>
            <p className="text-xs text-muted mt-1">Chạy offline, miễn phí — dùng <strong>llama-cpp-python</strong> in-process, không cần Ollama.</p>

            {activeCard === 'local' && (
              <div className="mt-4 space-y-3 border-t border-line pt-4" onClick={e => e.stopPropagation()}>
                {(llamaStatus?.installed) ? (
                  <p className="text-xs text-emerald-400">✓ Engine llama-cpp-python đã cài</p>
                ) : (
                  <div>
                    <p className="text-xs text-muted mb-2">Cần cài engine ~30MB (CPU) để chạy model local.</p>
                    <div className="flex flex-wrap gap-2">
                      {['cpu', 'cu121', 'cu124', 'cu126', 'rocm'].map(v => (
                        <button key={v} onClick={() => handleInstall(v)} disabled={installing}
                          className="px-3 py-1.5 text-xs border border-line rounded-lg hover:border-accent hover:text-accent disabled:opacity-40 transition-colors">
                          {installing ? '...' : `Cài (${v.toUpperCase()})`}
                        </button>
                      ))}
                    </div>
                  </div>
                )}

                {llamaStatus?.installed && (
                  <>
                    {/* Download presets */}
                    <div>
                      <p className="text-xs text-muted mb-2">Tải model:</p>
                      {Object.entries(presetModels).map(([id, m]) => (
                        <div key={id} className="border border-line rounded-lg p-3 mb-2">
                          <div className="flex items-center justify-between mb-1">
                            <span className="text-sm font-medium text-ink">{m.name}</span>
                            <span className="text-xs text-muted">{(m.size_mb / 1000).toFixed(1)} GB</span>
                          </div>
                          <p className="text-xs text-muted/60 mb-2">{m.description}</p>
                          {downloading === id
                            ? <p className="text-xs text-muted animate-pulse">Đang tải...</p>
                            : <button onClick={() => handleDownload(id)}
                                className="text-xs text-accent hover:text-accent-hover transition-colors">Tải xuống</button>}
                        </div>
                      ))}
                    </div>
                    {/* Select downloaded model */}
                    {downloadedModels.length > 0 && (
                      <div>
                        <label className="text-xs text-muted mb-1 block">Model đã tải:</label>
                        <select value={selectedLocalModel} onChange={e => setSelectedLocalModel(e.target.value)}
                          className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:border-accent">
                          {downloadedModels.map(d => <option key={d.path} value={d.path}>{d.name}</option>)}
                        </select>
                      </div>
                    )}
                  </>
                )}

                <div className="bg-amber-900/20 border border-amber-700/30 rounded-lg p-3">
                  <p className="text-xs text-amber-300">⚠️ CPU chậm — hợp model nhỏ / trợ lý; dịch sách dài nên dùng API hoặc bật GPU (Advanced).</p>
                </div>
                {localError && <p className="text-xs text-red-400">{localError}</p>}
                <button onClick={handleSaveLocal} disabled={isSaving}
                  className="w-full py-2 text-sm bg-accent hover:bg-accent-hover disabled:opacity-40 text-white rounded-lg font-medium transition-colors">
                  {savingCard === 'local' ? 'Đang lưu...' : 'Dùng Local AI'}
                </button>
              </div>
            )}
          </div>
        </div>

        {/* ── Card 3: Advanced ── */}
        <div className={`border rounded-lg mb-3 transition-colors cursor-pointer ${activeCard === 'advanced' ? 'border-accent ring-1 ring-accent/30' : 'border-line hover:border-accent/50'}`}
          onClick={() => toggleCard('advanced')}
        >
          <div className="p-4">
            <div className="flex items-center justify-between">
              <span className="text-sm font-semibold text-ink">⚡ Advanced</span>
              <span className="text-xs text-muted">{activeCard === 'advanced' ? '▲' : '▼'}</span>
            </div>
            <p className="text-xs text-muted mt-1">Cho người có GPU hoặc đã dùng Ollama / LM Studio.</p>

            {activeCard === 'advanced' && (
              <div className="mt-4 space-y-3 border-t border-line pt-4" onClick={e => e.stopPropagation()}>
                {/* CUDA install */}
                <div>
                  <p className="text-xs text-muted mb-2">Cài engine GPU (CUDA):</p>
                  <div className="flex flex-wrap gap-2">
                    {['cu121', 'cu124', 'cu126', 'rocm'].map(v => (
                      <button key={v} onClick={() => handleAdvInstall(v)} disabled={advInstalling}
                        className="px-3 py-1.5 text-xs border border-line rounded-lg hover:border-accent hover:text-accent disabled:opacity-40 transition-colors">
                        {advInstalling ? '...' : `Cài (${v.toUpperCase()})`}
                      </button>
                    ))}
                  </div>
                </div>

                {/* Ollama / LM Studio connect */}
                <div className="border-t border-line pt-3">
                  <p className="text-xs text-muted mb-2">Kết nối đến server đang chạy:</p>
                  <div className="space-y-2">
                    <div>
                      <label className="text-xs text-muted mb-1 block">Loại</label>
                      <select value={advProvider} onChange={e => { setAdvProvider(e.target.value); setAdvStatus('idle') }}
                        className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:border-accent">
                        <option value="ollama">Ollama</option>
                        <option value="lmstudio">LM Studio</option>
                        <option value="llama.cpp">llama.cpp (server)</option>
                      </select>
                    </div>
                    <div>
                      <label className="text-xs text-muted mb-1 block">Base URL</label>
                      <input type="text" value={advBaseUrl} onChange={e => { setAdvBaseUrl(e.target.value); setAdvStatus('idle') }}
                        placeholder="http://localhost:11434"
                        className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:border-accent" />
                    </div>
                    <div>
                      <label className="text-xs text-muted mb-1 block">Model <span className="text-muted/60">(tùy chọn)</span></label>
                      <input type="text" value={advModel} onChange={e => { setAdvModel(e.target.value); setAdvStatus('idle') }}
                        placeholder="qwen2.5:0.5b"
                        className="w-full bg-surface-alt border border-line rounded-lg px-3 py-2 text-sm text-ink focus:outline-none focus:border-accent" />
                    </div>
                  </div>
                </div>

                {advError && <p className="text-xs text-red-400">{advError}</p>}
                {advStatus === 'ok' && <p className="text-xs text-emerald-400">✓ Kết nối thành công</p>}
                <div className="flex gap-2">
                  <button onClick={handleAdvTest} disabled={advTesting}
                    className="px-3 py-2 text-xs border border-line rounded-lg hover:border-accent text-muted hover:text-ink disabled:opacity-40 transition-colors">
                    {advTesting ? 'Đang kiểm tra...' : 'Kiểm tra'}
                  </button>
                  <button onClick={handleSaveAdvanced} disabled={isSaving}
                    className="flex-1 py-2 text-sm bg-accent hover:bg-accent-hover disabled:opacity-40 text-white rounded-lg font-medium transition-colors">
                    {savingCard === 'advanced' ? 'Đang lưu...' : 'Dùng Advanced'}
                  </button>
                </div>
              </div>
            )}
          </div>
        </div>

        {/* ── Skip link ── */}
        <div className="text-center">
          <button onClick={handleSkip}
            className="text-xs text-muted hover:text-ink transition-colors">
            Bỏ qua — cấu hình sau qua ⚙ trên thanh header
          </button>
        </div>

        {/* ── Footer ── */}
        <p className="text-[10px] text-muted/60 text-center mt-3">
          Bạn có thể thay đổi thiết lập AI bất kỳ lúc nào qua biểu tượng ⚙ trên thanh header.
        </p>
      </div>
    </div>
  )
}

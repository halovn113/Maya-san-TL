/**
 * RoleConfigPanel — shared or per-role provider config panel.
 * Moved from the original AiSettingsDialog without behavior changes.
 */
import { useState, useEffect } from 'react'
import { getDesktopAdapter } from '../../adapters/desktop'
import {
  fetchProviderModels, getLlamaCppStatus, installLlamaCpp, listDownloadedModels,
  type ProviderInfo, type LlamaCppStatus, type DownloadedModel,
} from '../../services/api'
import { SamplingAdvancedPanel } from './SamplingAdvancedPanel'

const ANTHROPIC_FORMAT_PROVIDERS = new Set(['custom-anthropic'])

const SAMPLING_FIELDS = [
  { key: 'temperature', label: 'Temperature', min: 0, max: 2, step: 0.05, default: '0.3', tooltip: 'Higher = more creative, lower = more focused' },
  { key: 'top_p', label: 'Top P', min: 0, max: 1, step: 0.05, default: '1.0', tooltip: 'Nucleus sampling: 0.1 = only top 10% likely tokens' },
  { key: 'top_k', label: 'Top K', min: 0, max: 200, step: 1, default: '0', tooltip: '0 = disabled. Limits to K most likely tokens' },
  { key: 'repeat_penalty', label: 'Repeat Penalty', min: 1.0, max: 2.0, step: 0.05, default: '1.1', tooltip: '1.0 = no penalty. Higher = less repetition' },
]

const ENGINE_FIELDS = [
  { key: 'n_ctx', label: 'Context Window', min: 512, max: 131072, step: 512, default: '4096', tooltip: 'Max tokens the model can see at once' },
  { key: 'n_gpu_layers', label: 'GPU Layers', min: -1, max: 100, step: 1, default: '0', tooltip: '0 = CPU only. -1 = offload all to GPU' },
  { key: 'n_threads', label: 'Threads', min: 0, max: 64, step: 1, default: '0', tooltip: '0 = auto-detect. Number of CPU threads' },
]

function Slider({
  field, value, onChange, isLocal,
}: {
  field: { key: string; label: string; min: number; max: number; step: number; default: string; tooltip: string }
  value: string
  onChange: (val: string) => void
  isLocal: boolean
}) {
  const isNonStandard = field.key === 'top_k' || field.key === 'repeat_penalty' || field.key === 'min_p'
  if (isNonStandard && !isLocal) return null

  const numVal = parseFloat(value) || 0
  return (
    <div className="flex-1 min-w-[120px]">
      <label className="flex items-center gap-1 text-[10px] text-muted mb-1" title={field.tooltip}>
        <span>{field.label}</span>
        <span className="text-ink/60 font-mono text-[10px]">{value}</span>
      </label>
      <input
        type="range"
        min={field.min} max={field.max} step={field.step}
        value={numVal}
        onChange={(e) => onChange(e.target.value)}
        className="w-full h-1"
        style={{ accentColor: 'var(--color-accent)' }}
      />
    </div>
  )
}

interface RoleConfigPanelProps {
  label: string
  icon: string
  roleConfig: Record<string, string>
  onChange: (field: string, value: string) => void
  providers: ProviderInfo[]
  projectId: string
}

export function RoleConfigPanel({ label, icon, roleConfig, onChange, providers, projectId }: RoleConfigPanelProps) {
  const adapter = getDesktopAdapter()
  const [availableModels, setAvailableModels] = useState<string[]>([])
  const [modelFilter, setModelFilter] = useState('')
  const [downloadedModels, setDownloadedModels] = useState<DownloadedModel[]>([])
  const [fetchingModels, setFetchingModels] = useState(false)
  const [showKey, setShowKey] = useState(false)
  const [showAdvanced, setShowAdvanced] = useState(false)
  const [showEngine, setShowEngine] = useState(false)
  const [llamaStatus, setLlamaStatus] = useState<LlamaCppStatus | null>(null)
  const [installingLlama, setInstallingLlama] = useState(false)
  const [message, setMessage] = useState('')

  const provider = roleConfig.provider || 'ollama'
  const currentPreset = providers.find((p) => p.id === provider)
  const needsKey = currentPreset?.requires_key ?? false
  const isAzure = provider === 'azure'
  const isBuiltin = provider === 'llamacpp'
  const isLocal = currentPreset?.type === 'local' || isBuiltin || provider === 'custom'

  useEffect(() => {
    if (isBuiltin) getLlamaCppStatus().then(setLlamaStatus).catch(() => {})
  }, [isBuiltin])

  useEffect(() => {
    if (isBuiltin) listDownloadedModels().then(setDownloadedModels).catch(() => {})
  }, [isBuiltin])

  const handleProviderChange = (newProvider: string) => {
    onChange('provider', newProvider)
    const preset = providers.find((p) => p.id === newProvider)
    if (preset) {
      onChange('base_url', preset.base_url)
      const prevProvider = roleConfig.provider
      const prevPreset = providers.find((p) => p.id === prevProvider)
      if (!roleConfig.model || roleConfig.model === prevPreset?.default_model) {
        onChange('model', preset.default_model)
      }
      if (!preset.requires_key) onChange('api_key', '')
    }
    onChange('api_format', ANTHROPIC_FORMAT_PROVIDERS.has(newProvider) ? 'anthropic' : 'openai')
  }

  const fetchModels = async () => {
    setFetchingModels(true)
    setMessage('')
    try {
      const res = await fetchProviderModels({
        provider: roleConfig.provider,
        model: roleConfig.model,
        base_url: roleConfig.base_url,
        api_key: roleConfig.api_key,
        api_format: roleConfig.api_format,
        api_version: roleConfig.api_version,
      })
      const models = res.models || []
      setAvailableModels(models)
      setModelFilter('')
      if (res.error) {
        setMessage(res.error)
      } else {
        setMessage(models.length > 0 ? `Found ${models.length} models` : 'No models found')
      }
    } catch (e: any) { setMessage(e.message) }
    finally { setFetchingModels(false) }
  }
  void projectId

  const doInstall = async (variant: string) => {
    setInstallingLlama(true)
    try {
      const r = await installLlamaCpp(variant)
      setMessage(r.success ? `Installed (${variant})` : r.message)
    } catch (e: any) { setMessage(e.message) }
    finally { setInstallingLlama(false) }
  }

  const pickGguf = async () => {
    const result = await adapter.openFileDialog?.()
    if (result && typeof result === 'string') onChange('gguf_path', result)
  }

  return (
    <div className="space-y-3">
      <h4 className="text-sm font-medium text-ink/80">{icon} {label}</h4>

      {/* Provider */}
      <div>
        <label className="block text-[10px] text-muted uppercase tracking-wider mb-1">Provider</label>
        <select value={provider} onChange={(e) => handleProviderChange(e.target.value)}
          className="w-full bg-surface-alt border border-line rounded-lg px-3 py-1.5 text-sm text-ink focus:outline-none focus:border-accent">
          <optgroup label="Local"> {providers.filter(p => p.type === 'local').map(p => <option key={p.id} value={p.id}>{p.label}</option>)} </optgroup>
          <optgroup label="Cloud"> {providers.filter(p => p.type === 'cloud').map(p => <option key={p.id} value={p.id}>{p.label}</option>)} </optgroup>
          <optgroup label="Built-in"> {providers.filter(p => p.type === 'builtin').map(p => <option key={p.id} value={p.id}>{p.label}</option>)} </optgroup>
          <optgroup label="Custom"> {providers.filter(p => p.type === 'custom').map(p => <option key={p.id} value={p.id}>{p.label}</option>)} </optgroup>
        </select>
      </div>

      {/* URL or GGUF */}
      {isBuiltin ? (
        <div>
          <label className="block text-[10px] text-muted uppercase tracking-wider mb-1">GGUF Model File</label>
          <div className="flex gap-1">
            <input type="text" value={roleConfig.gguf_path || ''} onChange={(e) => onChange('gguf_path', e.target.value)}
              placeholder="C:\models\qwen2.5-3b.gguf"
              className="flex-1 bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink font-mono focus:outline-none focus:border-accent" />
            <button onClick={pickGguf} className="px-2 py-1.5 bg-surface-alt hover:bg-line border border-line rounded text-xs text-muted">Browse</button>
          </div>
          {downloadedModels.length > 0 && (
            <div className="mt-1">
              <label className="block text-[10px] text-muted mb-1">Downloaded models</label>
              <select value={roleConfig.gguf_path || ''}
                onChange={(e) => onChange('gguf_path', e.target.value)}
                className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent">
                <option value="">Select a downloaded model...</option>
                {downloadedModels.map(m => (
                  <option key={m.path} value={m.path}>{m.name} ({m.size_mb} MB)</option>
                ))}
              </select>
            </div>
          )}
          {llamaStatus && !llamaStatus.installed && (
            <div className="mt-2 p-2 bg-amber-900/20 border border-amber-800/50 rounded text-[10px]">
              <p className="text-amber-300 mb-1">llama-cpp-python not installed:</p>
              <div className="flex flex-wrap gap-1">
                {Object.entries(llamaStatus.variants).map(([v, lbl]) => (
                  <button key={v} onClick={() => doInstall(v)} disabled={installingLlama}
                    className="px-1.5 py-0.5 bg-surface-alt hover:bg-line disabled:opacity-50 border border-line rounded text-ink/80"
                    title={lbl as string}>{installingLlama ? '...' : v.toUpperCase()}</button>
                ))}
              </div>
            </div>
          )}
          {llamaStatus?.installed && (
            <p className="mt-1 text-[10px] text-emerald-400">Installed ({llamaStatus.version})</p>
          )}
        </div>
      ) : (
        <div>
          <label className="block text-[10px] text-muted uppercase tracking-wider mb-1">API Base URL</label>
          <input type="text" value={roleConfig.base_url || ''} onChange={(e) => onChange('base_url', e.target.value)}
            className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink font-mono focus:outline-none focus:border-accent" />
        </div>
      )}

      {(provider === 'custom' || provider === 'custom-anthropic' || provider === 'anthropic') && (
        <div>
          <label className="block text-[10px] text-muted uppercase tracking-wider mb-1">API Format</label>
          <select value={roleConfig.api_format || 'openai'} onChange={(e) => onChange('api_format', e.target.value)}
            className="w-full bg-surface-alt border border-line rounded-lg px-3 py-1.5 text-sm text-ink focus:outline-none focus:border-accent">
            <option value="openai">OpenAI-compatible (POST /chat/completions)</option>
            <option value="anthropic">Anthropic-compatible (POST /messages)</option>
          </select>
        </div>
      )}

      {isAzure && (
        <div>
          <label className="block text-[10px] text-muted uppercase tracking-wider mb-1">API Version</label>
          <input type="text" value={roleConfig.api_version || ''} onChange={(e) => onChange('api_version', e.target.value)}
            placeholder="2024-02-15-preview"
            className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink font-mono focus:outline-none focus:border-accent" />
        </div>
      )}

      {(needsKey || provider === 'custom') && (
        <div>
          <label className="block text-[10px] text-muted uppercase tracking-wider mb-1">API Key</label>
          <div className="flex gap-1">
            <input type={showKey ? 'text' : 'password'} value={roleConfig.api_key || ''}
              onChange={(e) => onChange('api_key', e.target.value)} placeholder="sk-..."
              className="flex-1 bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink font-mono focus:outline-none focus:border-accent" />
            <button onClick={() => setShowKey(!showKey)} className="px-1 text-xs text-muted/60">{showKey ? '***' : '...'}</button>
          </div>
        </div>
      )}

      {/* Model */}
      <div>
        <label className="block text-[10px] text-muted uppercase tracking-wider mb-1">Model</label>
        <div className="flex gap-1.5">
          <input type="text" value={roleConfig.model || ''} onChange={(e) => onChange('model', e.target.value)}
            className="flex-1 bg-surface-alt border border-line rounded-lg px-2.5 py-1.5 text-sm text-ink focus:outline-none focus:border-accent"
            list={`models-${label.replace(/\s/g, '')}`} />
          <button type="button" onClick={fetchModels} disabled={fetchingModels} className="px-3 text-xs bg-surface-alt hover:bg-line border border-line rounded-lg text-ink font-medium disabled:opacity-50 transition-colors"
            title="Lấy danh sách model từ provider">{fetchingModels ? 'Đang lấy…' : 'Fetch'}</button>
        </div>
        {availableModels.length > 0 && (() => {
          const q = modelFilter.trim().toLowerCase()
          const filtered = q ? availableModels.filter((m) => m.toLowerCase().includes(q)) : availableModels
          return (
            <div className="mt-2 rounded-lg border border-line bg-surface-alt/50 p-2 space-y-1.5">
              <div className="flex items-center justify-between gap-2">
                <span className="text-[10px] font-medium text-emerald-600 dark:text-emerald-400">
                  Chọn model ({availableModels.length})
                </span>
                {availableModels.length > 8 && (
                  <input
                    type="text"
                    value={modelFilter}
                    onChange={(e) => setModelFilter(e.target.value)}
                    placeholder="Lọc tên model…"
                    className="w-40 bg-surface border border-line rounded px-2 py-0.5 text-[11px] text-ink placeholder-muted/60 focus:outline-none focus:border-accent"
                  />
                )}
              </div>
              <div className="max-h-36 overflow-y-auto flex flex-wrap gap-1.5">
                {filtered.map((m) => {
                  const active = roleConfig.model === m
                  return (
                    <button
                      key={m}
                      type="button"
                      onClick={() => onChange('model', m)}
                      className={`px-2 py-1 rounded-md text-[11px] font-mono border transition-colors ${
                        active
                          ? 'bg-accent text-white border-accent font-medium shadow-xs'
                          : 'bg-surface border-line text-ink hover:border-accent/50 hover:bg-surface-alt'
                      }`}
                    >
                      {m}
                    </button>
                  )
                })}
                {filtered.length === 0 && (
                  <span className="text-[11px] text-muted">Không có model khớp “{modelFilter}”.</span>
                )}
              </div>
            </div>
          )
        })()}
        {availableModels.length > 0 && (
          <datalist id={`models-${label.replace(/\s/g, '')}`}>
            {availableModels.map((m) => <option key={m} value={m} />)}
          </datalist>
        )}
      </div>

      {/* ── Reasoning ─────────────────────────── */}
      <div className="border-t border-line pt-3">
        <h5 className="text-[10px] text-muted uppercase tracking-wider mb-2">Suy luận (Reasoning)</h5>
        <div className="flex flex-wrap gap-3">
          <label className="flex-1 min-w-[120px] text-[10px] text-muted">
            <span className="block mb-1">Thinking</span>
            <select
              value={roleConfig.enable_thinking || 'auto'}
              onChange={(e) => onChange('enable_thinking', e.target.value)}
              className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent"
            >
              <option value="auto">Auto (mặc định của model)</option>
              <option value="on">Bật suy luận</option>
              <option value="off">Tắt suy luận</option>
            </select>
          </label>
          <label className="flex-1 min-w-[120px] text-[10px] text-muted">
            <span className="block mb-1">Effort (độ sâu)</span>
            <select
              value={roleConfig.reasoning_effort || ''}
              onChange={(e) => onChange('reasoning_effort', e.target.value)}
              className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink focus:outline-none focus:border-accent"
            >
              <option value="">Mặc định</option>
              <option value="low">Thấp</option>
              <option value="medium">Vừa</option>
              <option value="high">Cao</option>
              <option value="max">Tối đa</option>
            </select>
          </label>
        </div>
        <div className="mt-2 p-2.5 bg-amber-500/10 border border-amber-500/35 rounded-lg text-[10px] leading-relaxed text-amber-800 dark:text-amber-300">
          <p className="font-semibold mb-1">⚠️ Lưu ý khi chỉnh</p>
          <ul className="list-disc pl-4 space-y-0.5 text-amber-800/90 dark:text-amber-300/90">
            <li><b>Hiện chỉ áp dụng cho DeepSeek V4</b> (flash/pro). Provider khác sẽ bỏ qua 2 mục này.</li>
            <li><b>Tắt suy luận</b>: rẻ &amp; nhanh hơn (ít token output), NHƯNG khi dịch lô nhiều đoạn dễ <b>bỏ sót / để nguyên tiếng gốc ở các đoạn giữa</b>. Với vai trò <b>Dịch (translator)</b> nên để <b>Auto</b> hoặc <b>Bật</b>.</li>
            <li><b>Effort cao</b> → suy luận kỹ hơn, chất lượng nhỉnh hơn nhưng <b>tốn token &amp; chậm hơn</b>. <b>Thấp</b> → nhanh/rẻ, đủ cho việc đơn giản.</li>
            <li><b>Sampling (Temperature/Top P…)</b>: Temperature cao → văn sáng tạo hơn nhưng dễ <b>lệch thuật ngữ/tên</b>; quá thấp → văn cứng, máy móc.</li>
          </ul>
        </div>
      </div>

      {/* ── Sampling ─────────────────────────── */}
      <div className="border-t border-line pt-3">
        <h5 className="text-[10px] text-muted uppercase tracking-wider mb-2">Sampling</h5>
        <div className="flex flex-wrap gap-x-3 gap-y-2">
          {SAMPLING_FIELDS.map(f => (
            <Slider key={f.key} field={f} value={roleConfig[f.key] || f.default}
              onChange={(v) => onChange(f.key, v)} isLocal={isLocal} />
          ))}
          <div className="w-24">
            <label className="block text-[10px] text-muted mb-1">Max Tokens</label>
            <input type="number" value={roleConfig.max_tokens || 2048}
              onChange={(e) => onChange('max_tokens', e.target.value)} min={256} max={65536} step={256}
              className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-sm text-ink focus:outline-none focus:border-accent" />
          </div>
        </div>
      </div>

      {/* ── Advanced ─────────────────────────── */}
      <div>
        <button onClick={() => setShowAdvanced(!showAdvanced)}
          className="flex items-center gap-1 text-[10px] text-muted hover:text-ink/60 transition-colors">
          <span>{showAdvanced ? '\u25BC' : '\u25B6'}</span> Advanced Sampling
        </button>
        {showAdvanced && (
          <div className="mt-2">
            <SamplingAdvancedPanel roleConfig={roleConfig} onChange={onChange} isLocal={isLocal} />
          </div>
        )}
      </div>

      {/* ── Local Engine (llama.cpp only) ── */}
      {isBuiltin && (
        <div>
          <button onClick={() => setShowEngine(!showEngine)}
            className="flex items-center gap-1 text-[10px] text-muted hover:text-ink/60 transition-colors">
            <span>{showEngine ? '\u25BC' : '\u25B6'}</span> Local Engine
          </button>
          {showEngine && (
            <div className="mt-2 flex flex-wrap gap-x-3 gap-y-2">
              {ENGINE_FIELDS.map(f => (
                <Slider key={f.key} field={f} value={roleConfig[f.key] || f.default}
                  onChange={(v) => onChange(f.key, v)} isLocal={true} />
              ))}
            </div>
          )}
        </div>
      )}

      {message && <p className={`text-[10px] ${message.startsWith('Found') || message.startsWith('Installed') ? 'text-emerald-400' : 'text-red-400'}`}>{message}</p>}
    </div>
  )
}

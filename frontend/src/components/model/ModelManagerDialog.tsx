/**
 * ModelManagerDialog — the full AI settings dialog, reorganized around a
 * model-manager mental model:
 *
 *   Quick presets → Roles → Translation mode guide → Connection test → Advanced
 *
 * Replaces the flat AiSettingsDialog scroll area. Keeps the same save/test
 * behavior and the same backend payload shape. `AiSettingsDialog` is kept as
 * a thin compatibility wrapper.
 */
import { useState, useEffect } from 'react'
import { useAppStore } from '../../stores/app'
import {
  getDirectorStatus, updateAiConfig, getAiConfig, getGlobalAiConfig, updateGlobalAiConfig,
  listProviders,
  getVietPhraseStatus, downloadVietPhrase,
  type DirectorStatus, type ProviderInfo, type VietPhraseStatus,
} from '../../services/api'
import QuickStartModels from '../QuickStartModels'
import { ProviderPresetCards, type ModelPreset } from './ProviderPresetCards'
import { TranslationModeGuide } from './TranslationModeGuide'
import { ConnectionTestPanel } from './ConnectionTestPanel'
import { RoleConfigPanel } from './RoleConfigPanel'
import { LocalEnginePanel } from './LocalEnginePanel'

interface Props { projectId: string; show: boolean; onClose: () => void }

const ANTHROPIC_FORMAT_PROVIDERS = new Set(['custom-anthropic'])

// Reasoning controls round-trip: the UI uses 'auto' | 'on' | 'off' strings, but the
// backend's enable_thinking is tri-state null | true | false.
const thinkingToUi = (v: unknown): string => (v === true ? 'on' : v === false ? 'off' : 'auto')
const thinkingToBackend = (v: string): boolean | null => (v === 'on' ? true : v === 'off' ? false : null)

function defaultConfig() {
  return {
    provider: 'ollama', model: 'qwen2.5:3b',
    base_url: 'http://localhost:11434/v1', api_key: '',
    temperature: '0.3', max_tokens: '2048',
    gguf_path: '', api_version: '', api_format: 'openai',
    top_p: '1.0', top_k: '0', repeat_penalty: '1.1', min_p: '0.0',
    presence_penalty: '0.0', frequency_penalty: '0.0', seed: '-1', stop: '',
    n_ctx: '4096', n_gpu_layers: '0', n_threads: '0',
    enable_thinking: 'auto', reasoning_effort: '',
  }
}

// ─── Main dialog ────────────────────────────────────────────

export default function ModelManagerDialog({ projectId, show, onClose }: Props) {
  const [providers, setProviders] = useState<ProviderInfo[]>([])
  const [mode, setMode] = useState<'shared' | 'separate'>('shared')
  const [activeTab, setActiveTab] = useState<'director' | 'translator'>('director')

  const [sharedConfig, setSharedConfig] = useState<Record<string, string>>(defaultConfig())
  const [directorConfig, setDirectorConfig] = useState<Record<string, string>>(() => ({ ...defaultConfig() }))
  const [translatorConfig, setTranslatorConfig] = useState<Record<string, string>>(() => ({ ...defaultConfig(), temperature: '0.6' }))
  const [loadStrategy, setLoadStrategy] = useState('auto')
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [status, setStatus] = useState<DirectorStatus | null>(null)
  const [showQuickStart, setShowQuickStart] = useState(false)
  const [showVietPhrase, setShowVietPhrase] = useState(false)
  const [vietPhraseStatus, setVietPhraseStatus] = useState<VietPhraseStatus | null>(null)
  const [vietPhraseDownloading, setVietPhraseDownloading] = useState(false)
  const [vietPhraseError, setVietPhraseError] = useState('')

  const { addActivityEntry, setDirectorConnected } = useAppStore()

  const applyConfig = (cfg: Record<string, unknown>) => {
    const str = (v: unknown, fallback = '') => (v != null ? String(v) : fallback)
    if (cfg.mode) setMode(cfg.mode as 'shared' | 'separate')
    if (cfg.load_strategy) setLoadStrategy(str(cfg.load_strategy, 'auto'))

    const shared: Record<string, string> = {
      provider: str(cfg.provider, 'ollama'),
      model: str(cfg.model, 'qwen2.5:3b'),
      base_url: str(cfg.base_url, 'http://localhost:11434/v1'),
      api_key: str(cfg.api_key, ''),
      temperature: str(cfg.temperature, '0.3'),
      max_tokens: str(cfg.max_tokens, '2048'),
      gguf_path: str(cfg.gguf_path, ''),
      api_version: str(cfg.api_version, ''),
      api_format: str(cfg.api_format, 'openai'),
      top_p: str(cfg.top_p, '1.0'),
      top_k: str(cfg.top_k, '0'),
      repeat_penalty: str(cfg.repeat_penalty, '1.1'),
      min_p: str(cfg.min_p, '0.0'),
      presence_penalty: str(cfg.presence_penalty, '0.0'),
      frequency_penalty: str(cfg.frequency_penalty, '0.0'),
      seed: str(cfg.seed, '-1'),
      stop: Array.isArray(cfg.stop) ? cfg.stop.join(', ') : str(cfg.stop, ''),
      n_ctx: str(cfg.n_ctx, '4096'),
      n_gpu_layers: str(cfg.n_gpu_layers, '0'),
      n_threads: str(cfg.n_threads, '0'),
      enable_thinking: thinkingToUi(cfg.enable_thinking),
      reasoning_effort: str(cfg.reasoning_effort, ''),
    }
    setSharedConfig(shared)

    const dirRaw = (cfg.director as Record<string, unknown>) || {}
    const dirStop = Array.isArray(dirRaw.stop) ? dirRaw.stop.join(', ') : str(dirRaw.stop, '')
    setDirectorConfig({
      ...shared,
      ...Object.fromEntries(Object.entries(dirRaw).map(([k, v]) => [k, k === 'stop' ? dirStop : str(v)])),
      enable_thinking: 'enable_thinking' in dirRaw ? thinkingToUi(dirRaw.enable_thinking) : shared.enable_thinking,
      reasoning_effort: 'reasoning_effort' in dirRaw ? str(dirRaw.reasoning_effort, '') : shared.reasoning_effort,
    })

    const trRaw = (cfg.translator as Record<string, unknown>) || {}
    const trStop = Array.isArray(trRaw.stop) ? trRaw.stop.join(', ') : str(trRaw.stop, '')
    setTranslatorConfig({
      ...shared,
      ...Object.fromEntries(Object.entries(trRaw).map(([k, v]) => [k, k === 'stop' ? trStop : str(v)])),
      enable_thinking: 'enable_thinking' in trRaw ? thinkingToUi(trRaw.enable_thinking) : shared.enable_thinking,
      reasoning_effort: 'reasoning_effort' in trRaw ? str(trRaw.reasoning_effort, '') : shared.reasoning_effort,
    })
  }

  useEffect(() => {
    if (!show) return
    listProviders().then(setProviders).catch(() => {})
    const loadConfig = projectId
      ? getAiConfig(projectId)
      : getGlobalAiConfig()
    loadConfig.then(applyConfig).catch(() => {})
    if (projectId) {
      getDirectorStatus(projectId).then(setStatus).catch(() => {})
    }
    getVietPhraseStatus().then(setVietPhraseStatus).catch(() => {})
  }, [show, projectId])

  const updateField = (role: 'shared' | 'director' | 'translator', field: string, value: string) => {
    if (role === 'shared') setSharedConfig((prev) => ({ ...prev, [field]: value }))
    else if (role === 'director') setDirectorConfig((prev) => ({ ...prev, [field]: value }))
    else setTranslatorConfig((prev) => ({ ...prev, [field]: value }))
  }

  const isDualLocal = mode === 'separate' &&
    (providers.find(p => p.id === directorConfig.provider)?.type === 'local' || directorConfig.provider === 'llamacpp') &&
    (providers.find(p => p.id === translatorConfig.provider)?.type === 'local' || translatorConfig.provider === 'llamacpp')

  const parseStop = (s: string): string[] => {
    if (!s) return []
    return s.split(',').map(x => x.trim()).filter(Boolean)
  }

  const applyPreset = (preset: ModelPreset) => {
    // Fill the currently-visible config (shared or the active role in separate mode).
    const target = mode === 'separate' ? (activeTab === 'director' ? 'director' : 'translator') : 'shared'
    updateField(target, 'provider', preset.provider)
    updateField(target, 'model', preset.model)
    updateField(target, 'base_url', preset.base_url)
    if (preset.provider === 'llamacpp') {
      updateField(target, 'gguf_path', '')
    }
    updateField(target, 'api_format', ANTHROPIC_FORMAT_PROVIDERS.has(preset.provider) ? 'anthropic' : 'openai')
  }

  const buildPayload = (): Record<string, unknown> => {
    const payload: Record<string, unknown> = { mode, load_strategy: loadStrategy }
    Object.assign(payload, sharedConfig)
    payload.stop = parseStop(sharedConfig.stop)
    payload.enable_thinking = thinkingToBackend(sharedConfig.enable_thinking)
    if (mode === 'separate') {
      payload.director = { ...directorConfig, stop: parseStop(directorConfig.stop), enable_thinking: thinkingToBackend(directorConfig.enable_thinking) }
      payload.translator = { ...translatorConfig, stop: parseStop(translatorConfig.stop), enable_thinking: thinkingToBackend(translatorConfig.enable_thinking) }
    }
    return payload
  }

  const handleSave = async () => {
    setSaving(true)
    try {
      const payload = buildPayload()
      if (projectId) {
        await updateAiConfig(projectId, payload as any)
        const s = await getDirectorStatus(projectId).catch(() => null)
        if (s) { setStatus(s); setDirectorConnected(s.connected) }
      } else {
        await updateGlobalAiConfig(payload)
      }
      addActivityEntry({ type: 'system', message: 'AI config saved' + (projectId ? '' : ' (global)') })
      setMessage('Saved!')
      setTimeout(onClose, 600)
    } catch (e: any) { setMessage(e.message) }
    finally { setSaving(false) }
  }

  const handleDownloadVietPhrase = async () => {
    setVietPhraseDownloading(true)
    setVietPhraseError('')
    try {
      await downloadVietPhrase()
      const poll = setInterval(async () => {
        try {
          const status = await getVietPhraseStatus()
          setVietPhraseStatus(status)
          if (status.loaded) {
            clearInterval(poll)
            setVietPhraseDownloading(false)
          }
        } catch {
          clearInterval(poll)
          setVietPhraseDownloading(false)
          setVietPhraseError('Failed to check status')
        }
      }, 2000)
    } catch (e: any) {
      setVietPhraseError(e.message || 'Download failed')
      setVietPhraseDownloading(false)
    }
  }


  if (!show) return null

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <div className="bg-surface border border-line rounded-xl w-[680px] max-h-[90vh] overflow-y-auto p-6 shadow-2xl">
        {/* Header */}
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-lg font-semibold text-ink">Model Manager</h2>
          <button onClick={onClose} className="text-muted hover:text-ink/80 text-xl">×</button>
        </div>

        {/* Quick presets */}
        <div className="mb-4">
          <ProviderPresetCards onApply={applyPreset} />
        </div>

        {/* Mode toggle */}
        <div className="flex gap-1 mb-4 bg-surface-alt rounded-lg p-1">
          <button onClick={() => setMode('shared')}
            className={`flex-1 py-1.5 text-xs rounded-md transition-colors ${mode === 'shared' ? 'bg-line text-ink' : 'text-muted hover:text-ink/80'}`}>
            Shared (use for all)
          </button>
          <button onClick={() => setMode('separate')}
            className={`flex-1 py-1.5 text-xs rounded-md transition-colors ${mode === 'separate' ? 'bg-line text-ink' : 'text-muted hover:text-ink/80'}`}>
            Separate per role
          </button>
        </div>

        {mode === 'shared' && (
          <RoleConfigPanel label="Default" icon="Config" roleConfig={sharedConfig}
            onChange={(f, v) => updateField('shared', f, v)} providers={providers} projectId={projectId} />
        )}

        {mode === 'separate' && (
          <>
            <div className="flex gap-1 mb-3">
              <button onClick={() => setActiveTab('director')}
                className={`flex-1 py-1.5 text-xs rounded-md transition-colors ${activeTab === 'director' ? 'bg-accent/10 border border-accent text-accent' : 'bg-surface-alt text-muted hover:text-ink/80'}`}>
                Director AI
              </button>
              <button onClick={() => setActiveTab('translator')}
                className={`flex-1 py-1.5 text-xs rounded-md transition-colors ${activeTab === 'translator' ? 'bg-blue-900/50 border border-blue-700 text-blue-200' : 'bg-surface-alt text-muted hover:text-ink/80'}`}>
                Translator AI
              </button>
            </div>

            {activeTab === 'director' && (
              <RoleConfigPanel label="Director" icon="Director" roleConfig={directorConfig}
                onChange={(f, v) => updateField('director', f, v)} providers={providers} projectId={projectId} />
            )}
            {activeTab === 'translator' && (
              <RoleConfigPanel label="Translator" icon="Translator" roleConfig={translatorConfig}
                onChange={(f, v) => updateField('translator', f, v)} providers={providers} projectId={projectId} />
            )}

            {isDualLocal && (
              <div className="mt-3 p-3 bg-amber-900/20 border border-amber-800/50 rounded-lg text-xs">
                <p className="text-amber-300 font-medium mb-1">Memory Warning</p>
                <p className="text-amber-400/80 mb-2">
                  Both Director and Translator use local models. Loading two models simultaneously may exceed your RAM/VRAM.
                </p>
                <div>
                  <label className="text-muted mb-1 block">Load Strategy:</label>
                  <div className="flex gap-1">
                    {[
                      { v: 'auto', l: 'Auto', d: 'Load one at a time automatically' },
                      { v: 'sequential', l: 'Sequential', d: 'Director first, unload, then Translator' },
                      { v: 'parallel', l: 'Parallel', d: 'Load both (needs more RAM)' },
                    ].map(({ v, l, d }) => (
                      <button key={v} onClick={() => setLoadStrategy(v)}
                        className={`flex-1 p-1.5 rounded text-[10px] border transition-colors ${loadStrategy === v ? 'bg-amber-900/30 border-amber-700 text-amber-200' : 'bg-surface-alt border-line text-muted hover:text-ink/80'}`}
                        title={d}>{l}</button>
                    ))}
                  </div>
                </div>
              </div>
            )}

            {directorConfig.provider !== translatorConfig.provider && (
              <div className="mt-2 p-2 bg-surface-alt/50 border border-line rounded-lg text-[10px] text-muted">
                Director: <span className="text-accent">{providers.find(p => p.id === directorConfig.provider)?.label}</span>
                {' -> '}
                Translator: <span className="text-blue-400">{providers.find(p => p.id === translatorConfig.provider)?.label}</span>
              </div>
            )}
          </>
        )}

        {/* Status */}
        {status && (
          <div className={`mt-3 p-2 rounded text-xs ${status.connected ? 'bg-emerald-900/20 border border-emerald-800 text-emerald-300' : 'bg-red-900/20 border border-red-800 text-red-300'}`}>
            {status.connected ? `Connected (${status.provider}/${status.model})` : `Not connected (${status.provider})`}
          </div>
        )}
        {message && !message.startsWith('Found') && (
          <p className={`mt-1 text-xs ${message === 'Saved!' || message === 'Connected!' ? 'text-emerald-400' : 'text-red-400'}`}>{message}</p>
        )}

        {/* Translation mode guide */}
        <div className="mt-4">
          <TranslationModeGuide />
        </div>

        {/* Connection test */}
        <div className="mt-4">
          <ConnectionTestPanel buildPayload={buildPayload} />
        </div>

        {/* QuickStart */}
        <div className="mt-4 border-t border-line pt-3">
          <button onClick={() => setShowQuickStart(!showQuickStart)}
            className="flex items-center gap-1 text-xs text-muted hover:text-ink/80 transition-colors">
            <span>{showQuickStart ? '\u25BC' : '\u25B6'}</span>
            QuickStart: Recommended Small Models
          </button>
          {showQuickStart && (
            <div className="mt-2">
              <QuickStartModels
                onSelectModel={(modelId) => {
                  if (mode === 'separate' && activeTab === 'director') {
                    updateField('director', 'model', modelId)
                    updateField('director', 'provider', 'ollama')
                  } else if (mode === 'separate' && activeTab === 'translator') {
                    updateField('translator', 'model', modelId)
                    updateField('translator', 'provider', 'ollama')
                  } else {
                    updateField('shared', 'model', modelId)
                    updateField('shared', 'provider', 'ollama')
                  }
                }}
              />
            </div>
          )}
        </div>

        {/* VietPhrase Dictionary */}
        <div className="mt-4 border-t border-line pt-3">
          <button onClick={() => setShowVietPhrase(!showVietPhrase)}
            className="flex items-center gap-1 text-xs text-muted hover:text-ink/80 transition-colors">
            <span>{showVietPhrase ? '\u25BC' : '\u25B6'}</span>
            VietPhrase Dictionary (ZH→VI)
          </button>
          {showVietPhrase && (
            <div className="mt-2">
              {vietPhraseStatus === null ? (
                <p className="text-xs text-muted">Checking...</p>
              ) : vietPhraseStatus.loaded ? (
                <div className="flex items-center justify-between">
                  <span className="text-xs text-emerald-400">
                    Loaded {vietPhraseStatus.entry_count} entries
                  </span>
                </div>
              ) : vietPhraseDownloading ? (
                <p className="text-xs text-amber-400">Downloading...</p>
              ) : (
                <div>
                  <p className="text-xs text-amber-400 mb-2">Not downloaded (~32 MB)</p>
                  <button onClick={handleDownloadVietPhrase}
                    className="px-3 py-1 text-xs bg-accent hover:bg-accent-hover text-white rounded transition-colors">
                    Download VietPhrase Dictionary
                  </button>
                </div>
              )}
              {vietPhraseError && (
                <p className="text-xs text-red-400 mt-1">{vietPhraseError}</p>
              )}
            </div>
          )}
        </div>

        <div className="mt-4 border-t border-line pt-3">
          <LocalEnginePanel />
        </div>

        {/* Actions */}
        <div className="flex gap-2 mt-4">
          <button onClick={handleSave} disabled={saving}
            className="flex-1 py-2 text-sm bg-accent hover:bg-accent disabled:opacity-50 text-white rounded font-medium">
            {saving ? 'Saving...' : 'Save Settings'}
          </button>
        </div>

        {/* Re-launch onboarding */}
        <div className="mt-4 pt-3 border-t border-line">
          <button
            onClick={() => {
              localStorage.removeItem('mayachan_onboarded')
              window.location.reload()
            }}
            className="text-[10px] text-muted hover:text-ink/60"
          >
            Hiện lại thiết lập ban đầu
          </button>
        </div>
      </div>
    </div>
  )
}

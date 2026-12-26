/**
 * ProviderHub — full-page AI provider manager (replaces the ModelManager dialog).
 *
 * Layout follows the "model manager" UX of LM Studio / Jan / SillyTavern:
 *   Scope banner → Mode toggle → Role tabs → Provider card grid → Detail form
 *   → Connection test → Save
 *
 * Supports all three roles (director / translator / assistant). The backend
 * `AiConfig` already persists `assistant`; an untouched assistant falls back
 * to the director config server-side.
 */
import { useEffect, useMemo, useState } from 'react'
import { useAppStore } from '../stores/app'
import { useI18n } from '../hooks/useI18n'
import {
  getDirectorStatus, updateAiConfig, getAiConfig, resetProjectAiConfig, getGlobalAiConfig, updateGlobalAiConfig,
  listProviders, discoverLocalProviders,
  type DirectorStatus, type ProviderInfo, type ProjectData, type LocalProviderDiscovery,
} from '../services/api'
import { ProviderPresetCards, type ModelPreset } from './model/ProviderPresetCards'
import { ConnectionTestPanel } from './model/ConnectionTestPanel'
import { RoleConfigPanel } from './model/RoleConfigPanel'
import { LocalEnginePanel } from './model/LocalEnginePanel'
import { Icons, Badge } from './Icons'
import { DirectorAvatar, TranslatorAvatar } from './Characters'

type Role = 'director' | 'translator' | 'assistant'
type Scope = 'project' | 'global'

const ANTHROPIC_FORMAT_PROVIDERS = new Set(['custom-anthropic'])

const thinkingToUi = (v: unknown): string => (v === true ? 'on' : v === false ? 'off' : 'auto')
const thinkingToBackend = (v: string): boolean | null => (v === 'on' ? true : v === 'off' ? false : null)

const ROLE_META: Record<Role, { label: string; hint: string }> = {
  director: { label: 'Director AI', hint: 'Plans, analyzes & extracts memory. Wants reasoning + quality.' },
  translator: { label: 'Translator AI', hint: 'Bulk per-chunk translation. Wants speed + low cost.' },
  assistant: { label: 'Assistant AI', hint: 'Front-desk chat / console. Small & fast is fine.' },
}

function defaultConfig(temp = '0.3') {
  return {
    provider: 'ollama', model: 'qwen2.5:3b',
    base_url: 'http://localhost:11434/v1', api_key: '',
    temperature: temp, max_tokens: '2048',
    gguf_path: '', api_version: '', api_format: 'openai',
    top_p: '1.0', top_k: '0', repeat_penalty: '1.1', min_p: '0.0',
    presence_penalty: '0.0', frequency_penalty: '0.0', seed: '-1', stop: '',
    n_ctx: '4096', n_gpu_layers: '0', n_threads: '0',
    enable_thinking: 'auto', reasoning_effort: '',
  }
}

const TYPE_GROUPS: { type: string; label: string }[] = [
  { type: 'local', label: 'Local' },
  { type: 'cloud', label: 'Cloud' },
  { type: 'builtin', label: 'Built-in' },
  { type: 'custom', label: 'Custom' },
]

function typeBadge(type: string) {
  switch (type) {
    case 'local': return <Badge variant="success">Local</Badge>
    case 'cloud': return <Badge variant="info">Cloud</Badge>
    case 'builtin': return <Badge variant="warning">Built-in</Badge>
    default: return <Badge>Custom</Badge>
  }
}

export default function ProviderHub({ project }: { project: ProjectData | null }) {
  const { t } = useI18n()
  const { addActivityEntry, setDirectorConnected } = useAppStore()
  const [providers, setProviders] = useState<ProviderInfo[]>([])
  const [scope, setScope] = useState<Scope>('global')
  const [hasProjectOverride, setHasProjectOverride] = useState(false)
  const [mode, setMode] = useState<'shared' | 'separate'>('shared')
  const [activeRole, setActiveRole] = useState<Role>('director')
  const [sharedConfig, setSharedConfig] = useState<Record<string, string>>(defaultConfig())
  const [directorConfig, setDirectorConfig] = useState<Record<string, string>>(() => ({ ...defaultConfig() }))
  const [translatorConfig, setTranslatorConfig] = useState<Record<string, string>>(() => ({ ...defaultConfig('0.6') }))
  const [assistantConfig, setAssistantConfig] = useState<Record<string, string>>(() => ({ ...defaultConfig('0.5') }))
  const [loadStrategy, setLoadStrategy] = useState('auto')
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [discoveringLocal, setDiscoveringLocal] = useState(false)
  const [localDiscovery, setLocalDiscovery] = useState<LocalProviderDiscovery | null>(null)

  const handleDiscoverLocal = async () => {
    setDiscoveringLocal(true)
    try {
      const res = await discoverLocalProviders()
      setLocalDiscovery(res)
    } catch {
      setLocalDiscovery({
        ollama: { running: false, base_url: 'http://localhost:11434/v1', models: [] },
        lmstudio: { running: false, base_url: 'http://localhost:1234/v1', models: [] },
        total_models: 0,
      })
    } finally {
      setDiscoveringLocal(false)
    }
  }

  const applyLocalModel = (providerId: 'ollama' | 'lmstudio', baseUrl: string, modelId: string) => {
    updateField(visibleRole, 'provider', providerId === 'ollama' ? 'ollama' : 'lmstudio')
    updateField(visibleRole, 'base_url', baseUrl)
    updateField(visibleRole, 'model', modelId)
    updateField(visibleRole, 'api_key', '')
    updateField(visibleRole, 'api_format', 'openai')
    updateField(visibleRole, 'temperature', '0.25')
    updateField(visibleRole, 'max_tokens', '4096')
    setMessage(`Selected local model: ${modelId} (${providerId}) — click Save to apply`)
  }
  const [status, setStatus] = useState<DirectorStatus | null>(null)

  const projectId = scope === 'project' ? project?.id || '' : ''

  // When switching projects, check if the project has its own override;
  // default to 'project' only if overridden, otherwise edit 'global' (default).
  useEffect(() => {
    if (!project?.id) {
      setScope('global')
      setHasProjectOverride(false)
      return
    }
    getAiConfig(project.id)
      .then((cfg) => {
        const overridden = Boolean(cfg.is_override)
        setHasProjectOverride(overridden)
        setScope(overridden ? 'project' : 'global')
      })
      .catch(() => {
        setHasProjectOverride(false)
        setScope('global')
      })
  }, [project?.id]) // eslint-disable-line react-hooks/exhaustive-deps

  const applyConfig = (cfg: Record<string, unknown>) => {
    const str = (v: unknown, fallback = '') => (v != null ? String(v) : fallback)
    const asObject = (v: unknown): Record<string, unknown> =>
      v !== null && typeof v === 'object' && !Array.isArray(v) ? v as Record<string, unknown> : {}
    if (cfg.mode) setMode(cfg.mode as 'shared' | 'separate')
    if (cfg.load_strategy) setLoadStrategy(str(cfg.load_strategy, 'auto'))

    const toStr = (raw: Record<string, unknown>, fallback: Record<string, string>): Record<string, string> => {
      const out: Record<string, string> = { ...fallback }
      for (const key of Object.keys(fallback)) {
        if (!(key in raw) || key === 'stop' || key === 'enable_thinking') continue
        out[key] = str(raw[key], fallback[key])
      }
      if ('stop' in raw) out.stop = Array.isArray(raw.stop) ? raw.stop.join(', ') : str(raw.stop, fallback.stop)
      if ('enable_thinking' in raw) out.enable_thinking = thinkingToUi(raw.enable_thinking)
      return out
    }

    const shared = toStr(cfg, defaultConfig())
    setSharedConfig(shared)
    setDirectorConfig(toStr(asObject(cfg.director), shared))
    setTranslatorConfig(toStr(asObject(cfg.translator), { ...shared, temperature: '0.6' }))
    setAssistantConfig(toStr(asObject(cfg.assistant), { ...shared, temperature: '0.5' }))
  }

  useEffect(() => {
    listProviders().then(setProviders).catch(() => {})
  }, [])

  useEffect(() => {
    setMessage('')
    const load = projectId ? getAiConfig(projectId) : getGlobalAiConfig()
    load.then(applyConfig).catch(() => {})
    if (projectId) {
      getDirectorStatus(projectId).then(setStatus).catch(() => {})
    } else {
      setStatus(null)
    }
  }, [projectId])

  const roleConfigs: Record<Role | 'shared', Record<string, string>> = useMemo(() => ({
    shared: sharedConfig,
    director: directorConfig,
    translator: translatorConfig,
    assistant: assistantConfig,
  }), [sharedConfig, directorConfig, translatorConfig, assistantConfig])

  const updateField = (role: 'shared' | Role, field: string, value: string) => {
    const setters = { shared: setSharedConfig, director: setDirectorConfig, translator: setTranslatorConfig, assistant: setAssistantConfig }
    setters[role]((prev) => ({ ...prev, [field]: value }))
  }

  // The config currently being edited (shared, or the active role tab)
  const visibleRole: 'shared' | Role = mode === 'shared' ? 'shared' : activeRole
  const visibleConfig = roleConfigs[visibleRole]

  const selectProvider = (providerId: string) => {
    const preset = providers.find((p) => p.id === providerId)
    updateField(visibleRole, 'provider', providerId)
    if (preset) {
      updateField(visibleRole, 'base_url', preset.base_url)
      const current = visibleConfig
      const prevPreset = providers.find((p) => p.id === current.provider)
      if (!current.model || current.model === prevPreset?.default_model) {
        updateField(visibleRole, 'model', preset.default_model)
      }
      if (!preset.requires_key) updateField(visibleRole, 'api_key', '')
    }
    updateField(visibleRole, 'api_format', ANTHROPIC_FORMAT_PROVIDERS.has(providerId) ? 'anthropic' : 'openai')
  }

  const applyPreset = (preset: ModelPreset) => {
    updateField(visibleRole, 'provider', preset.provider)
    updateField(visibleRole, 'model', preset.model)
    updateField(visibleRole, 'base_url', preset.base_url)
    if (preset.provider === 'llamacpp') updateField(visibleRole, 'gguf_path', '')
    updateField(visibleRole, 'api_format', ANTHROPIC_FORMAT_PROVIDERS.has(preset.provider) ? 'anthropic' : 'openai')
  }

  const isDualLocal =
    mode === 'separate' &&
    (providers.find((p) => p.id === directorConfig.provider)?.type === 'local' || directorConfig.provider === 'llamacpp') &&
    (providers.find((p) => p.id === translatorConfig.provider)?.type === 'local' || translatorConfig.provider === 'llamacpp')

  const parseStop = (s: string): string[] => {
    if (!s) return []
    return s.split(',').map((x) => x.trim()).filter(Boolean)
  }

  const buildPayload = (): Record<string, unknown> => {
    const payload: Record<string, unknown> = { mode, load_strategy: loadStrategy }
    Object.assign(payload, sharedConfig)
    payload.stop = parseStop(sharedConfig.stop)
    payload.enable_thinking = thinkingToBackend(sharedConfig.enable_thinking)
    if (mode === 'separate') {
      const pack = (c: Record<string, string>) => ({ ...c, stop: parseStop(c.stop), enable_thinking: thinkingToBackend(c.enable_thinking) })
      payload.director = pack(directorConfig)
      payload.translator = pack(translatorConfig)
      payload.assistant = pack(assistantConfig)
    }
    return payload
  }

  const handleSave = async () => {
    setSaving(true)
    setMessage('')
    try {
      const payload = buildPayload()
      if (projectId) {
        await updateAiConfig(projectId, payload as never)
        setHasProjectOverride(true)
        const s = await getDirectorStatus(projectId).catch(() => null)
        if (s) { setStatus(s); setDirectorConnected(s.connected) }
      } else {
        await updateGlobalAiConfig(payload)
        if (project?.id && !hasProjectOverride) {
          const s = await getDirectorStatus(project.id).catch(() => null)
          if (s) { setStatus(s); setDirectorConnected(s.connected) }
        }
      }
      addActivityEntry({ type: 'system', message: 'AI provider config saved' + (projectId ? ` (${project?.name})` : ' (global)') })
      setMessage('Saved!')
    } catch (e: unknown) {
      setMessage(e instanceof Error ? e.message : 'Save failed')
    } finally {
      setSaving(false)
    }
  }

  return (
    <div className="flex-1 overflow-y-auto p-6">
      <div className="max-w-5xl mx-auto flex flex-col gap-5">
        {/* Header */}
        <div>
          <h2 className="text-lg font-display font-semibold text-ink flex items-center gap-2">
            <Icons.Plug size={18} />
            {t('providers.title', 'AI Providers')}
          </h2>
          <p className="text-xs text-muted mt-1">
            {t('providers.subtitle', 'Pick a provider for each AI role. Director plans, Translator translates, Assistant chats.')}
          </p>
        </div>

        {/* Scope banner */}
        <div className="flex items-center gap-2 flex-wrap">
          {project ? (
            <>
              <div className="flex gap-1 bg-surface-alt rounded-lg p-1 border border-line">
                <button
                  onClick={() => setScope('global')}
                  className={`px-3 py-1.5 text-xs rounded-md transition-colors ${scope === 'global' ? 'bg-accent text-white font-medium' : 'text-muted hover:text-ink'}`}
                >
                  {t('providers.globalDefaults', 'Mặc định Global')}
                </button>
                <button
                  onClick={() => setScope('project')}
                  className={`px-3 py-1.5 text-xs rounded-md transition-colors ${scope === 'project' ? 'bg-accent text-white font-medium' : 'text-muted hover:text-ink'}`}
                >
                  {t('providers.projectOverride', 'Riêng cho dự án')}: {project.name}
                </button>
              </div>
              {hasProjectOverride ? (
                <button
                  type="button"
                  onClick={async () => {
                    try {
                      await resetProjectAiConfig(project.id)
                      setHasProjectOverride(false)
                      setScope('global')
                      const g = await getGlobalAiConfig()
                      applyConfig(g)
                      const s = await getDirectorStatus(project.id).catch(() => null)
                      if (s) { setStatus(s); setDirectorConnected(s.connected) }
                      setMessage('Đã chuyển dự án về dùng mặc định Global!')
                    } catch (e: any) {
                      setMessage(e?.message || 'Reset failed')
                    }
                  }}
                  className="text-[11px] px-2.5 py-1.5 rounded-lg border border-amber-500/40 bg-amber-500/10 text-amber-700 dark:text-amber-300 hover:bg-amber-500/20 transition-colors"
                  title="Xóa cấu hình riêng của dự án này để tự động dùng cấu hình Global"
                >
                  ↺ {t('providers.useGlobalDefault', 'Dùng lại mặc định Global')}
                </button>
              ) : (
                <span className="text-[11px] text-muted px-2.5 py-1.5 rounded-lg bg-surface-alt border border-line">
                  {scope === 'global'
                    ? t('providers.usingGlobalHint', `Dự án "${project.name}" đang tự động dùng cấu hình Global`)
                    : t('providers.willOverrideHint', `Bấm Lưu để tạo cấu hình riêng cho "${project.name}"`)}
                </span>
              )}
            </>
          ) : (
            <span className="text-[11px] text-muted px-2.5 py-1.5 rounded-lg bg-surface-alt border border-line">
              {t('providers.editingGlobal', 'Đang chỉnh cấu hình Global mặc định (mọi dự án chưa chỉnh riêng sẽ tự dùng cấu hình này)')}
            </span>
          )}
          {status && (
            <span className={`text-[11px] px-2.5 py-1.5 rounded-lg border ${status.connected ? 'bg-emerald-500/10 border-emerald-500/35 text-emerald-700 dark:text-emerald-300' : 'bg-red-500/10 border-red-500/35 text-red-700 dark:text-red-300'}`}>
              {status.connected ? `Connected (${status.provider}/${status.model})` : `Not connected (${status.provider})`}
            </span>
          )}
        </div>

        {/* Quick presets */}
        <ProviderPresetCards onApply={applyPreset} />

        {/* 1-Click Local AI Auto-Detect (Ollama / LM Studio) */}
        <div className="rounded-xl border border-line bg-surface/60 px-4 py-3 space-y-2.5">
          <div className="flex items-center justify-between gap-3 flex-wrap">
            <div>
              <div className="text-xs font-semibold text-ink flex items-center gap-1.5">
                <Icons.Zap size={13} className="text-accent" />
                {t('providers.discoverLocalTitle', '1-Click Local AI (Ollama / LM Studio)')}
              </div>
              <div className="text-[11px] text-muted">
                {t('providers.discoverLocalHint', 'Tự quét model đang chạy ở localhost (:11434 / :1234) để dịch offline 0đ — cũng hỗ trợ nhập nhiều API key ngăn cách bằng dấu phẩy cho cloud.')}
              </div>
            </div>
            <button
              onClick={() => void handleDiscoverLocal()}
              disabled={discoveringLocal}
              className="flex items-center gap-1.5 px-3 py-1.5 rounded-lg bg-surface-alt hover:bg-line border border-line text-xs font-medium text-ink disabled:opacity-40 transition-colors"
            >
              {discoveringLocal ? <Icons.Loader size={12} className="animate-spin" /> : <Icons.RefreshCw size={12} />}
              {discoveringLocal ? t('common.scanning', 'Đang quét...') : t('providers.scanLocal', 'Quét Local AI')}
            </button>
          </div>
          {localDiscovery && (
            <div className="flex flex-wrap items-center gap-2 pt-1 border-t border-line/60 text-xs">
              {localDiscovery.total_models === 0 ? (
                <span className="text-[11px] text-muted">
                  Không tìm thấy Ollama (:11434) hay LM Studio (:1234) đang chạy. Hãy bật ứng dụng local rồi quét lại.
                </span>
              ) : (
                <>
                  {localDiscovery.ollama.models.map((m) => (
                    <button
                      key={`ollama-${m.id}`}
                      onClick={() => applyLocalModel('ollama', localDiscovery.ollama.base_url, m.id)}
                      className="px-2.5 py-1 rounded-full border border-emerald-500/35 bg-emerald-500/10 hover:bg-emerald-500/20 text-emerald-400 text-[11px] font-medium transition-colors"
                    >
                      Ollama · {m.id}{m.size_gb ? ` (${m.size_gb} GB)` : ''}
                    </button>
                  ))}
                  {localDiscovery.lmstudio.models.map((m) => (
                    <button
                      key={`lms-${m.id}`}
                      onClick={() => applyLocalModel('lmstudio', localDiscovery.lmstudio.base_url, m.id)}
                      className="px-2.5 py-1 rounded-full border border-blue-500/35 bg-blue-500/10 hover:bg-blue-500/20 text-blue-400 text-[11px] font-medium transition-colors"
                    >
                      LM Studio · {m.id}
                    </button>
                  ))}
                </>
              )}
            </div>
          )}
        </div>

        {/* Mode toggle */}
        <div className="flex gap-1 bg-surface-alt rounded-lg p-1 max-w-md">
          <button
            onClick={() => setMode('shared')}
            className={`flex-1 py-1.5 text-xs rounded-md transition-colors ${mode === 'shared' ? 'bg-line text-ink' : 'text-muted hover:text-ink/80'}`}
          >
            {t('providers.shared', 'Shared (one for all)')}
          </button>
          <button
            onClick={() => setMode('separate')}
            className={`flex-1 py-1.5 text-xs rounded-md transition-colors ${mode === 'separate' ? 'bg-line text-ink' : 'text-muted hover:text-ink/80'}`}
          >
            {t('providers.separate', 'Separate per role')}
          </button>
        </div>

        {/* Role tabs (separate mode) */}
        {mode === 'separate' && (
          <div className="grid grid-cols-1 sm:grid-cols-3 gap-2">
            {(Object.keys(ROLE_META) as Role[]).map((role) => {
              const active = activeRole === role
              const cfg = roleConfigs[role]
              const preset = providers.find((p) => p.id === cfg.provider)
              return (
                <button
                  key={role}
                  onClick={() => setActiveRole(role)}
                  className={`text-left p-3 rounded-xl border transition-colors ${
                    active ? 'border-accent/60 bg-accent/5' : 'border-line bg-surface/50 hover:border-accent/30'
                  }`}
                >
                  <span className="flex items-center gap-2 text-sm font-medium text-ink">
                    {role === 'director' && <DirectorAvatar size={20} status="idle" />}
                    {role === 'translator' && <TranslatorAvatar size={20} status="idle" />}
                    {role === 'assistant' && <Icons.MessageSquare size={16} />}
                    {ROLE_META[role].label}
                  </span>
                  <span className="block text-[10px] text-muted mt-1 leading-snug">{ROLE_META[role].hint}</span>
                  <span className="block text-[11px] text-accent mt-1.5 truncate">
                    {preset?.label || cfg.provider} · <span className="font-mono">{cfg.model}</span>
                  </span>
                </button>
              )
            })}
          </div>
        )}

        {/* Provider card grid */}
        <div>
          <h4 className="text-[10px] text-muted uppercase tracking-wider mb-2">
            {t('providers.pick', 'Provider')} — {mode === 'shared' ? 'Shared' : ROLE_META[activeRole].label}
          </h4>
          <div className="flex flex-col gap-3">
            {TYPE_GROUPS.map(({ type, label }) => {
              const items = providers.filter((p) => p.type === type)
              if (items.length === 0) return null
              return (
                <div key={type}>
                  <div className="text-[10px] uppercase tracking-widest text-muted/60 mb-1.5">{label}</div>
                  <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-4 gap-2">
                    {items.map((p) => {
                      const selected = visibleConfig.provider === p.id
                      return (
                        <button
                          key={p.id}
                          onClick={() => selectProvider(p.id)}
                          className={`text-left p-2.5 rounded-lg border transition-colors ${
                            selected
                              ? 'border-accent bg-accent/10'
                              : 'border-line bg-surface-alt/60 hover:border-accent/40 hover:bg-surface'
                          }`}
                        >
                          <span className="flex items-center justify-between gap-1">
                            <span className="text-xs font-medium text-ink truncate">{p.label}</span>
                            {selected && <Icons.Check size={14} className="text-accent shrink-0" />}
                          </span>
                          <span className="block text-[10px] text-muted mt-0.5 font-mono truncate">{p.default_model}</span>
                          <span className="flex items-center gap-1 mt-1.5">
                            {typeBadge(p.type)}
                            {p.requires_key && <Badge variant="warning">Key</Badge>}
                          </span>
                        </button>
                      )
                    })}
                  </div>
                </div>
              )
            })}
            {providers.length === 0 && (
              <p className="text-xs text-muted">Loading providers…</p>
            )}
          </div>
        </div>

        {/* Detail form for the visible role */}
        <div className="rounded-xl border border-line bg-surface/50 p-4">
          <RoleConfigPanel
            label={mode === 'shared' ? 'Shared' : ROLE_META[activeRole].label}
            icon=""
            roleConfig={visibleConfig}
            onChange={(f, v) => updateField(visibleRole, f, v)}
            providers={providers}
            projectId={projectId}
          />
        </div>

        {isDualLocal && (
          <div className="p-3 bg-amber-900/20 border border-amber-800/50 rounded-lg text-xs">
            <p className="text-amber-300 font-medium mb-1">Memory Warning</p>
            <p className="text-amber-400/80 mb-2">
              Both Director and Translator use local models. Loading two models simultaneously may exceed your RAM/VRAM.
            </p>
            <div className="flex gap-1 max-w-md">
              {[
                { v: 'auto', l: 'Auto' },
                { v: 'sequential', l: 'Sequential' },
                { v: 'parallel', l: 'Parallel' },
              ].map(({ v, l }) => (
                <button
                  key={v}
                  onClick={() => setLoadStrategy(v)}
                  className={`flex-1 p-1.5 rounded text-[10px] border transition-colors ${loadStrategy === v ? 'bg-amber-900/30 border-amber-700 text-amber-200' : 'bg-surface-alt border-line text-muted hover:text-ink/80'}`}
                >
                  {l}
                </button>
              ))}
            </div>
          </div>
        )}

        {/* Connection test + save */}
        <div className="flex flex-col gap-3">
          <ConnectionTestPanel buildPayload={buildPayload} />
          {message && (
            <p className={`text-xs ${message === 'Saved!' ? 'text-emerald-400' : 'text-red-400'}`}>{message}</p>
          )}
          <div className="flex gap-2 sticky bottom-0 pb-1">
            <button
              onClick={handleSave}
              disabled={saving}
              className="flex-1 py-2.5 text-sm bg-accent hover:bg-accent disabled:opacity-50 text-white rounded-lg font-medium transition-colors"
            >
              {saving ? 'Saving…' : t('providers.save', 'Save provider settings')}
            </button>
          </div>
        </div>

        {/* Local engine */}
        <div className="rounded-xl border border-line bg-surface/50 p-4">
          <LocalEnginePanel />
        </div>
      </div>
    </div>
  )
}

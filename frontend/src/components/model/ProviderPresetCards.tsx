/**
 * ProviderPresetCards — one-click preset shortcuts that fill the
 * provider/model/base_url fields. Nothing is saved until the user
 * clicks Save in the dialog.
 */
import { useI18n } from '../../hooks/useI18n'

export interface ModelPreset {
  id: string
  label: string
  provider: string
  model: string
  base_url: string
  roles: string[]
  note: string
}

export const MODEL_PRESETS: ModelPreset[] = [
  {
    id: 'deepseek-cheap',
    label: 'DeepSeek cheap',
    provider: 'deepseek',
    model: 'deepseek-chat',
    base_url: 'https://api.deepseek.com/v1',
    roles: ['translator', 'assistant'],
    note: 'Cheap cloud default for Fast Translate or AI Balanced tier',
  },
  {
    id: 'quality-cloud',
    label: 'Quality cloud',
    provider: 'anthropic',
    model: 'claude-sonnet-4-5-20250929',
    base_url: 'https://api.anthropic.com/v1',
    roles: ['director', 'translator', 'assistant'],
    note: 'Better for full AI Quality tier; costs more',
  },
  {
    id: 'ollama-local',
    label: 'Ollama local',
    provider: 'ollama',
    model: 'qwen2.5:3b',
    base_url: 'http://localhost:11434/v1',
    roles: ['director', 'translator', 'assistant'],
    note: 'Private, free, slower on CPU',
  },
  {
    id: 'builtin-gguf',
    label: 'Built-in GGUF',
    provider: 'llamacpp',
    model: 'local-gguf',
    base_url: '',
    roles: ['director', 'translator'],
    note: 'No Ollama required; pick a GGUF file',
  },
]

interface ProviderPresetCardsProps {
  onApply: (preset: ModelPreset) => void
}

export function ProviderPresetCards({ onApply }: ProviderPresetCardsProps) {
  const { t } = useI18n()
  return (
    <div>
      <h4 className="text-[10px] text-muted uppercase tracking-wider mb-2">
        {t('modelManager.presets', 'Quick presets')}
      </h4>
      <div className="grid grid-cols-2 gap-2">
        {MODEL_PRESETS.map((preset) => (
          <button
            key={preset.id}
            onClick={() => onApply(preset)}
            className="text-left p-2.5 rounded-lg border border-line bg-surface-alt/60 hover:border-accent/40 hover:bg-surface transition-colors"
          >
            <span className="block text-xs font-medium text-ink">{preset.label}</span>
            <span className="block text-[10px] text-muted mt-0.5">{preset.model}</span>
            <span className="block text-[9px] text-muted/70 mt-0.5 leading-snug">{preset.note}</span>
          </button>
        ))}
      </div>
    </div>
  )
}

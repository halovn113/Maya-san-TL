/**
 * SamplingAdvancedPanel — advanced sampling sliders + stop sequences.
 * Extracted from the original AiSettingsDialog for the Model Manager layout.
 */
import { useI18n } from '../../hooks/useI18n'

const ADVANCED_FIELDS = [
  { key: 'min_p', label: 'Min P', min: 0, max: 1, step: 0.05, default: '0.0', tooltip: '0.0 = disabled. Filters tokens below P * top_prob' },
  { key: 'presence_penalty', label: 'Presence Penalty', min: -2, max: 2, step: 0.1, default: '0.0', tooltip: 'Positive = encourage new topics, negative = stay on topic' },
  { key: 'frequency_penalty', label: 'Frequency Penalty', min: -2, max: 2, step: 0.1, default: '0.0', tooltip: 'Positive = reduce repetition of frequent words' },
  { key: 'seed', label: 'Seed', min: -1, max: 999999, step: 1, default: '-1', tooltip: '-1 = random. Fixed seed = reproducible output' },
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

export function SamplingAdvancedPanel({
  roleConfig, onChange, isLocal,
}: {
  roleConfig: Record<string, string>
  onChange: (field: string, value: string) => void
  isLocal: boolean
}) {
  const { t } = useI18n()
  return (
    <div className="flex flex-wrap gap-x-3 gap-y-2">
      {ADVANCED_FIELDS.map((f) => (
        <Slider key={f.key} field={f} value={roleConfig[f.key] || f.default}
          onChange={(v) => onChange(f.key, v)} isLocal={isLocal} />
      ))}
      <div className="w-full">
        <label className="block text-[10px] text-muted mb-1">
          {t('modelManager.stopSequences', 'Stop Sequences (comma-separated)')}
        </label>
        <input type="text" value={roleConfig.stop || ''}
          onChange={(e) => onChange('stop', e.target.value)}
          placeholder="e.g. \n\n, END"
          className="w-full bg-surface-alt border border-line rounded-lg px-2 py-1.5 text-xs text-ink font-mono focus:outline-none focus:border-accent" />
      </div>
    </div>
  )
}

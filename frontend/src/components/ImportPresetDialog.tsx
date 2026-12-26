/**
 * ImportPresetDialog — import presets that guide the user through the best
 * import workflow for their file type. Guidance + parser options, not new
 * parsers. Game/renpy presets are marked Preview/TODO until tests exist.
 */
import { useState } from 'react'
import { useI18n } from '../hooks/useI18n'
import { Icons } from './Icons'

interface ImportPreset {
  id: string
  title: string
  extensions: string
  rule: string
  preview?: boolean
}

const PRESETS: ImportPreset[] = [
  {
    id: 'subtitle',
    title: 'Subtitle',
    extensions: '.srt, .ass, .ssa, .vtt',
    rule: 'Preserve cue order and timing.',
  },
  {
    id: 'novel',
    title: 'Novel / ebook',
    extensions: '.epub, .docx, .txt, .md',
    rule: 'Preserve chapters/paragraphs.',
  },
  {
    id: 'game-json',
    title: 'Game JSON',
    extensions: '.json',
    rule: 'Translate string values only, never keys.',
  },
  {
    id: 'spreadsheet',
    title: 'Spreadsheet',
    extensions: '.xlsx, .ods, .csv',
    rule: 'User chooses text column later.',
  },
  {
    id: 'renpy',
    title: 'Ren\u2019Py',
    extensions: '.rpy',
    rule: 'Preserve variables/tags, translate dialogue only.',
    preview: true,
  },
  {
    id: 'translator-pp',
    title: 'Translator++',
    extensions: '.json, .xlsx',
    rule: 'Preserve context IDs.',
    preview: true,
  },
]

const GAME_SAFE_RULES = [
  'Do not modify keys, IDs, placeholders, variables, escape codes, or tags.',
  'Translate only human-visible text.',
  'Keep line breaks unless user changes export setting.',
]

interface ImportPresetDialogProps {
  onClose: () => void
  onPick: (presetId: string) => void
}

export function ImportPresetDialog({ onClose, onPick }: ImportPresetDialogProps) {
  const { t } = useI18n()
  const [selected, setSelected] = useState<string>('novel')

  const selectedPreset = PRESETS.find((p) => p.id === selected)!

  return (
    <div className="fixed inset-0 bg-black/60 flex items-center justify-center z-50">
      <div className="bg-surface border border-line rounded-xl w-[620px] max-h-[90vh] overflow-y-auto p-6 shadow-2xl">
        <div className="flex items-center justify-between mb-4">
          <h2 className="text-lg font-semibold text-ink">{t('importPreset.title', 'Import Preset')}</h2>
          <button onClick={onClose} className="text-muted hover:text-ink/80 text-xl">×</button>
        </div>
        <p className="text-xs text-muted mb-4">
          {t('importPreset.subtitle', 'Pick a preset to guide how your file is parsed.')}
        </p>

        <div className="grid grid-cols-1 sm:grid-cols-2 gap-2">
          {PRESETS.map((p) => (
            <button
              key={p.id}
              onClick={() => setSelected(p.id)}
              className={`text-left p-3 rounded-lg border transition-colors ${
                selected === p.id
                  ? 'border-accent bg-accent/10'
                  : 'border-line bg-surface-alt/50 hover:border-accent/40'
              }`}
            >
              <span className="flex items-center gap-2 text-xs font-medium text-ink">
                {p.title}
                {p.preview && (
                  <span className="text-[9px] uppercase tracking-widest px-1.5 py-0.5 rounded-full bg-amber-900/30 text-amber-300">
                    {t('importPreset.preview', 'Preview')}
                  </span>
                )}
              </span>
              <span className="block text-[10px] text-muted mt-1">{p.extensions}</span>
            </button>
          ))}
        </div>

        {/* Selected preset details */}
        <div className="mt-4 p-3 rounded-lg bg-surface-alt/60 border border-line">
          <div className="text-xs font-medium text-ink mb-1">{selectedPreset.title}</div>
          <div className="text-[11px] text-muted">{selectedPreset.rule}</div>
          {selected === 'game-json' && (
            <div className="mt-2 pt-2 border-t border-line">
              <div className="text-[10px] text-amber-300 font-medium mb-1">
                {t('importPreset.gameSafeTitle', 'Game localization safe mode')}
              </div>
              <ul className="text-[10px] text-muted list-disc pl-4 flex flex-col gap-0.5">
                {GAME_SAFE_RULES.map((r, i) => (
                  <li key={i}>{r}</li>
                ))}
              </ul>
            </div>
          )}
        </div>

        <div className="flex gap-2 mt-4 justify-end">
          <button onClick={onClose}
            className="px-4 py-2 text-sm bg-surface-alt hover:bg-line border border-line rounded text-ink/80">
            {t('common.cancel', 'Cancel')}
          </button>
          <button onClick={() => onPick(selectedPreset.id)}
            className="px-4 py-2 text-sm bg-accent hover:bg-accent text-white rounded font-medium">
            {t('importPreset.usePreset', 'Use preset')}
          </button>
        </div>
      </div>
    </div>
  )
}

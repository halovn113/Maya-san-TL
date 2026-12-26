/**
 * TranslationModeGuide — teaches the difference between the three main
 * translation modes and the three AI tiers. Purely informational.
 */
import { useI18n } from '../../hooks/useI18n'

export function TranslationModeGuide() {
  const { t } = useI18n()
  return (
    <div className="rounded-lg border border-line bg-surface-alt/40 p-3">
      <h4 className="text-[10px] text-muted uppercase tracking-wider mb-2">
        {t('modelManager.modeGuide', 'Translation mode guide')}
      </h4>
      <ul className="text-[11px] text-muted flex flex-col gap-1.5">
        <li>
          <span className="text-amber-400 font-medium">{t('modelManager.modeInstant', 'Instant')}</span>{' '}
          — {t('modelManager.modeInstantDesc', 'Uses MT / local dictionary path. No context.')}
        </li>
        <li>
          <span className="text-blue-400 font-medium">{t('modelManager.modeFast', 'Fast')}</span>{' '}
          — {t('modelManager.modeFastDesc', 'Uses Translator role only. No Director memory.')}
        </li>
        <li>
          <span className="text-emerald-400 font-medium">{t('modelManager.modeAi', 'AI')}</span>{' '}
          — {t('modelManager.modeAiDesc', 'Uses Director + Translator + tier preset.')}
        </li>
      </ul>
      <h4 className="text-[10px] text-muted uppercase tracking-wider mt-3 mb-2">
        {t('modelManager.tierGuide', 'AI tier guide')}
      </h4>
      <ul className="text-[11px] text-muted flex flex-col gap-1.5">
        <li>
          <span className="font-medium text-ink/80">{t('modelManager.tierFast', 'AI Fast tier')}</span>{' '}
          — {t('modelManager.tierFastDesc', 'Cheaper/faster project AI. Less delta/context, more concurrency.')}
        </li>
        <li>
          <span className="font-medium text-ink/80">{t('modelManager.tierBalanced', 'AI Balanced tier')}</span>{' '}
          — {t('modelManager.tierBalancedDesc', 'Default. Balanced cost/quality.')}
        </li>
        <li>
          <span className="font-medium text-ink/80">{t('modelManager.tierQuality', 'AI Quality tier')}</span>{' '}
          — {t('modelManager.tierQualityDesc', 'Final prose. Slower, stricter, thinking where supported.')}
        </li>
      </ul>
    </div>
  )
}

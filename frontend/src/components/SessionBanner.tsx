/**
 * SessionBanner - Ephemeral session indicator bar
 *
 * Shown at the top of the workspace when the user is translating
 * without a project (ephemeral session mode).
 */

import { useAppStore } from '../stores/app'
import { useI18n } from '../hooks/useI18n'
import { Icons } from './Icons'
import { Button } from './ui'

interface SessionBannerProps {
  onSaveAsProject: () => void
}

export function SessionBanner({ onSaveAsProject }: SessionBannerProps) {
  const session = useAppStore((s) => s.session)
  const { t } = useI18n()

  if (!session?.session_id) return null

  return (
    <div className="flex items-center gap-2 px-4 py-1.5 bg-surface-alt border-b border-line text-xs text-ink">
      <Icons.AlertTriangle size={12} className="text-amber-400 shrink-0" />
      <span className="text-muted">
        {t('session.tempBanner', 'Working in a temporary session — translations will be lost when you exit')}
      </span>
      <Button variant="ghost" size="xs" onClick={onSaveAsProject} className="ml-auto">
        {t('session.saveAsProject', 'Save as project')}
      </Button>
    </div>
  )
}

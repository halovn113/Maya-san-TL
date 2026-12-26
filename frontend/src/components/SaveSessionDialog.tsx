/**
 * SaveSessionDialog - Modal for saving an ephemeral session as a project.
 *
 * Appears when the user clicks "Save as project" from the session banner,
 * or when trying to open/create a project while an ephemeral session has content.
 */

import { useState } from 'react'
import { useI18n } from '../hooks/useI18n'
import { Button, Panel } from './ui'

interface SaveSessionDialogProps {
  onSave: (name: string) => void
  onDiscard: () => void
  onClose: () => void
}

export function SaveSessionDialog({ onSave, onDiscard, onClose }: SaveSessionDialogProps) {
  const [name, setName] = useState('')
  const { t } = useI18n()

  const handleSave = () => {
    const trimmed = name.trim()
    if (!trimmed) return
    onSave(trimmed)
  }

  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/60" onClick={onClose}>
      <Panel
        className="p-6 w-full max-w-md mx-4"
        onClick={(e) => e.stopPropagation()}
      >
        <h2 className="text-base font-semibold text-ink mb-1">
          {t('session.saveDialog.title', 'Save translation session as a project?')}
        </h2>
        <p className="text-xs text-muted mb-4">
          {t('session.saveDialog.name', 'Project name')}
        </p>

        <input
          autoFocus
          value={name}
          onChange={(e) => setName(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === 'Enter') handleSave()
            if (e.key === 'Escape') onClose()
          }}
          placeholder={t('session.saveDialog.name', 'Project name')}
          className="w-full px-3 py-2 rounded-lg bg-surface-alt border border-line text-sm text-ink placeholder:text-muted/50 outline-none focus:border-accent transition-colors mb-5"
        />

        <div className="flex items-center justify-end gap-3">
          <Button variant="ghost" size="sm" onClick={onDiscard}>
            {t('session.saveDialog.discard', 'Discard & continue')}
          </Button>
          <Button variant="primary" size="sm" onClick={handleSave} disabled={!name.trim()}>
            {t('session.saveDialog.save', 'Save')}
          </Button>
        </div>
      </Panel>
    </div>
  )
}

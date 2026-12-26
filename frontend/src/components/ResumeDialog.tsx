/**
 * ResumeDialog — modal prompts user to Continue or Start Over a paused translation.
 */

interface ResumeDialogProps {
  sessionTime?: string
  onContinue: () => void
  onStartOver: () => void
  onDismiss: () => void
  t: (key: string) => string
}

export default function ResumeDialog({ sessionTime, onContinue, onStartOver, onDismiss, t }: ResumeDialogProps) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/50 backdrop-blur-sm"
      onClick={onDismiss}>
      <div className="max-w-sm mx-4 bg-surface border border-line rounded-xl shadow-2xl overflow-hidden"
        onClick={e => e.stopPropagation()}>
        <div className="flex items-center justify-between px-5 py-3 border-b border-line">
          <span className="text-sm font-semibold text-ink">⏸ {t('translation.resume.title')}</span>
          <button onClick={onDismiss} className="text-muted hover:text-ink text-lg leading-none">&times;</button>
        </div>
        <div className="px-5 py-4 text-xs text-ink/80 leading-relaxed">
          {t('translation.resume.body')}
          {sessionTime && <span className="block mt-1 text-muted/60">({sessionTime})</span>}
        </div>
        <div className="px-5 py-3 border-t border-line flex justify-end gap-2">
          <button onClick={onStartOver}
            className="px-4 py-1.5 rounded-lg bg-surface-alt border border-line text-muted hover:text-ink text-xs font-medium transition-colors">
            {t('translation.resume.startOver')}
          </button>
          <button onClick={onContinue}
            className="px-4 py-1.5 rounded-lg bg-amber-600 hover:bg-amber-500 text-white text-xs font-medium transition-colors">
            {t('translation.resume.continueBtn')}
          </button>
        </div>
      </div>
    </div>
  )
}

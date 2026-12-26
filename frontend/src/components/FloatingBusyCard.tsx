/**
 * FloatingBusyCard — Floating bottom-center status card featuring Maya-san
 * for long-running operations (import, folder import, Whisper ASR, export)
 * with clear progress feedback, celebrate state, and 1-click "Mở tệp / thư mục".
 */

import { MayaChan, MayaMood } from './Characters'
import { Icons } from './Icons'

export interface BusyCardState {
  mood: MayaMood
  title: string
  detail?: string
  spinning?: boolean
  actionLabel?: string
  onAction?: () => void
}

interface FloatingBusyCardProps {
  state: BusyCardState | null
  onDismiss: () => void
}

export function FloatingBusyCard({ state, onDismiss }: FloatingBusyCardProps) {
  if (!state) return null

  const borderTone =
    state.mood === 'celebrate'
      ? 'border-emerald-500/40'
      : state.mood === 'error' || state.mood === 'scold'
        ? 'border-red-500/40'
        : 'border-accent/40'

  return (
    <div
      role="status"
      aria-live="polite"
      className={`fixed bottom-5 left-1/2 -translate-x-1/2 z-50 w-[min(92vw,460px)] rounded-2xl border ${borderTone} bg-surface/95 backdrop-blur-md shadow-2xl px-4 py-3 flex items-center gap-3.5 transition-all`}
    >
      <MayaChan size={52} mood={state.mood} />
      <div className="min-w-0 flex-1">
        <div className="flex items-center gap-2 text-xs font-semibold text-ink">
          {state.spinning && <Icons.Loader size={13} className="animate-spin text-accent shrink-0" />}
          <span className="truncate">{state.title}</span>
        </div>
        {state.detail && (
          <p className="text-[11px] text-muted mt-0.5 truncate" title={state.detail}>
            {state.detail}
          </p>
        )}
      </div>
      {state.actionLabel && state.onAction && (
        <button
          onClick={state.onAction}
          className="px-2.5 py-1.5 rounded-lg bg-accent hover:bg-accent-hover text-white text-[11px] font-medium shrink-0 transition-colors"
        >
          {state.actionLabel}
        </button>
      )}
      {!state.spinning && (
        <button
          onClick={onDismiss}
          className="p-1 rounded-lg text-muted hover:text-ink hover:bg-surface-alt text-xs shrink-0 transition-colors"
          aria-label="Đóng"
        >
          ×
        </button>
      )}
    </div>
  )
}

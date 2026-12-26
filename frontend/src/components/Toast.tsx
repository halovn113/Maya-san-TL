/**
 * Toast Notification System
 * Provides non-blocking toast notifications for actions.
 */

import { useEffect, useRef, useMemo } from 'react'
import { create } from 'zustand'

export type ToastType = 'success' | 'error' | 'warning' | 'info' | 'progress'

export interface Toast {
  id: string
  type: ToastType
  message: string
  detail?: string
  action?: { label: string; onClick: () => void }
  duration?: number
  progress?: number  // 0-100 for progress toasts
}

interface ToastProps {
  toasts: Toast[]
  onDismiss: (id: string) => void
}

const iconPaths: Record<ToastType, string> = {
  success: 'M9 12l2 2 4-4m6 2a9 9 0 11-18 0 9 9 0 0118 0z',
  error: 'M12 2a10 10 0 1010 10A10 10 0 0012 2z M15 9l-6 6m0-6l6 6',
  warning: 'M12 9v4m0 5h.01M21 12a9 9 0 11-16 0 9 9 0 0116 0z',  // triangle
  info: 'M12 16v-4m0-4h.01M12 2a10 10 0 100 20 10 10 0 000-20z',  // info circle
  progress: 'M12 2v4m0 16v4M4.93 4.93l2.83 2.83m11.31 11.31l2.83 2.83M2 12h4m16 0h4',  // loader
}

const typeStyles: Record<ToastType, { bg: string; border: string; icon: string; text: string }> = {
  success: { bg: 'bg-emerald-900/90', border: 'border-emerald-600', icon: 'text-emerald-400', text: 'text-emerald-100' },
  error: { bg: 'bg-red-900/90', border: 'border-red-600', icon: 'text-red-400', text: 'text-red-100' },
  warning: { bg: 'bg-amber-900/90', border: 'border-amber-600', icon: 'text-amber-400', text: 'text-amber-100' },
  info: { bg: 'bg-blue-900/90', border: 'border-blue-600', icon: 'text-blue-400', text: 'text-blue-100' },
  progress: { bg: 'bg-surface/90', border: 'border-line', icon: 'text-muted', text: 'text-ink' },
}

function ToastItem({ toast, onDismiss }: { toast: Toast; onDismiss: () => void }) {
  const styles = typeStyles[toast.type]
  const isProgress = toast.type === 'progress'

  const onDismissRef = useRef(onDismiss)
  onDismissRef.current = onDismiss

  useEffect(() => {
    if (toast.duration && toast.duration > 0) {
      const timer = setTimeout(() => onDismissRef.current(), toast.duration)
      return () => clearTimeout(timer)
    }
  }, [toast.duration])

  return (
    <div
      className={`
        flex items-start gap-3 px-4 py-3 rounded-lg border backdrop-blur-sm
        shadow-lg min-w-[300px] max-w-[400px] animate-slide-in
        ${styles.bg} ${styles.border}
      `}
    >
      {/* Icon */}
      <div className={`flex-shrink-0 w-5 h-5 ${styles.icon}`}>
        {isProgress && toast.progress !== undefined ? (
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" className="animate-spin">
            <circle cx="12" cy="12" r="10" strokeOpacity="0.25" />
            <path d="M12 2a10 10 0 0 1 10 10" strokeOpacity="1" />
          </svg>
        ) : (
          <svg viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round">
            <path d={iconPaths[toast.type]} />
          </svg>
        )}
      </div>

      {/* Content */}
      <div className="flex-1 min-w-0">
        <p className={`text-sm font-medium ${styles.text}`}>{toast.message}</p>
        {toast.detail && (
          <p className="text-xs text-muted mt-0.5 truncate">{toast.detail}</p>
        )}
        {toast.action && (
          <button
            onClick={() => { toast.action!.onClick(); onDismiss() }}
            className="mt-1.5 text-xs px-2.5 py-1 rounded-md bg-accent/80 hover:bg-accent text-white transition-colors"
          >
            {toast.action.label}
          </button>
        )}
        {isProgress && toast.progress !== undefined && (
          <div className="mt-2 h-1 bg-line rounded-full overflow-hidden">
            <div
              className="h-full bg-blue-500 transition-all duration-300"
              style={{ width: `${toast.progress}%` }}
            />
          </div>
        )}
      </div>

      {/* Dismiss */}
      <button
        onClick={onDismiss}
        className="flex-shrink-0 text-muted hover:text-ink/80 transition-colors"
      >
        <svg className="w-4 h-4" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2">
          <path d="M18 6L6 18M6 6l12 12" />
        </svg>
      </button>
    </div>
  )
}

export default function ToastContainer({ toasts, onDismiss }: ToastProps) {
  return (
    <div className="fixed bottom-4 right-4 z-50 flex flex-col gap-2">
      {toasts.map(toast => (
        <ToastItem
          key={toast.id}
          toast={toast}
          onDismiss={() => onDismiss(toast.id)}
        />
      ))}
    </div>
  )
}

// ─── Global Toast Store (shared across all components) ──────

let toastIdCounter = 0

interface ToastState {
  toasts: Toast[]
  addToast: (toast: Omit<Toast, 'id'>) => string
  dismissToast: (id: string) => void
  updateToast: (id: string, updates: Partial<Toast>) => void
}

const useToastStore = create<ToastState>((set) => ({
  toasts: [],
  addToast: (toast) => {
    const id = `toast_${++toastIdCounter}`
    set((s) => ({ toasts: [...s.toasts, { ...toast, id }] }))
    return id
  },
  dismissToast: (id) => {
    set((s) => ({ toasts: s.toasts.filter((t) => t.id !== id) }))
  },
  updateToast: (id, updates) => {
    set((s) => ({
      toasts: s.toasts.map((t) => (t.id === id ? { ...t, ...updates } : t)),
    }))
  },
}))

export function useToast() {
  const toasts = useToastStore((s) => s.toasts)
  const addToast = useToastStore((s) => s.addToast)
  const dismissToast = useToastStore((s) => s.dismissToast)
  const updateToast = useToastStore((s) => s.updateToast)

  // Memoized so the object identity is STABLE across renders.
  const toast = useMemo(() => ({
    success: (message: string, detail?: string, action?: Toast['action']) =>
      addToast({ type: 'success', message, detail, action, duration: 4000 }),
    error: (message: string, detail?: string, action?: Toast['action']) =>
      addToast({ type: 'error', message, detail, action, duration: 6000 }),
    warning: (message: string, detail?: string, action?: Toast['action']) =>
      addToast({ type: 'warning', message, detail, action, duration: 5000 }),
    info: (message: string, detail?: string, action?: Toast['action']) =>
      addToast({ type: 'info', message, detail, action, duration: 4000 }),
    progress: (message: string, detail?: string, progress?: number) =>
      addToast({ type: 'progress', message, detail, progress, duration: 0 }),
    update: (id: string, updates: Partial<Toast>) => updateToast(id, updates),
    dismiss: dismissToast,
  }), [addToast, dismissToast, updateToast])

  return { toasts, toast, dismissToast }
}
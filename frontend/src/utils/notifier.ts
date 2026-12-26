/**
 * notifier.ts — OS Desktop Notifications + lightweight Web Audio API chimes.
 * Zero external audio assets; works identically in Electron, Browser, and Tauri.
 */

const SOUND_KEY = 'maya-sound-enabled'
const NOTIFY_KEY = 'maya-desktop-notify-enabled'

export function isSoundEnabled(): boolean {
  try {
    return localStorage.getItem(SOUND_KEY) !== 'false'
  } catch {
    return true
  }
}

export function setSoundEnabled(enabled: boolean): void {
  try {
    localStorage.setItem(SOUND_KEY, enabled ? 'true' : 'false')
  } catch { /* ignore */ }
}

export function isDesktopNotifyEnabled(): boolean {
  try {
    return localStorage.getItem(NOTIFY_KEY) !== 'false'
  } catch {
    return true
  }
}

export function setDesktopNotifyEnabled(enabled: boolean): void {
  try {
    localStorage.setItem(NOTIFY_KEY, enabled ? 'true' : 'false')
  } catch { /* ignore */ }
}

let _audioCtx: AudioContext | null = null

function getAudioContext(): AudioContext | null {
  if (typeof window === 'undefined') return null
  const Ctor = window.AudioContext || (window as unknown as { webkitAudioContext?: typeof AudioContext }).webkitAudioContext
  if (!Ctor) return null
  if (!_audioCtx) _audioCtx = new Ctor()
  if (_audioCtx.state === 'suspended') {
    void _audioCtx.resume().catch(() => {})
  }
  return _audioCtx
}

/** Play a soft, non-intrusive chime synthesized via Web Audio API. */
export function playChime(kind: 'success' | 'error' | 'info' = 'success'): void {
  if (!isSoundEnabled()) return
  try {
    const ctx = getAudioContext()
    if (!ctx) return
    const now = ctx.currentTime
    // Pleasant 3-note ascending arpeggio for success, soft low 2-note for error
    const notes: [number, number, number][] =
      kind === 'success'
        ? [
            [523.25, 0.0, 0.14], // C5
            [659.25, 0.09, 0.16], // E5
            [783.99, 0.18, 0.28], // G5
          ]
        : kind === 'error'
          ? [
              [311.13, 0.0, 0.18], // Eb4
              [233.08, 0.14, 0.28], // Bb3
            ]
          : [
              [587.33, 0.0, 0.14], // D5
              [659.25, 0.1, 0.16], // E5
            ]

    for (const [freq, delay, dur] of notes) {
      const osc = ctx.createOscillator()
      const gain = ctx.createGain()
      osc.type = kind === 'error' ? 'triangle' : 'sine'
      osc.frequency.setValueAtTime(freq, now + delay)
      gain.gain.setValueAtTime(0.0001, now + delay)
      gain.gain.exponentialRampToValueAtTime(0.11, now + delay + 0.02)
      gain.gain.exponentialRampToValueAtTime(0.0001, now + delay + dur)
      osc.connect(gain)
      gain.connect(ctx.destination)
      osc.start(now + delay)
      osc.stop(now + delay + dur + 0.02)
    }
  } catch {
    // Audio playback blocked or unavailable — ignore silently
  }
}

/** Request browser/Electron notification permission safely. */
export function ensureNotifyPermission(): void {
  if (typeof window === 'undefined' || !('Notification' in window)) return
  if (Notification.permission === 'default') {
    void Notification.requestPermission().catch(() => {})
  }
}

/** Fire sound chime + OS Desktop Notification (when enabled). */
export function notifyEvent(
  kind: 'success' | 'error' | 'info',
  title: string,
  body?: string,
): void {
  playChime(kind)
  if (!isDesktopNotifyEnabled()) return
  if (typeof window === 'undefined' || !('Notification' in window)) return

  const show = () => {
    try {
      const n = new Notification(title, {
        body: body || undefined,
        icon: '/assets/maya-icon.png',
        silent: true, // We already play our own gentle Web Audio chime
      })
      n.onclick = () => {
        try { window.focus() } catch { /* ignore */ }
        n.close()
      }
    } catch { /* ignore */ }
  }

  if (Notification.permission === 'granted') {
    show()
  } else if (Notification.permission === 'default') {
    Notification.requestPermission()
      .then((perm) => { if (perm === 'granted') show() })
      .catch(() => {})
  }
}

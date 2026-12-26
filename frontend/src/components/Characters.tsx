/**
 * Characters — Original Maya-san anime chibi mascot (8 expressive PNG states:
 * happy, idle, working, reading, celebrate, scold, error, offline) +
 * Director & Translator status avatars.
 */

import { ImgHTMLAttributes, SVGProps } from 'react'

export type MayaMood =
  | 'happy'
  | 'reading'
  | 'working'
  | 'idle'
  | 'celebrate'
  | 'scold'
  | 'error'
  | 'offline'

type MayaProps = Omit<ImgHTMLAttributes<HTMLImageElement>, 'src'> & {
  size?: number
  mood?: MayaMood
}

const MOOD_ASSETS: Record<MayaMood, string> = {
  happy: '/assets/maya-happy.png',
  idle: '/assets/maya-idle.png',
  working: '/assets/maya-working.png',
  reading: '/assets/maya-reading.png',
  celebrate: '/assets/maya-celebrate.png',
  scold: '/assets/maya-scold.png',
  error: '/assets/maya-error.png',
  offline: '/assets/maya-offline.png',
}

const MOOD_FALLBACK: Record<MayaMood, string> = {
  happy: '/assets/maya-logo.svg',
  idle: '/assets/maya-logo.svg',
  working: '/assets/maya-logo.svg',
  reading: '/assets/maya-logo.svg',
  celebrate: '/assets/maya-happy.png',
  scold: '/assets/maya-working.png',
  error: '/assets/maya-working.png',
  offline: '/assets/maya-idle.png',
}

const MOOD_ALT: Record<MayaMood, string> = {
  happy: 'Maya-san (ready)',
  idle: 'Maya-san (waiting)',
  working: 'Maya-san (translating)',
  reading: 'Maya-san (reading)',
  celebrate: 'Maya-san (celebrating big milestone)',
  scold: 'Maya-san (needs API setup)',
  error: 'Maya-san (error or out of tokens)',
  offline: 'Maya-san (offline / disconnected)',
}

export function MayaChan({ size = 64, mood = 'happy', className = '', style, alt, ...props }: MayaProps) {
  return (
    <img
      src={MOOD_ASSETS[mood] || MOOD_ASSETS.happy}
      alt={alt || MOOD_ALT[mood]}
      width={size}
      height={size}
      draggable={false}
      style={{ width: size, height: size, ...style }}
      className={`inline-block shrink-0 object-contain select-none drop-shadow-xs transition-transform duration-200 ${
        mood === 'working' ? 'animate-pulse' : ''
      } ${className}`.trim()}
      onError={(e) => {
        const el = e.currentTarget as HTMLImageElement
        const fb = MOOD_FALLBACK[mood] || '/assets/maya-logo.svg'
        if (!el.src.endsWith(fb)) {
          el.src = fb
        } else if (!el.src.endsWith('/assets/maya-logo.svg')) {
          el.src = '/assets/maya-logo.svg'
        }
      }}
      {...props}
    />
  )
}

// ─── Director AI — brain icon character ───────────────────

type AIProps = SVGProps<SVGGElement> & { size?: number; status?: 'idle' | 'working' | 'error' }

export function DirectorAvatar({ size = 28, status = 'idle', ...props }: AIProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg" {...props as any}>
      <circle cx="16" cy="16" r="14" fill={status === 'error' ? '#7F1D1D' : '#8E3D94'} opacity="0.16" />
      <circle cx="16" cy="16" r="14" stroke={status === 'error' ? '#EF4444' : '#8E3D94'} strokeWidth="1.5" opacity="0.45" />
      <path d="M12 10 C9 10 8 12.5 9 14.5 C8 16 8.5 18.5 10.5 19.5 C10 21.5 12 23 14.5 22 L16 22 L16 10 Z"
        fill={status === 'working' ? '#A855F7' : status === 'error' ? '#EF4444' : '#8E3D94'} opacity="0.85" />
      <path d="M20 10 C23 10 24 12.5 23 14.5 C24 16 23.5 18.5 21.5 19.5 C22 21.5 20 23 17.5 22 L16 22 L16 10 Z"
        fill={status === 'working' ? '#C084FC' : status === 'error' ? '#F87171' : '#A855F7'} opacity="0.65" />
      {status === 'working' && (
        <circle cx="25" cy="7" r="3" fill="#F59E0B">
          <animate attributeName="opacity" values="1;0.3;1" dur="1.2s" repeatCount="indefinite" />
        </circle>
      )}
    </svg>
  )
}

// ─── Translator AI — quill pen character ──────────────────

export function TranslatorAvatar({ size = 28, status = 'idle', ...props }: AIProps) {
  return (
    <svg width={size} height={size} viewBox="0 0 32 32" fill="none" xmlns="http://www.w3.org/2000/svg" {...props as any}>
      <circle cx="16" cy="16" r="14" fill={status === 'error' ? '#7F1D1D' : '#C2683D'} opacity="0.16" />
      <circle cx="16" cy="16" r="14" stroke={status === 'error' ? '#EF4444' : '#C2683D'} strokeWidth="1.5" opacity="0.45" />
      <path d="M23 9 C19 9 14 12 11 17 L9 23 L15 21 C20 18 23 13 23 9 Z"
        fill={status === 'working' ? '#D97706' : status === 'error' ? '#EF4444' : '#C2683D'} opacity="0.85" />
      <path d="M9 23 L17 15" stroke="#FAF8F4" strokeWidth="1.2" strokeLinecap="round" />
      {status === 'working' && (
        <circle cx="25" cy="7" r="3" fill="#10B981">
          <animate attributeName="opacity" values="1;0.3;1" dur="1.2s" repeatCount="indefinite" />
        </circle>
      )}
    </svg>
  )
}

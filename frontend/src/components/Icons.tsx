/**
 * Icon Components - Inline SVG icons
 * Replaces emoji with consistent, scalable SVG icons
 */

import { SVGProps } from 'react'

type IconProps = SVGProps<SVGSVGElement> & {
  size?: number
}

const defaultProps: IconProps = {
  size: 16,
  fill: 'none',
  stroke: 'currentColor',
  strokeWidth: 2,
  strokeLinecap: 'round',
  strokeLinejoin: 'round',
  className: 'inline-block',
}

function Icon({ size = 16, ...props }: IconProps) {
  return <svg width={size} height={size} viewBox="0 0 24 24" {...defaultProps} {...props} />
}

// ─── Navigation & UI Icons ──────────────────────────────────

export const Icons = {
  // Navigation
  ChevronLeft: (props?: Partial<IconProps>) => <Icon {...props}><path d="M15 18l-6-6 6-6" /></Icon>,
  ChevronRight: (props?: Partial<IconProps>) => <Icon {...props}><path d="M9 18l6-6-6-6" /></Icon>,
  ChevronDown: (props?: Partial<IconProps>) => <Icon {...props}><path d="M6 9l6 6 6-6" /></Icon>,
  ChevronUp: (props?: Partial<IconProps>) => <Icon {...props}><path d="M18 15l-6-6-6 6" /></Icon>,
  Home: (props?: Partial<IconProps>) => <Icon {...props}><path d="M3 9l9-7 9 7v11a2 2 0 01-2 2H5a2 2 0 01-2-2z" /><polyline points="9,22 9,12 15,12 15,22" /></Icon>,

  // Actions
  Plus: (props?: Partial<IconProps>) => <Icon {...props}><path d="M12 5v14M5 12h14" /></Icon>,
  Minus: (props?: Partial<IconProps>) => <Icon {...props}><path d="M5 12h14" /></Icon>,
  X: (props?: Partial<IconProps>) => <Icon {...props}><path d="M18 6L6 18M6 6l12 12" /></Icon>,
  Check: (props?: Partial<IconProps>) => <Icon {...props}><path d="M20 6L9 17l-5-5" /></Icon>,

  // Files & Folders
  Folder: (props?: Partial<IconProps>) => <Icon {...props}><path d="M22 19a2 2 0 01-2 2H4a2 2 0 01-2-2V5a2 2 0 012-2h5l2 3h9a2 2 0 012 2z" /></Icon>,
  FolderOpen: (props?: Partial<IconProps>) => <Icon {...props}><path d="M6 17h12l2-8H8l-2 8z" /><path d="M22 19a2 2 0 01-2 2H4a2 2 0 01-2-2V5a2 2 0 012-2h5l2 3h9a2 2 0 012 2v11z" /></Icon>,
  File: (props?: Partial<IconProps>) => <Icon {...props}><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z" /><polyline points="14,2 14,8 20,8" /></Icon>,
  FileText: (props?: Partial<IconProps>) => <Icon {...props}><path d="M14 2H6a2 2 0 00-2 2v16a2 2 0 002 2h12a2 2 0 002-2V8z" /><line x1="16" y1="13" x2="8" y2="13" /><line x1="16" y1="17" x2="8" y2="17" /><polyline points="14,2 14,8 20,8" /></Icon>,

  // AI & Translation
  Brain: (props?: Partial<IconProps>) => <Icon {...props}><path d="M12 5a3 3 0 00-3 3v1m0 8a3 3 0 010 6m0-8a3 3 0 013 3v1m0 8a3 3 0 010 6" /><circle cx="12" cy="12" r="3" /><path d="M12 2v2m0 16v2M2 12h2m16 0h2" /></Icon>,
  Globe: (props?: Partial<IconProps>) => <Icon {...props}><circle cx="12" cy="12" r="10" /><line x1="2" y1="12" x2="22" y2="12" /><path d="M12 2a15.3 15.3 0 014 10 15.3 15.3 0 01-4 10 15.3 15.3 0 01-4-10 15.3 15.3 0 014-10z" /></Icon>,
  Sparkles: (props?: Partial<IconProps>) => <Icon {...props}><path d="M12 3l1.5 4.5L18 9l-4.5 1.5L12 15l-1.5-4.5L6 9l4.5-1.5L12 3z" /><path d="M5 3l.5 1.5L7 5l-1.5.5L5 7l-.5-1.5L3 5l1.5-.5L5 3z" /><path d="M19 14l.5 1.5L21 16l-1.5.5L19 18l-.5-1.5L17 16l1.5-.5L19 14z" /></Icon>,

  // Status
  Loader: ({ animate = true, className = '', ...props }: Partial<IconProps> & { animate?: boolean } = {}) => (
    <Icon {...props} className={`${animate ? 'animate-spin' : ''} ${className}`.trim()}>
      <path d="M12 2v4m0 12v4M4.93 4.93l2.83 2.83m8.48 8.48l2.83 2.83M2 12h4m12 0h4M4.93 19.07l2.83-2.83m8.48-8.48l2.83-2.83" />
    </Icon>
  ),
  AlertCircle: (props?: Partial<IconProps>) => <Icon {...props}><circle cx="12" cy="12" r="10" /><line x1="12" y1="8" x2="12" y2="12" /><line x1="12" y1="16" x2="12.01" y2="16" /></Icon>,
  AlertTriangle: (props?: Partial<IconProps>) => <Icon {...props}><path d="M10.29 3.86L1.82 18a2 2 0 001.71 3h16.94a2 2 0 001.71-3L13.71 3.86a2 2 0 00-3.42 0z" /><line x1="12" y1="9" x2="12" y2="13" /><line x1="12" y1="17" x2="12.01" y2="17" /></Icon>,
  CheckCircle: (props?: Partial<IconProps>) => <Icon {...props}><path d="M22 11.08V12a10 10 0 11-5.93-9.14" /><polyline points="22,4 12,14.01 9,11.01" /></Icon>,

  // Settings
  Settings: (props?: Partial<IconProps>) => <Icon {...props}><circle cx="12" cy="12" r="3" /><path d="M19.4 15a1.65 1.65 0 00.33 1.82l.06.06a2 2 0 010 2.83 2 2 0 01-2.83 0l-.06-.06a1.65 1.65 0 00-1.82-.33 1.65 1.65 0 00-1 1.51V21a2 2 0 01-2 2 2 2 0 01-2-2v-.09A1.65 1.65 0 009 19.4a1.65 1.65 0 00-1.82.33l-.06.06a2 2 0 01-2.83 0 2 2 0 010-2.83l.06-.06a1.65 1.65 0 00.33-1.82 1.65 1.65 0 00-1.51-1H3a2 2 0 01-2-2 2 2 0 012-2h.09A1.65 1.65 0 004.6 9a1.65 1.65 0 00-1.82-.33l-.06-.06a2 2 0 010-2.83 2 2 0 012.83 0l.06.06a1.65 1.65 0 001.82.33H9a1.65 1.65 0 001-1.51V3a2 2 0 012-2 2 2 0 012 2v.09a1.65 1.65 0 001 1.51 1.65 1.65 0 001.82-.33l.06-.06a2 2 0 012.83 0 2 2 0 010 2.83l-.06.06a1.65 1.65 0 00-.33 1.82V9a1.65 1.65 0 001.51 1H21a2 2 0 012 2 2 2 0 01-2 2h-.09a1.65 1.65 0 00-1.51 1z" /></Icon>,

  // Export
  Download: (props?: Partial<IconProps>) => <Icon {...props}><path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4" /><polyline points="7,10 12,15 17,10" /><line x1="12" y1="15" x2="12" y2="3" /></Icon>,
  Upload: (props?: Partial<IconProps>) => <Icon {...props}><path d="M21 15v4a2 2 0 01-2 2H5a2 2 0 01-2-2v-4" /><polyline points="17,8 12,3 7,8" /><line x1="12" y1="3" x2="12" y2="15" /></Icon>,
  Package: (props?: Partial<IconProps>) => <Icon {...props}><path d="M16.5 9.4l-9-5.19M21 16V8a2 2 0 00-2-2H5a2 2 0 00-2 2v8a2 2 0 002 2h14a2 2 0 002-2z" /><line x1="3.27" y1="6" x2="12" y2="6" /><line x1="12" y1="6" x2="12" y2="22" /><line x1="9" y1="22" x2="15" y2="22" /></Icon>,

  // Misc
  Clock: (props?: Partial<IconProps>) => <Icon {...props}><circle cx="12" cy="12" r="10" /><polyline points="12,6 12,12 16,14" /></Icon>,
  Zap: (props?: Partial<IconProps>) => <Icon {...props}><polygon points="13,2 3,14 12,14 11,22 21,10 12,10 13,2" /></Icon>,
  Moon: (props?: Partial<IconProps>) => <Icon {...props}><path d="M21 12.79A9 9 0 1111.21 3 7 7 0 0012.79 21.79z" /></Icon>,
  Sun: (props?: Partial<IconProps>) => <Icon {...props}><circle cx="12" cy="12" r="5" /><line x1="12" y1="1" x2="12" y2="3" /><line x1="12" y1="21" x2="12" y2="23" /><line x1="4.22" y1="4.22" x2="5.64" y2="5.64" /><line x1="18.36" y1="18.36" x2="19.78" y2="19.78" /><line x1="1" y1="12" x2="3" y2="12" /><line x1="21" y1="12" x2="23" y2="12" /><line x1="4.22" y1="19.78" x2="5.64" y2="18.36" /><line x1="18.36" y1="5.64" x2="19.78" y2="4.22" /></Icon>,
  Database: (props?: Partial<IconProps>) => <Icon {...props}><ellipse cx="12" cy="5" rx="9" ry="3" /><path d="M21 12c0 1.66-4 3-9 3s-9-1.34-9-3" /><path d="M3 5v14c0 1.66 4 3 9 3s9-1.34 9-3V5" /></Icon>,
  Columns: (props?: Partial<IconProps>) => <Icon {...props}><path d="M12 3h7a2 2 0 012 2v14a2 2 0 01-2 2h-7m0-18H5a2 2 0 00-2 2v14a2 2 0 002 2h7m0-18v18" /></Icon>,
  Book: (props?: Partial<IconProps>) => <Icon {...props}><path d="M4 19.5A2.5 2.5 0 016.5 17H20" /><path d="M6.5 2H20v20H6.5A2.5 2.5 0 014 19.5v-15A2.5 2.5 0 016.5 2z" /></Icon>,
  Film: (props?: Partial<IconProps>) => <Icon {...props}><rect x="2" y="2" width="20" height="20" rx="2.18" ry="2.18" /><line x1="7" y1="2" x2="7" y2="22" /><line x1="17" y1="2" x2="17" y2="22" /><line x1="2" y1="12" x2="22" y2="12" /><line x1="2" y1="7" x2="7" y2="7" /><line x1="2" y1="17" x2="7" y2="17" /><line x1="17" y1="7" x2="22" y2="7" /><line x1="17" y1="17" x2="22" y2="17" /></Icon>,
  Gamepad: (props?: Partial<IconProps>) => <Icon {...props}><line x1="6" y1="11" x2="10" y2="11" /><line x1="8" y1="9" x2="8" y2="13" /><line x1="15" y1="12" x2="15.01" y2="12" /><line x1="18" y1="10" x2="18.01" y2="10" /><path d="M17.32 5H6.68a4 4 0 00-3.978 3.59c-.006.052-.01.101-.017.152C2.26 11.41 2 13.63 2 16c0 1.86.33 3.63.89 5.27a1 1 0 001.01.73h1.29a1 1 0 001.01-.73c.1-.37.27-.9.56-1.55.42-.94.97-1.84 2.01-2.2a2.5 2.5 0 012.46 0c1.04.36 1.59 1.26 2.01 2.2.29.65.46 1.18.56 1.55a1 1 0 001.01.73h1.29a1 1 0 001.01-.73C21.67 19.63 22 17.86 22 16c0-2.37-.26-4.59-.685-7.258-.007-.05-.011-.1-.017-.152A4 4 0 0017.32 5z" /></Icon>,
  Users: (props?: Partial<IconProps>) => <Icon {...props}><path d="M17 21v-2a4 4 0 00-4-4H5a4 4 0 00-4 4v2" /><circle cx="9" cy="7" r="4" /><path d="M23 21v-2a4 4 0 00-3-3.87" /><path d="M16 3.13a4 4 0 010 7.75" /></Icon>,
  MessageSquare: (props?: Partial<IconProps>) => <Icon {...props}><path d="M21 15a2 2 0 01-2 2H7l-4 4V5a2 2 0 012-2h14a2 2 0 012 2z" /></Icon>,
  BarChart: (props?: Partial<IconProps>) => <Icon {...props}><line x1="12" y1="20" x2="12" y2="10" /><line x1="18" y1="20" x2="18" y2="4" /><line x1="6" y1="20" x2="6" y2="16" /></Icon>,
  Layers: (props?: Partial<IconProps>) => <Icon {...props}><polygon points="12,2 2,7 12,12 22,7 12,2" /><polyline points="2,17 12,22 22,17" /><polyline points="2,12 12,17 22,12" /></Icon>,

  // Play & Media
  Play: (props?: Partial<IconProps>) => <Icon {...props}><polygon points="5,3 19,12 5,21 5,3" /></Icon>,
  Pause: (props?: Partial<IconProps>) => <Icon {...props}><rect x="6" y="4" width="4" height="16" /><rect x="14" y="4" width="4" height="16" /></Icon>,
  Square: (props?: Partial<IconProps>) => <Icon {...props}><rect x="3" y="3" width="18" height="18" rx="2" ry="2" /></Icon>,
  SkipBack: (props?: Partial<IconProps>) => <Icon {...props}><polygon points="19,20 9,12 19,4 19,20" /><line x1="5" y1="19" x2="5" y2="5" /></Icon>,
  SkipForward: (props?: Partial<IconProps>) => <Icon {...props}><polygon points="5,4 15,12 5,20 5,4" /><line x1="19" y1="5" x2="19" y2="19" /></Icon>,

  // Arrows
  ArrowRight: (props?: Partial<IconProps>) => <Icon {...props}><line x1="5" y1="12" x2="19" y2="12" /><polyline points="12,5 19,12 12,19" /></Icon>,
  ArrowLeft: (props?: Partial<IconProps>) => <Icon {...props}><line x1="19" y1="12" x2="5" y2="12" /><polyline points="12,19 5,12 12,5" /></Icon>,
  RefreshCw: (props?: Partial<IconProps> & { animate?: boolean }) => <Icon {...props} className={`${props?.animate !== false ? 'animate-spin' : ''} ${props?.className || ''}`}><polyline points="23,4 23,10 17,10" /><polyline points="1,20 1,14 7,14" /><path d="M3.51 9a9 9 0 0114-2" /><path d="M20.49 15a9 9 0 01-14 2" /></Icon>,

  // Connection
  Wifi: (props?: Partial<IconProps>) => <Icon {...props}><path d="M5 12.55a11 11 0 0114 0" /><path d="M1.42 9a16 16 0 0121.12 0" /><path d="M8.53 16.11a6 6 0 016 0" /><line x1="12" y1="20" x2="12.01" y2="20" /></Icon>,
  WifiOff: (props?: Partial<IconProps>) => <Icon {...props}><line x1="1" y1="1" x2="23" y2="23" /><path d="M16.72 11.06A10.94 10.94 0 0119 12.55" /><path d="M5 12.55a10.94 10.94 0 015.17-2.69" /><path d="M21.22 16.11a6 6 0 00-7.12-7.12" /><line x1="23" y1="1" x2="1" y2="23" /></Icon>,
  Plug: (props?: Partial<IconProps>) => <Icon {...props}><path d="M12 22v-5" /><path d="M7 17H5a2 2 0 01-2-2V7a2 2 0 012-2h2m10 0h2a2 2 0 012 2v8a2 2 0 01-2 2h-2" /><path d="M7 11V7a2 2 0 012-2h2" /><path d="M15 11V7a2 2 0 012-2h2" /></Icon>,

  // Search
  Search: (props?: Partial<IconProps>) => <Icon {...props}><circle cx="11" cy="11" r="8" /><line x1="21" y1="21" x2="16.65" y2="16.65" /></Icon>,
  Copy: (props?: Partial<IconProps>) => <Icon {...props}><rect x="9" y="9" width="13" height="13" rx="2" ry="2" /><path d="M5 15H4a2 2 0 01-2-2V4a2 2 0 012-2h9a2 2 0 012 2v1" /></Icon>,

  Image: (props?: Partial<IconProps>) => <Icon {...props}><rect x="3" y="3" width="18" height="18" rx="2" ry="2" /><circle cx="8.5" cy="8.5" r="1.5" /><polyline points="21,15 16,10 5,21" /></Icon>,
  Bell: (props?: Partial<IconProps>) => <Icon {...props}><path d="M18 8A6 6 0 006 8c0 7-3 9-3 9h18s-3-2-3-9" /><path d="M13.73 21a2 2 0 01-3.46 0" /></Icon>,
  BellOff: (props?: Partial<IconProps>) => <Icon {...props}><path d="M13.73 21a2 2 0 01-3.46 0" /><path d="M18.63 13A17.89 17.89 0 0118 8" /><path d="M6.26 6.26A5.86 5.86 0 006 8c0 7-3 9-3 9h14" /><path d="M18 8a6 6 0 00-9.33-5" /><line x1="1" y1="1" x2="23" y2="23" /></Icon>,
}

// ─── Badge Components ────────────────────────────────────────

type BadgeVariant = 'default' | 'success' | 'warning' | 'error' | 'info'

interface BadgeProps {
  variant?: BadgeVariant
  children: React.ReactNode
  icon?: React.ReactNode
  pulse?: boolean
  className?: string
}

const variantStyles: Record<BadgeVariant, string> = {
  default: 'bg-surface-alt text-ink',
  success: 'bg-emerald-900 text-emerald-300 border border-emerald-700',
  warning: 'bg-amber-900 text-amber-300 border border-amber-700',
  error: 'bg-red-900 text-red-300 border border-red-700',
  info: 'bg-blue-900 text-blue-300 border border-blue-700',
}

export function Badge({ variant = 'default', children, icon, pulse, className = '' }: BadgeProps) {
  return (
    <span className={`inline-flex items-center gap-1.5 px-2 py-0.5 rounded text-[10px] font-medium ${variantStyles[variant]} ${className}`}>
      {icon && <span className="w-3 h-3">{icon}</span>}
      {children}
      {pulse && (
        <span className="relative flex h-2 w-2">
          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-current opacity-75" />
          <span className="relative inline-flex rounded-full h-2 w-2 bg-current" />
        </span>
      )}
    </span>
  )
}

// ─── Status Indicator ───────────────────────────────────────

interface StatusDotProps {
  status: 'online' | 'offline' | 'busy' | 'idle'
  size?: 'sm' | 'md'
  label?: string
}

const statusColors = {
  online: 'bg-emerald-500',
  offline: 'bg-muted',
  busy: 'bg-amber-500',
  idle: 'bg-blue-500',
}

export function StatusDot({ status, size = 'md', label }: StatusDotProps) {
  const sizeClass = size === 'sm' ? 'w-1.5 h-1.5' : 'w-2 h-2'
  return (
    <span className="inline-flex items-center gap-1.5">
      <span className={`${sizeClass} rounded-full ${statusColors[status]} ${status === 'busy' ? 'animate-pulse' : ''}`} />
      {label && <span className="text-[10px] text-muted uppercase tracking-wide">{label}</span>}
    </span>
  )
}

// ─── Progress Bar ────────────────────────────────────────────

interface ProgressBarProps {
  value: number  // 0-100
  variant?: 'default' | 'success' | 'warning' | 'error'
  size?: 'sm' | 'md'
  showLabel?: boolean
  label?: string
  className?: string
}

const progressVariants = {
  default: 'bg-blue-500',
  success: 'bg-emerald-500',
  warning: 'bg-amber-500',
  error: 'bg-red-500',
}

export function ProgressBar({ value, variant = 'default', size = 'md', showLabel = false, label, className = '' }: ProgressBarProps) {
  const heightClass = size === 'sm' ? 'h-1' : 'h-2'
  const clampedValue = Math.min(100, Math.max(0, value))

  return (
    <div className={`w-full ${className}`}>
      {(showLabel || label) && (
        <div className="flex justify-between mb-1 text-[10px] text-muted">
          {label && <span>{label}</span>}
          {showLabel && <span>{Math.round(clampedValue)}%</span>}
        </div>
      )}
      <div className={`w-full ${heightClass} bg-line rounded-full overflow-hidden`}>
        <div
          className={`${heightClass} ${progressVariants[variant]} transition-all duration-500 ease-out rounded-full`}
          style={{ width: `${clampedValue}%` }}
        />
      </div>
    </div>
  )
}

// ─── Card Component ─────────────────────────────────────────

interface CardProps {
  children: React.ReactNode
  title?: string
  icon?: React.ReactNode
  variant?: 'default' | 'bordered' | 'ghost'
  className?: string
  actions?: React.ReactNode
}

const cardVariants = {
  default: 'bg-surface/50',
  bordered: 'bg-surface/50 border border-line',
  ghost: 'bg-transparent',
}

export function Card({ children, title, icon, variant = 'bordered', className = '', actions }: CardProps) {
  return (
    <div className={`rounded-lg ${cardVariants[variant]} ${className}`}>
      {title && (
        <div className="flex items-center justify-between px-4 py-2 border-b border-line">
          <div className="flex items-center gap-2 text-ink font-medium text-sm">
            {icon && <span className="w-4 h-4 text-muted">{icon}</span>}
            {title}
          </div>
          {actions && <div className="flex items-center gap-1">{actions}</div>}
        </div>
      )}
      <div className="p-4">
        {children}
      </div>
    </div>
  )
}

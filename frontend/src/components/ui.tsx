/**
 * ui.tsx — tiny shared UI primitives. No dependencies, no design system.
 * Token-first classes: paper/surface/ink/muted/line/accent.
 */
import type { ButtonHTMLAttributes, HTMLAttributes, LabelHTMLAttributes, ReactNode } from 'react'

const cx = (...parts: Array<string | false | null | undefined>) => parts.filter(Boolean).join(' ')

// ─── Button ─────────────────────────────────────────────────

export type ButtonVariant = 'primary' | 'secondary' | 'ghost' | 'danger' | 'warning'
export type ButtonSize = 'xs' | 'sm' | 'md'

const variants: Record<ButtonVariant, string> = {
  primary: 'bg-accent text-accent-text hover:bg-accent-hover border border-accent',
  secondary: 'bg-surface-alt border border-line text-ink hover:border-accent/50 hover:bg-surface',
  ghost: 'text-muted hover:text-ink hover:bg-surface-alt border border-transparent',
  danger: 'bg-red-600 text-white hover:bg-red-500 border border-red-500',
  warning: 'bg-amber-600 text-white hover:bg-amber-500 border border-amber-500',
}

const sizes: Record<ButtonSize, string> = {
  xs: 'px-2 py-1 text-[11px] rounded-md gap-1',
  sm: 'px-3 py-1.5 text-xs rounded-lg gap-1.5',
  md: 'px-4 py-2 text-sm rounded-lg gap-2',
}

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: ButtonSize
}

export function Button({ variant = 'secondary', size = 'sm', className = '', ...props }: ButtonProps) {
  return (
    <button
      className={cx(
        'inline-flex items-center justify-center font-medium transition-colors',
        'disabled:opacity-50 disabled:cursor-not-allowed',
        variants[variant],
        sizes[size],
        className,
      )}
      {...props}
    />
  )
}

// ─── IconButton ──────────────────────────────────────────────

interface IconButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  label: string
}

export function IconButton({ label, className = '', ...props }: IconButtonProps) {
  return (
    <button
      aria-label={label}
      title={label}
      className={cx(
        'inline-flex items-center justify-center rounded-md p-1.5 text-muted',
        'hover:text-ink hover:bg-surface-alt transition-colors',
        'disabled:opacity-50 disabled:cursor-not-allowed',
        className,
      )}
      {...props}
    />
  )
}

// ─── Card / Panel ───────────────────────────────────────────

interface CardProps extends HTMLAttributes<HTMLDivElement> {
  className?: string
}

export function Card({ className = '', ...props }: CardProps) {
  return <div className={cx('rounded-xl border border-line bg-surface', className)} {...props} />
}

export function Panel({ className = '', ...props }: CardProps) {
  return <div className={cx('rounded-xl border border-line bg-surface shadow-xl', className)} {...props} />
}

// ─── FieldLabel ─────────────────────────────────────────────

export function FieldLabel({ className = '', ...props }: LabelHTMLAttributes<HTMLLabelElement>) {
  return (
    <label
      className={cx('block text-[10px] text-muted uppercase tracking-wider mb-1', className)}
      {...props}
    />
  )
}

// ─── Notice ─────────────────────────────────────────────────

export type NoticeTone = 'neutral' | 'info' | 'warning' | 'error' | 'success'

const toneStyles: Record<NoticeTone, { box: string; chip: string }> = {
  neutral: { box: 'bg-surface-alt border-line text-ink', chip: 'text-muted' },
  info: { box: 'bg-surface-alt border-line text-ink', chip: 'text-blue-400' },
  warning: { box: 'bg-surface-alt border-line text-ink', chip: 'text-amber-400' },
  error: { box: 'bg-surface-alt border-line text-ink', chip: 'text-red-400' },
  success: { box: 'bg-surface-alt border-line text-ink', chip: 'text-emerald-400' },
}

const toneIcon: Record<NoticeTone, string> = {
  neutral: 'ℹ',
  info: 'ℹ',
  warning: '⚠',
  error: '✕',
  success: '✓',
}

interface NoticeProps extends HTMLAttributes<HTMLDivElement> {
  tone?: NoticeTone
  className?: string
}

export function Notice({ tone = 'info', className = '', children, ...props }: NoticeProps) {
  const s = toneStyles[tone]
  return (
    <div
      className={cx('rounded-lg border px-3 py-2 text-xs leading-relaxed flex items-start gap-2', s.box, className)}
      {...props}
    >
      <span className={cx('shrink-0 mt-px', s.chip)} aria-hidden>{toneIcon[tone]}</span>
      <span className="flex-1">{children}</span>
    </div>
  )
}

// ─── SectionHeader ──────────────────────────────────────────

interface SectionHeaderProps {
  title: string
  description?: string
  action?: ReactNode
}

export function SectionHeader({ title, description, action }: SectionHeaderProps) {
  return (
    <div className="flex items-start justify-between gap-4 mb-2">
      <div>
        <h3 className="text-sm font-medium text-ink">{title}</h3>
        {description && <p className="text-xs text-muted mt-0.5">{description}</p>}
      </div>
      {action}
    </div>
  )
}

// ─── SegmentedControl ───────────────────────────────────────

interface SegmentOption<T extends string> {
  value: T
  label: string
  description?: string
  icon?: ReactNode
  disabled?: boolean
}

interface SegmentedControlProps<T extends string> {
  value: T
  options: Array<SegmentOption<T>>
  onChange: (value: T) => void
  className?: string
}

export function SegmentedControl<T extends string>({
  value,
  options,
  onChange,
  className = '',
}: SegmentedControlProps<T>) {
  return (
    <div
      role="radiogroup"
      className={cx('inline-flex rounded-xl border border-line bg-surface-alt p-1 gap-0.5', className)}
    >
      {options.map((opt) => {
        const selected = opt.value === value
        return (
          <button
            key={opt.value}
            role="radio"
            aria-checked={selected}
            disabled={opt.disabled}
            onClick={() => onChange(opt.value)}
            title={opt.description}
            className={cx(
              'flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-xs font-medium transition-colors',
              'disabled:opacity-50 disabled:cursor-not-allowed',
              selected
                ? 'bg-surface text-ink border border-line shadow-sm'
                : 'text-muted hover:text-ink hover:bg-surface/60 border border-transparent',
            )}
          >
            {opt.icon}
            {opt.label}
          </button>
        )
      })}
    </div>
  )
}

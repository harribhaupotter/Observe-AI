import { CircleNotch, WarningCircle, ArrowClockwise } from '@phosphor-icons/react'
import { useEffect, useId, useRef, type ButtonHTMLAttributes, type ReactNode } from 'react'
import type { IncidentStatus, Severity } from '../api/types'
import { humanize } from '../lib/format'

type ButtonVariant = 'default' | 'primary' | 'danger' | 'ghost'

interface ButtonProps extends ButtonHTMLAttributes<HTMLButtonElement> {
  variant?: ButtonVariant
  size?: 'md' | 'sm'
  loading?: boolean
  icon?: ReactNode
}

export function Button({ variant = 'default', size = 'md', loading, icon, children, className, disabled, ...rest }: ButtonProps) {
  const classes = ['btn', variant !== 'default' && `btn-${variant}`, size === 'sm' && 'btn-sm', className]
    .filter(Boolean)
    .join(' ')
  return (
    <button type="button" className={classes} disabled={disabled || loading} aria-busy={loading || undefined} {...rest}>
      {loading ? <CircleNotch size={14} className="spin" aria-hidden /> : icon}
      {children}
    </button>
  )
}

export function SeverityBadge({ severity }: { severity: Severity }) {
  return (
    <span className={`badge sev-${severity}`}>
      <span className="badge-dot" aria-hidden />
      {humanize(severity)}
    </span>
  )
}

export function StatusBadge({ status }: { status: IncidentStatus }) {
  return (
    <span className={`badge status-${status}`}>
      <span className="badge-dot" aria-hidden />
      {humanize(status)}
    </span>
  )
}

export type Tone = 'success' | 'warning' | 'danger' | 'info' | 'neutral'

export function Badge({ tone = 'neutral', children, title }: { tone?: Tone; children: ReactNode; title?: string }) {
  return (
    <span className={`badge tone-${tone}`} title={title}>
      {children}
    </span>
  )
}

interface SwitchProps {
  checked: boolean
  onChange: (next: boolean) => void
  label: string
  disabled?: boolean
  danger?: boolean
  describedBy?: string
}

export function Switch({ checked, onChange, label, disabled, danger, describedBy }: SwitchProps) {
  return (
    <button
      type="button"
      role="switch"
      aria-checked={checked}
      aria-label={label}
      aria-describedby={describedBy}
      className={`switch${danger ? ' danger' : ''}`}
      disabled={disabled}
      onClick={() => onChange(!checked)}
    />
  )
}

export function Card({ title, hint, actions, children, bodyless }: {
  title?: ReactNode
  hint?: ReactNode
  actions?: ReactNode
  children: ReactNode
  bodyless?: boolean
}) {
  const headingId = useId()
  return (
    <section className="card" aria-labelledby={title ? headingId : undefined}>
      {(title || actions) && (
        <header className="card-header">
          <div className="row">
            {title && <h2 id={headingId}>{title}</h2>}
            {hint && <span className="hint">{hint}</span>}
          </div>
          {actions && <div className="row">{actions}</div>}
        </header>
      )}
      {bodyless ? children : <div className="card-body">{children}</div>}
    </section>
  )
}

export function Skeleton({ height = 16, width = '100%' }: { height?: number; width?: number | string }) {
  return <div className="skeleton" style={{ height, width }} aria-hidden />
}

export function LoadingRows({ rows = 4 }: { rows?: number }) {
  return (
    <div className="stack card-body" role="status" aria-label="Loading">
      {Array.from({ length: rows }, (_, i) => (
        <Skeleton key={i} height={18} width={`${90 - i * 12}%`} />
      ))}
    </div>
  )
}

export function ErrorState({ error, onRetry }: { error: unknown; onRetry?: () => void }) {
  const message = error instanceof Error ? error.message : 'Something went wrong.'
  return (
    <div className="empty" role="alert">
      <WarningCircle size={22} aria-hidden color="var(--danger)" />
      <strong>Could not load this data</strong>
      <span className="break-anywhere">{message}</span>
      {onRetry && (
        <Button size="sm" icon={<ArrowClockwise size={14} aria-hidden />} onClick={onRetry}>
          Retry
        </Button>
      )}
    </div>
  )
}

export function Empty({ title, children, icon }: { title: string; children?: ReactNode; icon?: ReactNode }) {
  return (
    <div className="empty">
      {icon}
      <strong>{title}</strong>
      {children}
    </div>
  )
}

export function Callout({ tone, icon, children }: { tone: 'warning' | 'danger' | 'info'; icon: ReactNode; children: ReactNode }) {
  return (
    <div className={`callout ${tone}`}>
      {icon}
      <div>{children}</div>
    </div>
  )
}

interface DialogProps {
  open: boolean
  onClose: () => void
  title: string
  description?: ReactNode
  children?: ReactNode
  footer: ReactNode
}

/** Native <dialog>: focus trapping, Escape and the backdrop come from the browser. */
export function Dialog({ open, onClose, title, description, children, footer }: DialogProps) {
  const ref = useRef<HTMLDialogElement>(null)
  const titleId = useId()
  const descId = useId()

  useEffect(() => {
    const dialog = ref.current
    if (!dialog) return
    if (open && !dialog.open) dialog.showModal()
    if (!open && dialog.open) dialog.close()
  }, [open])

  return (
    <dialog
      ref={ref}
      className="dialog"
      aria-labelledby={titleId}
      aria-describedby={description ? descId : undefined}
      onClose={onClose}
      onClick={(e) => {
        if (e.target === ref.current) onClose()
      }}
    >
      {open && (
        <>
          <div className="dialog-header">
            <h2 id={titleId}>{title}</h2>
            {description && (
              <p id={descId} className="muted">
                {description}
              </p>
            )}
          </div>
          {children && <div className="dialog-body">{children}</div>}
          <div className="dialog-footer">{footer}</div>
        </>
      )}
    </dialog>
  )
}

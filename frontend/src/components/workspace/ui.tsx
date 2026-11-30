import { useEffect, useId, useRef, type ButtonHTMLAttributes, type ReactNode } from "react"
import { when, type WsError, type WsRecord } from "@/lib/workspace"

export function PageHeader({ eyebrow, title, lede, actions }: { eyebrow: string; title: string; lede?: ReactNode; actions?: ReactNode }) {
  return (
    <header className="ws-page-head">
      <p className="ws-eyebrow">{eyebrow}</p>
      <h1 className="ws-title">{title}</h1>
      {lede && <p className="ws-lede">{lede}</p>}
      {actions && <div className="ws-head-actions">{actions}</div>}
    </header>
  )
}

const TONES: Record<string, { tone: string; glyph: string }> = {
  approved: { tone: "good", glyph: "✓" },
  accepted: { tone: "good", glyph: "✓" },
  accept: { tone: "good", glyph: "✓" },
  keep: { tone: "good", glyph: "✓" },
  confirmed: { tone: "good", glyph: "✓" },
  validated: { tone: "good", glyph: "✓" },
  released: { tone: "good", glyph: "■" },
  completed: { tone: "good", glyph: "✓" },
  succeeded: { tone: "good", glyph: "✓" },
  active: { tone: "good", glyph: "●" },
  user_reviewed: { tone: "good", glyph: "✓" },
  user_authored_unreviewed: { tone: "pending", glyph: "○" },
  retired: { tone: "muted", glyph: "–" },
  awaiting_input: { tone: "pending", glyph: "?" },
  cancelled: { tone: "muted", glyph: "–" },
  partial: { tone: "warn", glyph: "◐" },
  staged: { tone: "pending", glyph: "○" },
  proposed: { tone: "pending", glyph: "○" },
  unconfirmed: { tone: "pending", glyph: "○" },
  unassessed: { tone: "pending", glyph: "○" },
  needs_clarification: { tone: "pending", glyph: "?" },
  edit: { tone: "pending", glyph: "✎" },
  defer: { tone: "pending", glyph: "…" },
  deferred: { tone: "pending", glyph: "…" },
  queued: { tone: "pending", glyph: "…" },
  running: { tone: "pending", glyph: "…" },
  rendering: { tone: "pending", glyph: "…" },
  prepared: { tone: "pending", glyph: "○" },
  rejected: { tone: "bad", glyph: "✕" },
  reject: { tone: "bad", glyph: "✕" },
  revoked: { tone: "bad", glyph: "✕" },
  failed: { tone: "bad", glyph: "!" },
  disputed: { tone: "bad", glyph: "!" },
  stale: { tone: "warn", glyph: "↻" },
  blocked: { tone: "warn", glyph: "⊘" },
  disabled: { tone: "muted", glyph: "⊘" },
  unavailable: { tone: "warn", glyph: "⊘" },
  provisional: { tone: "muted", glyph: "◇" },
  legacy: { tone: "muted", glyph: "◇" },
}

export function StatusTag({ status, label }: { status: string; label?: string }) {
  const key = status.toLowerCase().replace(/[\s-]+/g, "_")
  const t = TONES[key] ?? { tone: "muted", glyph: "·" }
  return (
    <span className={`ws-tag ws-tag--${t.tone}`}>
      <span aria-hidden="true">{t.glyph}</span>
      {label ?? status.replace(/_/g, " ")}
    </span>
  )
}

export function Notice({ tone = "info", title, children, role }: { tone?: "info" | "warn" | "blocked" | "error" | "good"; title: string; children?: ReactNode; role?: "alert" | "status" }) {
  return (
    <div className={`ws-notice ws-notice--${tone}`} role={role ?? (tone === "error" ? "alert" : undefined)}>
      <p className="ws-notice-title">{title}</p>
      {children && <div className="ws-notice-body">{children}</div>}
    </div>
  )
}

export function ErrorNotice({ error, what, onRetry }: { error: WsError; what: string; onRetry?: () => void }) {
  const hint =
    error.status === 404
      ? "The workspace API for this area is not available yet, or the record does not belong to you."
      : error.status === 401
        ? "Your session has ended. Sign in again."
        : error.status === 503
          ? "The service reports this capability as unavailable."
          : undefined
  return (
    <Notice tone="error" title={`Could not load ${what}`}>
      <p>
        {error.message}
        {error.status ? <span className="ws-mono"> · HTTP {error.status}</span> : null}
      </p>
      {hint && <p>{hint}</p>}
      {onRetry && (
        <Btn variant="quiet" onClick={onRetry}>
          Try again
        </Btn>
      )}
    </Notice>
  )
}

export function Loading({ what }: { what: string }) {
  return (
    <p className="ws-loading" role="status">
      Loading {what}…
    </p>
  )
}

export function Empty({ title, children, action }: { title: string; children?: ReactNode; action?: ReactNode }) {
  return (
    <div className="ws-empty">
      <p className="ws-empty-title">{title}</p>
      {children && <div className="ws-empty-body">{children}</div>}
      {action}
    </div>
  )
}

export type SaveStatus = { state: "idle" } | { state: "dirty" } | { state: "saving" } | { state: "saved"; revision: number } | { state: "failed"; message: string } | { state: "conflict"; message: string }

export function SaveState({ status }: { status: SaveStatus }) {
  const text =
    status.state === "idle"
      ? "No changes"
      : status.state === "dirty"
        ? "Unsaved changes"
        : status.state === "saving"
          ? "Saving…"
          : status.state === "saved"
            ? `Saved · revision ${status.revision}`
            : status.state === "conflict"
              ? `Conflict — ${status.message}`
              : `Save failed — ${status.message}`
  return (
    <p className={`ws-save ws-save--${status.state}`} role="status" aria-live="polite">
      {text}
    </p>
  )
}

export function RecordMeta({ record }: { record: WsRecord<unknown> }) {
  return (
    <p className="ws-meta">
      <span className="ws-mono">{record.id}</span> · revision {record.revision} · updated {when(record.updated_at)}
    </p>
  )
}

type BtnProps = ButtonHTMLAttributes<HTMLButtonElement> & { variant?: "primary" | "quiet" | "ghost" | "danger" }

export function Btn({ variant = "primary", className, type = "button", ...rest }: BtnProps) {
  return <button type={type} className={`ws-btn ws-btn--${variant} ${className ?? ""}`} {...rest} />
}

export function Field({ label, hint, children, required }: { label: string; hint?: string; children: (id: string, describedBy?: string) => ReactNode; required?: boolean }) {
  const id = useId()
  const hintId = hint ? `${id}-hint` : undefined
  return (
    <div className="ws-field">
      <label htmlFor={id} className="ws-label">
        {label}
        {required && <span className="ws-req"> required</span>}
      </label>
      {children(id, hintId)}
      {hint && (
        <p id={hintId} className="ws-hint">
          {hint}
        </p>
      )}
    </div>
  )
}

const TAB_CANDIDATES = 'a[href], button, input, select, textarea, summary, iframe, [contenteditable]:not([contenteditable="false"]), [tabindex]'

function tabStops(root: HTMLElement) {
  return Array.from(root.querySelectorAll<HTMLElement>(TAB_CANDIDATES)).filter(
    (el) => el.tabIndex >= 0 && !el.matches(":disabled") && !el.closest("[hidden], [inert], [aria-hidden='true']") && el.getClientRects().length > 0 && getComputedStyle(el).visibility !== "hidden",
  )
}

// Only steps in where the browser would leave the dialog: at either end, from the container itself or from a
// non-tabbable focus holder such as a tabIndex=-1 status line.
function wrapTarget(root: HTMLElement, active: Element | null, back: boolean): HTMLElement | null | undefined {
  const stops = tabStops(root)
  if (stops.length === 0) return null
  const last = stops[stops.length - 1]
  if (!active || active === root || !root.contains(active)) return back ? last : stops[0]
  const i = stops.indexOf(active as HTMLElement)
  if (i >= 0) return back ? (i === 0 ? last : undefined) : i === stops.length - 1 ? stops[0] : undefined
  const next = stops.findIndex((el) => active.compareDocumentPosition(el) & Node.DOCUMENT_POSITION_FOLLOWING)
  if (back) return next <= 0 ? last : stops[next - 1]
  return next === -1 ? stops[0] : stops[next]
}

function restoreFocus(opener: HTMLElement | null) {
  if (opener && opener !== document.body && opener.isConnected && !opener.matches(":disabled")) {
    opener.focus()
    if (document.activeElement === opener) return
  }
  document.getElementById("ws-main")?.focus()
}

export function Drawer({ open, title, onClose, children }: { open: boolean; title: string; onClose: () => void; children: ReactNode }) {
  const ref = useRef<HTMLDivElement>(null)
  const titleId = useId()
  // Parents pass inline closures; keying the effect on them would re-run cleanup (and refocus the opener) on every parent render.
  const closeRef = useRef(onClose)
  useEffect(() => {
    closeRef.current = onClose
  })
  useEffect(() => {
    if (!open) return
    const opener = document.activeElement instanceof HTMLElement ? document.activeElement : null
    ref.current?.focus()
    const onKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") {
        e.preventDefault()
        closeRef.current()
        return
      }
      if (e.key !== "Tab" || !ref.current) return
      const target = wrapTarget(ref.current, document.activeElement, e.shiftKey)
      if (target === undefined) return
      e.preventDefault()
      ;(target ?? ref.current).focus()
    }
    document.addEventListener("keydown", onKey)
    return () => {
      document.removeEventListener("keydown", onKey)
      restoreFocus(opener)
    }
  }, [open])
  if (!open) return null
  return (
    <div className="ws-drawer-layer">
      <div className="ws-drawer-scrim" onClick={onClose} aria-hidden="true" />
      <div ref={ref} className="ws-drawer" role="dialog" aria-modal="true" aria-labelledby={titleId} tabIndex={-1}>
        <div className="ws-drawer-head">
          <h2 id={titleId} className="ws-h2">
            {title}
          </h2>
          <Btn variant="ghost" onClick={onClose} aria-label="Close source drawer">
            Close <kbd>Esc</kbd>
          </Btn>
        </div>
        <div className="ws-drawer-body">{children}</div>
      </div>
    </div>
  )
}

export function Segmented<T extends string>({ label, value, options, onChange }: { label: string; value: T; options: { value: T; label: string; disabled?: boolean; note?: string }[]; onChange: (v: T) => void }) {
  return (
    <div className="ws-seg" role="radiogroup" aria-label={label}>
      {options.map((o) => (
        <button
          key={o.value}
          type="button"
          role="radio"
          aria-checked={value === o.value}
          aria-disabled={o.disabled || undefined}
          disabled={o.disabled}
          title={o.note}
          className="ws-seg-opt"
          onClick={() => !o.disabled && onChange(o.value)}
        >
          {o.label}
          {o.note && <span className="ws-seg-note">{o.note}</span>}
        </button>
      ))}
    </div>
  )
}

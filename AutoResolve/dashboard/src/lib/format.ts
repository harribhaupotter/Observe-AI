const MINUTE = 60_000
const HOUR = 60 * MINUTE
const DAY = 24 * HOUR

/** Timestamps from the API are UTC; some omit the zone designator. */
export function parseApiDate(value: string): Date {
  return new Date(/[zZ]|[+-]\d\d:?\d\d$/.test(value) ? value : `${value}Z`)
}

export function relativeTime(value: string | null | undefined, now: Date = new Date()): string {
  if (!value) return '—'
  const diff = now.getTime() - parseApiDate(value).getTime()
  if (Number.isNaN(diff)) return '—'
  if (diff < 45_000) return 'just now'
  if (diff < HOUR) return `${Math.round(diff / MINUTE)} min ago`
  if (diff < DAY) return `${Math.round(diff / HOUR)} h ago`
  if (diff < 7 * DAY) return `${Math.round(diff / DAY)} d ago`
  return parseApiDate(value).toLocaleDateString(undefined, { month: 'short', day: 'numeric' })
}

export function absoluteTime(value: string | null | undefined): string {
  if (!value) return '—'
  const date = parseApiDate(value)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleString(undefined, {
    month: 'short',
    day: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
    second: '2-digit',
  })
}

export function formatDuration(minutes: number | null | undefined): string {
  if (minutes === null || minutes === undefined || Number.isNaN(minutes)) return '—'
  if (minutes < 1) return `${Math.max(1, Math.round(minutes * 60))} s`
  if (minutes < 60) return `${Math.round(minutes)} min`
  const hours = Math.floor(minutes / 60)
  const rest = Math.round(minutes % 60)
  return rest ? `${hours} h ${rest} min` : `${hours} h`
}

export function shortId(id: string): string {
  return id.slice(0, 8)
}

export function humanize(value: string): string {
  const text = value.replace(/[_-]+/g, ' ').trim()
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export function percent(value: number): string {
  return `${Math.round(value * 100)}%`
}

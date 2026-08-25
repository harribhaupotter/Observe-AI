import { ArrowRight, CheckCircle } from '@phosphor-icons/react'
import { Link } from 'react-router'
import { useActivity, useIncidents, useStats } from '../api/hooks'
import { SEVERITIES } from '../api/types'
import { IncidentTable } from '../components/IncidentTable'
import { LogStream } from '../components/LogStream'
import { Card, Empty, ErrorState, LoadingRows, SeverityBadge, Skeleton } from '../components/ui'
import { formatDuration, humanize, relativeTime } from '../lib/format'

function Stat({ label, value, note }: { label: string; value: React.ReactNode; note?: string }) {
  return (
    <div className="card stat">
      <span className="stat-label">{label}</span>
      <span className="stat-value">{value}</span>
      {note && <span className="stat-note">{note}</span>}
    </div>
  )
}

function StatsRow() {
  const { data, isPending, error, refetch } = useStats()
  if (error) return <Card><ErrorState error={error} onRetry={() => refetch()} /></Card>
  if (isPending) {
    return (
      <div className="grid grid-stats">
        {Array.from({ length: 4 }, (_, i) => (
          <div className="card stat" key={i}>
            <Skeleton width={80} height={12} />
            <Skeleton width={56} height={28} />
          </div>
        ))}
      </div>
    )
  }
  return (
    <div className="grid grid-stats">
      <Stat label="Open incidents" value={data.incidents_active} note="Triggered or acknowledged" />
      <Stat label="Resolved today" value={data.incidents_resolved_today} />
      <Stat label="Mean time to resolve" value={formatDuration(data.avg_resolution_time_minutes)} note="Across resolved incidents" />
      <Stat label="Health score" value={`${Math.round(data.health_score)}`} note="100 = nothing open" />
    </div>
  )
}

function SeverityBreakdown() {
  const { data, isPending, error, refetch } = useStats()
  const counts = data?.by_severity ?? {}
  const max = Math.max(1, ...SEVERITIES.map((s) => counts[s] ?? 0))
  return (
    <Card title="Open by severity">
      {error ? (
        <ErrorState error={error} onRetry={() => refetch()} />
      ) : isPending ? (
        <LoadingRows rows={4} />
      ) : (
        <div className="bars" role="list">
          {SEVERITIES.map((s) => {
            const n = counts[s] ?? 0
            return (
              <div className="bar-row" role="listitem" key={s} aria-label={`${humanize(s)}: ${n}`}>
                <SeverityBadge severity={s} />
                <div className={`bar-track sev-${s}`} aria-hidden>
                  <div className="bar-fill" style={{ transform: `scaleX(${n / max})` }} />
                </div>
                <span className="tabular" style={{ textAlign: 'right' }}>{n}</span>
              </div>
            )
          })}
        </div>
      )}
    </Card>
  )
}

function ActivityFeed() {
  const { data, isPending, error, refetch } = useActivity()
  return (
    <Card title="Recent activity" bodyless>
      {error ? (
        <ErrorState error={error} onRetry={() => refetch()} />
      ) : isPending ? (
        <LoadingRows rows={5} />
      ) : data.activities.length === 0 ? (
        <Empty title="No activity yet" />
      ) : (
        <ul className="list" style={{ listStyle: 'none', margin: 'var(--space-3) 0 0', padding: 0 }}>
          {data.activities.map((a) => (
            <li className="list-item" key={a.id}>
              <div className="break-anywhere" style={{ flex: 1 }}>
                <Link to={`/incidents/${a.incident_id}`} className="activity-link">{a.incident_title}</Link>
                <div className="muted">{a.message}</div>
                <div className="subtle" style={{ fontSize: 'var(--text-xs)' }}>
                  {humanize(a.type)} · {a.user}
                </div>
              </div>
              <time className="subtle tabular" style={{ fontSize: 'var(--text-xs)', whiteSpace: 'nowrap' }} dateTime={a.timestamp}>
                {relativeTime(a.timestamp)}
              </time>
            </li>
          ))}
        </ul>
      )}
    </Card>
  )
}

function OpenIncidents() {
  const triggered = useIncidents({ status: 'triggered', pageSize: 8 })
  return (
    <Card
      title="Needs attention"
      hint="Triggered incidents"
      actions={
        <Link to="/incidents" className="btn btn-ghost btn-sm">
          All incidents <ArrowRight size={14} aria-hidden />
        </Link>
      }
      bodyless
    >
      {triggered.error ? (
        <ErrorState error={triggered.error} onRetry={() => triggered.refetch()} />
      ) : triggered.isPending ? (
        <LoadingRows />
      ) : triggered.data.incidents.length === 0 ? (
        <Empty title="Nothing is firing" icon={<CheckCircle size={22} aria-hidden color="var(--success)" />}>
          New incidents arrive through <code>POST /api/v1/incidents/</code>.
        </Empty>
      ) : (
        <IncidentTable incidents={triggered.data.incidents} compact />
      )}
    </Card>
  )
}

export function Overview() {
  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Overview</h1>
          <p>Incidents, agent activity and cluster response at a glance.</p>
        </div>
      </header>
      <StatsRow />
      <div className="grid grid-2">
        <OpenIncidents />
        <SeverityBreakdown />
      </div>
      <div className="grid grid-2">
        <LogStream />
        <ActivityFeed />
      </div>
    </div>
  )
}

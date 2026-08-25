import { CaretLeft, CaretRight, MagnifyingGlass, Plus } from '@phosphor-icons/react'
import { useState } from 'react'
import { useSearchParams } from 'react-router'
import { useIncidents } from '../api/hooks'
import { SEVERITIES, STATUSES, type IncidentStatus, type Severity } from '../api/types'
import { IncidentTable } from '../components/IncidentTable'
import { NewIncidentDialog } from '../components/NewIncidentDialog'
import { Button, Card, Empty, ErrorState, LoadingRows } from '../components/ui'
import { humanize } from '../lib/format'

const PAGE_SIZE = 25

export function Incidents() {
  // Filters live in the URL so they survive navigation and can be shared.
  const [params, setParams] = useSearchParams()
  const status = (params.get('status') as IncidentStatus | null) ?? undefined
  const severity = (params.get('severity') as Severity | null) ?? undefined
  const service = params.get('service') ?? ''
  const page = Number(params.get('page') ?? '1') || 1
  const [serviceDraft, setServiceDraft] = useState(service)
  const [creating, setCreating] = useState(false)

  const { data, isPending, isFetching, error, refetch } = useIncidents({ status, severity, service: service || undefined, page, pageSize: PAGE_SIZE })

  const update = (key: string, value: string | undefined) => {
    const next = new URLSearchParams(params)
    if (value) next.set(key, value)
    else next.delete(key)
    if (key !== 'page') next.delete('page')
    setParams(next, { replace: true })
  }

  const filtered = Boolean(status || severity || service)

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Incidents</h1>
          <p>Every incident received through the webhook or created here.</p>
        </div>
        <Button variant="primary" icon={<Plus size={16} aria-hidden />} onClick={() => setCreating(true)}>
          New incident
        </Button>
      </header>

      <Card bodyless>
        <div className="card-body filters" role="search" aria-label="Filter incidents">
          <label className="sr-only" htmlFor="filter-status">Status</label>
          <select id="filter-status" className="select" value={status ?? ''} onChange={(e) => update('status', e.target.value)}>
            <option value="">All statuses</option>
            {STATUSES.map((s) => (
              <option key={s} value={s}>{humanize(s)}</option>
            ))}
          </select>
          <label className="sr-only" htmlFor="filter-severity">Severity</label>
          <select id="filter-severity" className="select" value={severity ?? ''} onChange={(e) => update('severity', e.target.value)}>
            <option value="">All severities</option>
            {SEVERITIES.map((s) => (
              <option key={s} value={s}>{humanize(s)}</option>
            ))}
          </select>
          <form
            className="row"
            onSubmit={(e) => {
              e.preventDefault()
              update('service', serviceDraft.trim())
            }}
          >
            <label className="sr-only" htmlFor="filter-service">Service</label>
            <input
              id="filter-service"
              className="input mono"
              placeholder="service name"
              value={serviceDraft}
              onChange={(e) => setServiceDraft(e.target.value)}
              onBlur={() => serviceDraft.trim() !== service && update('service', serviceDraft.trim())}
            />
            <Button type="submit" size="sm" variant="ghost" icon={<MagnifyingGlass size={14} aria-hidden />}>
              Filter
            </Button>
          </form>
          <span className="spacer" />
          {filtered && (
            <Button
              size="sm"
              variant="ghost"
              onClick={() => {
                setServiceDraft('')
                setParams(new URLSearchParams(), { replace: true })
              }}
            >
              Clear filters
            </Button>
          )}
          {data && (
            <span className="subtle tabular" aria-live="polite" style={{ fontSize: 'var(--text-xs)' }}>
              {data.total} {data.total === 1 ? 'incident' : 'incidents'}
              {isFetching && !isPending ? ' · refreshing' : ''}
            </span>
          )}
        </div>

        {error ? (
          <ErrorState error={error} onRetry={() => refetch()} />
        ) : isPending ? (
          <LoadingRows rows={6} />
        ) : data.incidents.length === 0 ? (
          <Empty title={filtered ? 'No incidents match these filters' : 'No incidents yet'}>
            {filtered ? 'Try clearing a filter.' : 'Create one here or send an alert to the incidents webhook.'}
          </Empty>
        ) : (
          <>
            <IncidentTable incidents={data.incidents} />
            {(page > 1 || data.has_next) && (
              <nav className="row card-body" aria-label="Pagination" style={{ justifyContent: 'flex-end' }}>
                <span className="subtle tabular" style={{ fontSize: 'var(--text-xs)' }}>
                  Page {page} of {Math.max(1, Math.ceil(data.total / PAGE_SIZE))}
                </span>
                <Button size="sm" icon={<CaretLeft size={14} aria-hidden />} disabled={page <= 1} onClick={() => update('page', String(page - 1))}>
                  Previous
                </Button>
                <Button size="sm" disabled={!data.has_next} onClick={() => update('page', String(page + 1))}>
                  Next <CaretRight size={14} aria-hidden />
                </Button>
              </nav>
            )}
          </>
        )}
      </Card>

      <NewIncidentDialog open={creating} onClose={() => setCreating(false)} />
    </div>
  )
}

import {
  ArrowClockwise,
  ArrowLeft,
  ArrowsOutLineVertical,
  Check,
  CheckCircle,
  DownloadSimple,
  ShareNetwork,
  Trash,
  Warning,
} from '@phosphor-icons/react'
import { useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router'
import { api, ApiError } from '../api/client'
import { useAgentConfig, useIncident, useIncidentMutations } from '../api/hooks'
import type { Incident } from '../api/types'
import { AnalysisPanel } from '../components/AnalysisPanel'
import { LogStream } from '../components/LogStream'
import { useOperator } from '../components/operator'
import { useToast } from '../components/toast-context'
import { Button, Callout, Card, Dialog, Empty, ErrorState, LoadingRows, SeverityBadge, StatusBadge } from '../components/ui'
import { absoluteTime, humanize, relativeTime, shortId } from '../lib/format'

type Pending = null | 'resolve' | 'restart' | 'scale' | 'delete'

function Details({ incident }: { incident: Incident }) {
  const meta = Object.entries(incident.metadata ?? {}).filter(([, v]) => v !== null && v !== '' && typeof v !== 'object')
  return (
    <Card title="Details">
      <dl className="dl">
        <dt>ID</dt>
        <dd className="mono">{incident.id}</dd>
        <dt>Service</dt>
        <dd className="mono">{incident.service_name}</dd>
        <dt>Source</dt>
        <dd>{humanize(incident.alert_source)}</dd>
        <dt>Opened</dt>
        <dd>{absoluteTime(incident.created_at)}</dd>
        {incident.assignee && (
          <>
            <dt>Assignee</dt>
            <dd>{incident.assignee}</dd>
          </>
        )}
        {incident.resolved_at && (
          <>
            <dt>Resolved</dt>
            <dd>{absoluteTime(incident.resolved_at)}</dd>
          </>
        )}
        {incident.resolution && (
          <>
            <dt>Resolution</dt>
            <dd>{incident.resolution}</dd>
          </>
        )}
        {meta.map(([key, value]) => (
          <div key={key} style={{ display: 'contents' }}>
            <dt>{humanize(key)}</dt>
            <dd className="mono">{String(value)}</dd>
          </div>
        ))}
      </dl>
      {incident.description && incident.description !== incident.title && (
        <p className="muted break-anywhere" style={{ marginTop: 'var(--space-4)', fontSize: 'var(--text-sm)' }}>
          {incident.description}
        </p>
      )}
    </Card>
  )
}

function Timeline({ incident }: { incident: Incident }) {
  const events = [...(incident.timeline ?? [])].reverse()
  return (
    <Card title="Timeline">
      {events.length === 0 ? (
        <Empty title="No events yet" />
      ) : (
        <ol className="timeline">
          {events.map((e, i) => (
            <li key={`${e.timestamp}-${i}`}>
              <div className="break-anywhere">{e.description || humanize(e.event)}</div>
              <div className="when">
                <time dateTime={e.timestamp} title={absoluteTime(e.timestamp)}>{relativeTime(e.timestamp)}</time>
                {' · '}
                {humanize(e.event)}
                {e.user ? ` · ${e.user}` : e.automated ? ' · agent' : ''}
              </div>
            </li>
          ))}
        </ol>
      )}
    </Card>
  )
}

export function IncidentDetail() {
  const { id = '' } = useParams()
  const navigate = useNavigate()
  const toast = useToast()
  const [operator] = useOperator()
  const { data: incident, error, isPending, refetch } = useIncident(id)
  const config = useAgentConfig()
  const m = useIncidentMutations(id)
  const [pending, setPending] = useState<Pending>(null)
  const [resolution, setResolution] = useState('')
  const [replicas, setReplicas] = useState('2')

  if (error) {
    return (
      <div className="page">
        <Link to="/incidents" className="btn btn-ghost btn-sm" style={{ justifySelf: 'start' }}>
          <ArrowLeft size={14} aria-hidden /> Incidents
        </Link>
        <Card>
          {error instanceof ApiError && error.status === 404 ? (
            <Empty title="Incident not found">It may have been deleted.</Empty>
          ) : (
            <ErrorState error={error} onRetry={() => refetch()} />
          )}
        </Card>
      </div>
    )
  }
  if (isPending) return <div className="page"><Card><LoadingRows rows={6} /></Card></div>

  const resolved = incident.status === 'resolved'
  const target = String(incident.metadata?.pod_name ?? incident.service_name)
  const yolo = config.data?.mode === 'elite'

  const done = (message: string) => () => {
    toast.success(message)
    setPending(null)
  }

  return (
    <div className="page">
      <Link to="/incidents" className="btn btn-ghost btn-sm" style={{ justifySelf: 'start' }}>
        <ArrowLeft size={14} aria-hidden /> Incidents
      </Link>

      <header className="page-header" style={{ alignItems: 'flex-start' }}>
        <div className="stack" style={{ gap: 'var(--space-2)', minWidth: 0 }}>
          <div className="row">
            <SeverityBadge severity={incident.severity} />
            <StatusBadge status={incident.status} />
            <span className="subtle mono" style={{ fontSize: 'var(--text-xs)' }}>#{shortId(incident.id)}</span>
          </div>
          <h1 className="break-anywhere">{incident.title}</h1>
          <p className="muted" style={{ margin: 0 }}>
            <span className="mono">{incident.service_name}</span> · opened {relativeTime(incident.created_at)}
          </p>
        </div>
        <div className="row">
          {incident.status === 'triggered' && (
            <Button
              icon={<Check size={16} aria-hidden />}
              loading={m.acknowledge.isPending}
              onClick={() => m.acknowledge.mutate(operator, { onSuccess: done('Incident acknowledged.'), onError: toast.error })}
            >
              Acknowledge
            </Button>
          )}
          {!resolved && (
            <Button variant="primary" icon={<CheckCircle size={16} aria-hidden />} onClick={() => setPending('resolve')}>
              Resolve
            </Button>
          )}
        </div>
      </header>

      <div className="grid grid-2" style={{ alignItems: 'start' }}>
        <div className="stack" style={{ gap: 'var(--space-4)' }}>
          <AnalysisPanel incidentId={incident.id} />
          <LogStream incidentId={incident.id} title="Agent log for this incident" />
        </div>
        <div className="stack" style={{ gap: 'var(--space-4)' }}>
          <Card title="Remediate" hint={yolo ? 'YOLO mode on' : undefined}>
            <div className="stack">
              <p className="muted" style={{ fontSize: 'var(--text-sm)' }}>
                These run against the cluster now and are recorded on the timeline.
              </p>
              <Button icon={<ArrowClockwise size={16} aria-hidden />} disabled={resolved} onClick={() => setPending('restart')}>
                Restart pod
              </Button>
              <Button icon={<ArrowsOutLineVertical size={16} aria-hidden />} disabled={resolved} onClick={() => setPending('scale')}>
                Scale deployment
              </Button>
              <hr style={{ border: 0, borderTop: '1px solid var(--border)', width: '100%', margin: 'var(--space-1) 0' }} />
              <Button
                icon={<ShareNetwork size={16} aria-hidden />}
                loading={m.share.isPending}
                onClick={() =>
                  m.share.mutate(undefined, {
                    onSuccess: (r) => (r.success ? toast.success('Shared to Slack.') : toast.error(r.error ?? 'Slack did not accept the message.')),
                    onError: toast.error,
                  })
                }
              >
                Share to Slack
              </Button>
              <a className="btn" href={api.reportUrl(incident.id, 'markdown')} download={`incident-${shortId(incident.id)}.md`}>
                <DownloadSimple size={16} aria-hidden /> Download report
              </a>
            </div>
          </Card>
          <Details incident={incident} />
          <Timeline incident={incident} />
          <Card title="Danger zone">
            <div className="row">
              <p className="muted" style={{ flex: 1, fontSize: 'var(--text-sm)', minWidth: 180 }}>
                Delete the incident, its analysis and its timeline.
              </p>
              <Button variant="danger" icon={<Trash size={16} aria-hidden />} onClick={() => setPending('delete')}>
                Delete
              </Button>
            </div>
          </Card>
        </div>
      </div>

      <Dialog
        open={pending === 'resolve'}
        onClose={() => setPending(null)}
        title="Resolve incident"
        description="Record what fixed it. This appears on the timeline and in the report."
        footer={
          <>
            <Button onClick={() => setPending(null)}>Cancel</Button>
            <Button
              variant="primary"
              loading={m.resolve.isPending}
              disabled={!resolution.trim()}
              onClick={() =>
                m.resolve.mutate(
                  { resolution: resolution.trim(), user: operator },
                  { onSuccess: done('Incident resolved.'), onError: toast.error },
                )
              }
            >
              Resolve
            </Button>
          </>
        }
      >
        <div className="field">
          <label htmlFor="resolution">Resolution <span aria-hidden>*</span></label>
          <textarea id="resolution" className="textarea" value={resolution} onChange={(e) => setResolution(e.target.value)} required />
        </div>
      </Dialog>

      <Dialog
        open={pending === 'restart'}
        onClose={() => setPending(null)}
        title="Restart pod?"
        description={
          <>
            This deletes <span className="mono">{target}</span> so its controller recreates it. Running requests on that pod are dropped.
          </>
        }
        footer={
          <>
            <Button onClick={() => setPending(null)}>Cancel</Button>
            <Button
              variant="danger"
              loading={m.runAction.isPending}
              onClick={() =>
                m.runAction.mutate(
                  { type: 'restart_pod', params: {}, user: operator },
                  { onSuccess: done('Restart requested. The result will appear on the timeline.'), onError: toast.error },
                )
              }
            >
              Restart pod
            </Button>
          </>
        }
      />

      <Dialog
        open={pending === 'scale'}
        onClose={() => setPending(null)}
        title="Scale deployment"
        description={
          <>
            Set the replica count for <span className="mono">{String(incident.metadata?.deployment ?? incident.service_name)}</span>.
          </>
        }
        footer={
          <>
            <Button onClick={() => setPending(null)}>Cancel</Button>
            <Button
              variant="primary"
              loading={m.runAction.isPending}
              disabled={!/^\d+$/.test(replicas) || Number(replicas) > 50}
              onClick={() =>
                m.runAction.mutate(
                  { type: 'scale_deployment', params: { replicas: Number(replicas) }, user: operator },
                  { onSuccess: done('Scale requested. The result will appear on the timeline.'), onError: toast.error },
                )
              }
            >
              Scale
            </Button>
          </>
        }
      >
        <div className="field">
          <label htmlFor="replicas">Replicas</label>
          <input
            id="replicas"
            className="input tabular"
            type="number"
            inputMode="numeric"
            min={0}
            max={50}
            value={replicas}
            onChange={(e) => setReplicas(e.target.value)}
            aria-describedby="replicas-help"
          />
          <span className="help" id="replicas-help">Between 0 and 50. 0 stops the service.</span>
        </div>
        {replicas === '0' && (
          <Callout tone="warning" icon={<Warning size={16} aria-hidden />}>
            Scaling to 0 takes the service offline.
          </Callout>
        )}
      </Dialog>

      <Dialog
        open={pending === 'delete'}
        onClose={() => setPending(null)}
        title="Delete incident?"
        description="The incident, its analysis and timeline are removed permanently. This cannot be undone."
        footer={
          <>
            <Button onClick={() => setPending(null)}>Cancel</Button>
            <Button
              variant="danger"
              loading={m.remove.isPending}
              onClick={() =>
                m.remove.mutate(undefined, {
                  onSuccess: () => {
                    toast.success('Incident deleted.')
                    navigate('/incidents')
                  },
                  onError: toast.error,
                })
              }
            >
              Delete incident
            </Button>
          </>
        }
      />
    </div>
  )
}

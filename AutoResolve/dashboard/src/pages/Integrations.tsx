import { Lightning } from '@phosphor-icons/react'
import { useState } from 'react'
import { api } from '../api/client'
import { useIntegrations } from '../api/hooks'
import type { Integration, IntegrationStatus, IntegrationTestResult } from '../api/types'
import { useToast } from '../components/toast-context'
import { Badge, Button, Card, ErrorState, LoadingRows, type Tone } from '../components/ui'
import { humanize, relativeTime } from '../lib/format'

const TONE: Record<IntegrationStatus, Tone> = {
  connected: 'success',
  connecting: 'warning',
  disconnected: 'neutral',
  error: 'danger',
}

const DESCRIPTION: Record<string, string> = {
  gemini: 'Writes the root cause analysis and recommended actions.',
  kubernetes: 'Source of pod status, logs and events; target of restarts and scaling.',
  prometheus: 'Metrics queried during each investigation.',
  grafana: 'Dashboards linked from incident reports.',
  slack: 'Incident notifications and shared analyses.',
  langfuse: 'Traces of every Gemini call for evaluation.',
}

function IntegrationTile({ integration }: { integration: Integration }) {
  const toast = useToast()
  const [testing, setTesting] = useState(false)
  const [result, setResult] = useState<IntegrationTestResult | null>(null)
  const error = integration.health?.error

  const test = async () => {
    setTesting(true)
    try {
      const r = await api.testIntegration(integration.name)
      setResult(r)
      if (r.success) toast.success(`${humanize(integration.name)}: ${r.message}`)
      else toast.error(`${humanize(integration.name)}: ${r.message}`)
    } catch (err) {
      toast.error(err)
    } finally {
      setTesting(false)
    }
  }

  return (
    <div className="card stack card-body">
      <div className="row">
        <h2>{humanize(integration.name)}</h2>
        <span className="spacer" />
        <Badge tone={TONE[integration.status]}>{humanize(integration.status)}</Badge>
      </div>
      <p className="muted" style={{ fontSize: 'var(--text-sm)' }}>{DESCRIPTION[integration.name] ?? humanize(integration.type)}</p>
      {error && <p className="break-anywhere" style={{ fontSize: 'var(--text-xs)', color: 'var(--danger)' }}>{error}</p>}
      {integration.capabilities.length > 0 && (
        <div className="chips" aria-label="Capabilities">
          {integration.capabilities.map((c) => (
            <span className="chip" key={c}>{c}</span>
          ))}
        </div>
      )}
      <div className="row" style={{ marginTop: 'auto' }}>
        <span className="subtle" style={{ fontSize: 'var(--text-xs)' }}>
          {result?.latency_ms != null
            ? `Last test ${Math.round(result.latency_ms)} ms`
            : integration.health?.last_check
              ? `Checked ${relativeTime(integration.health.last_check)}`
              : ''}
        </span>
        <span className="spacer" />
        <Button size="sm" icon={<Lightning size={14} aria-hidden />} loading={testing} onClick={test}>
          Test
        </Button>
      </div>
    </div>
  )
}

export function Integrations() {
  const { data, isPending, error, refetch } = useIntegrations()
  const connected = data?.filter((i) => i.status === 'connected').length ?? 0

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Integrations</h1>
          <p>Live connection checks for every service the agent depends on.</p>
        </div>
        {data && <span className="muted tabular">{connected} of {data.length} connected</span>}
      </header>
      {error ? (
        <Card><ErrorState error={error} onRetry={() => refetch()} /></Card>
      ) : isPending ? (
        <Card><LoadingRows rows={6} /></Card>
      ) : (
        <div className="integrations">
          {data.map((i) => (
            <IntegrationTile key={i.name} integration={i} />
          ))}
        </div>
      )}
    </div>
  )
}

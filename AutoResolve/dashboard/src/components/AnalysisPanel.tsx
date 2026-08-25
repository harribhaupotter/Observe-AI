import { CaretRight, CircleNotch, Info, Warning } from '@phosphor-icons/react'
import { isPending } from '../api/client'
import { useAnalysis } from '../api/hooks'
import type { Analysis, RecommendedAction } from '../api/types'
import { ApiError } from '../api/client'
import { absoluteTime, humanize, percent } from '../lib/format'
import { Badge, Callout, Card, Empty, ErrorState, LoadingRows } from './ui'

/** Renders `backtick` spans from model output as inline code. */
function RichText({ text }: { text: string }) {
  return (
    <>
      {text.split(/(`[^`]+`)/g).map((part, i) =>
        part.length > 2 && part.startsWith('`') && part.endsWith('`') ? <code key={i}>{part.slice(1, -1)}</code> : part,
      )}
    </>
  )
}

const GROUPS: { type: string; label: string }[] = [
  { type: 'immediate', label: 'Do now' },
  { type: 'investigation', label: 'Investigate' },
  { type: 'long_term', label: 'Prevent' },
]

function Recommendations({ actions }: { actions: RecommendedAction[] }) {
  if (!actions.length) return null
  const known = new Set(GROUPS.map((g) => g.type))
  const groups = [...GROUPS, { type: 'other', label: 'Other' }]
  return (
    <div className="stack">
      <h3>Recommended actions</h3>
      {groups.map(({ type, label }) => {
        const items = actions.filter((a) => (type === 'other' ? !known.has(a.type ?? '') : a.type === type))
        if (!items.length) return null
        return (
          <div key={type} className="stack" style={{ gap: 'var(--space-2)' }}>
            <span className="stat-label">{label}</span>
            <ol className="stack" style={{ margin: 0, paddingLeft: 'var(--space-5)', gap: 'var(--space-2)' }}>
              {items.map((a, i) => (
                <li key={i} className="break-anywhere">
                  <RichText text={a.action} />
                  {a.reason && <div className="subtle" style={{ fontSize: 'var(--text-xs)' }}>{a.reason}</div>}
                </li>
              ))}
            </ol>
          </div>
        )
      })}
    </div>
  )
}

function SourceBadge({ analysis }: { analysis: Analysis }) {
  if (analysis.analysis_source === 'gemini') {
    return <Badge tone="info" title={analysis.model}>Gemini{analysis.model ? ` · ${analysis.model}` : ''}</Badge>
  }
  if (analysis.analysis_source === 'rule_based_fallback') {
    return <Badge tone="warning" title={analysis.analysis_error ?? undefined}>Rule-based fallback</Badge>
  }
  return null
}

function AgentActions({ analysis }: { analysis: Analysis }) {
  const actions = analysis.actions_taken ?? []
  return (
    <div className="stack">
      <h3>Actions taken by the agent</h3>
      {actions.length === 0 ? (
        <p className="muted" style={{ fontSize: 'var(--text-sm)' }}>
          {analysis.yolo_mode === false && ['crash', 'oom', 'cpu_high', 'disk_full', 'api_failure'].includes(analysis.strategy)
            ? 'None. YOLO mode was off, so the agent recommended a fix instead of applying it.'
            : 'None.'}
        </p>
      ) : (
        <ul className="stack" style={{ listStyle: 'none', margin: 0, padding: 0 }}>
          {actions.map((a, i) => (
            <li key={i} className="callout" style={{ display: 'grid', gap: 'var(--space-1)' }}>
              <div className="row">
                <strong className="mono">{a.action}</strong>
                <Badge tone={a.result === 'success' ? 'success' : 'danger'}>{humanize(a.result)}</Badge>
                {a.verification && a.verification.resolved !== null && (
                  <Badge tone={a.verification.resolved ? 'success' : 'warning'}>
                    {a.verification.resolved ? 'Verified fixed' : 'Not verified'}
                  </Badge>
                )}
              </div>
              <span className="break-anywhere">{a.message}</span>
              {a.verification?.summary && <span className="subtle break-anywhere">{a.verification.summary}</span>}
            </li>
          ))}
        </ul>
      )}
    </div>
  )
}

function ToolCalls({ analysis }: { analysis: Analysis }) {
  const calls = analysis.mcp_calls ?? []
  if (!calls.length) return null
  return (
    <div className="stack">
      <h3>Evidence gathered ({calls.length} tool calls)</h3>
      <div className="card" style={{ background: 'var(--bg)' }}>
        {calls.map((c, i) => {
          const source = c.result?.source
          return (
            <details key={i} className="tool list-item" style={{ display: 'block' }}>
              <summary className="row">
                <CaretRight size={12} className="chev" aria-hidden />
                <span className="mono">{c.tool}</span>
                {source && <Badge tone={source === 'real' ? 'success' : 'warning'}>{source === 'real' ? 'Live' : humanize(source)}</Badge>}
                {c.result?.error && <Badge tone="danger">Error</Badge>}
                <span className="spacer" />
                <span className="subtle tabular" style={{ fontSize: 'var(--text-xs)', whiteSpace: 'nowrap' }}>{Math.round(c.duration_ms)} ms</span>
              </summary>
              <pre className="pre" style={{ marginTop: 'var(--space-2)' }}>{JSON.stringify(c.result, null, 2)}</pre>
            </details>
          )
        })}
      </div>
    </div>
  )
}

export function AnalysisPanel({ incidentId }: { incidentId: string }) {
  const { data, error, isPending: loading, refetch } = useAnalysis(incidentId, true)

  if (error) {
    if (error instanceof ApiError && error.status === 404) {
      return (
        <Card title="AI analysis">
          <Empty title="No analysis for this incident">
            The agent only analyses incidents while it is switched on.
          </Empty>
        </Card>
      )
    }
    return <Card title="AI analysis"><ErrorState error={error} onRetry={() => refetch()} /></Card>
  }
  if (loading) return <Card title="AI analysis"><LoadingRows rows={5} /></Card>
  if (isPending(data)) {
    return (
      <Card title="AI analysis">
        <div className="row muted" role="status">
          <CircleNotch size={16} className="spin" aria-hidden />
          The agent is gathering evidence and analysing this incident.
        </div>
      </Card>
    )
  }

  const a = data
  return (
    <Card
      title="AI analysis"
      hint={a.analyzed_at ? absoluteTime(a.analyzed_at) : undefined}
      actions={
        <>
          <SourceBadge analysis={a} />
          <Badge title="Model confidence">{percent(a.confidence_score)} confidence</Badge>
        </>
      }
    >
      <div className="stack" style={{ gap: 'var(--space-5)' }}>
        {a.status === 'error' && (
          <Callout tone="danger" icon={<Warning size={16} aria-hidden />}>
            The analysis failed. Details are in the agent log.
          </Callout>
        )}
        {a.analysis_source === 'rule_based_fallback' && (
          <Callout tone="warning" icon={<Info size={16} aria-hidden />}>
            Gemini was unavailable, so this analysis was built from the cluster evidence by rules.
            {a.analysis_error && <div className="subtle break-anywhere" style={{ marginTop: 4 }}>{a.analysis_error}</div>}
          </Callout>
        )}
        <div className="stack">
          <p style={{ fontSize: 'var(--text-md)', maxWidth: '75ch' }} className="break-anywhere">{a.summary}</p>
          <dl className="dl">
            <dt>Root cause</dt>
            <dd>{a.root_cause ? <RichText text={a.root_cause} /> : '—'}</dd>
            <dt>Impact</dt>
            <dd>{a.impact_assessment || '—'}</dd>
            <dt>Detected as</dt>
            <dd>
              <span className="mono">{a.strategy}</span>
              {a.pod_reason && <span className="subtle"> · {a.pod_reason}</span>}
            </dd>
          </dl>
        </div>
        <Recommendations actions={a.recommended_actions ?? []} />
        <AgentActions analysis={a} />
        <ToolCalls analysis={a} />
      </div>
    </Card>
  )
}

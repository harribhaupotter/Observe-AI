import { Info, OctagonIcon, ShieldWarning, Warning } from '@phosphor-icons/react'
import { useState } from 'react'
import { useAgentConfig, useAgentMutations, useAgentToggle } from '../api/hooks'
import { LogStream } from '../components/LogStream'
import { useOperator } from '../components/operator'
import { useToast } from '../components/toast-context'
import { Badge, Button, Callout, Card, Dialog, ErrorState, LoadingRows, Switch } from '../components/ui'

function OperatorName() {
  const [name, setName] = useOperator()
  const [draft, setDraft] = useState(name === 'operator' ? '' : name)
  return (
    <div className="setting">
      <div className="setting-text">
        <label htmlFor="operator" style={{ fontWeight: 600 }}>Your name</label>
        <p id="operator-help">Used to attribute acknowledgements, resolutions and manual actions on the timeline. Stored in this browser only.</p>
      </div>
      <input
        id="operator"
        className="input"
        style={{ width: 200 }}
        value={draft}
        placeholder="operator"
        autoComplete="name"
        aria-describedby="operator-help"
        onChange={(e) => setDraft(e.target.value)}
        onBlur={() => setName(draft)}
      />
    </div>
  )
}

export function Agent() {
  const toggle = useAgentToggle()
  const config = useAgentConfig()
  const m = useAgentMutations()
  const toast = useToast()
  const [confirmYolo, setConfirmYolo] = useState(false)
  const [confirmStop, setConfirmStop] = useState(false)

  const error = toggle.error ?? config.error
  const loading = toggle.isPending || config.isPending
  const enabled = toggle.data?.ai_agent_enabled ?? false
  const envBlocked = toggle.data ? !toggle.data.env_var_enabled : false
  const yolo = config.data?.mode === 'elite'

  const setYolo = (on: boolean) =>
    m.setMode.mutate(on ? 'elite' : 'plan', {
      onSuccess: () => {
        toast.success(on ? 'YOLO mode is on. The agent will apply fixes itself.' : 'YOLO mode is off. The agent will only recommend fixes.')
        setConfirmYolo(false)
      },
      onError: toast.error,
    })

  return (
    <div className="page">
      <header className="page-header">
        <div>
          <h1>Agent</h1>
          <p>Control what the AI agent is allowed to do and watch it work.</p>
        </div>
        <Button variant="danger" icon={<OctagonIcon size={16} aria-hidden />} onClick={() => setConfirmStop(true)}>
          Emergency stop
        </Button>
      </header>

      {error ? (
        <Card><ErrorState error={error} onRetry={() => { toggle.refetch(); config.refetch() }} /></Card>
      ) : loading ? (
        <Card><LoadingRows rows={4} /></Card>
      ) : (
        <Card title="Controls" bodyless>
          <div style={{ marginTop: 'var(--space-2)' }}>
            <div className="setting">
              <div className="setting-text">
                <div className="row">
                  <span id="ai-label" style={{ fontWeight: 600 }}>AI analysis</span>
                  <Badge tone={enabled ? 'success' : 'neutral'}>{enabled ? 'On' : 'Off'}</Badge>
                </div>
                <p id="ai-help">
                  When on, every new incident is investigated: the agent reads pod status, logs, events and Prometheus metrics,
                  then asks Gemini for a root cause and recommended actions.
                </p>
                {envBlocked && (
                  <Callout tone="info" icon={<Info size={16} aria-hidden />}>
                    Disabled by the server: <code>AI_AGENT_ENABLED</code> is false. Set it to true and restart the API.
                  </Callout>
                )}
              </div>
              <Switch
                checked={toggle.data?.ui_toggle_enabled ?? false}
                label="AI analysis"
                describedBy="ai-help"
                disabled={envBlocked || m.setEnabled.isPending}
                onChange={(next) =>
                  m.setEnabled.mutate(next, {
                    onSuccess: () => toast.success(next ? 'AI analysis is on.' : 'AI analysis is off.'),
                    onError: toast.error,
                  })
                }
              />
            </div>

            <div className="setting">
              <div className="setting-text">
                <div className="row">
                  <span style={{ fontWeight: 600 }}>YOLO mode</span>
                  <Badge tone={yolo ? 'danger' : 'neutral'}>{yolo ? 'On' : 'Off'}</Badge>
                  <span className="subtle" style={{ fontSize: 'var(--text-xs)' }}>also called elite mode</span>
                </div>
                <p id="yolo-help">
                  Off: the agent only recommends fixes and a person applies them. On: for crashes, OOM kills, CPU, disk and API
                  failures the agent restarts pods or scales deployments by itself, then checks whether the fix worked. The server
                  must also allow it with <code>K8S_ENABLE_DESTRUCTIVE_OPERATIONS=true</code>.
                </p>
                {yolo && (
                  <Callout tone="danger" icon={<ShieldWarning size={16} aria-hidden />}>
                    The agent is changing the cluster without asking. Turn this off when you are not watching.
                  </Callout>
                )}
              </div>
              <Switch
                checked={yolo}
                danger
                label="YOLO mode"
                describedBy="yolo-help"
                disabled={m.setMode.isPending}
                onChange={(next) => (next ? setConfirmYolo(true) : setYolo(false))}
              />
            </div>

            <OperatorName />
          </div>
        </Card>
      )}

      <LogStream />

      <Dialog
        open={confirmYolo}
        onClose={() => setConfirmYolo(false)}
        title="Turn on YOLO mode?"
        description="The agent will restart pods and scale deployments on its own when it decides a fix is needed."
        footer={
          <>
            <Button onClick={() => setConfirmYolo(false)}>Cancel</Button>
            <Button variant="danger" loading={m.setMode.isPending} onClick={() => setYolo(true)}>
              Turn on YOLO mode
            </Button>
          </>
        }
      >
        <Callout tone="warning" icon={<Warning size={16} aria-hidden />}>
          Use this on test clusters. Emergency stop turns it off again at once.
        </Callout>
      </Dialog>

      <Dialog
        open={confirmStop}
        onClose={() => setConfirmStop(false)}
        title="Emergency stop?"
        description="Turns off AI analysis and YOLO mode immediately. Investigations already running finish, but no fixes are applied."
        footer={
          <>
            <Button onClick={() => setConfirmStop(false)}>Cancel</Button>
            <Button
              variant="danger"
              loading={m.emergencyStop.isPending}
              onClick={() =>
                m.emergencyStop.mutate(undefined, {
                  onSuccess: () => {
                    toast.success('Agent stopped. AI analysis and YOLO mode are off.')
                    setConfirmStop(false)
                  },
                  onError: toast.error,
                })
              }
            >
              Stop the agent
            </Button>
          </>
        }
      />
    </div>
  )
}

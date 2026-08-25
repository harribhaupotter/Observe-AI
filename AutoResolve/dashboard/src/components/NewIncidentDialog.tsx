import { useState, type FormEvent } from 'react'
import { useNavigate } from 'react-router'
import { useCreateIncident } from '../api/hooks'
import { SEVERITIES, type Severity } from '../api/types'
import { humanize } from '../lib/format'
import { useToast } from './toast-context'
import { Button, Dialog } from './ui'

interface Form {
  title: string
  description: string
  severity: Severity
  service_name: string
  namespace: string
  pod_name: string
}

const EMPTY: Form = { title: '', description: '', severity: 'high', service_name: '', namespace: '', pod_name: '' }

type Errors = Partial<Record<keyof Form, string>>

function validate(form: Form): Errors {
  const errors: Errors = {}
  if (!form.title.trim()) errors.title = 'Give the incident a short title, for example "checkout pods crash looping".'
  if (!form.service_name.trim()) errors.service_name = 'Enter the affected service or deployment name.'
  else if (!/^[a-z0-9]([-a-z0-9.]*[a-z0-9])?$/.test(form.service_name.trim()))
    errors.service_name = 'Use a Kubernetes-style name: lowercase letters, digits, "-" and ".".'
  return errors
}

export function NewIncidentDialog({ open, onClose }: { open: boolean; onClose: () => void }) {
  const [form, setForm] = useState<Form>(EMPTY)
  const [errors, setErrors] = useState<Errors>({})
  const create = useCreateIncident()
  const toast = useToast()
  const navigate = useNavigate()

  const set = (key: keyof Form) => (e: { target: { value: string } }) => setForm((f) => ({ ...f, [key]: e.target.value }))

  const close = () => {
    setForm(EMPTY)
    setErrors({})
    create.reset()
    onClose()
  }

  const submit = (e: FormEvent) => {
    e.preventDefault()
    const found = validate(form)
    setErrors(found)
    const first = Object.keys(found)[0]
    if (first) {
      document.getElementById(`new-${first}`)?.focus()
      return
    }
    const metadata: Record<string, string> = {}
    if (form.namespace.trim()) metadata.namespace = form.namespace.trim()
    if (form.pod_name.trim()) metadata.pod_name = form.pod_name.trim()
    create.mutate(
      {
        title: form.title.trim(),
        description: form.description.trim() || form.title.trim(),
        severity: form.severity,
        service_name: form.service_name.trim(),
        alert_source: 'dashboard',
        metadata,
      },
      {
        onSuccess: (incident) => {
          toast.success('Incident created. The agent is investigating.')
          close()
          navigate(`/incidents/${incident.id}`)
        },
        onError: (err) => toast.error(err),
      },
    )
  }

  const fieldError = (key: keyof Form) =>
    errors[key] ? (
      <span className="error" id={`new-${key}-error`} role="alert">
        {errors[key]}
      </span>
    ) : null

  return (
    <Dialog
      open={open}
      onClose={close}
      title="New incident"
      description="Creating an incident starts the agent's investigation, the same as an alert arriving on the webhook."
      footer={
        <>
          <Button onClick={close}>Cancel</Button>
          <Button variant="primary" type="submit" form="new-incident" loading={create.isPending}>
            Create incident
          </Button>
        </>
      }
    >
      <form id="new-incident" className="stack" onSubmit={submit} noValidate>
        <div className="field">
          <label htmlFor="new-title">Title <span aria-hidden>*</span></label>
          <input
            id="new-title"
            className="input"
            value={form.title}
            onChange={set('title')}
            required
            aria-invalid={!!errors.title}
            aria-describedby={errors.title ? 'new-title-error' : undefined}
          />
          {fieldError('title')}
        </div>
        <div className="grid grid-halves">
          <div className="field">
            <label htmlFor="new-service_name">Service <span aria-hidden>*</span></label>
            <input
              id="new-service_name"
              className="input mono"
              value={form.service_name}
              onChange={set('service_name')}
              autoComplete="off"
              spellCheck={false}
              required
              aria-invalid={!!errors.service_name}
              aria-describedby={errors.service_name ? 'new-service_name-error' : 'new-service-help'}
            />
            {fieldError('service_name') ?? <span className="help" id="new-service-help">Deployment the agent inspects.</span>}
          </div>
          <div className="field">
            <label htmlFor="new-severity">Severity</label>
            <select id="new-severity" className="select" value={form.severity} onChange={set('severity')}>
              {SEVERITIES.map((s) => (
                <option key={s} value={s}>{humanize(s)}</option>
              ))}
            </select>
          </div>
        </div>
        <div className="grid grid-halves">
          <div className="field">
            <label htmlFor="new-namespace">Namespace</label>
            <input id="new-namespace" className="input mono" value={form.namespace} onChange={set('namespace')} placeholder="default" spellCheck={false} />
          </div>
          <div className="field">
            <label htmlFor="new-pod_name">Pod</label>
            <input id="new-pod_name" className="input mono" value={form.pod_name} onChange={set('pod_name')} placeholder="found automatically" spellCheck={false} />
          </div>
        </div>
        <div className="field">
          <label htmlFor="new-description">Description</label>
          <textarea id="new-description" className="textarea" value={form.description} onChange={set('description')} />
        </div>
      </form>
    </Dialog>
  )
}

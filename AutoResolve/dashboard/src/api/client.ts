import type {
  ActionType,
  Activity,
  AgentConfig,
  AgentMode,
  AgentToggle,
  Analysis,
  AnalysisPending,
  DashboardStats,
  Incident,
  IncidentList,
  IncidentStatus,
  Integration,
  IntegrationTestResult,
  NewIncident,
  Severity,
} from './types'

/** Base URL of the API. Empty means same origin (proxied by Vite or nginx). */
export const API_BASE = (import.meta.env.VITE_API_URL ?? '').replace(/\/$/, '')

export class ApiError extends Error {
  readonly status: number

  constructor(status: number, message: string) {
    super(message)
    this.name = 'ApiError'
    this.status = status
  }
}

async function request<T>(path: string, init?: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(`${API_BASE}${path}`, {
      ...init,
      headers: { Accept: 'application/json', ...(init?.body ? { 'Content-Type': 'application/json' } : {}), ...init?.headers },
    })
  } catch {
    throw new ApiError(0, 'Cannot reach the AutoResolve API. Is it running on port 8000?')
  }
  if (!response.ok) {
    let detail = response.statusText
    try {
      const body = (await response.json()) as { detail?: unknown; message?: string }
      if (typeof body.detail === 'string') detail = body.detail
      else if (Array.isArray(body.detail)) detail = 'The request was not valid.'
      else if (body.message) detail = body.message
    } catch {
      /* body was not JSON */
    }
    throw new ApiError(response.status, detail || `Request failed (${response.status})`)
  }
  if (response.status === 204) return undefined as T
  return (await response.json()) as T
}

const qs = (params: Record<string, string | number | undefined>) => {
  const search = new URLSearchParams()
  for (const [key, value] of Object.entries(params)) {
    if (value !== undefined && value !== '') search.set(key, String(value))
  }
  const text = search.toString()
  return text ? `?${text}` : ''
}

export interface IncidentFilters {
  status?: IncidentStatus
  severity?: Severity
  service?: string
  page?: number
  pageSize?: number
}

export const api = {
  stats: () => request<DashboardStats>('/api/v1/dashboard/stats'),
  activity: (limit = 12) => request<{ activities: Activity[] }>(`/api/v1/dashboard/activity-feed${qs({ limit })}`),

  incidents: (f: IncidentFilters = {}) =>
    request<IncidentList>(
      `/api/v1/incidents/${qs({ status: f.status, severity: f.severity, service: f.service, page: f.page, page_size: f.pageSize ?? 50 })}`,
    ),
  incident: (id: string) => request<Incident>(`/api/v1/incidents/${encodeURIComponent(id)}`),
  analysis: (id: string) => request<Analysis | AnalysisPending>(`/api/v1/incidents/${encodeURIComponent(id)}/analysis`),
  createIncident: (body: NewIncident) =>
    request<Incident>('/api/v1/incidents/', { method: 'POST', body: JSON.stringify(body) }),
  acknowledge: (id: string, user: string) =>
    request<unknown>(`/api/v1/incidents/${encodeURIComponent(id)}/acknowledge${qs({ user })}`, { method: 'POST' }),
  resolve: (id: string, resolution: string, user: string) =>
    request<unknown>(`/api/v1/incidents/${encodeURIComponent(id)}/resolve${qs({ resolution, user })}`, { method: 'POST' }),
  runAction: (id: string, action_type: ActionType, parameters: Record<string, unknown>, user: string) =>
    request<unknown>(`/api/v1/incidents/${encodeURIComponent(id)}/actions`, {
      method: 'POST',
      body: JSON.stringify({ action_type, parameters, automated: false, user }),
    }),
  shareToSlack: (id: string) =>
    request<{ success: boolean; error?: string }>(`/api/v1/incidents/${encodeURIComponent(id)}/share/slack`, { method: 'POST' }),
  deleteIncident: (id: string) => request<void>(`/api/v1/incidents/${encodeURIComponent(id)}`, { method: 'DELETE' }),
  reportUrl: (id: string, format: 'markdown' | 'json') =>
    `${API_BASE}/api/v1/incidents/${encodeURIComponent(id)}/report/${format}`,

  agentConfig: () => request<AgentConfig>('/api/v1/agent/config'),
  setAgentMode: (mode: AgentMode) =>
    request<AgentConfig>('/api/v1/agent/config', { method: 'PUT', body: JSON.stringify({ mode }) }),
  agentToggle: () => request<AgentToggle>('/api/v1/agent/toggle'),
  setAgentEnabled: (enabled: boolean) =>
    request<AgentToggle>(`/api/v1/agent/toggle${qs({ enabled: String(enabled) })}`, { method: 'POST' }),
  emergencyStop: () => request<unknown>('/api/v1/agent/emergency-stop', { method: 'POST' }),

  integrations: () => request<Integration[]>('/api/v1/integrations/'),
  testIntegration: (name: string) =>
    request<IntegrationTestResult>(`/api/v1/integrations/${encodeURIComponent(name)}/test`, { method: 'POST' }),

  logStreamUrl: (incidentId?: string) =>
    `${API_BASE}/api/v1/agent-logs/stream${qs({ anomaly_identifier: incidentId })}`,
}

export const isPending = (a: Analysis | AnalysisPending | undefined): a is AnalysisPending =>
  !!a && a.status === 'pending'

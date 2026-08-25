export type Severity = 'low' | 'medium' | 'high' | 'critical'
export type IncidentStatus = 'triggered' | 'acknowledged' | 'resolved'

export const SEVERITIES: Severity[] = ['critical', 'high', 'medium', 'low']
export const STATUSES: IncidentStatus[] = ['triggered', 'acknowledged', 'resolved']

export interface TimelineEvent {
  timestamp: string
  event: string
  description: string
  user?: string
  automated?: boolean
}

export interface Incident {
  id: string
  title: string
  description: string
  severity: Severity
  status: IncidentStatus
  service_name: string
  alert_source: string
  assignee: string | null
  resolution: string | null
  created_at: string
  updated_at: string | null
  resolved_at: string | null
  metadata: Record<string, unknown>
  timeline: TimelineEvent[]
}

export interface IncidentList {
  incidents: Incident[]
  total: number
  page: number
  page_size: number
  has_next: boolean
  total_active: number
  total_resolved: number
  total_critical: number
}

export interface NewIncident {
  title: string
  description: string
  severity: Severity
  service_name: string
  alert_source?: string
  metadata?: Record<string, string>
}

export interface ToolCall {
  tool: string
  params: Record<string, unknown>
  result: Record<string, unknown> & { source?: string; error?: string }
  timestamp: string
  duration_ms: number
}

export interface Verification {
  resolved: boolean | null
  summary?: string
  command?: string
  output?: string
}

export interface AgentAction {
  action: string
  params: Record<string, unknown>
  result: 'success' | 'failed' | string
  message: string
  timestamp: string
  automated: boolean
  verification: Verification | null
}

export interface RecommendedAction {
  action: string
  type?: 'immediate' | 'investigation' | 'long_term' | string
  reason?: string
  risk?: string
  command?: string
}

export interface AnalysisPending {
  anomaly_identifier: string
  status: 'pending'
  message?: string
}

export interface Analysis {
  anomaly_identifier: string
  status: 'analyzed' | 'error'
  analyzed_at: string
  analysis_source?: 'gemini' | 'rule_based_fallback'
  analysis_error?: string | null
  model?: string
  yolo_mode?: boolean
  summary: string
  root_cause: string
  impact_assessment: string
  confidence_score: number
  strategy: string
  pod_reason: string
  auto_fix_applied: boolean
  mcp_calls: ToolCall[]
  actions_taken: AgentAction[]
  recommended_actions: RecommendedAction[]
}

export interface DashboardStats {
  incidents_total: number
  incidents_active: number
  incidents_resolved_today: number
  avg_resolution_time_minutes: number | null
  by_severity: Partial<Record<Severity, number>>
  health_score: number
}

export interface Activity {
  id: string
  incident_id: string
  incident_title: string
  timestamp: string
  type: string
  message: string
  severity: Severity | null
  user: string
}

export type AgentMode = 'plan' | 'approval' | 'elite'

export interface AgentConfig {
  mode: AgentMode
  confidence_threshold: number
  auto_execute_enabled: boolean
}

export interface AgentToggle {
  ai_agent_enabled: boolean
  env_var_enabled: boolean
  ui_toggle_enabled: boolean
  disabled_by?: 'environment_variable' | 'ui_toggle' | null
  message: string
}

export type IntegrationStatus = 'connected' | 'disconnected' | 'error' | 'connecting'

export interface Integration {
  name: string
  type: string
  status: IntegrationStatus
  capabilities: string[]
  config: { enabled: boolean; config: Record<string, unknown> }
  health: { name: string; status: IntegrationStatus; last_check: string; error: string | null } | null
}

export interface IntegrationTestResult {
  success: boolean
  message: string
  details: Record<string, unknown>
  latency_ms: number | null
}

export interface AgentLogEntry {
  timestamp: string
  level: 'INFO' | 'WARNING' | 'ERROR' | 'SUCCESS' | 'ALERT' | 'DEBUG' | string
  message: string
  anomaly_identifier?: string | null
  stage?: string | null
  progress?: number | null
  metadata?: Record<string, unknown> | null
}

export type ActionType = 'restart_pod' | 'scale_deployment' | 'run_diagnostics' | 'notify_team'

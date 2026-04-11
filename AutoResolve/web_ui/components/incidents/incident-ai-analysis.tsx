'use client'

import { useEffect, useState } from 'react'
import { useQuery } from '@tanstack/react-query'
import { Skeleton } from '@/components/ui/skeleton'
import { Badge } from '@/components/ui/badge'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import {
  Brain, Loader2, Terminal, CheckCircle2, XCircle, ChevronDown, ChevronRight,
  Zap, Clock, Activity, AlertTriangle, BarChart3, Server, Cpu,
  RefreshCw, Container, Database, BarChart, Flame, Shield, Info,
  ArrowRight, Play, Search, Wrench, Bell, GitBranch, HardDrive,
  TrendingUp, Eye, Layers, CheckCheck, Radio, Hash, CornerDownRight,
  Box, Network
} from 'lucide-react'
import { cn } from '@/lib/utils'

interface IncidentAIAnalysisProps {
  eventId: string
  className?: string
}

// ── Tool metadata ──────────────────────────────────────────────────────────────

const TOOL_META: Record<string, { icon: any; label: string; color: string; bg: string; source: 'k8s' | 'prometheus' | 'action'; command?: string }> = {
  get_pod_status:        { icon: Server,    label: 'Pod Status Check',      color: 'text-blue-600',   bg: 'bg-blue-50',   source: 'k8s',        command: 'kubectl get pod {pod} -n {ns} -o json' },
  get_pod_logs:          { icon: Terminal,  label: 'Fetch Pod Logs',         color: 'text-slate-600',  bg: 'bg-slate-50',  source: 'k8s',        command: 'kubectl logs {pod} -n {ns} --tail=50' },
  get_pod_events:        { icon: Activity,  label: 'K8s Events',             color: 'text-purple-600', bg: 'bg-purple-50', source: 'k8s',        command: 'kubectl get events -n {ns} --field-selector=involvedObject.name={pod}' },
  get_deployment_status: { icon: Layers,    label: 'Deployment Status',      color: 'text-indigo-600', bg: 'bg-indigo-50', source: 'k8s',        command: 'kubectl get deployment {deploy} -n {ns} -o json' },
  get_service_metrics:   { icon: BarChart,  label: 'Prometheus Metrics',     color: 'text-orange-600', bg: 'bg-orange-50', source: 'prometheus', command: 'PromQL: kube_pod_container_status_restarts_total{namespace="{ns}",pod=~"{svc}.*"}' },
  get_grafana_alerts:    { icon: Radio,     label: 'Grafana Alert Check',    color: 'text-red-600',    bg: 'bg-red-50',    source: 'prometheus', command: 'PromQL: kube_pod_container_status_waiting_reason{namespace="{ns}"}' },
  restart_pod:           { icon: RefreshCw, label: 'Restart Pod',            color: 'text-green-600',  bg: 'bg-green-50',  source: 'action',     command: 'kubectl delete pod {pod} -n {ns}' },
  scale_deployment:      { icon: TrendingUp,label: 'Scale Deployment',       color: 'text-green-600',  bg: 'bg-green-50',  source: 'action',     command: 'kubectl scale deployment {deploy} --replicas={n} -n {ns}' },
  cleanup_logs:          { icon: HardDrive, label: 'Cleanup Logs',           color: 'text-amber-600',  bg: 'bg-amber-50',  source: 'action',     command: 'kubectl exec {pod} -n {ns} -- find /var/log -name "*.log" -size +5000k -delete' },
  switch_to_fallback:    { icon: GitBranch, label: 'Switch to Fallback',     color: 'text-blue-600',   bg: 'bg-blue-50',   source: 'action',     command: 'kubectl patch service {svc} -n {ns} --type=json -p \'[{"op":"replace","path":"/spec/selector/app","value":"{fallback}"}]\'' },
  escalate_incident:     { icon: Bell,      label: 'Escalate Incident',      color: 'text-red-600',    bg: 'bg-red-50',    source: 'action',     command: 'POST https://slack.com/api/chat.postMessage → #{channel}' },
  get_node_status:       { icon: Server,    label: 'Node Health Check',      color: 'text-cyan-600',   bg: 'bg-cyan-50',   source: 'k8s',        command: 'kubectl get node {node} -o json' },
  get_resource_limits:   { icon: Box,       label: 'Resource Limits',        color: 'text-violet-600', bg: 'bg-violet-50', source: 'k8s',        command: 'kubectl get pod {pod} -n {ns} -o jsonpath=\'{.spec.containers[*].resources}\'' },
  get_hpa_status:        { icon: TrendingUp,label: 'HPA Status',             color: 'text-teal-600',   bg: 'bg-teal-50',   source: 'k8s',        command: 'kubectl get hpa {deploy} -n {ns} -o json' },
  get_service_endpoints: { icon: Network,   label: 'Service Endpoints',      color: 'text-pink-600',   bg: 'bg-pink-50',   source: 'k8s',        command: 'kubectl get endpoints {svc} -n {ns} -o json' },
}

// ── Build human-readable kubectl command from params ───────────────────────────

function buildCommand(tool: string, params: any): string {
  const pod    = params?.pod_name    || '<pod>'
  const ns     = params?.namespace   || 'default'
  const svc    = params?.service_name|| pod.split('-')[0] || '<svc>'
  const deploy = params?.deployment_name || svc
  const fallback = params?.fallback_service || `${svc}-fallback`
  const channel = params?.channel || '#oncall-escalation'
  const n      = params?.replicas || '?'
  const node   = params?.node_name   || '<node>'

  const tmpl = TOOL_META[tool]?.command || tool
  return tmpl
    .replace(/{pod}/g, pod)
    .replace(/{ns}/g, ns)
    .replace(/{svc}/g, svc)
    .replace(/{deploy}/g, deploy)
    .replace(/{fallback}/g, fallback)
    .replace(/{channel}/g, channel)
    .replace(/{n}/g, String(n))
    .replace(/{node}/g, node)
}

// ── Source badge ───────────────────────────────────────────────────────────────

function SourceBadge({ source, real }: { source: string; real?: boolean }) {
  if (source === 'prometheus') return <Badge variant="outline" className="border-orange-300 text-orange-700 text-[10px] h-4">Prometheus</Badge>
  if (source === 'action')     return <Badge variant="outline" className="border-emerald-400 text-emerald-700 text-[10px] h-4">kubectl</Badge>
  if (real === true)           return <Badge variant="outline" className="border-blue-300 text-blue-700 text-[10px] h-4">K8s API</Badge>
  return <Badge variant="outline" className="border-gray-300 text-gray-400 text-[10px] h-4">simulated</Badge>
}

// ── Terminal block ─────────────────────────────────────────────────────────────

function Terminal2({ title, children, className }: { title?: string; children: React.ReactNode; className?: string }) {
  return (
    <div className={cn("rounded-lg overflow-hidden border border-gray-800 font-mono text-xs", className)}>
      {title && (
        <div className="flex items-center gap-2 px-3 py-1.5 bg-gray-900 border-b border-gray-800">
          <span className="h-2.5 w-2.5 rounded-full bg-red-500" />
          <span className="h-2.5 w-2.5 rounded-full bg-yellow-500" />
          <span className="h-2.5 w-2.5 rounded-full bg-green-500" />
          <span className="text-gray-400 ml-1">{title}</span>
        </div>
      )}
      <div className="bg-gray-950 px-3 py-2 text-gray-200 overflow-auto max-h-40 whitespace-pre-wrap leading-relaxed">
        {children}
      </div>
    </div>
  )
}

// ── Per-tool result renderers ──────────────────────────────────────────────────

function PodStatusResult({ result }: { result: any }) {
  const statusColor = result.ready ? 'text-green-600' : result.reason ? 'text-red-600' : 'text-yellow-600'
  return (
    <div className="grid grid-cols-3 gap-2">
      {[
        { label: 'Phase',    val: result.phase || '—',                      c: 'text-gray-900' },
        { label: 'Ready',    val: result.ready ? '✅ Yes' : '❌ No',         c: statusColor },
        { label: 'Reason',   val: result.reason || 'None',                  c: result.reason ? 'text-red-600' : 'text-gray-400' },
        { label: 'Restarts', val: result.restart_count ?? 0,                c: (result.restart_count || 0) > 5 ? 'text-red-600' : 'text-gray-900' },
        { label: 'Exit Code',val: result.exit_code ?? '—',                  c: 'font-mono text-gray-900' },
        { label: 'Node',     val: (result.node || '—').split('-').slice(-3).join('-'), c: 'text-gray-500 text-[11px]' },
      ].map(({ label, val, c }) => (
        <div key={label} className="bg-gray-50 rounded p-2">
          <div className="text-[10px] text-gray-400 uppercase tracking-wide">{label}</div>
          <div className={cn("font-semibold text-sm mt-0.5", c)}>{String(val)}</div>
        </div>
      ))}
    </div>
  )
}

function PodLogsResult({ result }: { result: any }) {
  const logs: string = result.logs || '(no logs)'
  const lines = logs.split('\n')
  return (
    <Terminal2 title={`pod logs  (${lines.length} lines)`}>
      {logs}
    </Terminal2>
  )
}

function EventsResult({ result }: { result: any }) {
  const events: any[] = result.events || []
  if (events.length === 0) return <p className="text-sm text-gray-400 py-2">No events found.</p>
  return (
    <div className="space-y-1.5">
      {events.map((e, i) => (
        <div key={i} className={cn(
          "flex items-start gap-2 p-2 rounded-lg text-xs border",
          e.type === 'Warning' ? 'bg-red-50 border-red-200' : 'bg-gray-50 border-gray-200'
        )}>
          <div className="shrink-0 mt-0.5">
            {e.type === 'Warning'
              ? <AlertTriangle className="h-3.5 w-3.5 text-red-500" />
              : <CheckCircle2 className="h-3.5 w-3.5 text-green-500" />}
          </div>
          <div className="min-w-0">
            <div className="flex items-center gap-1.5 flex-wrap">
              <span className={cn("font-semibold", e.type === 'Warning' ? 'text-red-700' : 'text-gray-700')}>{e.reason}</span>
              {e.count > 1 && <span className="text-gray-400">×{e.count}</span>}
            </div>
            <p className="text-gray-600 mt-0.5 break-words">{e.message}</p>
          </div>
        </div>
      ))}
    </div>
  )
}

function DeploymentResult({ result }: { result: any }) {
  const desired = result.desired ?? 0
  const ready   = result.ready ?? 0
  const pct     = desired > 0 ? Math.round((ready / desired) * 100) : 0
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-4 gap-2">
        {[
          { label: 'Desired',     val: result.desired ?? 0,     color: 'text-gray-800' },
          { label: 'Ready',       val: result.ready ?? 0,       color: ready === desired ? 'text-green-600' : 'text-red-600' },
          { label: 'Available',   val: result.available ?? 0,   color: 'text-blue-600' },
          { label: 'Unavailable', val: result.unavailable ?? 0, color: (result.unavailable ?? 0) > 0 ? 'text-red-600' : 'text-gray-400' },
        ].map(({ label, val, color }) => (
          <div key={label} className="bg-gray-50 rounded-lg p-2 text-center">
            <div className="text-[10px] text-gray-400 uppercase tracking-wide">{label}</div>
            <div className={cn("text-2xl font-bold mt-0.5", color)}>{val}</div>
          </div>
        ))}
      </div>
      <div>
        <div className="flex justify-between text-xs text-gray-500 mb-1">
          <span>Availability</span><span>{pct}%</span>
        </div>
        <div className="h-2 bg-gray-200 rounded-full overflow-hidden">
          <div className={cn("h-full rounded-full transition-all", pct === 100 ? 'bg-green-500' : pct > 50 ? 'bg-yellow-500' : 'bg-red-500')} style={{ width: `${pct}%` }} />
        </div>
      </div>
    </div>
  )
}

function PrometheusMetricsResult({ result }: { result: any }) {
  const pods = Object.keys(result.memory_usage_mb || {})
  return (
    <div className="space-y-3">
      <div className="grid grid-cols-4 gap-2">
        {[
          { label: 'Total Restarts', val: result.total_restarts ?? 0, color: (result.total_restarts ?? 0) > 10 ? 'text-red-600' : 'text-gray-900' },
          { label: 'Ready Pods',     val: result.ready_pods?.length ?? 0, color: (result.ready_pods?.length ?? 0) > 0 ? 'text-green-600' : 'text-red-600' },
          { label: 'OOMKilled',      val: result.oom_killed_pods?.length ?? 0, color: (result.oom_killed_pods?.length ?? 0) > 0 ? 'text-red-600' : 'text-gray-400' },
          { label: 'Pods Tracked',   val: pods.length, color: 'text-gray-900' },
        ].map(({ label, val, color }) => (
          <div key={label} className="bg-orange-50 border border-orange-100 rounded-lg p-2 text-center">
            <div className="text-[10px] text-gray-400">{label}</div>
            <div className={cn("text-xl font-bold mt-0.5", color)}>{val}</div>
          </div>
        ))}
      </div>
      {pods.length > 0 && (
        <div className="overflow-hidden rounded-lg border border-gray-200">
          <table className="w-full text-xs">
            <thead className="bg-gray-50 border-b border-gray-200">
              <tr>{['Pod','Memory','Limit','CPU (m)'].map(h => <th key={h} className="text-left p-2 font-medium text-gray-500">{h}</th>)}</tr>
            </thead>
            <tbody className="divide-y divide-gray-100">
              {pods.map(pod => {
                const mem = result.memory_usage_mb?.[pod] ?? 0
                const limit = result.memory_limit_mb?.[pod]
                const cpu  = result.cpu_millicores?.[pod] ?? 0
                const pct  = limit ? Math.round((mem / limit) * 100) : null
                return (
                  <tr key={pod} className="hover:bg-gray-50">
                    <td className="p-2 font-mono text-gray-700 text-[11px]">…-{pod.split('-').slice(-2).join('-')}</td>
                    <td className="p-2 text-right"><span className={cn("font-medium", pct && pct > 80 ? 'text-red-600' : 'text-gray-700')}>{mem} MB</span>{pct !== null && <span className="text-gray-400 ml-1">({pct}%)</span>}</td>
                    <td className="p-2 text-right text-gray-500">{limit ? `${limit} MB` : '—'}</td>
                    <td className="p-2 text-right text-gray-700">{cpu}</td>
                  </tr>
                )
              })}
            </tbody>
          </table>
        </div>
      )}
    </div>
  )
}

function GrafanaAlertsResult({ result }: { result: any }) {
  const alerts: any[] = result.firing_alerts || []
  const highRestart: any[] = result.high_restart_pods || []
  if (alerts.length === 0 && highRestart.length === 0) {
    return (
      <div className="flex items-center gap-2 text-sm text-green-600 py-1">
        <CheckCircle2 className="h-4 w-4" />
        No firing alerts — system looks clean in Prometheus
      </div>
    )
  }
  return (
    <div className="space-y-2">
      {alerts.map((a, i) => (
        <div key={i} className="flex items-center gap-2 p-2 bg-red-50 border border-red-200 rounded-lg text-xs">
          <Flame className="h-3.5 w-3.5 text-red-500 shrink-0" />
          <span className="font-mono text-gray-700 flex-1">{a.pod}/{a.container}</span>
          <Badge variant="outline" className="border-red-300 text-red-700 text-xs">{a.reason}</Badge>
        </div>
      ))}
      {highRestart.map((p, i) => (
        <div key={i} className="flex items-center gap-2 p-2 bg-orange-50 border border-orange-200 rounded-lg text-xs">
          <AlertTriangle className="h-3.5 w-3.5 text-orange-500 shrink-0" />
          <span className="font-mono text-gray-700 flex-1">{p.pod}</span>
          <Badge variant="outline" className="border-orange-300 text-orange-700 text-xs">{p.restarts} restarts</Badge>
        </div>
      ))}
    </div>
  )
}

// ── Post-fix verification block ───────────────────────────────────────────────

function VerificationBlock({ verification }: { verification: any }) {
  if (!verification) return null
  const resolved = verification.resolved
  const borderCls = resolved === true  ? 'border-emerald-400 bg-emerald-50'
                  : resolved === false ? 'border-red-400 bg-red-50'
                  : 'border-yellow-400 bg-yellow-50'
  const iconCls   = resolved === true  ? 'text-emerald-600'
                  : resolved === false ? 'text-red-600'
                  : 'text-yellow-600'
  const label     = resolved === true  ? 'Issue resolved — verified'
                  : resolved === false ? 'Issue NOT resolved — needs attention'
                  : 'Verification pending / inconclusive'
  const Icon      = resolved === true ? CheckCircle2 : resolved === false ? XCircle : AlertTriangle

  return (
    <div className={cn("mt-3 rounded-lg border-2 p-3", borderCls)}>
      <div className="flex items-center gap-2 mb-2">
        <Icon className={cn("h-4 w-4 shrink-0", iconCls)} />
        <span className={cn("text-sm font-bold", iconCls)}>Verification</span>
        <span className={cn("text-xs ml-auto font-semibold", iconCls)}>{verification.summary}</span>
      </div>
      {/* Command run for verification */}
      <div className="flex items-start gap-1.5 bg-gray-950 rounded px-2 py-1.5 mb-2">
        <CornerDownRight className="h-3 w-3 text-cyan-400 shrink-0 mt-0.5" />
        <code className="text-cyan-300 text-[11px] font-mono break-all">{verification.command}</code>
      </div>
      {/* Raw output */}
      {verification.output && (
        <pre className="bg-gray-900 text-gray-200 font-mono text-[11px] rounded px-2 py-1.5 overflow-auto max-h-28 whitespace-pre-wrap leading-relaxed">
          {verification.output}
        </pre>
      )}
      {/* Extra detail fields */}
      {verification.desired != null && (
        <div className="flex items-center gap-3 mt-2 text-xs">
          <span className="text-gray-500">Replicas:</span>
          <span className="font-bold text-gray-800">{verification.ready ?? 0} / {verification.desired} ready</span>
          {(verification.ready ?? 0) < verification.desired && (
            <span className="text-yellow-600 text-[11px]">still scaling up…</span>
          )}
        </div>
      )}
      {verification.running_count != null && (
        <div className="flex items-center gap-3 mt-2 text-xs">
          <span className="text-gray-500">Pods:</span>
          <span className="font-bold text-gray-800">{verification.running_count} / {verification.total_count} Running</span>
        </div>
      )}
      {verification.current_selector != null && (
        <div className="flex items-center gap-2 mt-2 text-xs">
          <span className="text-gray-500">Service selector:</span>
          <code className={cn("font-semibold px-1.5 py-0.5 rounded text-[11px]",
            verification.resolved ? "bg-emerald-100 text-emerald-800" : "bg-red-100 text-red-800")}>
            app={verification.current_selector}
          </code>
          {!verification.resolved && (
            <span className="text-red-600">expected: {verification.expected_selector}</span>
          )}
        </div>
      )}
      {verification.log_dir_size && (
        <div className="flex items-center gap-2 mt-2 text-xs">
          <span className="text-gray-500">/var/log size:</span>
          <span className="font-bold text-gray-800">{verification.log_dir_size}</span>
          {verification.disk_use_pct != null && (
            <span className={cn("font-semibold", verification.disk_use_pct < 90 ? 'text-emerald-600' : 'text-red-600')}>
              ({verification.disk_use_pct}% disk used)
            </span>
          )}
        </div>
      )}
    </div>
  )
}

// ── Action results with full command output ────────────────────────────────────

function ActionResult({ call }: { call: any }) {
  const success = call.result?.success
  const r = call.result || {}

  // Build what was actually run
  const cmdRan = buildCommand(call.tool, call.params)

  // Build response details per tool
  let details: React.ReactNode = null

  if (call.tool === 'cleanup_logs') {
    details = (
      <div className="space-y-2 mt-2">
        <div className="grid grid-cols-2 gap-2">
          <div className="bg-gray-100 rounded p-2 text-center">
            <div className="text-[10px] text-gray-400 uppercase">Before</div>
            <div className="text-lg font-bold text-gray-700">{r.before_size || '?'}</div>
          </div>
          <div className="bg-green-100 rounded p-2 text-center">
            <div className="text-[10px] text-gray-400 uppercase">After</div>
            <div className="text-lg font-bold text-green-700">{r.after_size || '?'}</div>
          </div>
        </div>
        {r.df_output && (
          <Terminal2 title="df -h output">
            <span className="text-green-400">$ df -h /</span>{'\n'}{r.df_output}
          </Terminal2>
        )}
      </div>
    )
  } else if (call.tool === 'switch_to_fallback') {
    details = (
      <div className="space-y-2 mt-2">
        <div className="flex items-center gap-2 p-2 bg-blue-50 border border-blue-200 rounded-lg text-xs">
          <GitBranch className="h-3.5 w-3.5 text-blue-600 shrink-0" />
          <span className="text-gray-600">Traffic:</span>
          <code className="text-red-600 font-semibold">{r.service || call.params?.service_name}</code>
          <ArrowRight className="h-3 w-3 text-gray-400" />
          <code className="text-green-600 font-semibold">{r.fallback_service || call.params?.fallback_service}</code>
        </div>
        {r.kubectl_output && (
          <Terminal2 title="kubectl output">
            <span className="text-green-400">$ {cmdRan}</span>{'\n'}
            <span className="text-yellow-300">{r.kubectl_output}</span>
          </Terminal2>
        )}
      </div>
    )
  } else if (call.tool === 'escalate_incident') {
    details = (
      <div className="space-y-2 mt-2">
        <div className="grid grid-cols-3 gap-2 text-xs">
          <div className="bg-gray-100 rounded p-2 text-center">
            <div className="text-[10px] text-gray-400 uppercase">Channel</div>
            <div className="font-semibold text-gray-800 text-[11px]">{r.escalated_to || call.params?.channel || '#oncall'}</div>
          </div>
          <div className="bg-gray-100 rounded p-2 text-center">
            <div className="text-[10px] text-gray-400 uppercase">Fix Attempts</div>
            <div className="font-bold text-red-600">{r.auto_fix_attempts ?? call.params?.auto_fix_attempts ?? '?'}</div>
          </div>
          <div className="bg-gray-100 rounded p-2 text-center">
            <div className="text-[10px] text-gray-400 uppercase">Restarts</div>
            <div className="font-bold text-red-600">{r.restart_count ?? call.params?.restart_count ?? '?'}</div>
          </div>
        </div>
        <div className={cn("flex items-center gap-2 p-2 rounded-lg text-xs border",
          r.slack_sent ? "bg-green-50 border-green-200" : "bg-yellow-50 border-yellow-200")}>
          <Bell className={cn("h-3.5 w-3.5 shrink-0", r.slack_sent ? "text-green-600" : "text-yellow-600")} />
          {r.slack_sent
            ? <span className="text-green-700 font-medium">Slack alert sent to {r.escalated_to}</span>
            : <span className="text-yellow-700">Escalation logged — configure SLACK_BOT_TOKEN to send Slack alerts</span>}
        </div>
      </div>
    )
  } else if (call.tool === 'scale_deployment') {
    details = r.new_replicas != null ? (
      <div className="flex items-center gap-3 mt-2 text-sm">
        <div className="bg-gray-100 rounded p-2 text-center min-w-[70px]">
          <div className="text-[10px] text-gray-400 uppercase">Previous</div>
          <div className="text-xl font-bold text-gray-600">{r.previous_replicas ?? '?'}</div>
        </div>
        <ArrowRight className="h-4 w-4 text-gray-400 shrink-0" />
        <div className="bg-green-100 rounded p-2 text-center min-w-[70px]">
          <div className="text-[10px] text-gray-400 uppercase">New</div>
          <div className="text-xl font-bold text-green-700">{r.new_replicas}</div>
        </div>
        <span className="text-xs text-gray-500 flex-1">replicas</span>
      </div>
    ) : null
  } else if (call.tool === 'restart_pod') {
    details = (
      <div className="flex items-center gap-2 mt-2 p-2 bg-green-50 border border-green-200 rounded-lg text-xs">
        <RefreshCw className="h-3.5 w-3.5 text-green-600 shrink-0 animate-spin" style={{ animationDuration: '3s' }} />
        <span className="text-green-700">Pod deleted — Kubernetes is rescheduling a fresh instance automatically</span>
      </div>
    )
  }

  return (
    <div className={cn("rounded-lg p-3 border", success ? 'bg-green-50 border-green-200' : 'bg-red-50 border-red-200')}>
      <div className="flex items-start gap-2">
        {success
          ? <CheckCircle2 className="h-4 w-4 text-green-600 shrink-0 mt-0.5" />
          : <XCircle className="h-4 w-4 text-red-600 shrink-0 mt-0.5" />}
        <div className="min-w-0 flex-1">
          <div className={cn("text-sm font-semibold", success ? 'text-green-700' : 'text-red-700')}>
            {success ? 'Command executed successfully' : 'Command failed'}
          </div>
          <div className="text-xs text-gray-600 mt-0.5">{r.message || r.error}</div>
        </div>
      </div>
      {details}
      <VerificationBlock verification={r.verification} />
    </div>
  )
}

function renderToolResult(call: { tool: string; result: any; params: any }) {
  switch (call.tool) {
    case 'get_pod_status':        return <PodStatusResult result={call.result} />
    case 'get_pod_logs':          return <PodLogsResult result={call.result} />
    case 'get_pod_events':        return <EventsResult result={call.result} />
    case 'get_deployment_status': return <DeploymentResult result={call.result} />
    case 'get_service_metrics':   return <PrometheusMetricsResult result={call.result} />
    case 'get_grafana_alerts':    return <GrafanaAlertsResult result={call.result} />
    case 'restart_pod':
    case 'scale_deployment':
    case 'cleanup_logs':
    case 'switch_to_fallback':
    case 'escalate_incident':     return <ActionResult call={call} />
    default:
      return (
        <pre className="bg-gray-950 text-green-300 font-mono text-xs p-3 rounded-lg overflow-auto max-h-40 whitespace-pre-wrap">
          {JSON.stringify(call.result, null, 2)}
        </pre>
      )
  }
}

// ── Timeline step ──────────────────────────────────────────────────────────────

function TimelineStep({ call, index, total }: { call: any; index: number; total: number }) {
  const [expanded, setExpanded] = useState(true)
  const meta    = TOOL_META[call.tool] || { icon: Database, label: call.tool, color: 'text-gray-600', bg: 'bg-gray-50', source: 'k8s' }
  const Icon    = meta.icon
  const isAction     = meta.source === 'action'
  const isPrometheus = meta.source === 'prometheus'
  const isLast  = index === total - 1
  const cmdRan  = buildCommand(call.tool, call.params)

  const stepBorder = isAction
    ? 'border-emerald-400 bg-emerald-500'
    : isPrometheus
    ? 'border-orange-400 bg-orange-500'
    : 'border-blue-400 bg-blue-500'

  const cardBorder = isAction
    ? 'border-emerald-200 bg-emerald-50/40'
    : isPrometheus
    ? 'border-orange-200 bg-orange-50/40'
    : 'border-gray-200 bg-white'

  return (
    <div className="flex gap-3">
      {/* ── Spine ── */}
      <div className="flex flex-col items-center shrink-0 w-6">
        <div className={cn("w-6 h-6 rounded-full border-2 flex items-center justify-center text-white text-[10px] font-bold shrink-0", stepBorder)}>
          {index + 1}
        </div>
        {!isLast && <div className="w-px flex-1 mt-1 bg-gray-200 min-h-[16px]" />}
      </div>

      {/* ── Card ── */}
      <div className={cn("flex-1 rounded-lg border mb-2 overflow-hidden", cardBorder)}>
        <button
          className="w-full flex items-center justify-between px-3 py-2.5 text-left hover:bg-black/[0.02] transition-colors"
          onClick={() => setExpanded(!expanded)}
        >
          <div className="flex items-center gap-2 min-w-0">
            <div className={cn("p-1 rounded", meta.bg)}>
              <Icon className={cn("h-3.5 w-3.5 shrink-0", meta.color)} />
            </div>
            <span className="font-semibold text-sm text-gray-800">{meta.label}</span>
            {isAction && (
              <Badge className={cn("text-[10px] h-4", call.result?.success === false ? 'bg-red-600' : 'bg-emerald-600') + ' text-white'}>
                {call.result?.success === false ? 'FAILED' : 'EXECUTED'}
              </Badge>
            )}
            {isPrometheus && <Badge variant="outline" className="border-orange-300 text-orange-700 text-[10px] h-4">Prometheus</Badge>}
            {call.result?.source === 'simulated' && <Badge variant="outline" className="border-gray-300 text-gray-400 text-[10px] h-4">simulated</Badge>}
          </div>
          <div className="flex items-center gap-2 shrink-0">
            <span className="text-[11px] text-gray-400 flex items-center gap-1">
              <Clock className="h-3 w-3" />{call.duration_ms}ms
            </span>
            {expanded ? <ChevronDown className="h-3.5 w-3.5 text-gray-400" /> : <ChevronRight className="h-3.5 w-3.5 text-gray-400" />}
          </div>
        </button>

        {expanded && (
          <div className="border-t border-gray-200/70 bg-white">
            {/* Command line */}
            <div className="px-3 py-2 bg-gray-950 flex items-start gap-2">
              <CornerDownRight className="h-3 w-3 text-green-500 shrink-0 mt-0.5" />
              <code className="text-green-400 text-[11px] font-mono break-all leading-relaxed">{cmdRan}</code>
            </div>
            {/* Result */}
            <div className="p-3">
              <div className="text-[10px] uppercase tracking-wider text-gray-400 mb-2 flex items-center gap-1">
                <Hash className="h-2.5 w-2.5" /> Response
                <SourceBadge source={call.result?.source} real={call.result?.real} />
              </div>
              {renderToolResult(call)}
            </div>
          </div>
        )}
      </div>
    </div>
  )
}

// ── Strategy config ────────────────────────────────────────────────────────────

const STRATEGY_CONFIG: Record<string, { label: string; color: string; bg: string; border: string; desc: string }> = {
  crash:       { label: 'CRASH',       color: 'text-red-700',    bg: 'bg-red-100',    border: 'border-red-300',    desc: 'Pod is CrashLooping — restart triggered' },
  oom:         { label: 'OOM KILL',    color: 'text-orange-700', bg: 'bg-orange-100', border: 'border-orange-300', desc: 'Out-of-Memory kill detected — checking memory limits' },
  image:       { label: 'IMAGE PULL',  color: 'text-purple-700', bg: 'bg-purple-100', border: 'border-purple-300', desc: 'Container image cannot be pulled' },
  perf:        { label: 'PERF',        color: 'text-blue-700',   bg: 'bg-blue-100',   border: 'border-blue-300',   desc: 'Performance degradation — gathering metrics' },
  cpu_high:    { label: 'HIGH CPU',    color: 'text-yellow-700', bg: 'bg-yellow-100', border: 'border-yellow-300', desc: 'CPU above threshold — scaling deployment up' },
  disk_full:   { label: 'DISK FULL',   color: 'text-amber-700',  bg: 'bg-amber-100',  border: 'border-amber-300',  desc: 'Disk usage critical — running log cleanup' },
  api_failure: { label: 'API FAILURE', color: 'text-pink-700',   bg: 'bg-pink-100',   border: 'border-pink-300',   desc: 'API error rate critical — switching to fallback service' },
  escalation:  { label: 'ESCALATION', color: 'text-red-800',    bg: 'bg-red-100',    border: 'border-red-500',    desc: 'Auto-fix attempts exhausted — escalating to on-call engineer' },
}

// ── Main component ─────────────────────────────────────────────────────────────

export function IncidentAIAnalysis({ eventId, className }: IncidentAIAnalysisProps) {
  const [analysisFromLogs, setAnalysisFromLogs] = useState<any>(null)

  const { data: analysisData, isLoading, error, refetch } = useQuery({
    queryKey: ['incident-analysis', eventId],
    queryFn: async () => {
      const res = await fetch(`/api/v1/incidents/${eventId}/analysis`)
      if (!res.ok) throw new Error('Failed to fetch analysis')
      return res.json()
    },
  })

  useEffect(() => {
    if (analysisData?.status === 'pending') {
      const interval = setInterval(() => { refetch() }, 5000)
      return () => clearInterval(interval)
    }
  }, [analysisData?.status, refetch])

  useEffect(() => {
    const handleLogUpdate = (event: CustomEvent) => {
      if (event.detail?.incident_id === eventId && event.detail?.stage === 'complete') {
        const m = event.detail.metadata
        if (m?.analysis && m?.parsed_analysis) {
          setAnalysisFromLogs({ analysis: m.analysis, parsed_analysis: m.parsed_analysis, confidence_score: m.confidence_score })
        }
      }
    }
    window.addEventListener('agent-log-update' as any, handleLogUpdate)
    return () => window.removeEventListener('agent-log-update' as any, handleLogUpdate)
  }, [eventId])

  const analysis = analysisFromLogs || analysisData

  if (isLoading) {
    return (
      <div className={cn("space-y-3", className)}>
        <Skeleton className="h-20 w-full rounded-lg" />
        <Skeleton className="h-32 w-full rounded-lg" />
        <Skeleton className="h-48 w-full rounded-lg" />
      </div>
    )
  }

  if (error) {
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 p-4 text-sm text-red-700">
        Failed to load AI analysis. The analysis may still be running — refresh in a moment.
      </div>
    )
  }

  if (analysis?.status === 'error') {
    return (
      <div className="rounded-lg border border-red-200 bg-red-50 p-4 space-y-1">
        <p className="text-sm font-semibold text-red-700">AI analysis failed</p>
        <p className="text-xs text-red-600">{analysis.error || analysis.summary || 'An unexpected error occurred during analysis.'}</p>
        <p className="text-xs text-gray-500 mt-1">Check core_api logs for details. You can re-trigger analysis by re-opening the incident.</p>
      </div>
    )
  }

  if (analysis?.status === 'pending' || !analysis) {
    return (
      <div className="rounded-lg border border-blue-200 bg-blue-50 p-6 flex items-center gap-3">
        <Loader2 className="h-5 w-5 text-blue-600 animate-spin shrink-0" />
        <div>
          <p className="text-sm font-medium text-blue-700">AI Agent is investigating…</p>
          <p className="text-xs text-blue-500 mt-0.5">Running K8s + Prometheus MCP tools — usually 10–30s</p>
        </div>
      </div>
    )
  }

  const mcpCalls: any[]      = analysis.mcp_calls || []
  const actionsTaken: any[]  = analysis.actions_taken || []
  const strategy: string     = analysis.strategy || ''
  const podReason: string    = analysis.pod_reason || ''
  const confidence           = analysis.confidence_score ?? 0
  const confidencePct        = Math.round(confidence * 100)
  const confidenceColor      = confidencePct >= 75 ? 'text-green-600' : confidencePct >= 50 ? 'text-yellow-600' : 'text-red-600'
  const confidenceBar        = confidencePct >= 75 ? 'bg-green-500' : confidencePct >= 50 ? 'bg-yellow-500' : 'bg-red-500'
  const stratCfg             = STRATEGY_CONFIG[strategy]

  const promMetrics  = mcpCalls.find(c => c.tool === 'get_service_metrics')?.result
  const promAlerts   = mcpCalls.find(c => c.tool === 'get_grafana_alerts')?.result
  const deployStatus = mcpCalls.find(c => c.tool === 'get_deployment_status')?.result
  const podStatus    = mcpCalls.find(c => c.tool === 'get_pod_status')?.result

  const parsed      = analysis.parsed_analysis || {}
  const summary     = analysis.summary || parsed.summary
  const rootCause   = analysis.root_cause || (Array.isArray(parsed.root_cause) ? parsed.root_cause[0] : parsed.root_cause)
  const impact      = analysis.impact_assessment || (Array.isArray(parsed.impact) ? parsed.impact[0] : parsed.impact)
  const recommendedActions: any[] = analysis.recommended_actions || []

  const realCount      = mcpCalls.filter(c => c.result?.real === true).length
  const actionCall     = mcpCalls.find(c => TOOL_META[c.tool]?.source === 'action')
  const actionSuccess  = actionCall?.result?.success

  return (
    <div className={cn("space-y-4", className)}>

      {/* ── Hero status banner ── */}
      <div className={cn(
        "rounded-xl border-2 p-4",
        actionSuccess === true  ? "border-emerald-400 bg-gradient-to-r from-emerald-50 to-green-50" :
        actionSuccess === false ? "border-amber-400 bg-amber-50" :
        "border-blue-300 bg-blue-50"
      )}>
        <div className="flex items-start gap-3">
          <div className={cn("p-2 rounded-full shrink-0",
            actionSuccess === true  ? "bg-emerald-100" :
            actionSuccess === false ? "bg-amber-100" :
            "bg-blue-100"
          )}>
            {actionSuccess === true
              ? <CheckCheck className="h-5 w-5 text-emerald-600" />
              : actionSuccess === false
              ? <AlertTriangle className="h-5 w-5 text-amber-600" />
              : <Brain className="h-5 w-5 text-blue-600" />}
          </div>
          <div className="flex-1 min-w-0">
            <div className="flex items-center gap-2 flex-wrap">
              <span className={cn("font-bold text-base",
                actionSuccess === true ? "text-emerald-700" : actionSuccess === false ? "text-amber-700" : "text-blue-700"
              )}>
                {actionSuccess === true ? "Auto-remediation applied successfully" :
                 actionSuccess === false ? "Auto-fix attempted — manual review needed" :
                 "Analysis complete"}
              </span>
              {stratCfg && (
                <Badge className={cn("text-xs", stratCfg.bg, stratCfg.color, stratCfg.border, "border")}>
                  {stratCfg.label}
                </Badge>
              )}
            </div>
            <p className="text-sm text-gray-600 mt-0.5">{stratCfg?.desc || summary}</p>
            <div className="flex items-center gap-4 mt-2 text-xs text-gray-500">
              <span className="flex items-center gap-1"><Play className="h-3 w-3" />{mcpCalls.length} tools executed</span>
              <span className="flex items-center gap-1"><Eye className="h-3 w-3" />{realCount}/{mcpCalls.length} real data sources</span>
              <span className="flex items-center gap-1"><Brain className="h-3 w-3" />{confidencePct}% confidence</span>
              {analysis.analyzed_at && (
                <span className="flex items-center gap-1"><Clock className="h-3 w-3" />{new Date(analysis.analyzed_at).toLocaleTimeString()}</span>
              )}
            </div>
          </div>
        </div>
      </div>

      {/* ── Quick stats row ── */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-2">
        <div className="bg-white border border-gray-200 rounded-lg p-3">
          <div className="text-[10px] text-gray-400 uppercase tracking-wide">AI Confidence</div>
          <div className={cn("text-2xl font-bold mt-1", confidenceColor)}>{confidencePct}%</div>
          <div className="h-1.5 bg-gray-200 rounded-full mt-1.5 overflow-hidden">
            <div className={cn("h-full rounded-full", confidenceBar)} style={{ width: `${confidencePct}%` }} />
          </div>
        </div>
        <div className="bg-white border border-gray-200 rounded-lg p-3">
          <div className="text-[10px] text-gray-400 uppercase tracking-wide">Pod Status</div>
          <div className={cn("text-sm font-bold mt-1", podReason || podStatus?.reason ? 'text-red-600' : 'text-green-600')}>
            {podReason || podStatus?.reason || 'Healthy'}
          </div>
          {podStatus?.restart_count != null && (
            <div className="text-xs text-gray-400 mt-0.5">{podStatus.restart_count} restarts</div>
          )}
        </div>
        <div className="bg-white border border-gray-200 rounded-lg p-3">
          <div className="text-[10px] text-gray-400 uppercase tracking-wide">Deployment</div>
          <div className={cn("text-2xl font-bold mt-1", (deployStatus?.ready ?? 0) < (deployStatus?.desired ?? 1) ? 'text-red-600' : 'text-green-600')}>
            {deployStatus ? `${deployStatus.ready ?? 0}/${deployStatus.desired ?? 0}` : '—'}
          </div>
          <div className="text-xs text-gray-400 mt-0.5">pods ready</div>
        </div>
        <div className="bg-white border border-gray-200 rounded-lg p-3">
          <div className="text-[10px] text-gray-400 uppercase tracking-wide">Firing Alerts</div>
          <div className={cn("text-2xl font-bold mt-1", (promAlerts?.alert_count ?? 0) > 0 ? 'text-red-600' : 'text-gray-400')}>
            {promAlerts?.alert_count ?? '—'}
          </div>
          {promMetrics?.total_restarts != null && (
            <div className="text-xs text-gray-400 mt-0.5">{promMetrics.total_restarts} total restarts</div>
          )}
        </div>
      </div>

      {/* ── Auto-fix summary (if action taken) ── */}
      {actionsTaken.length > 0 && (
        <div className={cn("rounded-xl border-2 p-4",
          actionsTaken.some(a => a.result === 'success') ? "border-emerald-300 bg-emerald-50" : "border-amber-300 bg-amber-50"
        )}>
          <div className="flex items-center gap-2 mb-3">
            <Wrench className="h-4 w-4 text-emerald-600" />
            <span className="font-bold text-emerald-700">Automated Remediation</span>
            <Badge className="bg-emerald-600 text-white text-xs">{actionsTaken.length} action{actionsTaken.length > 1 ? 's' : ''}</Badge>
          </div>
          <div className="space-y-2">
            {actionsTaken.map((a, i) => {
              const aMeta = TOOL_META[a.action]
              const AIcon = aMeta?.icon || Zap
              const succeeded = a.result === 'success'
              return (
                <div key={i} className="bg-white rounded-lg border border-emerald-200 p-3">
                  <div className="flex items-center gap-2">
                    {succeeded
                      ? <CheckCircle2 className="h-4 w-4 text-emerald-600 shrink-0" />
                      : <XCircle className="h-4 w-4 text-red-500 shrink-0" />}
                    <AIcon className={cn("h-4 w-4 shrink-0", aMeta?.color || 'text-gray-600')} />
                    <span className="font-semibold text-sm capitalize">{a.action.replace(/_/g, ' ')}</span>
                    <Badge variant="outline" className={cn("text-[10px] h-4 ml-auto",
                      succeeded ? "border-emerald-400 text-emerald-700" : "border-red-400 text-red-700"
                    )}>
                      {succeeded ? 'success' : 'failed'}
                    </Badge>
                  </div>
                  <div className="mt-2 ml-8">
                    {/* Command that ran */}
                    <div className="flex items-start gap-1.5 bg-gray-950 rounded px-2 py-1.5 mb-1.5">
                      <CornerDownRight className="h-3 w-3 text-green-500 shrink-0 mt-0.5" />
                      <code className="text-green-400 text-[11px] font-mono break-all">{buildCommand(a.action, a.params)}</code>
                    </div>
                    <p className="text-xs text-gray-600">{a.message}</p>
                    <VerificationBlock verification={a.verification} />
                  </div>
                </div>
              )
            })}
          </div>
        </div>
      )}

      {/* ── AI Gemini analysis ── */}
      {(summary || rootCause) && (
        <Card>
          <CardHeader className="pb-2">
            <CardTitle className="flex items-center gap-2 text-sm">
              <Brain className="h-4 w-4 text-violet-600" />
              Gemini AI Analysis
              <Badge variant="outline" className="text-[10px] ml-auto border-violet-300 text-violet-600">
                {confidencePct}% confidence
              </Badge>
            </CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {summary && (
              <div className="bg-violet-50 border-l-4 border-violet-400 rounded-r-lg p-3 text-sm text-gray-700 leading-relaxed">
                {summary}
              </div>
            )}
            {rootCause && (
              <div className="space-y-1">
                <div className="flex items-center gap-1.5 text-xs font-bold text-orange-600 uppercase tracking-wide">
                  <Info className="h-3.5 w-3.5" />Root Cause
                </div>
                <p className="text-sm text-gray-700 leading-relaxed">{rootCause}</p>
              </div>
            )}
            {impact && (
              <div className="space-y-1">
                <div className="flex items-center gap-1.5 text-xs font-bold text-yellow-600 uppercase tracking-wide">
                  <AlertTriangle className="h-3.5 w-3.5" />Impact
                </div>
                <p className="text-sm text-gray-700 leading-relaxed">{impact}</p>
              </div>
            )}
            {recommendedActions.length > 0 && (
              <div className="space-y-1.5">
                <div className="flex items-center gap-1.5 text-xs font-bold text-gray-600 uppercase tracking-wide">
                  <Zap className="h-3.5 w-3.5" />Recommended Actions
                </div>
                {recommendedActions.map((a, i) => {
                  const typeStyle: Record<string, string> = {
                    immediate:     'border-red-300 bg-red-50',
                    investigation: 'border-blue-300 bg-blue-50',
                    long_term:     'border-gray-300 bg-gray-50',
                  }
                  const typeLabel: Record<string, string> = { immediate: 'Immediate', investigation: 'Investigate', long_term: 'Long-term' }
                  return (
                    <div key={i} className={cn("border rounded-lg p-3", typeStyle[a.type] || typeStyle.long_term)}>
                      <Badge variant="outline" className="text-[10px] mb-1.5">{typeLabel[a.type] || a.type}</Badge>
                      <p className="text-sm text-gray-800">{a.action}</p>
                      {a.reason && <p className="text-xs text-gray-500 mt-1">{a.reason}</p>}
                    </div>
                  )
                })}
              </div>
            )}
          </CardContent>
        </Card>
      )}

      {/* ── Investigation timeline ── */}
      {mcpCalls.length > 0 && (
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="flex items-center gap-2 text-sm flex-wrap">
              <Search className="h-4 w-4 text-blue-600" />
              Investigation Timeline
              <div className="flex items-center gap-1.5 ml-1 flex-wrap">
                <Badge variant="secondary" className="text-[10px]">{mcpCalls.length} steps</Badge>
                {stratCfg && (
                  <Badge variant="outline" className={cn("text-[10px] font-bold", stratCfg.color, stratCfg.border)}>
                    {stratCfg.label} strategy
                  </Badge>
                )}
                {mcpCalls.filter(c => c.result?.source === 'real').length > 0 && (
                  <Badge variant="outline" className="border-blue-300 text-blue-700 text-[10px]">
                    {mcpCalls.filter(c => c.result?.source === 'real').length} K8s API
                  </Badge>
                )}
                {mcpCalls.filter(c => c.result?.source === 'prometheus').length > 0 && (
                  <Badge variant="outline" className="border-orange-300 text-orange-700 text-[10px]">
                    {mcpCalls.filter(c => c.result?.source === 'prometheus').length} Prometheus
                  </Badge>
                )}
                {mcpCalls.filter(c => c.result?.source === 'action').length > 0 && (
                  <Badge variant="outline" className="border-emerald-400 text-emerald-700 text-[10px]">
                    {mcpCalls.filter(c => c.result?.source === 'action').length} kubectl
                  </Badge>
                )}
              </div>
            </CardTitle>
          </CardHeader>
          <CardContent>
            <div className="pt-1">
              {mcpCalls.map((call, i) => (
                <TimelineStep key={i} call={call} index={i} total={mcpCalls.length} />
              ))}
            </div>
          </CardContent>
        </Card>
      )}
    </div>
  )
}

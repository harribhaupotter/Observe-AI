'use client';

import { use, useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useRouter } from 'next/navigation';
import { formatDistanceToNow, format } from 'date-fns';
import {
  ArrowLeft, Clock, Server, AlertCircle, CheckCircle2,
  XCircle, AlertTriangle, Info, Activity, Cpu, RefreshCw,
  Bot, Terminal, Zap, User, Tag, CheckCheck, Eye
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import { Tabs, TabsContent, TabsList, TabsTrigger } from '@/components/ui/tabs';
import { AgentLogs } from '@/components/incidents/agent-logs';
import { IncidentAIAnalysis } from '@/components/incidents/incident-ai-analysis';
import { useQueryClient } from '@tanstack/react-query';

// ── Simple modal ──────────────────────────────────────────────────────────────

function Modal({ title, children, onClose }: { title: string; children: React.ReactNode; onClose: () => void }) {
  return (
    <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 backdrop-blur-sm">
      <div className="bg-white rounded-xl shadow-xl border border-gray-200 w-full max-w-md mx-4">
        <div className="flex items-center justify-between px-5 py-4 border-b border-gray-100">
          <h2 className="font-semibold text-gray-900 text-sm">{title}</h2>
          <button onClick={onClose} className="text-gray-400 hover:text-gray-600 text-lg leading-none">×</button>
        </div>
        <div className="p-5">{children}</div>
      </div>
    </div>
  );
}

// ── Config ────────────────────────────────────────────────────────────────────

const SEVERITY_CONFIG = {
  critical: { label: 'Critical', bg: 'bg-red-50', border: 'border-red-200', text: 'text-red-700', dot: 'bg-red-500', icon: XCircle },
  high:     { label: 'High',     bg: 'bg-orange-50', border: 'border-orange-200', text: 'text-orange-700', dot: 'bg-orange-500', icon: AlertCircle },
  medium:   { label: 'Medium',   bg: 'bg-yellow-50', border: 'border-yellow-200', text: 'text-yellow-700', dot: 'bg-yellow-400', icon: AlertTriangle },
  low:      { label: 'Low',      bg: 'bg-blue-50',   border: 'border-blue-200',   text: 'text-blue-700',  dot: 'bg-blue-400',  icon: Info },
};

const STATUS_CONFIG: Record<string, { label: string; color: string; icon: any }> = {
  triggered:    { label: 'Triggered',    color: 'bg-red-100 text-red-700 border-red-200',       icon: AlertCircle },
  acknowledged: { label: 'Acknowledged', color: 'bg-yellow-100 text-yellow-700 border-yellow-200', icon: Clock },
  investigating:{ label: 'Investigating',color: 'bg-blue-100 text-blue-700 border-blue-200',     icon: Activity },
  resolved:     { label: 'Resolved',     color: 'bg-green-100 text-green-700 border-green-200',  icon: CheckCircle2 },
};

// ── Sub-components ────────────────────────────────────────────────────────────

function InfoRow({ label, value, mono = false }: { label: string; value: string; mono?: boolean }) {
  return (
    <div className="flex items-start justify-between py-2.5 border-b border-gray-100 last:border-0">
      <span className="text-sm text-gray-500 shrink-0">{label}</span>
      <span className={`text-sm font-medium text-gray-900 text-right ml-4 ${mono ? 'font-mono text-xs' : ''}`}>
        {value}
      </span>
    </div>
  );
}

function TimelineItem({ event }: { event: any }) {
  const icons: Record<string, any> = {
    incident_created: Activity,
    status_changed: RefreshCw,
    acknowledged: User,
    note_added: Terminal,
    action_executed: Zap,
    assigned: User,
  };
  const Icon = icons[event.event] ?? Activity;
  return (
    <div className="flex gap-3">
      <div className="flex flex-col items-center">
        <div className="flex h-7 w-7 items-center justify-center rounded-full bg-gray-100 ring-2 ring-white shrink-0">
          <Icon className="h-3.5 w-3.5 text-gray-600" />
        </div>
        <div className="w-px flex-1 bg-gray-200 mt-1" />
      </div>
      <div className="pb-4 min-w-0">
        <p className="text-sm text-gray-800">{event.description}</p>
        <p className="text-xs text-gray-400 mt-0.5">
          {format(new Date(event.timestamp), 'MMM d, HH:mm:ss')}
          {event.user && <span className="ml-2 text-gray-500">· {event.user}</span>}
        </p>
      </div>
    </div>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────

export default function IncidentDetailPage({ params }: { params: Promise<{ id: string }> }) {
  const { id } = use(params);
  const router = useRouter();
  const queryClient = useQueryClient();
  const [actioning, setActioning] = useState<string | null>(null);
  const [modal, setModal] = useState<'acknowledge' | 'resolve' | null>(null);
  const [modalUser, setModalUser] = useState('oncall-engineer');
  const [modalResolution, setModalResolution] = useState('Issue resolved via AutoResolve');
  const [actionError, setActionError] = useState<string | null>(null);

  const { data: incident, isLoading, refetch } = useQuery({
    queryKey: ['incident', id],
    queryFn: async () => {
      const res = await fetch(`/api/v1/incidents/${id}`);
      if (!res.ok) throw new Error('Incident not found');
      return res.json();
    },
    refetchInterval: 30000,
  });

  async function submitAction() {
    if (!modal) return;
    setActioning(modal);
    setActionError(null);
    try {
      let url = `/api/v1/incidents/${id}/${modal}?user=${encodeURIComponent(modalUser)}`;
      if (modal === 'resolve') url += `&resolution=${encodeURIComponent(modalResolution)}`;
      const res = await fetch(url, { method: 'POST' });
      if (!res.ok) {
        const body = await res.json().catch(() => ({}));
        throw new Error(body.detail || `HTTP ${res.status}`);
      }
      setModal(null);
      await refetch();
      queryClient.invalidateQueries({ queryKey: ['incidents'] });
    } catch (err: any) {
      setActionError(err.message ?? 'Request failed');
    } finally {
      setActioning(null);
    }
  }

  if (isLoading) {
    return (
      <div className="min-h-screen bg-gray-50">
        <div className="max-w-5xl mx-auto px-6 py-6 space-y-4">
          <Skeleton className="h-8 w-48" />
          <Skeleton className="h-32 w-full rounded-xl" />
          <Skeleton className="h-64 w-full rounded-xl" />
        </div>
      </div>
    );
  }

  if (!incident) {
    return (
      <div className="min-h-screen bg-gray-50 flex items-center justify-center">
        <div className="text-center">
          <XCircle className="h-12 w-12 text-gray-300 mx-auto mb-3" />
          <p className="text-gray-500">Incident not found</p>
          <Button variant="outline" className="mt-4" onClick={() => router.push('/incidents')}>
            Back to Incidents
          </Button>
        </div>
      </div>
    );
  }

  const sev = SEVERITY_CONFIG[incident.severity as keyof typeof SEVERITY_CONFIG] ?? SEVERITY_CONFIG.low;
  const SevIcon = sev.icon;
  const status = STATUS_CONFIG[incident.status] ?? STATUS_CONFIG.triggered;
  const StatusIcon = status.icon;
  const isResolved = incident.status === 'resolved';
  const isCritical = incident.severity === 'critical' && !isResolved;

  return (
    <div className="min-h-screen bg-gray-50">
      {/* Top bar */}
      <div className="bg-white border-b border-gray-200 sticky top-0 z-10">
        <div className="max-w-5xl mx-auto px-6 py-3 flex items-center justify-between">
          <button
            onClick={() => router.push('/incidents')}
            className="flex items-center gap-1.5 text-sm text-gray-500 hover:text-gray-900 transition-colors"
          >
            <ArrowLeft className="h-4 w-4" />
            Incidents
          </button>
          <div className="flex items-center gap-2">
            {incident && incident.status !== 'resolved' && (
              <>
                {incident.status === 'triggered' && (
                  <Button
                    size="sm"
                    variant="outline"
                    className="gap-1.5 text-xs border-yellow-300 text-yellow-700 hover:bg-yellow-50"
                    disabled={!!actioning}
                    onClick={() => { setActionError(null); setModal('acknowledge'); }}
                  >
                    <Eye className="h-3 w-3" />
                    Acknowledge
                  </Button>
                )}
                <Button
                  size="sm"
                  className="gap-1.5 text-xs bg-green-600 hover:bg-green-700 text-white"
                  disabled={!!actioning}
                  onClick={() => { setActionError(null); setModal('resolve'); }}
                >
                  <CheckCheck className="h-3 w-3" />
                  Resolve
                </Button>
              </>
            )}
            <Button variant="outline" size="sm" onClick={() => refetch()} className="gap-1.5 text-xs">
              <RefreshCw className="h-3 w-3" /> Refresh
            </Button>
          </div>
        </div>
      </div>

      <div className="max-w-5xl mx-auto px-6 py-6 space-y-5">

        {/* Hero card */}
        <div className={`rounded-xl border ${sev.border} ${sev.bg} p-5`}>
          <div className="flex items-start justify-between gap-4">
            <div className="flex items-start gap-3 min-w-0">
              <div className={`mt-0.5 p-2 rounded-lg bg-white/80 shrink-0 ${sev.text}`}>
                <SevIcon className="h-5 w-5" />
              </div>
              <div className="min-w-0">
                <div className="flex items-center gap-2 flex-wrap mb-1">
                  <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-semibold border bg-white/60 ${sev.border} ${sev.text}`}>
                    <span className={`h-1.5 w-1.5 rounded-full ${sev.dot} ${isCritical ? 'animate-pulse' : ''}`} />
                    {sev.label}
                  </span>
                  <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium border ${status.color}`}>
                    <StatusIcon className="h-3 w-3" />
                    {status.label}
                  </span>
                </div>
                <h1 className="text-lg font-bold text-gray-900 leading-snug">{incident.title}</h1>
                <p className="text-sm text-gray-600 mt-1">{incident.description}</p>
              </div>
            </div>
          </div>

          {/* Meta row */}
          <div className="flex flex-wrap gap-4 mt-4 pt-4 border-t border-white/40 text-xs text-gray-600">
            <span className="flex items-center gap-1.5">
              <Clock className="h-3.5 w-3.5" />
              Created {formatDistanceToNow(new Date(incident.created_at), { addSuffix: true })}
            </span>
            <span className="flex items-center gap-1.5">
              <Server className="h-3.5 w-3.5" />
              {incident.service_name || '—'}
            </span>
            <span className="flex items-center gap-1.5">
              <Tag className="h-3.5 w-3.5" />
              {incident.alert_source}
            </span>
            {incident.assignee && (
              <span className="flex items-center gap-1.5">
                <User className="h-3.5 w-3.5" />
                {incident.assignee}
              </span>
            )}
            {incident.metadata?.pod_name && (
              <span className="flex items-center gap-1.5 font-mono bg-white/50 px-1.5 py-0.5 rounded">
                <Cpu className="h-3.5 w-3.5" />
                {incident.metadata.pod_name}
                {incident.metadata.namespace && (
                  <span className="text-gray-400">/{incident.metadata.namespace}</span>
                )}
              </span>
            )}
          </div>
        </div>

        {/* Tabs */}
        <Tabs defaultValue="analysis">
          <TabsList className="bg-white border border-gray-200 w-full justify-start h-auto p-1 gap-1">
            <TabsTrigger value="analysis" className="gap-1.5 text-xs data-[state=active]:bg-gray-100">
              <Bot className="h-3.5 w-3.5" /> AI Analysis
            </TabsTrigger>
            <TabsTrigger value="logs" className="gap-1.5 text-xs data-[state=active]:bg-gray-100">
              <Terminal className="h-3.5 w-3.5" /> Agent Logs
            </TabsTrigger>
            <TabsTrigger value="details" className="gap-1.5 text-xs data-[state=active]:bg-gray-100">
              <Info className="h-3.5 w-3.5" /> Details
            </TabsTrigger>
            <TabsTrigger value="timeline" className="gap-1.5 text-xs data-[state=active]:bg-gray-100">
              <Activity className="h-3.5 w-3.5" /> Timeline
            </TabsTrigger>
          </TabsList>

          {/* AI Analysis */}
          <TabsContent value="analysis" className="mt-4">
            <IncidentAIAnalysis eventId={id} />
          </TabsContent>

          {/* Agent Logs */}
          <TabsContent value="logs" className="mt-4">
            <AgentLogs eventId={id} />
          </TabsContent>

          {/* Details */}
          <TabsContent value="details" className="mt-4">
            <div className="bg-white rounded-xl border border-gray-200 p-5 space-y-1">
              <h3 className="text-sm font-semibold text-gray-700 mb-3">Incident Details</h3>
              <InfoRow label="ID" value={incident.id} mono />
              <InfoRow label="Title" value={incident.title} />
              <InfoRow label="Service" value={incident.service_name || '—'} />
              <InfoRow label="Source" value={incident.alert_source} />
              <InfoRow label="Severity" value={incident.severity} />
              <InfoRow label="Status" value={incident.status} />
              <InfoRow label="Created" value={format(new Date(incident.created_at), 'PPpp')} />
              {incident.updated_at && (
                <InfoRow label="Updated" value={format(new Date(incident.updated_at), 'PPpp')} />
              )}
              {incident.resolved_at && (
                <InfoRow label="Resolved" value={format(new Date(incident.resolved_at), 'PPpp')} />
              )}
              {incident.assignee && <InfoRow label="Assignee" value={incident.assignee} />}

              {incident.metadata && Object.keys(incident.metadata).length > 0 && (
                <>
                  <h3 className="text-sm font-semibold text-gray-700 pt-4 pb-1">Metadata</h3>
                  {Object.entries(incident.metadata).map(([k, v]) => (
                    <InfoRow key={k} label={k} value={String(v)} mono />
                  ))}
                </>
              )}
            </div>
          </TabsContent>

          {/* Timeline */}
          <TabsContent value="timeline" className="mt-4">
            <div className="bg-white rounded-xl border border-gray-200 p-5">
              <h3 className="text-sm font-semibold text-gray-700 mb-4">Incident Timeline</h3>
              {incident.timeline?.length > 0 ? (
                <div>
                  {[...incident.timeline].reverse().map((event: any, i: number) => (
                    <TimelineItem key={i} event={event} />
                  ))}
                </div>
              ) : (
                <p className="text-sm text-gray-400 text-center py-8">No timeline events yet</p>
              )}
            </div>
          </TabsContent>
        </Tabs>
      </div>

      {/* ── Acknowledge / Resolve modal ── */}
      {modal && (
        <Modal
          title={modal === 'acknowledge' ? 'Acknowledge Incident' : 'Resolve Incident'}
          onClose={() => { setModal(null); setActionError(null); }}
        >
          <div className="space-y-3">
            <div>
              <label className="text-xs font-medium text-gray-600 block mb-1">Your name / identifier</label>
              <input
                className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500"
                value={modalUser}
                onChange={e => setModalUser(e.target.value)}
                placeholder="oncall-engineer"
              />
            </div>
            {modal === 'resolve' && (
              <div>
                <label className="text-xs font-medium text-gray-600 block mb-1">Resolution summary</label>
                <textarea
                  className="w-full border border-gray-200 rounded-lg px-3 py-2 text-sm focus:outline-none focus:ring-2 focus:ring-blue-500 resize-none"
                  rows={3}
                  value={modalResolution}
                  onChange={e => setModalResolution(e.target.value)}
                  placeholder="Describe how the issue was resolved…"
                />
              </div>
            )}
            {actionError && (
              <p className="text-xs text-red-600 bg-red-50 border border-red-200 rounded-lg px-3 py-2">{actionError}</p>
            )}
            <div className="flex gap-2 pt-1">
              <Button
                className={`flex-1 text-sm gap-1.5 ${modal === 'resolve' ? 'bg-green-600 hover:bg-green-700' : 'bg-yellow-500 hover:bg-yellow-600'} text-white`}
                disabled={!!actioning || !modalUser.trim() || (modal === 'resolve' && !modalResolution.trim())}
                onClick={submitAction}
              >
                {actioning === modal ? (
                  <><RefreshCw className="h-3.5 w-3.5 animate-spin" /> {modal === 'acknowledge' ? 'Acknowledging…' : 'Resolving…'}</>
                ) : modal === 'acknowledge' ? (
                  <><Eye className="h-3.5 w-3.5" /> Acknowledge</>
                ) : (
                  <><CheckCheck className="h-3.5 w-3.5" /> Mark Resolved</>
                )}
              </Button>
              <Button variant="outline" className="text-sm" onClick={() => { setModal(null); setActionError(null); }}>
                Cancel
              </Button>
            </div>
          </div>
        </Modal>
      )}
    </div>
  );
}

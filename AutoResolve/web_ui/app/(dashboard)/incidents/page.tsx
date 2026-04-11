'use client';

import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { useRouter } from 'next/navigation';
import { formatDistanceToNow, format } from 'date-fns';
import {
  AlertCircle, AlertTriangle, CheckCircle2, Clock, Search,
  Filter, RefreshCw, Zap, Bot, ChevronRight, Activity,
  Server, Cpu, Database, Globe, Info, XCircle
} from 'lucide-react';
import { Badge } from '@/components/ui/badge';
import { Button } from '@/components/ui/button';
import { Input } from '@/components/ui/input';
import { Select, SelectContent, SelectItem, SelectTrigger, SelectValue } from '@/components/ui/select';
import { Skeleton } from '@/components/ui/skeleton';

// ── Types ─────────────────────────────────────────────────────────────────────

interface Incident {
  id: string;
  title: string;
  description: string;
  severity: 'critical' | 'high' | 'medium' | 'low';
  status: string;
  service_name: string;
  alert_source: string;
  assignee?: string;
  created_at: string;
  updated_at?: string;
  resolved_at?: string;
  metadata?: Record<string, any>;
}

interface IncidentListResponse {
  incidents: Incident[];
  total: number;
  page: number;
  page_size: number;
  has_next: boolean;
  total_active: number;
  total_resolved: number;
  total_critical: number;
}

// ── Config ────────────────────────────────────────────────────────────────────

const SEVERITY_CONFIG = {
  critical: {
    label: 'Critical',
    color: 'bg-red-500/10 text-red-600 border-red-200',
    dot: 'bg-red-500',
    ring: 'ring-red-500/20',
    icon: XCircle,
  },
  high: {
    label: 'High',
    color: 'bg-orange-500/10 text-orange-600 border-orange-200',
    dot: 'bg-orange-500',
    ring: 'ring-orange-500/20',
    icon: AlertCircle,
  },
  medium: {
    label: 'Medium',
    color: 'bg-yellow-500/10 text-yellow-600 border-yellow-200',
    dot: 'bg-yellow-500',
    ring: 'ring-yellow-500/20',
    icon: AlertTriangle,
  },
  low: {
    label: 'Low',
    color: 'bg-blue-500/10 text-blue-600 border-blue-200',
    dot: 'bg-blue-500',
    ring: 'ring-blue-500/20',
    icon: Info,
  },
};

const STATUS_CONFIG: Record<string, { label: string; color: string; icon: any }> = {
  triggered: { label: 'Triggered', color: 'bg-red-100 text-red-700', icon: AlertCircle },
  acknowledged: { label: 'Acknowledged', color: 'bg-yellow-100 text-yellow-700', icon: Clock },
  investigating: { label: 'Investigating', color: 'bg-blue-100 text-blue-700', icon: Activity },
  resolved: { label: 'Resolved', color: 'bg-green-100 text-green-700', icon: CheckCircle2 },
};

const SOURCE_ICONS: Record<string, any> = {
  kubernetes: Cpu,
  database: Database,
  web: Globe,
  server: Server,
  api: Globe,
};

// ── Sub-components ────────────────────────────────────────────────────────────

function SeverityBar({ severity }: { severity: string }) {
  const levels = ['low', 'medium', 'high', 'critical'];
  const idx = levels.indexOf(severity);
  const colors = ['bg-blue-400', 'bg-yellow-400', 'bg-orange-400', 'bg-red-500'];
  return (
    <div className="flex gap-0.5 items-end h-4">
      {levels.map((_, i) => (
        <div
          key={i}
          className={`w-1 rounded-sm transition-all ${i <= idx ? colors[idx] : 'bg-gray-200'}`}
          style={{ height: `${(i + 1) * 25}%` }}
        />
      ))}
    </div>
  );
}

function IncidentCard({ incident, onClick }: { incident: Incident; onClick: () => void }) {
  const sev = SEVERITY_CONFIG[incident.severity] ?? SEVERITY_CONFIG.low;
  const SevIcon = sev.icon;
  const status = STATUS_CONFIG[incident.status] ?? STATUS_CONFIG.triggered;
  const StatusIcon = status.icon;
  const SourceIcon = SOURCE_ICONS[incident.alert_source] ?? Server;
  const isResolved = incident.status === 'resolved';
  const isCritical = incident.severity === 'critical';

  return (
    <div
      onClick={onClick}
      className={`
        group relative bg-white rounded-xl border cursor-pointer
        transition-all duration-200 hover:shadow-md hover:-translate-y-0.5
        ${isCritical && !isResolved ? 'border-red-200 shadow-red-50 shadow-sm' : 'border-gray-200'}
      `}
    >
      {/* Critical pulse indicator */}
      {isCritical && !isResolved && (
        <span className="absolute -top-1 -right-1 flex h-3 w-3">
          <span className="animate-ping absolute inline-flex h-full w-full rounded-full bg-red-400 opacity-75" />
          <span className="relative inline-flex rounded-full h-3 w-3 bg-red-500" />
        </span>
      )}

      <div className="p-5">
        {/* Header row */}
        <div className="flex items-start justify-between gap-3 mb-3">
          <div className="flex items-start gap-3 min-w-0">
            <div className={`mt-0.5 p-1.5 rounded-lg ${sev.color} shrink-0`}>
              <SevIcon className="h-4 w-4" />
            </div>
            <div className="min-w-0">
              <h3 className="font-semibold text-gray-900 text-sm leading-snug truncate group-hover:text-blue-600 transition-colors">
                {incident.title}
              </h3>
              <p className="text-xs text-gray-500 mt-0.5 line-clamp-1">{incident.description}</p>
            </div>
          </div>
          <ChevronRight className="h-4 w-4 text-gray-400 shrink-0 mt-1 group-hover:text-blue-500 group-hover:translate-x-0.5 transition-all" />
        </div>

        {/* Badges row */}
        <div className="flex flex-wrap items-center gap-2 mb-3">
          <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium border ${sev.color}`}>
            <span className={`h-1.5 w-1.5 rounded-full ${sev.dot} ${isCritical && !isResolved ? 'animate-pulse' : ''}`} />
            {sev.label}
          </span>

          <span className={`inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium ${status.color}`}>
            <StatusIcon className="h-3 w-3" />
            {status.label}
          </span>

          <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-medium bg-gray-100 text-gray-600">
            <SourceIcon className="h-3 w-3" />
            {incident.service_name || incident.alert_source}
          </span>

          {incident.metadata?.pod_name && (
            <span className="inline-flex items-center gap-1 px-2 py-0.5 rounded-full text-xs font-mono bg-slate-100 text-slate-600">
              {incident.metadata.pod_name}
            </span>
          )}
        </div>

        {/* Footer row */}
        <div className="flex items-center justify-between">
          <div className="flex items-center gap-1 text-xs text-gray-400">
            <Clock className="h-3 w-3" />
            <span>{formatDistanceToNow(new Date(incident.created_at), { addSuffix: true })}</span>
          </div>
          <div className="flex items-center gap-2">
            <SeverityBar severity={incident.severity} />
            <span className="text-xs text-gray-400 font-mono">
              {format(new Date(incident.created_at), 'HH:mm')}
            </span>
          </div>
        </div>
      </div>
    </div>
  );
}

function StatCard({ label, value, icon: Icon, color }: { label: string; value: number; icon: any; color: string }) {
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-4 flex items-center gap-3">
      <div className={`p-2 rounded-lg ${color}`}>
        <Icon className="h-5 w-5" />
      </div>
      <div>
        <div className="text-2xl font-bold text-gray-900">{value}</div>
        <div className="text-xs text-gray-500">{label}</div>
      </div>
    </div>
  );
}

function SkeletonCard() {
  return (
    <div className="bg-white rounded-xl border border-gray-200 p-5 space-y-3">
      <div className="flex items-start gap-3">
        <Skeleton className="h-8 w-8 rounded-lg" />
        <div className="flex-1 space-y-2">
          <Skeleton className="h-4 w-3/4" />
          <Skeleton className="h-3 w-1/2" />
        </div>
      </div>
      <div className="flex gap-2">
        <Skeleton className="h-5 w-16 rounded-full" />
        <Skeleton className="h-5 w-20 rounded-full" />
        <Skeleton className="h-5 w-24 rounded-full" />
      </div>
      <Skeleton className="h-3 w-32" />
    </div>
  );
}

// ── Main Page ─────────────────────────────────────────────────────────────────

export default function IncidentsPage() {
  const router = useRouter();
  const [search, setSearch] = useState('');
  const [filterStatus, setFilterStatus] = useState('all');
  const [filterSeverity, setFilterSeverity] = useState('all');
  const [page, setPage] = useState(1);

  const { data, isLoading, refetch, isFetching } = useQuery<IncidentListResponse>({
    queryKey: ['incidents', page, filterStatus, filterSeverity],
    queryFn: async () => {
      const params = new URLSearchParams({
        page: String(page),
        page_size: '20',
        sort_by: 'created_at',
        sort_order: 'desc',
      });
      if (filterStatus !== 'all') params.append('status', filterStatus);
      if (filterSeverity !== 'all') params.append('severity', filterSeverity);
      const res = await fetch(`/api/v1/incidents/?${params}`);
      if (!res.ok) throw new Error('Failed to fetch incidents');
      return res.json();
    },
    refetchInterval: 15000,
  });

  const incidents = data?.incidents ?? [];
  const total = data?.total ?? 0;

  const filtered = incidents.filter(inc =>
    !search ||
    inc.title.toLowerCase().includes(search.toLowerCase()) ||
    inc.service_name?.toLowerCase().includes(search.toLowerCase()) ||
    inc.metadata?.pod_name?.toLowerCase().includes(search.toLowerCase())
  );

  // Stats — use aggregate counts from backend (covers all pages, not just current 20)
  const stats = {
    total,
    critical: data?.total_critical ?? 0,
    active: data?.total_active ?? 0,
    resolved: data?.total_resolved ?? 0,
  };

  return (
    <div className="min-h-screen bg-gray-50">
      {/* Header */}
      <div className="bg-white border-b border-gray-200 sticky top-0 z-10">
        <div className="max-w-7xl mx-auto px-6 py-4">
          <div className="flex items-center justify-between">
            <div>
              <h1 className="text-xl font-bold text-gray-900 flex items-center gap-2">
                <Activity className="h-5 w-5 text-blue-600" />
                Incidents
              </h1>
              <p className="text-sm text-gray-500 mt-0.5">
                {total} total · auto-refreshes every 15s
              </p>
            </div>
            <Button
              variant="outline"
              size="sm"
              onClick={() => refetch()}
              disabled={isFetching}
              className="gap-2"
            >
              <RefreshCw className={`h-3.5 w-3.5 ${isFetching ? 'animate-spin' : ''}`} />
              Refresh
            </Button>
          </div>
        </div>
      </div>

      <div className="max-w-7xl mx-auto px-6 py-6 space-y-6">

        {/* Stats row */}
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
          <StatCard label="Total" value={stats.total} icon={Activity} color="bg-blue-50 text-blue-600" />
          <StatCard label="Critical" value={stats.critical} icon={XCircle} color="bg-red-50 text-red-600" />
          <StatCard label="Active" value={stats.active} icon={AlertCircle} color="bg-orange-50 text-orange-600" />
          <StatCard label="Resolved" value={stats.resolved} icon={CheckCircle2} color="bg-green-50 text-green-600" />
        </div>

        {/* Filters */}
        <div className="flex flex-col sm:flex-row gap-3">
          <div className="relative flex-1">
            <Search className="absolute left-3 top-1/2 -translate-y-1/2 h-4 w-4 text-gray-400" />
            <Input
              placeholder="Search by title, service, pod name..."
              value={search}
              onChange={e => setSearch(e.target.value)}
              className="pl-9 bg-white"
            />
          </div>
          <Select value={filterSeverity} onValueChange={v => { setFilterSeverity(v); setPage(1); }}>
            <SelectTrigger className="w-full sm:w-40 bg-white">
              <SelectValue placeholder="Severity" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All severities</SelectItem>
              <SelectItem value="critical">🔴 Critical</SelectItem>
              <SelectItem value="high">🟠 High</SelectItem>
              <SelectItem value="medium">🟡 Medium</SelectItem>
              <SelectItem value="low">🔵 Low</SelectItem>
            </SelectContent>
          </Select>
          <Select value={filterStatus} onValueChange={v => { setFilterStatus(v); setPage(1); }}>
            <SelectTrigger className="w-full sm:w-40 bg-white">
              <SelectValue placeholder="Status" />
            </SelectTrigger>
            <SelectContent>
              <SelectItem value="all">All statuses</SelectItem>
              <SelectItem value="triggered">Triggered</SelectItem>
              <SelectItem value="acknowledged">Acknowledged</SelectItem>
              <SelectItem value="investigating">Investigating</SelectItem>
              <SelectItem value="resolved">Resolved</SelectItem>
            </SelectContent>
          </Select>
        </div>

        {/* Severity legend */}
        <div className="flex flex-wrap gap-3 text-xs text-gray-500 items-center">
          <span className="font-medium text-gray-600 flex items-center gap-1"><Filter className="h-3 w-3" /> Severity:</span>
          {Object.entries(SEVERITY_CONFIG).map(([key, cfg]) => (
            <button
              key={key}
              onClick={() => setFilterSeverity(filterSeverity === key ? 'all' : key)}
              className={`flex items-center gap-1.5 px-2 py-1 rounded-full border transition-all ${
                filterSeverity === key ? cfg.color + ' font-semibold' : 'border-gray-200 hover:border-gray-300'
              }`}
            >
              <span className={`h-2 w-2 rounded-full ${cfg.dot}`} />
              {cfg.label}
            </button>
          ))}
        </div>

        {/* Incident grid */}
        {isLoading ? (
          <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
            {Array.from({ length: 6 }).map((_, i) => <SkeletonCard key={i} />)}
          </div>
        ) : filtered.length === 0 ? (
          <div className="flex flex-col items-center justify-center py-20 text-gray-400">
            <CheckCircle2 className="h-12 w-12 mb-3 opacity-30" />
            <p className="text-lg font-medium">No incidents found</p>
            <p className="text-sm mt-1">
              {search || filterStatus !== 'all' || filterSeverity !== 'all'
                ? 'Try adjusting your filters'
                : 'All clear — no incidents reported'}
            </p>
          </div>
        ) : (
          <>
            <div className="flex items-center justify-between text-sm text-gray-500">
              <span>Showing {filtered.length} of {total} incidents</span>
              {isFetching && <span className="flex items-center gap-1 text-blue-500"><RefreshCw className="h-3 w-3 animate-spin" /> Updating...</span>}
            </div>
            <div className="grid grid-cols-1 md:grid-cols-2 xl:grid-cols-3 gap-4">
              {filtered.map(incident => (
                <IncidentCard
                  key={incident.id}
                  incident={incident}
                  onClick={() => router.push(`/incidents/${incident.id}`)}
                />
              ))}
            </div>

            {/* Pagination */}
            {(data?.has_next || page > 1) && (
              <div className="flex justify-center gap-2 pt-2">
                <Button
                  variant="outline"
                  size="sm"
                  disabled={page === 1}
                  onClick={() => setPage(p => p - 1)}
                >
                  Previous
                </Button>
                <span className="flex items-center px-3 text-sm text-gray-500">
                  Page {page}
                </span>
                <Button
                  variant="outline"
                  size="sm"
                  disabled={!data?.has_next}
                  onClick={() => setPage(p => p + 1)}
                >
                  Next
                </Button>
              </div>
            )}
          </>
        )}
      </div>
    </div>
  );
}

'use client';

import { useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Card,
  CardContent,
  CardHeader,
  CardTitle,
} from '@/components/ui/card';
import { Badge } from '@/components/ui/badge';
import { Skeleton } from '@/components/ui/skeleton';
import {
  AlertCircle, CheckCircle, TrendingUp, TrendingDown,
  Shield, RefreshCw, Clock, Activity, XCircle, AlertTriangle, Info,
} from 'lucide-react';
import { Button } from '@/components/ui/button';
import { useRouter } from 'next/navigation';
import { formatDistanceToNow } from 'date-fns';

// ── Types ─────────────────────────────────────────────────────────────────────

interface DashboardMetrics {
  activeIncidents: number;
  resolvedToday: number;
  resolvedTodayChange: number;
  avgResponseTime: string;
  healthScore: number;
  aiAgentStatus: 'online' | 'offline';
}

interface RecentIncident {
  id: string;
  title: string;
  severity: string;
  status: string;
  createdAt: string;
}

interface RecentAiAction {
  id: number;
  action: string;
  description: string | null;
  createdAt: string;
}

// ── Config ────────────────────────────────────────────────────────────────────

const SEVERITY_ICON: Record<string, any> = {
  critical: XCircle,
  high: AlertCircle,
  medium: AlertTriangle,
  low: Info,
};

const SEVERITY_COLOR: Record<string, string> = {
  critical: 'text-red-500',
  high: 'text-orange-500',
  medium: 'text-yellow-500',
  low: 'text-blue-400',
};

const STATUS_BADGE: Record<string, string> = {
  resolved: 'bg-green-100 text-green-700 border-green-200',
  triggered: 'bg-red-100 text-red-700 border-red-200',
  acknowledged: 'bg-yellow-100 text-yellow-700 border-yellow-200',
  investigating: 'bg-blue-100 text-blue-700 border-blue-200',
};

// ── Sub-components ────────────────────────────────────────────────────────────

function StatCard({
  title,
  value,
  sub,
  icon: Icon,
  iconColor,
  loading,
}: {
  title: string;
  value: string | number;
  sub?: React.ReactNode;
  icon: any;
  iconColor: string;
  loading: boolean;
}) {
  return (
    <Card>
      <CardHeader className="flex flex-row items-center justify-between space-y-0 pb-2">
        <CardTitle className="text-sm font-medium text-gray-600">{title}</CardTitle>
        <Icon className={`h-4 w-4 ${iconColor}`} />
      </CardHeader>
      <CardContent>
        {loading ? (
          <Skeleton className="h-8 w-16" />
        ) : (
          <div className="text-2xl font-bold">{value}</div>
        )}
        {sub && <div className="text-xs text-gray-500 mt-1">{sub}</div>}
      </CardContent>
    </Card>
  );
}

// ── Page ──────────────────────────────────────────────────────────────────────

export default function DashboardPage() {
  const queryClient = useQueryClient();
  const router = useRouter();

  const { data: metrics, isLoading: metricsLoading, refetch: refetchMetrics } = useQuery<DashboardMetrics>({
    queryKey: ['dashboard-metrics'],
    queryFn: async () => {
      const res = await fetch('/api/public/dashboard/metrics');
      if (!res.ok) throw new Error('Failed to fetch metrics');
      return res.json();
    },
    refetchInterval: 15000,
  });

  const { data: incidents = [], isLoading: incidentsLoading } = useQuery<RecentIncident[]>({
    queryKey: ['recent-incidents'],
    queryFn: async () => {
      const res = await fetch('/api/public/dashboard/incidents?limit=6');
      if (!res.ok) throw new Error('Failed to fetch incidents');
      return res.json();
    },
    refetchInterval: 15000,
  });

  const { data: aiActions = [], isLoading: aiActionsLoading } = useQuery<RecentAiAction[]>({
    queryKey: ['recent-ai-actions'],
    queryFn: async () => {
      const res = await fetch('/api/public/dashboard/ai-actions?limit=5');
      if (!res.ok) throw new Error('Failed to fetch AI actions');
      return res.json();
    },
    refetchInterval: 15000,
  });

  const m = metrics;
  const changePositive = m && m.resolvedTodayChange >= 0;

  return (
    <section className="flex-1 p-4 lg:p-8 space-y-6">

      {/* Header */}
      <div className="flex items-center justify-between">
        <div>
          <h1 className="text-2xl font-bold text-gray-900">Dashboard</h1>
          <p className="text-sm text-gray-500 mt-0.5">Real-time incident monitoring &amp; AI resolution</p>
        </div>
        <div className="flex items-center gap-3">
          <span className={`inline-flex items-center gap-1.5 px-3 py-1 rounded-full text-xs font-medium border ${
            m?.aiAgentStatus === 'online'
              ? 'bg-green-50 text-green-700 border-green-200'
              : 'bg-red-50 text-red-700 border-red-200'
          }`}>
            <span className={`h-1.5 w-1.5 rounded-full ${m?.aiAgentStatus === 'online' ? 'bg-green-500 animate-pulse' : 'bg-red-500'}`} />
            AI Agent {m?.aiAgentStatus ?? '…'}
          </span>
          <Button
            variant="outline"
            size="sm"
            onClick={() => {
              queryClient.invalidateQueries({ queryKey: ['dashboard-metrics'] });
              queryClient.invalidateQueries({ queryKey: ['recent-incidents'] });
              queryClient.invalidateQueries({ queryKey: ['recent-ai-actions'] });
            }}
            className="gap-1.5 text-xs"
          >
            <RefreshCw className="h-3 w-3" /> Refresh
          </Button>
        </div>
      </div>

      {/* Stat cards */}
      <div className="grid gap-4 grid-cols-2 lg:grid-cols-4">
        <StatCard
          title="Active Incidents"
          value={m?.activeIncidents ?? 0}
          sub="Requires attention"
          icon={AlertCircle}
          iconColor="text-red-500"
          loading={metricsLoading}
        />
        <StatCard
          title="Resolved Today"
          value={m?.resolvedToday ?? 0}
          sub={
            m ? (
              <span className={`flex items-center gap-0.5 ${changePositive ? 'text-green-600' : 'text-red-500'}`}>
                {changePositive ? <TrendingUp className="h-3 w-3" /> : <TrendingDown className="h-3 w-3" />}
                {m.resolvedTodayChange > 0 ? '+' : ''}{m.resolvedTodayChange}% vs yesterday
              </span>
            ) : null
          }
          icon={CheckCircle}
          iconColor="text-green-500"
          loading={metricsLoading}
        />
        <StatCard
          title="Avg Resolution"
          value={m?.avgResponseTime ?? '—'}
          sub="Last 7 days"
          icon={Clock}
          iconColor="text-blue-500"
          loading={metricsLoading}
        />
        <StatCard
          title="Health Score"
          value={m ? `${m.healthScore}%` : '—'}
          sub={
            m ? (
              <div className="mt-1.5">
                <div className="w-full bg-gray-100 rounded-full h-1.5">
                  <div
                    className={`h-1.5 rounded-full ${m.healthScore >= 80 ? 'bg-green-500' : m.healthScore >= 50 ? 'bg-yellow-500' : 'bg-red-500'}`}
                    style={{ width: `${m.healthScore}%` }}
                  />
                </div>
              </div>
            ) : null
          }
          icon={Activity}
          iconColor="text-purple-500"
          loading={metricsLoading}
        />
      </div>

      {/* Recent Incidents + AI Actions */}
      <div className="grid gap-4 lg:grid-cols-3">

        {/* Recent Incidents — takes 2 cols */}
        <Card className="lg:col-span-2">
          <CardHeader className="flex flex-row items-center justify-between pb-3">
            <CardTitle className="text-sm font-semibold">Recent Incidents</CardTitle>
            <Button
              variant="ghost"
              size="sm"
              className="text-xs text-blue-600 hover:text-blue-700 h-auto py-0"
              onClick={() => router.push('/incidents')}
            >
              View all →
            </Button>
          </CardHeader>
          <CardContent>
            {incidentsLoading ? (
              <div className="space-y-3">
                {[...Array(4)].map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}
              </div>
            ) : incidents.length > 0 ? (
              <div className="space-y-2">
                {incidents.map((inc) => {
                  const SevIcon = SEVERITY_ICON[inc.severity] ?? AlertCircle;
                  return (
                    <button
                      key={inc.id}
                      onClick={() => router.push(`/incidents/${inc.id}`)}
                      className="w-full flex items-center justify-between gap-3 p-2.5 rounded-lg hover:bg-gray-50 border border-transparent hover:border-gray-100 transition-all text-left"
                    >
                      <div className="flex items-center gap-2.5 min-w-0">
                        <SevIcon className={`h-4 w-4 shrink-0 ${SEVERITY_COLOR[inc.severity] ?? 'text-gray-400'}`} />
                        <span className="text-sm text-gray-800 truncate">{inc.title}</span>
                      </div>
                      <div className="flex items-center gap-2 shrink-0">
                        <span className={`inline-flex px-2 py-0.5 rounded-full text-xs font-medium border ${STATUS_BADGE[inc.status] ?? 'bg-gray-100 text-gray-600 border-gray-200'}`}>
                          {inc.status}
                        </span>
                        <span className="text-xs text-gray-400">
                          {formatDistanceToNow(new Date(inc.createdAt), { addSuffix: true })}
                        </span>
                      </div>
                    </button>
                  );
                })}
              </div>
            ) : (
              <div className="text-sm text-gray-400 text-center py-8">
                <CheckCircle className="h-8 w-8 mx-auto mb-2 text-gray-300" />
                No incidents — system is healthy
              </div>
            )}
          </CardContent>
        </Card>

        {/* AI Actions */}
        <Card>
          <CardHeader className="pb-3">
            <CardTitle className="text-sm font-semibold">AI Actions Taken</CardTitle>
          </CardHeader>
          <CardContent>
            {aiActionsLoading ? (
              <div className="space-y-3">
                {[...Array(3)].map((_, i) => <Skeleton key={i} className="h-10 w-full" />)}
              </div>
            ) : aiActions.length > 0 ? (
              <div className="space-y-3">
                {aiActions.map((action) => (
                  <div key={action.id} className="flex items-start gap-2.5 pb-3 border-b border-gray-100 last:border-0 last:pb-0">
                    <Shield className="h-4 w-4 text-violet-500 shrink-0 mt-0.5" />
                    <div className="min-w-0">
                      <p className="text-sm text-gray-700 leading-snug">{action.description || action.action}</p>
                      <p className="text-xs text-gray-400 mt-0.5">
                        {formatDistanceToNow(new Date(action.createdAt), { addSuffix: true })}
                      </p>
                    </div>
                  </div>
                ))}
              </div>
            ) : (
              <div className="text-sm text-gray-400 text-center py-8">
                <Shield className="h-8 w-8 mx-auto mb-2 text-gray-300" />
                No AI actions yet
              </div>
            )}
          </CardContent>
        </Card>
      </div>
    </section>
  );
}

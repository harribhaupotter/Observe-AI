import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query'
import { useEffect, useRef, useState } from 'react'
import { api, isPending, type IncidentFilters } from './client'
import type { ActionType, AgentLogEntry, AgentMode, NewIncident } from './types'

/** Refresh interval for live views. Polling stops while the tab is hidden. */
const LIVE_MS = 10_000

export const keys = {
  stats: ['stats'] as const,
  activity: ['activity'] as const,
  incidents: (f: IncidentFilters) => ['incidents', f] as const,
  incident: (id: string) => ['incident', id] as const,
  analysis: (id: string) => ['analysis', id] as const,
  agentConfig: ['agent', 'config'] as const,
  agentToggle: ['agent', 'toggle'] as const,
  integrations: ['integrations'] as const,
}

export const useStats = () => useQuery({ queryKey: keys.stats, queryFn: api.stats, refetchInterval: LIVE_MS })
export const useActivity = () =>
  useQuery({ queryKey: keys.activity, queryFn: () => api.activity(), refetchInterval: LIVE_MS })
export const useIncidents = (filters: IncidentFilters) =>
  useQuery({ queryKey: keys.incidents(filters), queryFn: () => api.incidents(filters), refetchInterval: LIVE_MS })
export const useIncident = (id: string) =>
  useQuery({ queryKey: keys.incident(id), queryFn: () => api.incident(id), refetchInterval: LIVE_MS })

/** Polls quickly while the analysis is pending, then stops. */
export const useAnalysis = (id: string, enabled: boolean) =>
  useQuery({
    queryKey: keys.analysis(id),
    queryFn: () => api.analysis(id),
    enabled,
    refetchInterval: (query) => (isPending(query.state.data) ? 3_000 : false),
  })

export const useAgentConfig = () => useQuery({ queryKey: keys.agentConfig, queryFn: api.agentConfig })
export const useAgentToggle = () => useQuery({ queryKey: keys.agentToggle, queryFn: api.agentToggle })
export const useIntegrations = () =>
  useQuery({ queryKey: keys.integrations, queryFn: api.integrations, refetchInterval: 30_000 })

function useInvalidate() {
  const client = useQueryClient()
  return (...prefixes: string[]) =>
    Promise.all(prefixes.map((p) => client.invalidateQueries({ queryKey: [p] })))
}

export function useCreateIncident() {
  const invalidate = useInvalidate()
  return useMutation({
    mutationFn: (body: NewIncident) => api.createIncident(body),
    onSuccess: () => invalidate('incidents', 'stats', 'activity'),
  })
}

export function useIncidentMutations(id: string) {
  const invalidate = useInvalidate()
  const refresh = () => invalidate('incident', 'incidents', 'stats', 'activity', 'analysis')
  return {
    acknowledge: useMutation({ mutationFn: (user: string) => api.acknowledge(id, user), onSuccess: refresh }),
    resolve: useMutation({
      mutationFn: ({ resolution, user }: { resolution: string; user: string }) => api.resolve(id, resolution, user),
      onSuccess: refresh,
    }),
    runAction: useMutation({
      mutationFn: ({ type, params, user }: { type: ActionType; params: Record<string, unknown>; user: string }) =>
        api.runAction(id, type, params, user),
      onSuccess: refresh,
    }),
    share: useMutation({ mutationFn: () => api.shareToSlack(id) }),
    remove: useMutation({ mutationFn: () => api.deleteIncident(id), onSuccess: () => invalidate('incidents', 'stats', 'activity') }),
  }
}

export function useAgentMutations() {
  const invalidate = useInvalidate()
  const refresh = () => invalidate('agent')
  return {
    setMode: useMutation({ mutationFn: (mode: AgentMode) => api.setAgentMode(mode), onSuccess: refresh }),
    setEnabled: useMutation({ mutationFn: (enabled: boolean) => api.setAgentEnabled(enabled), onSuccess: refresh }),
    emergencyStop: useMutation({ mutationFn: api.emergencyStop, onSuccess: refresh }),
  }
}

export type StreamState = 'connecting' | 'open' | 'closed'

/** Subscribes to the agent's Server-Sent Events log stream. */
export function useAgentLogStream(incidentId?: string, max = 200) {
  const streamKey = incidentId ?? '*'
  // State is tagged with the stream it belongs to, so switching incidents
  // shows an empty log at once without resetting state inside the effect.
  const [log, setLog] = useState<{ key: string; entries: AgentLogEntry[]; state: StreamState }>({
    key: streamKey,
    entries: [],
    state: 'connecting',
  })
  const paused = useRef(false)
  const [isPaused, setPaused] = useState(false)

  useEffect(() => {
    const update = (patch: Partial<{ entries: AgentLogEntry[]; state: StreamState }>) =>
      setLog((prev) => {
        const base = prev.key === streamKey ? prev : { key: streamKey, entries: [], state: 'connecting' as StreamState }
        return { ...base, ...patch }
      })
    const source = new EventSource(api.logStreamUrl(incidentId))
    source.onopen = () => update({ state: 'open' })
    source.onerror = () => update({ state: source.readyState === EventSource.CLOSED ? 'closed' : 'connecting' })
    source.onmessage = (event: MessageEvent<string>) => {
      if (paused.current) return
      try {
        const payload = JSON.parse(event.data) as { data?: AgentLogEntry; type?: string }
        if (payload.type === 'heartbeat' || !payload.data) return
        const entry = payload.data
        setLog((prev) => {
          const entries = prev.key === streamKey ? prev.entries : []
          return { key: streamKey, state: 'open', entries: [...entries.slice(-(max - 1)), entry] }
        })
      } catch {
        /* ignore malformed events */
      }
    }
    return () => source.close()
  }, [incidentId, streamKey, max])

  const current = log.key === streamKey ? log : { entries: [], state: 'connecting' as StreamState }

  const togglePause = () => {
    paused.current = !paused.current
    setPaused(paused.current)
  }

  return {
    entries: current.entries,
    state: current.state,
    isPaused,
    togglePause,
    clear: () => setLog((prev) => ({ ...prev, entries: [] })),
  }
}

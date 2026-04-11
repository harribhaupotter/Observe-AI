'use client'

import { useEffect, useState, useRef, useCallback } from 'react'

export interface AgentLogEntry {
  timestamp: string
  level: 'DEBUG' | 'INFO' | 'WARNING' | 'ERROR' | 'SUCCESS' | 'ALERT'
  message: string
  incident_id?: string
  integration?: string
  action_type?: string
  metadata?: Record<string, any>
  progress?: number
  stage?: string
}

export interface AgentLogStreamState {
  logs: AgentLogEntry[]
  isConnected: boolean
  activeIncidents: Set<string>
  currentStage?: string
  currentProgress?: number
}

// Exponential backoff: 2s → 4s → 8s → 16s → 30s (cap)
function backoffDelay(attempt: number): number {
  return Math.min(2000 * Math.pow(2, attempt), 30000)
}

export function useAgentLogs(eventId?: string) {
  const [state, setState] = useState<AgentLogStreamState>({
    logs: [],
    isConnected: false,
    activeIncidents: new Set(),
    currentStage: undefined,
    currentProgress: undefined,
  })

  const eventSourceRef    = useRef<EventSource | null>(null)
  const reconnectTimerRef = useRef<ReturnType<typeof setTimeout> | null>(null)
  const mountedRef        = useRef(true)   // guard against reconnect after unmount
  const attemptRef        = useRef(0)      // backoff attempt counter

  const connect = useCallback(() => {
    if (!mountedRef.current) return

    // Tear down any existing connection first
    if (eventSourceRef.current) {
      eventSourceRef.current.close()
      eventSourceRef.current = null
    }
    if (reconnectTimerRef.current) {
      clearTimeout(reconnectTimerRef.current)
      reconnectTimerRef.current = null
    }

    // Build SSE URL — go directly to nginx (port 80) which proxies to core_api
    // with proxy_buffering off, bypassing Next.js server-side rewrites that buffer SSE.
    const params = new URLSearchParams()
    if (eventId) params.append('anomaly_identifier', eventId)
    params.append('client_id', `web-${Date.now()}`)

    const apiBase = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000'
    const url = `${apiBase}/api/v1/agent-logs/stream?${params}`

    const es = new EventSource(url)
    eventSourceRef.current = es

    es.onopen = () => {
      if (!mountedRef.current) { es.close(); return }
      attemptRef.current = 0          // reset backoff on success
      setState(prev => ({ ...prev, isConnected: true }))
    }

    es.onmessage = (event) => {
      if (!mountedRef.current) return
      try {
        const data = JSON.parse(event.data)
        if (data.type === 'heartbeat') return

        if (data.data) {
          const logEntry = data.data as AgentLogEntry
          setState(prev => {
            const newActiveIncidents = new Set(prev.activeIncidents)

            if (logEntry.incident_id) {
              if (logEntry.stage === 'complete') {
                newActiveIncidents.delete(logEntry.incident_id)
                if (logEntry.metadata?.analysis) {
                  window.dispatchEvent(new CustomEvent('agent-log-update', {
                    detail: {
                      incident_id: logEntry.incident_id,
                      stage: logEntry.stage,
                      metadata: logEntry.metadata,
                    },
                  }))
                }
              } else if (logEntry.stage === 'activation') {
                newActiveIncidents.add(logEntry.incident_id)
              }
            }

            return {
              logs: [...prev.logs, logEntry].slice(-500),
              isConnected: true,
              activeIncidents: newActiveIncidents,
              currentStage: logEntry.stage || prev.currentStage,
              currentProgress: logEntry.progress ?? prev.currentProgress,
            }
          })
        }
      } catch {
        // ignore malformed SSE frames
      }
    }

    es.onerror = () => {
      if (!mountedRef.current) return
      es.close()
      eventSourceRef.current = null
      setState(prev => ({ ...prev, isConnected: false }))

      // Reconnect with exponential backoff
      const delay = backoffDelay(attemptRef.current)
      attemptRef.current += 1
      reconnectTimerRef.current = setTimeout(() => {
        if (mountedRef.current) connect()
      }, delay)
    }
  }, [eventId])  // eslint-disable-line react-hooks/exhaustive-deps

  const disconnect = useCallback(() => {
    mountedRef.current = false
    eventSourceRef.current?.close()
    eventSourceRef.current = null
    if (reconnectTimerRef.current) {
      clearTimeout(reconnectTimerRef.current)
      reconnectTimerRef.current = null
    }
    setState(prev => ({ ...prev, isConnected: false }))
  }, [])

  const clearLogs = useCallback(() => {
    setState(prev => ({ ...prev, logs: [] }))
  }, [])

  useEffect(() => {
    mountedRef.current = true
    attemptRef.current = 0
    connect()
    return () => {
      mountedRef.current = false
      eventSourceRef.current?.close()
      eventSourceRef.current = null
      if (reconnectTimerRef.current) clearTimeout(reconnectTimerRef.current)
    }
  }, [connect])

  return { ...state, clearLogs, reconnect: connect, disconnect }
}
import { Pause, Play, Trash } from '@phosphor-icons/react'
import { useEffect, useRef } from 'react'
import { useAgentLogStream } from '../api/hooks'
import { parseApiDate } from '../lib/format'
import { Badge, Button, Card } from './ui'

const STATE_LABEL = { open: 'Live', connecting: 'Connecting', closed: 'Disconnected' } as const
const STATE_TONE = { open: 'success', connecting: 'warning', closed: 'danger' } as const

function time(value: string) {
  const d = parseApiDate(value)
  return Number.isNaN(d.getTime()) ? '' : d.toLocaleTimeString(undefined, { hour12: false })
}

/** Live agent log over Server-Sent Events, optionally scoped to one incident. */
export function LogStream({ incidentId, title = 'Agent log' }: { incidentId?: string; title?: string }) {
  const { entries, state, isPaused, togglePause, clear } = useAgentLogStream(incidentId)
  const scroller = useRef<HTMLDivElement>(null)
  const stickToBottom = useRef(true)

  useEffect(() => {
    const el = scroller.current
    if (el && stickToBottom.current) el.scrollTop = el.scrollHeight
  }, [entries])

  return (
    <Card
      title={title}
      hint={<Badge tone={STATE_TONE[state]}>{STATE_LABEL[state]}</Badge>}
      actions={
        <>
          <Button
            size="sm"
            variant="ghost"
            icon={isPaused ? <Play size={14} aria-hidden /> : <Pause size={14} aria-hidden />}
            onClick={togglePause}
            aria-pressed={isPaused}
          >
            {isPaused ? 'Resume' : 'Pause'}
          </Button>
          <Button size="sm" variant="ghost" icon={<Trash size={14} aria-hidden />} onClick={clear} disabled={!entries.length}>
            Clear
          </Button>
        </>
      }
      bodyless
    >
      <div
        className="log"
        ref={scroller}
        role="log"
        aria-live={isPaused ? 'off' : 'polite'}
        aria-label={title}
        tabIndex={0}
        onScroll={(e) => {
          const el = e.currentTarget
          stickToBottom.current = el.scrollHeight - el.scrollTop - el.clientHeight < 24
        }}
        style={{ marginTop: 'var(--space-3)' }}
      >
        {entries.length === 0 ? (
          <span className="subtle">
            {incidentId ? 'No agent activity for this incident yet.' : 'Waiting for agent activity. Create an incident to see the agent work.'}
          </span>
        ) : (
          entries.map((e, i) => (
            <div className="log-line" key={`${e.timestamp}-${i}`}>
              <span className="time">{time(e.timestamp)}</span>
              <span className={`log-level-${e.level}`}>{e.level}</span>
              <span className="break-anywhere">{e.message}</span>
            </div>
          ))
        )}
      </div>
    </Card>
  )
}

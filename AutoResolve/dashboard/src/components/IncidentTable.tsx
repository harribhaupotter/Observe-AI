import { Link, useNavigate } from 'react-router'
import type { Incident } from '../api/types'
import { absoluteTime, relativeTime, shortId } from '../lib/format'
import { SeverityBadge, StatusBadge } from './ui'

export function IncidentTable({ incidents, compact }: { incidents: Incident[]; compact?: boolean }) {
  const navigate = useNavigate()
  return (
    <div className="table-wrap" style={{ marginTop: 'var(--space-3)' }}>
      <table className="table">
        <thead>
          <tr>
            <th scope="col">Incident</th>
            <th scope="col">Severity</th>
            {!compact && <th scope="col">Status</th>}
            <th scope="col">Service</th>
            <th scope="col">Opened</th>
          </tr>
        </thead>
        <tbody>
          {incidents.map((incident) => (
            <tr
              key={incident.id}
              className="clickable"
              // The title link is the keyboard and screen-reader path; the row
              // click is a pointer convenience.
              onClick={(e) => {
                if (!(e.target as HTMLElement).closest('a')) navigate(`/incidents/${incident.id}`)
              }}
            >
              <td>
                <div className="title-cell">
                  <Link to={`/incidents/${incident.id}`} className="break-anywhere">
                    {incident.title}
                  </Link>
                  <span className="subtle mono" style={{ fontSize: 'var(--text-xs)' }}>
                    {shortId(incident.id)}
                  </span>
                </div>
              </td>
              <td>
                <SeverityBadge severity={incident.severity} />
              </td>
              {!compact && (
                <td>
                  <StatusBadge status={incident.status} />
                </td>
              )}
              <td className="mono break-anywhere">{incident.service_name}</td>
              <td className="tabular" style={{ whiteSpace: 'nowrap' }}>
                <time dateTime={incident.created_at} title={absoluteTime(incident.created_at)}>
                  {relativeTime(incident.created_at)}
                </time>
              </td>
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  )
}

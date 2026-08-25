import { Gauge, Plugs, Robot, Siren } from '@phosphor-icons/react'
import { useEffect, useRef } from 'react'
import { NavLink, Outlet, useLocation } from 'react-router'
import { useAgentConfig, useAgentToggle } from '../api/hooks'
import { Badge } from './ui'

const NAV = [
  { to: '/', label: 'Overview', icon: Gauge, end: true },
  { to: '/incidents', label: 'Incidents', icon: Siren, end: false },
  { to: '/agent', label: 'Agent', icon: Robot, end: false },
  { to: '/integrations', label: 'Integrations', icon: Plugs, end: false },
]

function AgentStatusSummary() {
  const toggle = useAgentToggle()
  const config = useAgentConfig()
  if (!toggle.data || !config.data) return null
  const enabled = toggle.data.ai_agent_enabled
  const yolo = config.data.mode === 'elite'
  return (
    <div className="stack" style={{ gap: 6 }} aria-label="Agent status">
      <div className="row">
        <span>AI agent</span>
        <span className="spacer" />
        <Badge tone={enabled ? 'success' : 'neutral'}>{enabled ? 'On' : 'Off'}</Badge>
      </div>
      <div className="row">
        <span>YOLO mode</span>
        <span className="spacer" />
        <Badge tone={yolo ? 'danger' : 'neutral'}>{yolo ? 'On' : 'Off'}</Badge>
      </div>
    </div>
  )
}

export function Layout() {
  const location = useLocation()
  const mainRef = useRef<HTMLElement>(null)
  const firstRender = useRef(true)

  // Move focus to the page on route change so screen readers announce it.
  useEffect(() => {
    if (firstRender.current) {
      firstRender.current = false
      return
    }
    mainRef.current?.focus({ preventScroll: true })
    window.scrollTo(0, 0)
  }, [location.pathname])

  return (
    <div className="shell">
      <a className="skip-link" href="#main">
        Skip to content
      </a>
      <aside className="sidebar">
        <div className="brand">
          <span className="brand-mark" aria-hidden>
            AR
          </span>
          AutoResolve
        </div>
        <nav className="nav" aria-label="Main">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end} className="nav-link" aria-label={label}>
              <Icon size={18} aria-hidden />
              <span>{label}</span>
            </NavLink>
          ))}
        </nav>
        <div className="sidebar-footer">
          <AgentStatusSummary />
        </div>
      </aside>
      <main id="main" className="main" ref={mainRef} tabIndex={-1} style={{ outline: 'none' }}>
        <Outlet />
      </main>
    </div>
  )
}

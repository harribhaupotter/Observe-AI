import { createBrowserRouter, Link, RouterProvider } from 'react-router'
import { Layout } from './components/Layout'
import { Empty } from './components/ui'
import { Agent } from './pages/Agent'
import { IncidentDetail } from './pages/IncidentDetail'
import { Incidents } from './pages/Incidents'
import { Integrations } from './pages/Integrations'
import { Overview } from './pages/Overview'

function NotFound() {
  return (
    <div className="page">
      <div className="card">
        <Empty title="Page not found">
          <Link to="/" className="btn btn-sm">Back to overview</Link>
        </Empty>
      </div>
    </div>
  )
}

const router = createBrowserRouter([
  {
    element: <Layout />,
    children: [
      { path: '/', element: <Overview /> },
      { path: '/incidents', element: <Incidents /> },
      { path: '/incidents/:id', element: <IncidentDetail /> },
      { path: '/agent', element: <Agent /> },
      { path: '/integrations', element: <Integrations /> },
      { path: '*', element: <NotFound /> },
    ],
  },
])

export function App() {
  return <RouterProvider router={router} />
}

import { Outlet } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import Sidebar from './Sidebar.jsx'
import { api } from '../api/client.js'

export default function Layout() {
  // Determine if the user can see admin nav: any membership with admin/manager role.
  const { data: memberships } = useQuery({
    queryKey: ['memberships'],
    queryFn: () => api.get('/memberships/').then((r) => r.data),
  })
  const canAdmin = (memberships?.results || []).some(
    (m) => m.role === 'admin' || m.role === 'manager',
  )

  return (
    <div className="flex min-h-screen">
      <Sidebar canAdmin={canAdmin} />
      <main className="flex-1 min-w-0 bg-zuddl-light">
        <Outlet />
      </main>
    </div>
  )
}

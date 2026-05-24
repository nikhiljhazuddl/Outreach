import { useQuery } from '@tanstack/react-query'
import Topbar from '../components/Topbar.jsx'
import LoadingSpinner from '../components/LoadingSpinner.jsx'
import DataTable from '../components/DataTable.jsx'
import StatusBadge from '../components/StatusBadge.jsx'
import { api } from '../api/client.js'

export default function TeamMembers() {
  const { data, isLoading } = useQuery({
    queryKey: ['memberships'],
    queryFn: () => api.get('/memberships/').then((r) => r.data),
  })

  if (isLoading) return <LoadingSpinner fullscreen />
  const rows = data?.results || []

  return (
    <>
      <Topbar
        title="Team"
        subtitle="Manage who has access to this organization"
      />
      <div className="p-8">
        <DataTable
          columns={[
            { key: 'user_username', label: 'User' },
            { key: 'user_email', label: 'Email' },
            { key: 'role', label: 'Role', render: (m) => <StatusBadge status={m.role} /> },
            { key: 'created_at', label: 'Joined',
              render: (m) => new Date(m.created_at).toLocaleDateString() },
          ]}
          rows={rows}
          empty="No memberships yet."
        />
        <p className="helper mt-3">
          Inviting new users by email is part of the governance release (Phase 6).
          For now, create users directly from Django Admin and assign them a membership here.
        </p>
      </div>
    </>
  )
}

import { useQuery } from '@tanstack/react-query'
import { Download } from 'lucide-react'
import Topbar from '../components/Topbar.jsx'
import LoadingSpinner from '../components/LoadingSpinner.jsx'
import DataTable from '../components/DataTable.jsx'
import StatusBadge from '../components/StatusBadge.jsx'
import MetricCard from '../components/MetricCard.jsx'
import { api } from '../api/client.js'

// Single-call org-wide rollup (Phase 6). Earlier prototype fanned out
// /api/dashboard/?user_id=N per member from the client; the dedicated
// endpoint replaces that to keep the page snappy as orgs grow.
export default function OrgDashboard() {
  const { data: orgs } = useQuery({
    queryKey: ['organizations'],
    queryFn: () => api.get('/organizations/').then((r) => r.data),
  })
  const orgId = orgs?.results?.[0]?.id

  const { data, isLoading } = useQuery({
    queryKey: ['org-dashboard', orgId],
    enabled: !!orgId,
    queryFn: () => api.get(`/dashboard/org/${orgId}/`).then((r) => r.data),
    refetchInterval: 60_000,
  })

  if (isLoading || !data) return <LoadingSpinner fullscreen />

  const totals = data.totals_7d || {}
  return (
    <>
      <Topbar
        title="Organization dashboard"
        subtitle={`${data.organization?.name} — last 7 days`}
        right={
          <button
            className="btn-secondary text-sm"
            onClick={async () => {
              // JWT bearer header won't ride a plain anchor — fetch as blob.
              const res = await api.get(`/exports/org/${orgId}/deals.csv`, { responseType: 'blob' })
              const url = URL.createObjectURL(res.data)
              const a = document.createElement('a')
              a.href = url
              a.download = `${data.organization?.slug || 'org'}-deals.csv`
              a.click()
              URL.revokeObjectURL(url)
            }}
          >
            <Download size={14} className="mr-1.5" /> Export deals
          </button>
        }
      />
      <div className="p-8 space-y-6">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <MetricCard label="Operators" value={totals.operators ?? 0} />
          <MetricCard label="Invites (7d)" value={totals.connects_sent ?? 0} />
          <MetricCard label="Accepted" value={totals.accepted ?? 0} />
          <MetricCard label="Acceptance rate"
            value={`${Math.round((totals.acceptance_rate || 0) * 100)}%`} />
        </div>
        <DataTable
          columns={[
            { key: 'user', label: 'User', render: (d) => d.user.username },
            { key: 'status', label: 'Status', render: (d) => (
              <StatusBadge status={d.linkedin_profile?.daemon_status}>
                {d.linkedin_profile?.daemon_status}
              </StatusBadge>
            )},
            { key: 'connects', label: 'Invites (7d)',
              render: (d) => d.metrics_7d.connects_sent },
            { key: 'accepted', label: 'Accepted',
              render: (d) => d.metrics_7d.accepted },
            { key: 'rate', label: 'Rate', render: (d) =>
              `${Math.round((d.metrics_7d.acceptance_rate || 0) * 100)}%` },
            { key: 'follow_ups', label: 'Messages (7d)',
              render: (d) => d.metrics_7d.follow_ups_sent },
          ]}
          rows={data.per_user || []}
          empty="No operators with data."
        />
      </div>
    </>
  )
}

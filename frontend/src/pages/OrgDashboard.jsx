import { useQuery } from '@tanstack/react-query'
import Topbar from '../components/Topbar.jsx'
import LoadingSpinner from '../components/LoadingSpinner.jsx'
import DataTable from '../components/DataTable.jsx'
import StatusBadge from '../components/StatusBadge.jsx'
import MetricCard from '../components/MetricCard.jsx'
import { api } from '../api/client.js'

// Aggregates each member's per-user dashboard. The DashboardView supports
// ?user_id= for admin/manager so we can render an org rollup client-side
// without a dedicated org endpoint (deferred to Phase 6).
export default function OrgDashboard() {
  const { data: memberships, isLoading } = useQuery({
    queryKey: ['memberships'],
    queryFn: () => api.get('/memberships/').then((r) => r.data),
  })
  const memberIds = (memberships?.results || []).map((m) => m.user)

  const { data: dashboards } = useQuery({
    queryKey: ['org-dashboards', memberIds],
    enabled: memberIds.length > 0,
    queryFn: async () => {
      const results = await Promise.allSettled(
        memberIds.map((id) => api.get(`/dashboard/?user_id=${id}`).then((r) => r.data)),
      )
      return results
        .filter((r) => r.status === 'fulfilled')
        .map((r) => r.value)
    },
  })

  if (isLoading) return <LoadingSpinner fullscreen />

  const totals = (dashboards || []).reduce(
    (acc, d) => {
      acc.connects += d.metrics_7d?.connects_sent || 0
      acc.follow_ups += d.metrics_7d?.follow_ups_sent || 0
      acc.accepted += d.metrics_7d?.accepted || 0
      return acc
    },
    { connects: 0, follow_ups: 0, accepted: 0 },
  )
  const rate = totals.connects ? totals.accepted / totals.connects : 0

  return (
    <>
      <Topbar
        title="Organization dashboard"
        subtitle="Org-wide rollup. Each row is one operator's last 7 days."
      />
      <div className="p-8 space-y-6">
        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <MetricCard label="Operators" value={dashboards?.length || 0} />
          <MetricCard label="Invites (7d, org)" value={totals.connects} />
          <MetricCard label="Accepted" value={totals.accepted} />
          <MetricCard label="Acceptance rate" value={`${Math.round(rate * 100)}%`} />
        </div>
        <DataTable
          columns={[
            { key: 'user', label: 'User', render: (d) => d.user?.username },
            { key: 'status', label: 'Status', render: (d) => (
              <StatusBadge status={d.linkedin_profile?.daemon_status}>
                {d.linkedin_profile?.daemon_status || 'unknown'}
              </StatusBadge>
            )},
            { key: 'connects', label: 'Invites (7d)',
              render: (d) => d.metrics_7d?.connects_sent ?? 0 },
            { key: 'accepted', label: 'Accepted',
              render: (d) => d.metrics_7d?.accepted ?? 0 },
            { key: 'rate', label: 'Rate', render: (d) =>
              `${Math.round((d.metrics_7d?.acceptance_rate || 0) * 100)}%` },
            { key: 'follow_ups', label: 'Messages (7d)',
              render: (d) => d.metrics_7d?.follow_ups_sent ?? 0 },
          ]}
          rows={dashboards || []}
          empty="No operators have data yet."
        />
      </div>
    </>
  )
}

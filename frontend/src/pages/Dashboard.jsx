import { useQuery } from '@tanstack/react-query'
import { Link } from 'react-router-dom'
import { Rocket } from 'lucide-react'
import { formatDistanceToNow } from 'date-fns'
import {
  ResponsiveContainer, BarChart, Bar, XAxis, YAxis, Tooltip, Cell,
} from 'recharts'
import Topbar from '../components/Topbar.jsx'
import MetricCard from '../components/MetricCard.jsx'
import StatusBadge from '../components/StatusBadge.jsx'
import LoadingSpinner from '../components/LoadingSpinner.jsx'
import EmptyState from '../components/EmptyState.jsx'
import { api } from '../api/client.js'
import { useAuth } from '../auth/AuthContext.jsx'

const PIPELINE_ORDER = [
  'Qualified', 'Ready to Connect', 'Pending', 'Connected', 'Completed', 'Failed',
]
const PIPELINE_COLORS = ['#AD7FF5', '#5C16CC', '#F79009', '#12B76A', '#320972', '#F04438']

export default function Dashboard() {
  const { user } = useAuth()

  const { data, isLoading } = useQuery({
    queryKey: ['dashboard'],
    queryFn: () => api.get('/dashboard/').then((r) => r.data),
    refetchInterval: 30_000,
  })

  if (isLoading) return <LoadingSpinner fullscreen />

  const profile = data?.linkedin_profile || {}
  const metrics = data?.metrics_7d || {}
  const pipeline = data?.pipeline || {}
  const pipelineData = PIPELINE_ORDER.map((state) => ({ state, count: pipeline[state] || 0 }))

  const statusTone = {
    running: 'success', idle: 'neutral', paused: 'warning',
    error: 'error', unconfigured: 'warning',
  }[profile.daemon_status] || 'neutral'

  return (
    <>
      <Topbar
        title={`Good day, ${user?.first_name || user?.username}`}
        subtitle={
          profile.last_heartbeat
            ? `Last active ${formatDistanceToNow(new Date(profile.last_heartbeat))} ago`
            : 'Not yet active'
        }
        right={
          <StatusBadge tone={statusTone} dot={profile.daemon_status === 'running'}>
            {profile.daemon_status || 'unknown'}
          </StatusBadge>
        }
      />

      <div className="p-8 space-y-6">
        {!profile.connected && (
          <EmptyState
            icon={Rocket}
            title="Finish setting up your account"
            body="Connect your LinkedIn account and create your first campaign to start running outbound."
            action={<Link to="/onboarding" className="btn-primary">Start onboarding</Link>}
          />
        )}

        <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-4">
          <MetricCard label="Invites sent (7d)" value={metrics.connects_sent ?? 0} />
          <MetricCard label="Accepted" value={metrics.accepted ?? 0} />
          <MetricCard label="Messages sent (7d)" value={metrics.follow_ups_sent ?? 0} />
          <MetricCard
            label="Acceptance rate"
            value={`${Math.round((metrics.acceptance_rate || 0) * 100)}%`}
          />
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <div className="card lg:col-span-2">
            <div className="flex items-center justify-between mb-4">
              <h2 className="font-heading font-semibold text-lg">Pipeline</h2>
              <span className="text-xs text-zuddl-gray">deals by stage</span>
            </div>
            <ResponsiveContainer width="100%" height={260}>
              <BarChart data={pipelineData} layout="vertical" margin={{ left: 30 }}>
                <XAxis type="number" hide />
                <YAxis type="category" dataKey="state" width={130}
                  tick={{ fill: '#667085', fontSize: 12 }} axisLine={false} tickLine={false} />
                <Tooltip cursor={{ fill: '#F7F3FF' }} />
                <Bar dataKey="count" radius={[0, 6, 6, 0]}>
                  {pipelineData.map((_, i) => <Cell key={i} fill={PIPELINE_COLORS[i]} />)}
                </Bar>
              </BarChart>
            </ResponsiveContainer>
          </div>

          <div className="card">
            <h2 className="font-heading font-semibold text-lg mb-4">Campaigns</h2>
            <div className="text-3xl font-heading font-bold text-zuddl-primary">
              {data?.campaigns?.count ?? 0}
            </div>
            <p className="text-xs text-zuddl-gray mt-1">active campaigns</p>
            <ul className="mt-4 space-y-2 text-sm">
              {(data?.campaigns?.names || []).slice(0, 6).map((n) => (
                <li key={n} className="truncate text-zuddl-primary">• {n}</li>
              ))}
              {!data?.campaigns?.count && (
                <li className="text-zuddl-gray text-xs">No campaigns yet.</li>
              )}
            </ul>
            <Link to="/campaigns" className="btn-secondary w-full mt-5 text-sm">
              View all
            </Link>
          </div>
        </div>
      </div>
    </>
  )
}

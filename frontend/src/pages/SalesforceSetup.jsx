import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Link2, RefreshCw, Trash2 } from 'lucide-react'
import { useSearchParams } from 'react-router-dom'
import Topbar from '../components/Topbar.jsx'
import LoadingSpinner from '../components/LoadingSpinner.jsx'
import StatusBadge from '../components/StatusBadge.jsx'
import DataTable from '../components/DataTable.jsx'
import EmptyState from '../components/EmptyState.jsx'
import { api } from '../api/client.js'

const REDIRECT_URI = window.location.origin + '/settings/salesforce'

export default function SalesforceSetup() {
  const [params] = useSearchParams()
  const qc = useQueryClient()
  const [error, setError] = useState(null)

  const config = useQuery({
    queryKey: ['sf-config'],
    queryFn: () => api.get('/salesforce/config/').then((r) => r.data),
  })
  const mappings = useQuery({
    queryKey: ['sf-mappings'],
    queryFn: () => api.get('/salesforce/mappings/').then((r) => r.data),
  })
  const logs = useQuery({
    queryKey: ['sf-sync-logs'],
    queryFn: () => api.get('/salesforce/sync-logs/').then((r) => r.data),
    enabled: !!config.data?.connected,
  })

  // OAuth callback: SF redirects back here with ?code= → exchange + persist.
  const callback = useMutation({
    mutationFn: (code) => api.post('/salesforce/oauth/callback/', { code, redirect_uri: REDIRECT_URI }),
    onSuccess: () => {
      qc.invalidateQueries({ queryKey: ['sf-config'] })
      window.history.replaceState({}, '', '/settings/salesforce')
    },
    onError: (e) => setError(e.response?.data?.detail || 'OAuth exchange failed'),
  })
  const code = params.get('code')
  if (code && !callback.isPending && !callback.isSuccess) {
    callback.mutate(code)
  }

  const connect = async () => {
    setError(null)
    try {
      const { data } = await api.get('/salesforce/oauth/authorize/', {
        params: { redirect_uri: REDIRECT_URI },
      })
      window.location.href = data.authorization_url
    } catch (e) {
      setError(e.response?.data?.detail || 'Failed to start OAuth flow.')
    }
  }

  const disconnect = useMutation({
    mutationFn: () => api.delete('/salesforce/config/'),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sf-config'] }),
  })
  const triggerSync = useMutation({
    mutationFn: () => api.post('/salesforce/sync/'),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['sf-sync-logs'] }),
    onError: (e) => setError(
      e.response?.data?.detail || 'Sync failed — backend lands in Phase 5.',
    ),
  })

  if (config.isLoading) return <LoadingSpinner fullscreen />

  return (
    <>
      <Topbar
        title="Salesforce"
        subtitle="SF ownership determines which platform user runs outreach for each lead"
      />
      <div className="p-8 space-y-6 max-w-4xl">
        <div className="card">
          <h2 className="font-heading font-semibold text-lg mb-4">Connection</h2>
          {config.data?.connected ? (
            <div className="space-y-3 text-sm">
              <div className="flex items-center justify-between">
                <div>
                  <StatusBadge tone="success" dot>Connected</StatusBadge>
                  <div className="mt-2 text-zuddl-gray">
                    Instance: <span className="text-zuddl-primary">{config.data.instance_url}</span>
                  </div>
                </div>
                <button
                  className="btn-danger text-sm"
                  onClick={() => disconnect.mutate()}
                  disabled={disconnect.isPending}
                >
                  <Trash2 size={14} className="mr-1.5" /> Disconnect
                </button>
              </div>
            </div>
          ) : (
            <EmptyState
              icon={Link2}
              title="Not connected"
              body="Connect a Salesforce org via OAuth to pull ownership-routed leads into outreach."
              action={<button className="btn-primary" onClick={connect}>Connect Salesforce</button>}
            />
          )}
          {callback.isPending && <div className="text-sm text-zuddl-gray mt-3">Exchanging code…</div>}
          {error && <div className="text-sm text-zuddl-error mt-3">{error}</div>}
        </div>

        {config.data?.connected && (
          <>
            <div className="card">
              <div className="flex items-center justify-between mb-4">
                <h2 className="font-heading font-semibold text-lg">Owner mappings</h2>
                <span className="text-xs text-zuddl-gray">
                  Email matches auto-create on first sync
                </span>
              </div>
              <DataTable
                columns={[
                  { key: 'sf_user_name', label: 'SF user' },
                  { key: 'sf_user_email', label: 'SF email' },
                  { key: 'linkedin_profile_username', label: 'LinkedIn operator' },
                  { key: 'is_active', label: 'Active',
                    render: (m) => m.is_active ? 'yes' : 'no' },
                ]}
                rows={mappings.data?.results || []}
                empty="No owner mappings yet. Run a sync to auto-create from email matches."
              />
            </div>

            <div className="card">
              <div className="flex items-center justify-between mb-4">
                <h2 className="font-heading font-semibold text-lg">Recent syncs</h2>
                <button
                  className="btn-secondary text-sm"
                  onClick={() => triggerSync.mutate()}
                  disabled={triggerSync.isPending}
                >
                  <RefreshCw size={14} className="mr-1.5" /> Sync now
                </button>
              </div>
              <DataTable
                columns={[
                  { key: 'started_at', label: 'Started',
                    render: (l) => new Date(l.started_at).toLocaleString() },
                  { key: 'status', label: 'Status',
                    render: (l) => <StatusBadge status={l.status} /> },
                  { key: 'records_found', label: 'Found' },
                  { key: 'records_created', label: 'Created' },
                ]}
                rows={logs.data || []}
                empty="No sync runs yet."
              />
            </div>
          </>
        )}
      </div>
    </>
  )
}

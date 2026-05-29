import { useState } from 'react'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Plus, Copy, Check } from 'lucide-react'
import Topbar from '../components/Topbar.jsx'
import LoadingSpinner from '../components/LoadingSpinner.jsx'
import DataTable from '../components/DataTable.jsx'
import StatusBadge from '../components/StatusBadge.jsx'
import { api } from '../api/client.js'

export default function TeamMembers() {
  const qc = useQueryClient()
  const [showInvite, setShowInvite] = useState(false)
  const [invited, setInvited] = useState(null)
  const [error, setError] = useState(null)

  const { data: memberships, isLoading } = useQuery({
    queryKey: ['memberships'],
    queryFn: () => api.get('/memberships/').then((r) => r.data),
  })
  const { data: orgs } = useQuery({
    queryKey: ['organizations'],
    queryFn: () => api.get('/organizations/').then((r) => r.data),
  })
  const orgId = orgs?.results?.[0]?.id

  const invite = useMutation({
    mutationFn: (payload) => api.post(`/organizations/${orgId}/invite/`, payload),
    onSuccess: ({ data }) => {
      setInvited(data)
      setShowInvite(false)
      qc.invalidateQueries({ queryKey: ['memberships'] })
    },
    onError: (e) => setError(
      e.response?.data?.detail || JSON.stringify(e.response?.data) || 'Invite failed',
    ),
  })

  const changeRole = useMutation({
    mutationFn: ({ id, role }) => api.patch(`/memberships/${id}/`, { role }),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['memberships'] }),
  })
  const remove = useMutation({
    mutationFn: (id) => api.delete(`/memberships/${id}/`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['memberships'] }),
  })

  if (isLoading) return <LoadingSpinner fullscreen />

  return (
    <>
      <Topbar
        title="Team"
        subtitle="Invite operators and manage roles"
        right={
          <button className="btn-primary text-sm" onClick={() => { setShowInvite(true); setError(null); setInvited(null) }}>
            <Plus size={16} className="mr-1.5" /> Invite user
          </button>
        }
      />
      <div className="p-8 space-y-5">
        {invited && <InviteResult invited={invited} onDismiss={() => setInvited(null)} />}
        {showInvite && (
          <InviteForm
            onSubmit={(payload) => invite.mutate(payload)}
            onCancel={() => setShowInvite(false)}
            busy={invite.isPending}
            error={error}
          />
        )}
        <DataTable
          columns={[
            { key: 'user_username', label: 'User' },
            { key: 'user_email', label: 'Email' },
            { key: 'role', label: 'Role', render: (m) => (
              <select
                value={m.role}
                onChange={(e) => changeRole.mutate({ id: m.id, role: e.target.value })}
                className="input !py-1 !px-2 text-xs"
              >
                <option value="admin">admin</option>
                <option value="manager">manager</option>
                <option value="operator">operator</option>
                <option value="viewer">viewer</option>
              </select>
            )},
            { key: 'actions', label: '', render: (m) => (
              <button
                className="text-xs text-zuddl-error hover:underline"
                onClick={() => {
                  if (confirm(`Remove ${m.user_username} from this org?`)) remove.mutate(m.id)
                }}
              >
                Remove
              </button>
            )},
          ]}
          rows={memberships?.results || []}
          empty="No memberships yet."
        />
      </div>
    </>
  )
}

function InviteForm({ onSubmit, onCancel, busy, error }) {
  const [form, setForm] = useState({ email: '', username: '', role: 'operator' })
  return (
    <form
      className="card max-w-2xl space-y-4"
      onSubmit={(e) => { e.preventDefault(); onSubmit(form) }}
    >
      <h2 className="font-heading font-semibold text-lg">Invite a teammate</h2>
      <div className="grid grid-cols-2 gap-3">
        <div>
          <label className="label">Email</label>
          <input className="input" type="email" required
            value={form.email}
            onChange={(e) => setForm({ ...form, email: e.target.value })} />
        </div>
        <div>
          <label className="label">Username</label>
          <input className="input" required
            value={form.username}
            onChange={(e) => setForm({ ...form, username: e.target.value })}
            placeholder="auto-derived from email if blank" />
        </div>
      </div>
      <div>
        <label className="label">Role</label>
        <select className="input" value={form.role}
          onChange={(e) => setForm({ ...form, role: e.target.value })}>
          <option value="operator">operator — runs their own outreach</option>
          <option value="viewer">viewer — read-only</option>
          <option value="manager">manager — sees all org data</option>
          <option value="admin">admin — manages users + SF config</option>
        </select>
      </div>
      {error && <div className="text-sm text-zuddl-error">{error}</div>}
      <div className="flex gap-3">
        <button type="button" className="btn-secondary" onClick={onCancel}>Cancel</button>
        <button className="btn-primary" disabled={busy}>
          {busy ? 'Creating…' : 'Create user'}
        </button>
      </div>
    </form>
  )
}

function InviteResult({ invited, onDismiss }) {
  const [copied, setCopied] = useState(false)
  const copy = () => {
    navigator.clipboard.writeText(invited.temporary_password)
    setCopied(true)
    setTimeout(() => setCopied(false), 2000)
  }
  return (
    <div className="card border-zuddl-accent1">
      <div className="flex items-start justify-between gap-3">
        <div className="space-y-2 text-sm">
          <h3 className="font-heading font-semibold text-zuddl-primary">User created</h3>
          <div className="text-zuddl-gray">
            Share these credentials with <span className="text-zuddl-primary font-medium">{invited.email}</span> out-of-band.
          </div>
          <div className="space-y-1">
            <div className="text-zuddl-gray text-xs uppercase tracking-wide">Username (to log in)</div>
            <div className="font-mono bg-zuddl-light px-2 py-1.5 rounded text-zuddl-primary">
              {invited.username}
            </div>
          </div>
          <div className="space-y-1">
            <div className="text-zuddl-gray text-xs uppercase tracking-wide">Temporary password</div>
            <div className="flex items-center gap-2 font-mono bg-zuddl-light p-2 rounded text-zuddl-primary">
              {invited.temporary_password}
              <button onClick={copy} className="text-zuddl-accent1">
                {copied ? <Check size={14} /> : <Copy size={14} />}
              </button>
            </div>
          </div>
        </div>
        <button className="text-zuddl-gray text-sm" onClick={onDismiss}>Dismiss</button>
      </div>
    </div>
  )
}

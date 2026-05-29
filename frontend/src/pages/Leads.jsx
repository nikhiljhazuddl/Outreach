import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import Topbar from '../components/Topbar.jsx'
import DataTable from '../components/DataTable.jsx'
import LoadingSpinner from '../components/LoadingSpinner.jsx'
import StatusBadge from '../components/StatusBadge.jsx'
import { api } from '../api/client.js'

const ALL_STATES = ['Pending', 'Qualified', 'Ready to Connect', 'Connected', 'Completed', 'Failed']

const STATE_LABEL = {
  Failed: 'Not fit',
  FAILED: 'Not fit',
}

function stateLabel(s) {
  return STATE_LABEL[s] || s
}

export default function Leads() {
  const [q, setQ] = useState('')
  const [statusFilter, setStatusFilter] = useState('')
  const [campaignFilter, setCampaignFilter] = useState('')

  const { data, isLoading } = useQuery({
    queryKey: ['leads'],
    queryFn: () => api.get('/leads/?page_size=10000').then((r) => r.data),
  })
  const { data: dealsData } = useQuery({
    queryKey: ['leads-deals'],
    queryFn: () => api.get('/deals/?page_size=10000').then((r) => r.data),
  })
  const { data: campaignsData } = useQuery({
    queryKey: ['campaigns'],
    queryFn: () => api.get('/campaigns/').then((r) => r.data),
  })

  if (isLoading) return <LoadingSpinner fullscreen />

  // Build maps from deals
  const dealsByLeadId = {}
  for (const d of (dealsData?.results || [])) {
    if (!dealsByLeadId[d.lead]) dealsByLeadId[d.lead] = []
    dealsByLeadId[d.lead].push(d)
  }

  const campaigns = campaignsData?.results || []
  const campaignNameById = Object.fromEntries(campaigns.map((c) => [c.id, c.name]))

  const rows = (data?.results || []).filter((l) => {
    // text search
    if (q && !l.public_identifier?.toLowerCase().includes(q.toLowerCase())) return false
    const deals = dealsByLeadId[l.id] || []
    // status filter
    if (statusFilter) {
      if (!deals.some((d) => d.state === statusFilter)) return false
    }
    // campaign filter
    if (campaignFilter) {
      if (!deals.some((d) => String(d.campaign) === campaignFilter)) return false
    }
    return true
  })

  return (
    <>
      <Topbar title="Leads" subtitle="Everyone your campaigns have touched" />
      <div className="p-8 space-y-4">
        {/* Filters row */}
        <div className="flex flex-wrap gap-3 items-center">
          <input
            className="input max-w-xs"
            placeholder="Search by identifier…"
            value={q}
            onChange={(e) => setQ(e.target.value)}
          />
          <select
            className="input max-w-[180px]"
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
          >
            <option value="">All statuses</option>
            {ALL_STATES.map((s) => (
              <option key={s} value={s}>{STATE_LABEL[s] || s.replace(/_/g, ' ')}</option>
            ))}
          </select>
          <select
            className="input max-w-[220px]"
            value={campaignFilter}
            onChange={(e) => setCampaignFilter(e.target.value)}
          >
            <option value="">All campaigns</option>
            {campaigns.map((c) => (
              <option key={c.id} value={String(c.id)}>{c.name}</option>
            ))}
          </select>
          {(q || statusFilter || campaignFilter) && (
            <button
              className="text-sm text-zuddl-accent1 hover:underline"
              onClick={() => { setQ(''); setStatusFilter(''); setCampaignFilter('') }}
            >
              Clear filters
            </button>
          )}
          <span className="text-sm text-zuddl-gray ml-auto">{rows.length} lead{rows.length !== 1 ? 's' : ''}</span>
        </div>

        <DataTable
          columns={[
            { key: 'public_identifier', label: 'Identifier', render: (l) => (
              <Link to={`/leads/${l.id}`} className="text-zuddl-accent1 hover:underline">
                {l.public_identifier}
              </Link>
            )},
            { key: 'state', label: 'Status', render: (l) => {
              const deals = dealsByLeadId[l.id] || []
              if (!deals.length) return <span className="text-zuddl-gray">—</span>
              return (
                <div className="flex flex-wrap gap-1">
                  {deals.map((d) => (
                    <StatusBadge key={d.id} status={d.state}>
                      {STATE_LABEL[d.state] || d.state}
                    </StatusBadge>
                  ))}
                </div>
              )
            }},
            { key: 'campaign', label: 'Campaign', render: (l) => {
              const deals = dealsByLeadId[l.id] || []
              if (!deals.length) return <span className="text-zuddl-gray">—</span>
              return (
                <div className="text-xs text-zuddl-gray space-y-0.5">
                  {deals.map((d) => (
                    <div key={d.id}>{campaignNameById[d.campaign] || `#${d.campaign}`}</div>
                  ))}
                </div>
              )
            }},
            { key: 'linkedin_url', label: 'LinkedIn', render: (l) => (
              <a href={l.linkedin_url} target="_blank" rel="noreferrer"
                 className="text-zuddl-accent1 hover:underline text-xs">profile ↗</a>
            )},
            { key: 'update_date', label: 'Updated', render: (l) =>
              new Date(l.update_date).toLocaleDateString() },
          ]}
          rows={rows}
          empty="No leads yet."
        />
      </div>
    </>
  )
}

import { useState } from 'react'
import { Link } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import Topbar from '../components/Topbar.jsx'
import DataTable from '../components/DataTable.jsx'
import LoadingSpinner from '../components/LoadingSpinner.jsx'
import StatusBadge from '../components/StatusBadge.jsx'
import { api } from '../api/client.js'

export default function Leads() {
  const [q, setQ] = useState('')
  const { data, isLoading } = useQuery({
    queryKey: ['leads'],
    queryFn: () => api.get('/leads/').then((r) => r.data),
  })
  const { data: dealsData } = useQuery({
    queryKey: ['leads-deals'],
    queryFn: () => api.get('/deals/').then((r) => r.data),
  })
  if (isLoading) return <LoadingSpinner fullscreen />

  const stateByLeadId = {}
  for (const d of (dealsData?.results || [])) {
    stateByLeadId[d.lead] = d.state
  }

  const rows = (data?.results || []).filter((l) =>
    !q || l.public_identifier?.toLowerCase().includes(q.toLowerCase()),
  )

  return (
    <>
      <Topbar title="Leads" subtitle="Everyone your campaigns have touched" />
      <div className="p-8 space-y-5">
        <input
          className="input max-w-md"
          placeholder="Search by public identifier"
          value={q}
          onChange={(e) => setQ(e.target.value)}
        />
        <DataTable
          columns={[
            { key: 'public_identifier', label: 'Identifier', render: (l) => (
              <Link to={`/leads/${l.id}`} className="text-zuddl-accent1 hover:underline">
                {l.public_identifier}
              </Link>
            )},
            { key: 'state', label: 'State', render: (l) => {
              const s = stateByLeadId[l.id]
              return s ? <StatusBadge status={s} /> : <span className="text-zuddl-gray">—</span>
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

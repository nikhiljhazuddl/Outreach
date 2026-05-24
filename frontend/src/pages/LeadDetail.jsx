import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import Topbar from '../components/Topbar.jsx'
import LoadingSpinner from '../components/LoadingSpinner.jsx'
import StatusBadge from '../components/StatusBadge.jsx'
import { api } from '../api/client.js'

export default function LeadDetail() {
  const { id } = useParams()
  const { data: lead, isLoading } = useQuery({
    queryKey: ['lead', id],
    queryFn: () => api.get(`/leads/${id}/`).then((r) => r.data),
  })
  const { data: dealsData } = useQuery({
    queryKey: ['deals'],
    queryFn: () => api.get('/deals/').then((r) => r.data),
  })
  if (isLoading) return <LoadingSpinner fullscreen />

  const deals = (dealsData?.results || []).filter((d) => d.lead === lead?.id)

  return (
    <>
      <Topbar
        title={lead?.public_identifier || 'Lead'}
        subtitle={
          <Link to="/leads" className="text-zuddl-accent1 hover:underline">
            ← All leads
          </Link>
        }
      />
      <div className="p-8 grid grid-cols-1 lg:grid-cols-5 gap-6">
        <div className="card lg:col-span-3 space-y-3 text-sm">
          <h2 className="font-heading font-semibold text-lg">Profile</h2>
          <Row label="LinkedIn URL" value={
            <a href={lead?.linkedin_url} target="_blank" rel="noreferrer"
               className="text-zuddl-accent1 hover:underline">{lead?.linkedin_url}</a>
          } />
          <Row label="Public ID" value={lead?.public_identifier} />
          <Row label="URN" value={lead?.urn || '—'} />
          <Row label="Disqualified" value={lead?.disqualified ? 'yes' : 'no'} />
        </div>
        <div className="card lg:col-span-2 space-y-3">
          <h2 className="font-heading font-semibold text-lg">Deals</h2>
          {!deals.length && <div className="text-sm text-zuddl-gray">No deals.</div>}
          {deals.map((d) => (
            <div key={d.id} className="border-t border-zuddl-border pt-3 first:border-t-0 first:pt-0">
              <div className="flex items-center justify-between">
                <span className="text-sm text-zuddl-primary font-medium">{d.campaign_name}</span>
                <StatusBadge status={d.state} />
              </div>
              {d.outcome && (
                <div className="text-xs text-zuddl-gray mt-1">Outcome: {d.outcome}</div>
              )}
              {d.reason && (
                <p className="text-xs text-zuddl-gray mt-1 line-clamp-3">{d.reason}</p>
              )}
            </div>
          ))}
        </div>
      </div>
    </>
  )
}

function Row({ label, value }) {
  return (
    <div className="flex justify-between gap-4">
      <span className="text-zuddl-gray">{label}</span>
      <span className="text-zuddl-primary truncate">{value}</span>
    </div>
  )
}

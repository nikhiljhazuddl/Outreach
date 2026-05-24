import { useState } from 'react'
import { Link, useParams } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import clsx from 'clsx'
import Topbar from '../components/Topbar.jsx'
import LoadingSpinner from '../components/LoadingSpinner.jsx'
import DataTable from '../components/DataTable.jsx'
import StatusBadge from '../components/StatusBadge.jsx'
import { api } from '../api/client.js'

const TABS = ['Pipeline', 'Leads', 'Settings']

export default function CampaignDetail() {
  const { id } = useParams()
  const [tab, setTab] = useState('Pipeline')

  const { data: campaign, isLoading } = useQuery({
    queryKey: ['campaign', id],
    queryFn: () => api.get(`/campaigns/${id}/`).then((r) => r.data),
  })

  const { data: dealsData } = useQuery({
    queryKey: ['deals', id],
    queryFn: () => api.get(`/deals/?campaign=${id}`).then((r) => r.data),
    enabled: !!id,
  })

  if (isLoading) return <LoadingSpinner fullscreen />

  return (
    <>
      <Topbar
        title={campaign?.name || 'Campaign'}
        subtitle={
          <Link to="/campaigns" className="text-zuddl-accent1 hover:underline">
            ← All campaigns
          </Link>
        }
      />
      <div className="px-8 pt-4">
        <div className="flex gap-1 border-b border-zuddl-border">
          {TABS.map((t) => (
            <button
              key={t}
              onClick={() => setTab(t)}
              className={clsx(
                'px-4 py-2 text-sm font-medium border-b-2 transition-colors',
                tab === t
                  ? 'border-zuddl-accent1 text-zuddl-primary'
                  : 'border-transparent text-zuddl-gray hover:text-zuddl-primary',
              )}
            >
              {t}
            </button>
          ))}
        </div>
      </div>

      <div className="p-8">
        {tab === 'Pipeline' && <PipelineTab deals={dealsData?.results || []} />}
        {tab === 'Leads' && <LeadsTab deals={dealsData?.results || []} />}
        {tab === 'Settings' && <SettingsTab campaign={campaign} />}
      </div>
    </>
  )
}

function PipelineTab({ deals }) {
  const counts = deals.reduce((acc, d) => ((acc[d.state] = (acc[d.state] || 0) + 1), acc), {})
  return (
    <div className="grid grid-cols-2 md:grid-cols-3 lg:grid-cols-6 gap-3">
      {Object.entries(counts).map(([state, c]) => (
        <div key={state} className="card">
          <div className="text-xs text-zuddl-gray">{state}</div>
          <div className="text-2xl font-heading font-bold text-zuddl-primary mt-1">{c}</div>
        </div>
      ))}
      {!deals.length && (
        <div className="col-span-full text-sm text-zuddl-gray">No deals yet.</div>
      )}
    </div>
  )
}

function LeadsTab({ deals }) {
  return (
    <DataTable
      columns={[
        { key: 'lead', label: 'Lead', render: (d) => (
          <Link to={`/leads/${d.lead}`} className="text-zuddl-accent1 hover:underline">
            {d.lead_public_identifier}
          </Link>
        )},
        { key: 'state', label: 'State', render: (d) => <StatusBadge status={d.state} /> },
        { key: 'outcome', label: 'Outcome', render: (d) => d.outcome || '—' },
        { key: 'update_date', label: 'Updated', render: (d) => new Date(d.update_date).toLocaleDateString() },
      ]}
      rows={deals}
      empty="No leads in this campaign yet."
    />
  )
}

function SettingsTab({ campaign }) {
  if (!campaign) return null
  return (
    <div className="card max-w-2xl space-y-3 text-sm">
      <Row label="Name" value={campaign.name} />
      <Row label="Booking link" value={campaign.booking_link || '—'} />
      <Row label="Owner" value={campaign.owner_username || '—'} />
      <Row label="Objective" value={campaign.campaign_objective || '—'} multiline />
      <Row label="Product docs" value={campaign.product_docs || '—'} multiline />
    </div>
  )
}

function Row({ label, value, multiline }) {
  return (
    <div className={clsx(multiline ? 'block' : 'flex justify-between gap-4')}>
      <span className="text-zuddl-gray">{label}</span>
      <span className={clsx('text-zuddl-primary', multiline && 'block mt-1 whitespace-pre-wrap')}>
        {value}
      </span>
    </div>
  )
}

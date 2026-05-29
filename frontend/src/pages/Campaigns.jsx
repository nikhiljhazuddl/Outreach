import { Link } from 'react-router-dom'
import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query'
import { Megaphone, Plus, Trash2 } from 'lucide-react'
import Topbar from '../components/Topbar.jsx'
import LoadingSpinner from '../components/LoadingSpinner.jsx'
import EmptyState from '../components/EmptyState.jsx'
import { api } from '../api/client.js'

export default function Campaigns() {
  const qc = useQueryClient()
  const { data, isLoading } = useQuery({
    queryKey: ['campaigns'],
    queryFn: () => api.get('/campaigns/').then((r) => r.data),
  })

  const deleteCampaign = useMutation({
    mutationFn: (id) => api.delete(`/campaigns/${id}/`),
    onSuccess: () => qc.invalidateQueries({ queryKey: ['campaigns'] }),
  })

  const handleDelete = (e, campaign) => {
    e.preventDefault()
    e.stopPropagation()
    if (confirm(`Delete "${campaign.name}"? This will also delete all its deals and cannot be undone.`)) {
      deleteCampaign.mutate(campaign.id)
    }
  }

  if (isLoading) return <LoadingSpinner fullscreen />
  const campaigns = data?.results || []

  return (
    <>
      <Topbar
        title="Campaigns"
        subtitle="Independent outbound campaigns — your messaging, your booking link"
        right={
          <Link to="/campaigns/new" className="btn-primary text-sm">
            <Plus size={16} className="mr-1.5" /> New campaign
          </Link>
        }
      />
      <div className="p-8">
        {!campaigns.length ? (
          <EmptyState
            icon={Megaphone}
            title="No campaigns yet"
            body="Each campaign has its own target audience, messaging, and ML model. Start with one."
            action={<Link to="/campaigns/new" className="btn-primary">Create campaign</Link>}
          />
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            {campaigns.map((c) => (
              <Link
                key={c.id}
                to={`/campaigns/${c.id}`}
                className="card hover:border-zuddl-accent1 transition-colors group"
              >
                <div className="flex items-start justify-between gap-2">
                  <h3 className="font-heading font-semibold text-lg text-zuddl-primary truncate">
                    {c.name}
                  </h3>
                  <div className="flex items-center gap-2 shrink-0">
                    {c.is_freemium && (
                      <span className="text-xs bg-zuddl-light text-zuddl-accent1 px-2 py-0.5 rounded-full">
                        freemium
                      </span>
                    )}
                    <button
                      onClick={(e) => handleDelete(e, c)}
                      className="opacity-0 group-hover:opacity-100 transition-opacity p-1 rounded hover:bg-red-50 text-zuddl-gray hover:text-zuddl-error"
                      title="Delete campaign"
                    >
                      <Trash2 size={15} />
                    </button>
                  </div>
                </div>
                <p className="text-sm text-zuddl-gray mt-2 line-clamp-2">
                  {c.campaign_objective || 'No objective set.'}
                </p>
                <div className="text-xs text-zuddl-gray mt-4">
                  Owner: <span className="text-zuddl-primary">{c.owner_username || '—'}</span>
                </div>
              </Link>
            ))}
          </div>
        )}
      </div>
    </>
  )
}

import { useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { useQuery } from '@tanstack/react-query'
import Topbar from '../components/Topbar.jsx'
import { api } from '../api/client.js'

export default function CampaignCreate() {
  const navigate = useNavigate()
  const [error, setError] = useState(null)
  const [busy, setBusy] = useState(false)
  const { data: orgs } = useQuery({
    queryKey: ['organizations'],
    queryFn: () => api.get('/organizations/').then((r) => r.data),
  })
  const myOrg = orgs?.results?.[0]

  const onSubmit = async (e) => {
    e.preventDefault()
    setError(null); setBusy(true)
    const fd = new FormData(e.currentTarget)
    try {
      const { data } = await api.post('/campaigns/', {
        organization: myOrg?.id,
        name: fd.get('name'),
        product_docs: fd.get('product_docs'),
        campaign_objective: fd.get('campaign_objective'),
        booking_link: fd.get('booking_link'),
        seed_public_ids: (fd.get('seed_public_ids') || '')
          .split('\n').map(s => s.trim()).filter(Boolean),
      })
      navigate(`/campaigns/${data.id}`)
    } catch (err) {
      setError(err.response?.data?.detail || JSON.stringify(err.response?.data) || 'Failed to create campaign.')
    } finally { setBusy(false) }
  }

  return (
    <>
      <Topbar title="New campaign" subtitle="One target audience, one ML model, one booking link" />
      <div className="p-8">
        <form onSubmit={onSubmit} className="max-w-2xl space-y-6">
          <div className="card space-y-4">
            <h2 className="font-heading font-semibold text-lg">Campaign details</h2>
            <div>
              <label className="label">Name</label>
              <input className="input" name="name" required />
            </div>
            <div>
              <label className="label">Product / company description</label>
              <textarea className="input" name="product_docs" rows={6} required />
              <p className="helper">The qualifier prompt + follow-up agent both read this.</p>
            </div>
          </div>

          <div className="card space-y-4">
            <h2 className="font-heading font-semibold text-lg">Targeting</h2>
            <div>
              <label className="label">Target audience (ICP)</label>
              <textarea className="input" name="campaign_objective" rows={3} required />
            </div>
            <div>
              <label className="label">Seed LinkedIn URLs (one per line, optional)</label>
              <textarea className="input" name="seed_public_ids" rows={3}
                placeholder="https://linkedin.com/in/janedoe" />
            </div>
          </div>

          <div className="card space-y-4">
            <h2 className="font-heading font-semibold text-lg">Outreach</h2>
            <div>
              <label className="label">Booking link</label>
              <input className="input" name="booking_link" type="url"
                placeholder="https://cal.com/you/15min" />
            </div>
          </div>

          {error && <div className="text-sm text-zuddl-error">{error}</div>}
          <div className="flex gap-3">
            <button type="button" className="btn-secondary" onClick={() => navigate(-1)}>
              Cancel
            </button>
            <button className="btn-primary" type="submit" disabled={busy}>
              {busy ? 'Creating…' : 'Create campaign'}
            </button>
          </div>
        </form>
      </div>
    </>
  )
}
